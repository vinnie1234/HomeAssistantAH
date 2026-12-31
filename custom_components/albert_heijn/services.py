"""Services: refresh, set the category of a product, and look up receipts and products.

The look-up services answer with data (a service response), for scripts, automations and dashboards: a sensor
attribute cannot hold every receipt or every product.
"""

from __future__ import annotations

import asyncio
from collections import Counter, defaultdict
from datetime import date
from statistics import median
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .api import AhError
from .archive import ArchiveData, merge_archives
from .categories import (
    DEPOSIT,
    CategoryIndex,
    build_index,
    categorize,
    find_product,
    find_product_candidates,
    unit_price,
)
from .const import (
    ATTR_CATEGORY,
    ATTR_IN_BONUS,
    ATTR_LIMIT,
    ATTR_PERSON,
    ATTR_PREVIOUSLY_BOUGHT,
    ATTR_PRODUCT,
    ATTR_PRODUCT_ID,
    ATTR_QUERY,
    ATTR_RECEIPT_ID,
    ATTR_SINCE,
    ATTR_UNTIL,
    DOMAIN,
    SERVICE_GET_PREVIOUSLY_BOUGHT,
    SERVICE_GET_PRODUCT,
    SERVICE_GET_PRODUCT_MATCHES,
    SERVICE_GET_RECEIPT,
    SERVICE_GET_RECEIPTS,
    SERVICE_REFRESH,
    SERVICE_SEARCH_PRODUCTS,
    SERVICE_SET_CATEGORY,
    SERVICE_SET_PRODUCT,
)
from .coordinator import unique_products
from .data import AccountRuntime, AhConfigEntry
from .models import Product, Receipt
from .parsing import parse_product
from .products import product_key
from .serialize import product_to_dict, receipt_summary_to_dict, receipt_to_dict

SET_CATEGORY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PRODUCT): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
        # Empty: back to the category the integration finds itself
        vol.Optional(ATTR_CATEGORY, default=""): vol.All(cv.string, vol.Strip),
    }
)
SET_PRODUCT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PRODUCT): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
        # Empty / None: back to automatic product matching
        vol.Optional(ATTR_PRODUCT_ID): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=1))),
    }
)
SEARCH_PRODUCTS_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_QUERY): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
        vol.Optional(ATTR_PREVIOUSLY_BOUGHT, default=False): cv.boolean,
        vol.Optional(ATTR_LIMIT, default=10): vol.All(vol.Coerce(int), vol.Range(min=1, max=50)),
    }
)
GET_PRODUCT_MATCHES_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_PRODUCT): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
        vol.Optional(ATTR_LIMIT, default=25): vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
    }
)
GET_RECEIPTS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_PERSON): cv.entity_id,
        vol.Optional(ATTR_SINCE): cv.date,
        vol.Optional(ATTR_UNTIL): cv.date,
        vol.Optional(ATTR_LIMIT, default=100): vol.All(vol.Coerce(int), vol.Range(min=1, max=5000)),
    }
)
GET_RECEIPT_SCHEMA = vol.Schema({vol.Required(ATTR_RECEIPT_ID): vol.All(cv.string, vol.Strip, vol.Length(min=1))})
GET_PREVIOUSLY_BOUGHT_SCHEMA = vol.Schema(
    {vol.Optional(ATTR_PERSON): cv.entity_id, vol.Optional(ATTR_IN_BONUS, default=False): cv.boolean}
)
GET_PRODUCT_SCHEMA = vol.Schema({vol.Required(ATTR_PRODUCT_ID): vol.All(vol.Coerce(int), vol.Range(min=1))})


def _error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN, translation_key=key, translation_placeholders=placeholders or None
    )


def _loaded_entries(hass: HomeAssistant) -> list[AhConfigEntry]:
    entries = [entry for entry in hass.config_entries.async_entries(DOMAIN) if entry.state is ConfigEntryState.LOADED]
    if not entries:
        raise _error("no_accounts")
    return entries


def _accounts(hass: HomeAssistant, person: str | None = None) -> list[AccountRuntime]:
    """The accounts of the household, or those linked to one person."""
    accounts = [account for entry in _loaded_entries(hass) for account in entry.runtime_data.accounts.values()]
    if person is None:
        return accounts
    linked = [account for account in accounts if account.person == person]
    if not linked:
        raise _error("no_account_for_person", person=person)
    return linked


async def _async_refresh(call: ServiceCall) -> None:
    coordinators: list[Any] = [entry.runtime_data.bonus for entry in _loaded_entries(call.hass)]
    for account in _accounts(call.hass):
        coordinators.extend(part for part in (account.account, account.products, account.receipts) if part)
    await asyncio.gather(*(coordinator.async_request_refresh() for coordinator in coordinators))


def _receipts_coordinators(accounts: list[AccountRuntime]) -> list[Any]:
    coordinators = [account.receipts for account in accounts if account.receipts is not None]
    if not coordinators:
        raise _error("receipts_off")
    return coordinators


