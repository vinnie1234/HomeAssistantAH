"""Refreshing the data of a household and its AH accounts.

The bonus is the same for everyone, so the household reads it once (BonusCoordinator). Each account reads what is
its own: the member, Premium, messages, koopzegels, store and Bonus Box (AccountCoordinator), the products it bought
before (ProductsCoordinator) and its receipts (ReceiptsCoordinator). The household's spending and advice take the
receipts of all accounts together (HouseholdCoordinator), so a product two people buy is on the list once.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, replace
from datetime import date, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.debounce import Debouncer
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import AhAuthError, AhClient, AhDataError, AhError, AhGraphQlError
from .archive import (
    ArchiveData,
    ReceiptArchive,
    merge_archives,
    with_all_queued,
    with_pending,
    with_receipts,
    with_unreadable,
)
from .categories import CategoryIndex, build_index, find_product, price_fits, unit_price, unknown_lines
from .const import (
    DOMAIN,
    PERSONAL_PROMOTION_TYPES,
    PRODUCT_SEARCH_MIN_PURCHASES,
    PRODUCT_SEARCHES_PER_REFRESH,
    REANALYSE_COOLDOWN_SECONDS,
    RECEIPT_DETAILS_PER_REFRESH,
    RECEIPT_LIST_VERSION,
    RECEIPTS_MAX,
    RECEIPTS_PAGE_SIZE,
    SCAN_INTERVAL_ACCOUNT_MIN,
    SCAN_INTERVAL_BACKFILL_MIN,
    SCAN_INTERVAL_BONUS_HOURS,
    SCAN_INTERVAL_PRODUCTS_HOURS,
    SCAN_INTERVAL_RECEIPTS_MIN,
)
from .habits import Advice, Habit, advise, find_habits
from .models import (
    BonusBox,
    BonusPeriod,
    Member,
    MessageCenter,
    Product,
    Promotion,
    Receipt,
    ReceiptLine,
    ReceiptSummary,
    StampBalance,
    Store,
)
from .products import product_key
from .settings import Settings
from .spending import SpendingSummary, summarize

_LOGGER = logging.getLogger(__name__)

RECEIPTS_INTERVAL = timedelta(minutes=SCAN_INTERVAL_RECEIPTS_MIN)
BACKFILL_INTERVAL = timedelta(minutes=SCAN_INTERVAL_BACKFILL_MIN)


def _raise_for(err: AhError) -> None:
    """Turn an API error into what a coordinator reports: a new login, or a failed refresh."""
    if isinstance(err, AhAuthError):
        raise ConfigEntryAuthFailed(str(err)) from err
    raise UpdateFailed(str(err)) from err


async def _optional[T](name: str, call: Callable[[], Awaitable[T]]) -> T | None:
    """A part that may fail on its own (stamps, messages, ...) without taking the rest down. A login failure does."""
    try:
        return await call()
    except AhAuthError:
        raise
    except AhError as err:
        _LOGGER.warning("Could not read the %s of the AH account: %s", name, err)
        return None


def is_personal(promotion: Promotion) -> bool:
    return bool({promotion.promotion_type, promotion.segment_type} & PERSONAL_PROMOTION_TYPES)


# --- The household's bonus ---


@dataclass(frozen=True, slots=True)
class BonusData:
    period: BonusPeriod
    # The offers for everyone; personal offers are in the Bonus Box of each account
    promotions: tuple[Promotion, ...]


class BonusCoordinator(DataUpdateCoordinator[BonusData]):
    """The bonus of this week, read once for the household with the login of any account that works."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, clients: Callable[[], list[AhClient]]) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} bonus",
            config_entry=entry,
            update_interval=timedelta(hours=SCAN_INTERVAL_BONUS_HOURS),
        )
        self._clients = clients

    async def _async_update_data(self) -> BonusData:
        last_error: AhError | None = None
        for client in self._clients():
            try:
                return await self._read(client)
            except AhError as err:
                # The next account may still work: one expired login must not hide the bonus
                last_error = err
        if last_error is None:
            raise UpdateFailed("The household has no AH account")
        _raise_for(last_error)

    @staticmethod
    async def _read(client: AhClient) -> BonusData:
        period = await client.async_bonus_period(dt_util.now().date())
        promotions = await client.async_promotions(period)
        return BonusData(period, tuple(promotion for promotion in promotions if not is_personal(promotion)))


# --- One account ---


@dataclass(frozen=True, slots=True)
class AccountData:
    member: Member
    messages: MessageCenter | None
    stamps: StampBalance | None
    store: Store | None
    bonus_box: BonusBox | None


