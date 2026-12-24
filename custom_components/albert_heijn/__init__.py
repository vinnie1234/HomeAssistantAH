"""Albert Heijn: the bonus, the Bonus Box, receipts, koopzegels and shopping advice of a household's AH accounts.

The config entry is the household. Each AH account is a subentry, optionally linked to a person. The household's
options say which parts are on: reading receipts, shopping advice, products bought before.
"""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import AhClient
from .archive import ReceiptArchive
from .auth import token_data, tokens_from_data
from .const import CONF_MEMBER_ID, CONF_PERSON, DOMAIN, SUBENTRY_ACCOUNT
from .coordinator import (
    AccountCoordinator,
    AccountSources,
    BonusCoordinator,
    HouseholdCoordinator,
    ProductsCoordinator,
    ReceiptsCoordinator,
)
from .data import AccountRuntime, AhConfigEntry, AhRuntimeData
from .models import AhTokens
from .services import async_register_services
from .settings import Settings, settings_from_options

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


def _accounts(entry: AhConfigEntry) -> dict[str, tuple[str, str | None]]:
    """The accounts (member id) and their persons, by subentry id."""
    return {
        subentry_id: (subentry.data[CONF_MEMBER_ID], subentry.data.get(CONF_PERSON))
        for subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == SUBENTRY_ACCOUNT
    }


def _settings(entry: AhConfigEntry) -> tuple[Any, ...]:
    """What needs a reload when it changes: the accounts, their persons and the options. New tokens do not."""
    return (_accounts(entry), settings_from_options(entry.options))


async def _async_remove_archives(hass: HomeAssistant, member_ids: set[str]) -> None:
    for member_id in member_ids:
        await ReceiptArchive(hass, member_id).async_remove()


def _create_account(
    hass: HomeAssistant, entry: AhConfigEntry, settings: Settings, bonus: BonusCoordinator, subentry: ConfigSubentry
) -> AccountRuntime:
    @callback
    def _keep_tokens(tokens: AhTokens) -> None:
        # A refresh token is used once: the new one must be kept, or the next start needs a new login
        current = entry.subentries[subentry.subentry_id]
        hass.config_entries.async_update_subentry(entry, current, data={**current.data, **token_data(tokens)})

    client = AhClient(async_get_clientsession(hass), tokens_from_data(subentry.data), _keep_tokens)
    member_id = subentry.data[CONF_MEMBER_ID]
    title = subentry.title
    account = AccountCoordinator(hass, entry, client, title)
    products = ProductsCoordinator(hass, entry, client, title) if settings.previously_bought else None
    receipts = (
        ReceiptsCoordinator(
            hass, entry, client, ReceiptArchive(hass, member_id), (bonus, account, products), settings, title
        )
        if settings.read_receipts
        else None
    )
    return AccountRuntime(
        subentry_id=subentry.subentry_id,
        member_id=member_id,
        title=title,
        person=subentry.data.get(CONF_PERSON),
        client=client,
        account=account,
        products=products,
        receipts=receipts,
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: AhConfigEntry) -> bool:
    settings = settings_from_options(entry.options)

    def _clients() -> list[AhClient]:
        return [account.client for account in entry.runtime_data.accounts.values()]

    def _sources() -> list[AccountSources]:
        accounts = entry.runtime_data.accounts.values()
        return [(account.account, account.receipts, account.products) for account in accounts if account.receipts]

    bonus = BonusCoordinator(hass, entry, _clients)
    household = HouseholdCoordinator(hass, entry, bonus, _sources, settings) if settings.read_receipts else None
    runtime = AhRuntimeData(settings=settings, bonus=bonus, household=household)
    for subentry in entry.subentries.values():
        if subentry.subentry_type == SUBENTRY_ACCOUNT:
            runtime.accounts[subentry.subentry_id] = _create_account(hass, entry, settings, bonus, subentry)
    entry.runtime_data = runtime

    accounts = list(runtime.accounts.values())
    # A failed first refresh must not block setup: its entities stay unavailable and it retries on its own.
    # A rejected login starts a new login (reauth) and the rest of the household carries on.
    await asyncio.gather(
        *(account.account.async_refresh() for account in accounts),
        *(account.products.async_refresh() for account in accounts if account.products),
    )
    await bonus.async_refresh()
    await asyncio.gather(*(account.receipts.async_refresh() for account in accounts if account.receipts))
    if household is not None:
        await household.async_refresh()
    _follow_changes(entry, runtime)

    snapshot = _settings(entry)

    async def _async_entry_updated(hass: HomeAssistant, updated: AhConfigEntry) -> None:
        current = _settings(updated)
        if current == snapshot:
            return
        await hass.config_entries.async_reload(updated.entry_id)
        # An account that was removed takes its receipt archive along. After the reload: until then its receipts
        # could still be refreshed and saved again.
        before = {member for member, _person in snapshot[0].values()}
        await _async_remove_archives(hass, before - {member for member, _person in current[0].values()})

    entry.async_on_unload(entry.add_update_listener(_async_entry_updated))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


def _follow_changes(entry: AhConfigEntry, runtime: AhRuntimeData) -> None:
    """New bonus, Bonus Box or products: the advice follows. New receipts of an account: the household follows."""
    for account in runtime.accounts.values():
        receipts = account.receipts
        if receipts is None:
            continue
        sources = [runtime.bonus, account.account, *([account.products] if account.products else [])]
        for source in sources:
            entry.async_on_unload(source.async_add_listener(receipts.async_reanalyse))
        if runtime.household is not None:
            entry.async_on_unload(receipts.async_add_listener(runtime.household.async_reanalyse))


async def async_unload_entry(hass: HomeAssistant, entry: AhConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: AhConfigEntry) -> None:
    """Removing the household removes the receipt archives of its accounts too."""
    await _async_remove_archives(hass, {member for member, _person in _accounts(entry).values()})