async def _async_refresh_households(hass: HomeAssistant) -> None:
    """Re-analyse household coordinators immediately after a user override."""
    households = [
        entry.runtime_data.household for entry in _loaded_entries(hass) if entry.runtime_data.household is not None
    ]
    if households:
        await asyncio.gather(*(household.async_refresh() for household in households))


async def _async_set_category(call: ServiceCall) -> None:
    """For every account, so a product is in the same category in the whole household."""
    key = product_key(call.data[ATTR_PRODUCT])
    if not key:
        raise _error("no_product_words")
    category = call.data[ATTR_CATEGORY] or None
    coordinators = _receipts_coordinators(_accounts(call.hass))
    await asyncio.gather(*(coordinator.async_set_category(key, category) for coordinator in coordinators))
    await _async_refresh_households(call.hass)


async def _async_fetch_product(hass: HomeAssistant, product_id: int) -> dict[str, Any]:
    """Fetch product details live from AH using any working account."""
    last_error: AhError | None = None
    for account in _accounts(hass):
        try:
            return await account.client.async_product(product_id)
        except AhError as err:
            last_error = err
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="product_failed",
        translation_placeholders={"product_id": str(product_id), "error": str(last_error)},
    ) from last_error


async def _async_set_product(call: ServiceCall) -> None:
    """Link a receipt item to a specific AH product, or clear the link back to automatic matching."""
    key = product_key(call.data[ATTR_PRODUCT])
    if not key:
        raise _error("no_product_words")
    coordinators = _receipts_coordinators(_accounts(call.hass))
    product_id: int | None = call.data.get(ATTR_PRODUCT_ID)
    chosen: Product | None = None
    if product_id is not None:
        known = {
            product.id: product
            for account in _accounts(call.hass)
            if account.products is not None
            for product in account.products.data or ()
        }
        chosen = known.get(product_id)
        if chosen is None:
            chosen = parse_product(await _async_fetch_product(call.hass, product_id))
    await asyncio.gather(*(coordinator.async_set_product(key, chosen) for coordinator in coordinators))
    await _async_refresh_households(call.hass)


def _receipts(accounts: list[AccountRuntime]) -> tuple[Receipt, ...]:
    """The receipts of these accounts, newest first; one read in two accounts counts once."""
    return merge_archives([coordinator.archived for coordinator in _receipts_coordinators(accounts)]).receipts


async def _async_get_receipts(call: ServiceCall) -> ServiceResponse:
    since: date | None = call.data.get(ATTR_SINCE)
    until: date | None = call.data.get(ATTR_UNTIL)
    selected = [
        receipt
        for receipt in _receipts(_accounts(call.hass, call.data.get(ATTR_PERSON)))
        if (since is None or receipt.date_time.date() >= since) and (until is None or receipt.date_time.date() <= until)
    ]
    limit = call.data[ATTR_LIMIT]
    return {
        "count": len(selected),
        "total": round(sum(receipt.total for receipt in selected), 2),
        "saved": round(sum(receipt.discount_total for receipt in selected), 2),
        "receipts": [receipt_summary_to_dict(receipt) for receipt in selected[:limit]],
    }


async def _async_get_receipt(call: ServiceCall) -> ServiceResponse:
    receipt_id = call.data[ATTR_RECEIPT_ID]
    for coordinator in _receipts_coordinators(_accounts(call.hass)):
        receipt = next((item for item in coordinator.archived.receipts if item.id == receipt_id), None)
        if receipt is not None and coordinator.data is not None:
            return receipt_to_dict(receipt, coordinator.data.index)
    raise _error("receipt_not_found", receipt_id=receipt_id)


async def _async_get_previously_bought(call: ServiceCall) -> ServiceResponse:
    accounts = _accounts(call.hass, call.data.get(ATTR_PERSON))
    coordinators = [account.products for account in accounts if account.products is not None]
    if not coordinators:
        raise _error("previously_bought_off")
    products = unique_products(product for coordinator in coordinators for product in coordinator.data or ())
    if call.data[ATTR_IN_BONUS]:
        products = tuple(product for product in products if product.in_bonus)
    ordered = sorted(products, key=lambda product: product.title.casefold())
    return {"count": len(ordered), "products": [product_to_dict(product) for product in ordered]}


def _catalog_inputs(accounts: list[AccountRuntime]) -> tuple[list[ArchiveData], tuple[Product, ...]]:
    archives = [account.receipts.archived for account in accounts if account.receipts is not None]
    products = unique_products(
        product for account in accounts if account.products is not None for product in account.products.data or ()
    )
    return archives, products


def _household_index(archives: list[ArchiveData], products: tuple[Product, ...]) -> tuple[ArchiveData, CategoryIndex]:
    archive = merge_archives(archives)
    index = build_index(products, archive.overrides, archive.product_overrides, cached_products=archive.found_products)
    return archive, index