class AccountCoordinator(DataUpdateCoordinator[AccountData]):
    """The member, AH Premium, messages, koopzegels, favourite store and Bonus Box of one account."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: AhClient, title: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} account {title}",
            config_entry=entry,
            update_interval=timedelta(minutes=SCAN_INTERVAL_ACCOUNT_MIN),
        )
        self._client = client

    async def _async_update_data(self) -> AccountData:
        client = self._client
        try:
            member = await client.async_member()
            return AccountData(
                member=member,
                messages=await _optional("messages", client.async_messages),
                stamps=await _optional("koopzegels", client.async_stamps),
                store=await _optional("favourite store", client.async_favorite_store),
                bonus_box=await _optional("Bonus Box", self._bonus_box),
            )
        except AhError as err:
            _raise_for(err)

    async def _bonus_box(self) -> BonusBox:
        period = await self._client.async_bonus_period(dt_util.now().date())
        return await self._client.async_bonus_box(period)


# --- Products bought before ---


class ProductsCoordinator(DataUpdateCoordinator[tuple[Product, ...]]):
    """The products one account bought before, with their picture, price and bonus of now."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: AhClient, title: str) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} products {title}",
            config_entry=entry,
            update_interval=timedelta(hours=SCAN_INTERVAL_PRODUCTS_HOURS),
        )
        self._client = client

    async def _async_update_data(self) -> tuple[Product, ...]:
        try:
            return await self._client.async_previously_bought()
        except AhError as err:
            _raise_for(err)


def unique_products(products: Iterable[Product]) -> tuple[Product, ...]:
    """Products two accounts bought count once."""
    return tuple({product.id: product for product in products}.values())


# --- Receipts and what follows from them ---


@dataclass(frozen=True, slots=True)
class Insights:
    """Receipts and what follows from them: of one account, or of the whole household."""

    receipts: tuple[Receipt, ...]
    # Receipts found in the list that are still to be read in full
    pending: int
    index: CategoryIndex
    spending: SpendingSummary
    # Empty when shopping advice is off
    habits: tuple[Habit, ...]
    advice: tuple[Advice, ...]


def analyse(
    archive: ArchiveData,
    products: tuple[Product, ...],
    promotions: tuple[Promotion, ...],
    activated: tuple[Promotion, ...],
    today: date,
    settings: Settings,
) -> Insights:
    """Pure: the spending, habits and advice of an archive, with this week's offers and activated Bonus Box offers."""
    index = build_index(products, archive.overrides, archive.product_overrides, cached_products=archive.found_products)
    habits = find_habits(archive.receipts, index, today) if settings.shopping_advice else ()
    return Insights(
        receipts=archive.receipts,
        pending=len(archive.pending),
        index=index,
        spending=summarize(archive.receipts, index, today),
        habits=habits,
        advice=advise(habits, promotions, activated, today, settings.advises) if settings.shopping_advice else (),
    )


@dataclass(frozen=True, slots=True)
class _Inputs:
    """Everything an analysis uses."""

    archive: ArchiveData
    products: tuple[Product, ...]
    promotions: tuple[Promotion, ...]
    activated: tuple[Promotion, ...]
    today: date
    settings: Settings


class _Analyser:
    """Runs `analyse` in the executor, and only when something it uses changed.

    Matching every receipt line to the products bought before takes seconds for a long history: in the event loop
    that would freeze Home Assistant. Most refreshes find nothing new and get the last answer.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._last: tuple[_Inputs, Insights] | None = None

    async def async_analyse(self, inputs: _Inputs) -> Insights:
        if self._last is not None and self._last[0] == inputs:
            return self._last[1]
        insights = await self._hass.async_add_executor_job(
            analyse,
            inputs.archive,
            inputs.products,
            inputs.promotions,
            inputs.activated,
            inputs.today,
            inputs.settings,
        )
        self._last = (inputs, insights)
        return insights


class _ReanalysingCoordinator(DataUpdateCoordinator[Insights]):
    """A coordinator whose data follows other coordinators: their changes are analysed again, together."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, name: str, update_interval: timedelta | None) -> None:
        super().__init__(hass, _LOGGER, name=name, config_entry=entry, update_interval=update_interval)
        self._analyser = _Analyser(hass)
        self._reanalyser = Debouncer(
            hass, _LOGGER, cooldown=REANALYSE_COOLDOWN_SECONDS, immediate=True, function=self._async_reanalyse
        )

    def _inputs(self) -> _Inputs | None:
        """What to analyse; None while there is nothing yet."""
        raise NotImplementedError

    async def _async_analyse(self) -> Insights:
        inputs = self._inputs()
        if inputs is None:
            raise UpdateFailed("Nothing to analyse yet")
        return await self._analyser.async_analyse(inputs)

    @callback
    def async_reanalyse(self) -> None:
        self._reanalyser.async_schedule_call()

    async def _async_reanalyse(self) -> None:
        if self._inputs() is not None:
            self.async_set_updated_data(await self._async_analyse())

    async def async_shutdown(self) -> None:
        self._reanalyser.async_shutdown()
        await super().async_shutdown()


def unique_offers(offers: Iterable[Promotion]) -> tuple[Promotion, ...]:
    """Offers activated in several accounts count once."""
    return tuple({offer.id: offer for offer in offers}.values())


def _activated(account: AccountCoordinator) -> tuple[Promotion, ...]:
    data = account.data
    return data.bonus_box.activated if data and data.bonus_box else ()


def _promotions(bonus: BonusCoordinator) -> tuple[Promotion, ...]:
    return bonus.data.promotions if bonus.data else ()


def _products(products: ProductsCoordinator | None) -> tuple[Product, ...]:
    return products.data if products is not None and products.data else ()


def _unknown_to_search(data: ArchiveData, products: tuple[Product, ...]) -> list[ReceiptLine]:
    """Unlinked receipt lines to look up next in AH's search, built off the event loop."""
    index = build_index(products, data.overrides, data.product_overrides, cached_products=data.found_products)
    return unknown_lines(data.receipts, index, data.searched, PRODUCT_SEARCH_MIN_PURCHASES)[
        :PRODUCT_SEARCHES_PER_REFRESH
    ]


class ReceiptsCoordinator(_ReanalysingCoordinator):
    """Reads the receipts of one account into its archive and analyses it.

    Each refresh goes through the receipt list for receipts it does not know yet, and reads a batch of them in full.
    The first time (or after another history choice) it goes through the whole list back to the chosen history, and
    refreshes often until the queue is read. When the bonus, the Bonus Box or the products change,
    `async_reanalyse` updates the advice without asking the API.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: AhClient,
        archive: ReceiptArchive,
        sources: tuple[BonusCoordinator, AccountCoordinator, ProductsCoordinator | None],
        settings: Settings,
        title: str,
    ) -> None:
        super().__init__(hass, entry, f"{DOMAIN} receipts {title}", RECEIPTS_INTERVAL)
        self._client = client
        self._archive = archive
        self._bonus, self._account, self._products = sources
        self._settings = settings
        self._archived: ArchiveData | None = None

    @property
    def archived(self) -> ArchiveData:
        """The archive as it was last read or written; empty before the first refresh."""
        return self._archived or ArchiveData()

    async def _async_load(self) -> ArchiveData:
        return self._archived if self._archived is not None else await self._archive.async_load()

    async def _async_update_data(self) -> Insights:
        stored = await self._async_load()
        updated = stored if stored.started else replace(stored, started=dt_util.now())
        try:
            try:
                updated = await self._queue_new(updated)
            except AhAuthError:
                raise
            except AhError as err:
                # The receipts in the queue can still be read, and the archive has everything read before
                _LOGGER.warning("Could not read the AH receipt list: %s", err)
            updated = await self._async_keep(stored, await self._read_queued(updated))
            # Receipts are kept before the products are looked up: a search can take long or fail
            await self._async_keep(updated, await self._search_unknown(updated))
        except AhAuthError as err:
            _raise_for(err)
        updated = self.archived
        self.update_interval = BACKFILL_INTERVAL if updated.pending else RECEIPTS_INTERVAL
        return await self._async_analyse()

    async def _async_keep(self, before: ArchiveData, after: ArchiveData) -> ArchiveData:
        """Save the archive when it changed, and use it from now on."""
        if self._archived is not None:
            # A category or product set while the refresh waited on AH is newer than the copy the refresh started with
            after = replace(
                after, overrides=self._archived.overrides, product_overrides=self._archived.product_overrides
            )
        if after != before:
            await self._archive.async_save(after)
        self._archived = after
        return after

    def _inputs(self) -> _Inputs | None:
        if self._archived is None:
            return None
        return _Inputs(
            self._archived,
            _products(self._products),
            _promotions(self._bonus),
            _activated(self._account),
            dt_util.now().date(),
            self._settings,
        )

    async def _search_unknown(self, data: ArchiveData) -> ArchiveData:
        """Look up a few receipt lines that match no product bought before in AH's search, and keep what was found."""
        if not data.receipts:
            return data
        lines = await self.hass.async_add_executor_job(_unknown_to_search, data, _products(self._products))
        searched = dict(data.searched)
        for line in lines:
            try:
                searched[product_key(line.description)] = await self._search(line)
            except AhAuthError:
                raise
            except AhError as err:
                _LOGGER.debug("Could not search AH for %s, trying again later: %s", line.description, err)
                break
        return replace(data, searched=searched) if searched != data.searched else data

    async def _search(self, line: ReceiptLine) -> Product | None:
        """The product of a receipt line among AH's search results: first those bought before, then all.

        The search answers anything (MAALTIJD gives grated cheese), so a result only counts when its name fits the line
        and it costs about what was paid.
        """
        paid = unit_price(line)
        for previously_bought in (True, False):
            found = await self._client.async_search_products(line.description, previously_bought)
            fitting = tuple(product for product in found if price_fits(product, paid))
            product = find_product(line.description, build_index(fitting, {}), paid)
            if product is not None:
                return product
        return None

    async def _queue_new(self, data: ArchiveData) -> ArchiveData:
        """Queue the receipts of the list that are new. Pages back to the history start when that was not done yet."""
        start = self._settings.history_start(dt_util.now().date(), data.started.date())
        # The history choice and the list version: a new choice, or a fix that raised the version, goes through it again
        list_done = f"{self._settings.history}/v{RECEIPT_LIST_VERSION}"
        whole_list = data.history_done != list_done
        read_again = (data.history_done or "").rpartition("/v")[2] != str(RECEIPT_LIST_VERSION)
        known = data.known_ids
        found: list[ReceiptSummary] = []
        offset = 0
        while offset < RECEIPTS_MAX:
            page = await self._client.async_receipts(offset)
            found.extend(summary for summary in page if start is None or summary.date_time.date() >= start)
            if len(page) < RECEIPTS_PAGE_SIZE:
                break
            if start is not None and page[-1].date_time.date() < start:
                break
            if not whole_list and any(summary.id in known for summary in page):
                break
            offset += len(page)
        queued = with_all_queued(data, found) if read_again else with_pending(data, found)
        return replace(queued, history_done=list_done) if whole_list else queued

    async def _read_queued(self, data: ArchiveData) -> ArchiveData:
        """Read a batch of queued receipts in full. What was read stays read when a later one fails."""
        read: list[Receipt] = []
        unreadable: set[str] = set()
        for summary in data.pending[:RECEIPT_DETAILS_PER_REFRESH]:
            try:
                receipt = await self._client.async_receipt(summary.id)
            except AhGraphQlError as err:
                # The query itself is refused: the receipts stay queued for a fixed version of the integration
                _LOGGER.warning("AH refused the receipt query, trying again later: %s", err)
                break
            except AhDataError as err:
                # The receipt does not read as expected: trying again gives the same. A new list version retries it.
                _LOGGER.warning("Skipping AH receipt of %s that could not be read: %s", summary.date_time.date(), err)
                unreadable.add(summary.id)
                continue
            except AhAuthError:
                raise
            except AhError as err:
                _LOGGER.warning("Could not read AH receipts, trying again later: %s", err)
                break
            # The list knows the store and the time, the details may not
            read.append(replace(receipt, store=summary.store, date_time=summary.date_time))
        if read:
            _LOGGER.debug("Read %d receipts, %d still queued", len(read), len(data.pending) - len(read))
        return with_unreadable(with_receipts(data, read), unreadable)

    async def async_set_category(self, product_key: str, category: str | None) -> None:
        """The user's category of a product; None goes back to the automatic one."""
        data = await self._async_load()
        overrides = {key: value for key, value in data.overrides.items() if key != product_key}
        if category:
            overrides[product_key] = category
        self._archived = replace(data, overrides=overrides)
        await self._archive.async_save(self._archived)
        self.async_set_updated_data(await self._async_analyse())

    async def async_set_product(self, product_key: str, product: Product | None) -> None:
        """The user's linked product of a receipt item; None goes back to the automatic one."""
        data = await self._async_load()
        product_overrides = {key: value for key, value in data.product_overrides.items() if key != product_key}
        if product is not None:
            product_overrides[product_key] = product
        self._archived = replace(data, product_overrides=product_overrides)
        await self._archive.async_save(self._archived)
        self.async_set_updated_data(await self._async_analyse())


# The parts of one account the household takes together
type AccountSources = tuple[AccountCoordinator, ReceiptsCoordinator, ProductsCoordinator | None]


class HouseholdCoordinator(_ReanalysingCoordinator):
    """The receipts of all accounts together. It asks no API: it follows the other coordinators."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        bonus: BonusCoordinator,
        accounts: Callable[[], list[AccountSources]],
        settings: Settings,
    ) -> None:
        super().__init__(hass, entry, f"{DOMAIN} household", None)
        self._bonus = bonus
        self._accounts = accounts
        self._settings = settings

    async def _async_update_data(self) -> Insights:
        return await self._async_analyse()

    def _inputs(self) -> _Inputs:
        accounts = self._accounts()
        archive = merge_archives([receipts.archived for _account, receipts, _products in accounts])
        activated = unique_offers(offer for account, _receipts, _products in accounts for offer in _activated(account))
        products = unique_products(product for *_rest, coordinator in accounts for product in _products(coordinator))
        return _Inputs(archive, products, _promotions(self._bonus), activated, dt_util.now().date(), self._settings)