def _search_local_products(
    query: str, limit: int, archives: list[ArchiveData], products: tuple[Product, ...]
) -> list[dict[str, Any]]:
    """Find matching catalog products off the event loop."""
    _archive, index = _household_index(archives, products)
    return [product_to_dict(product) for product in find_product_candidates(query, index)[:limit]]


def _product_matches(
    archives: list[ArchiveData],
    products: tuple[Product, ...],
    target: str | None,
    limit: int,
) -> ServiceResponse:
    """Build the receipt item match overview off the event loop."""
    archive, index = _household_index(archives, products)
    counts: Counter[str] = Counter()
    latest: dict[str, str] = {}
    prices: dict[str, list[float]] = defaultdict(list)
    for receipt in sorted(archive.receipts, key=lambda item: item.date_time):
        for line in receipt.lines:
            key = product_key(line.description)
            if not key or line.amount <= 0 or categorize(line.description, index) == DEPOSIT:
                continue
            counts[key] += 1
            latest[key] = line.description
            if (paid := unit_price(line)) is not None:
                prices[key].append(paid)

    def _entry(key: str, description: str) -> dict[str, Any]:
        usual_price = round(float(median(prices[key])), 2) if prices[key] else None
        matched = find_product(description, index, usual_price)
        options = find_product_candidates(description, index, usual_price)
        return {
            "product": description,
            "times_bought": counts[key],
            "usual_price": usual_price,
            "manual": key in index.product_overrides,
            "matched": product_to_dict(matched) if matched else None,
            "options": [product_to_dict(option) for option in options],
        }

    if target is not None:
        key = product_key(target)
        items = [_entry(key, latest.get(key, target))]
    else:
        items = []
        for key, _count in counts.most_common():
            if key in index.product_overrides:
                continue
            entry = _entry(key, latest[key])
            if entry["matched"] is None or len(entry["options"]) > 1:
                items.append(entry)
            if len(items) >= limit:
                break
    return {"count": len(items), "products": items}


async def _async_search_products(call: ServiceCall) -> ServiceResponse:
    """Search AH products live and also return matching products from the local catalog."""
    query: str = call.data[ATTR_QUERY]
    previously_bought: bool = call.data[ATTR_PREVIOUSLY_BOUGHT]
    limit: int = call.data[ATTR_LIMIT]
    accounts = _accounts(call.hass)
    archives, products = _catalog_inputs(accounts)
    matches = await call.hass.async_add_executor_job(_search_local_products, query, limit, archives, products)
    last_error: AhError | None = None
    for account in accounts:
        try:
            found = await account.client.async_search_products(query, previously_bought, size=limit)
            return {
                "query": query,
                "count": len(found),
                "matches": matches,
                "products": [product_to_dict(product) for product in found],
            }
        except AhError as err:
            last_error = err
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="search_failed",
        translation_placeholders={"query": query, "error": str(last_error)},
    ) from last_error


async def _async_get_product_matches(call: ServiceCall) -> ServiceResponse:
    """Receipt items with no match or multiple candidate products so the user can pick the right one."""
    accounts = _accounts(call.hass)
    _receipts_coordinators(accounts)
    target: str | None = call.data.get(ATTR_PRODUCT)
    if target is not None and not product_key(target):
        raise _error("no_product_words")
    archives, products = _catalog_inputs(accounts)
    return await call.hass.async_add_executor_job(_product_matches, archives, products, target, call.data[ATTR_LIMIT])


async def _async_get_product(call: ServiceCall) -> ServiceResponse:
    """Everything AH has of one product, asked live with the login of any account that works."""
    return {"product": await _async_fetch_product(call.hass, call.data[ATTR_PRODUCT_ID])}


def async_register_services(hass: HomeAssistant) -> None:
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _async_refresh)
    hass.services.async_register(DOMAIN, SERVICE_SET_CATEGORY, _async_set_category, schema=SET_CATEGORY_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_SET_PRODUCT, _async_set_product, schema=SET_PRODUCT_SCHEMA)
    for name, handler, schema in (
        (SERVICE_GET_RECEIPTS, _async_get_receipts, GET_RECEIPTS_SCHEMA),
        (SERVICE_GET_RECEIPT, _async_get_receipt, GET_RECEIPT_SCHEMA),
        (SERVICE_GET_PREVIOUSLY_BOUGHT, _async_get_previously_bought, GET_PREVIOUSLY_BOUGHT_SCHEMA),
        (SERVICE_GET_PRODUCT, _async_get_product, GET_PRODUCT_SCHEMA),
        (SERVICE_SEARCH_PRODUCTS, _async_search_products, SEARCH_PRODUCTS_SCHEMA),
        (SERVICE_GET_PRODUCT_MATCHES, _async_get_product_matches, GET_PRODUCT_MATCHES_SCHEMA),
    ):
        hass.services.async_register(DOMAIN, name, handler, schema=schema, supports_response=SupportsResponse.ONLY)
