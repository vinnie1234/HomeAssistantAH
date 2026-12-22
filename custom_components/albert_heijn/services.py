"""Services: refresh, set the category of a product, and look up receipts and products.

The look-up services answer with data (a service response), for scripts, automations and dashboards: a sensor
attribute cannot hold every receipt or every product.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
import voluptuous as vol

from .api import AhError
from .archive import merge_archives
from .const import (
    ATTR_CATEGORY,
    ATTR_IN_BONUS,
    ATTR_LIMIT,
    ATTR_PERSON,
    ATTR_PRODUCT,
    ATTR_PRODUCT_ID,
    ATTR_RECEIPT_ID,
    ATTR_SINCE,
    ATTR_UNTIL,
    DOMAIN,
    SERVICE_GET_PREVIOUSLY_BOUGHT,
    SERVICE_GET_PRODUCT,
    SERVICE_GET_RECEIPT,
    SERVICE_GET_RECEIPTS,
    SERVICE_REFRESH,
    SERVICE_SET_CATEGORY,
)
from .coordinator import unique_products
from .data import AccountRuntime, AhConfigEntry
from .models import Receipt
from .products import product_key
from .serialize import product_to_dict, receipt_summary_to_dict, receipt_to_dict

SET_CATEGORY_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_PRODUCT): vol.All(cv.string, vol.Strip, vol.Length(min=1)),
        # Empty: back to the category the integration finds itself
        vol.Optional(ATTR_CATEGORY, default=""): vol.All(cv.string, vol.Strip),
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


async def _async_set_category(call: ServiceCall) -> None:
    """For every account, so a product is in the same category in the whole household."""
    key = product_key(call.data[ATTR_PRODUCT])
    if not key:
        raise _error("no_product_words")
    category = call.data[ATTR_CATEGORY] or None
    coordinators = _receipts_coordinators(_accounts(call.hass))
    await asyncio.gather(*(coordinator.async_set_category(key, category) for coordinator in coordinators))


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


async def _async_get_product(call: ServiceCall) -> ServiceResponse:
    """Everything AH has of one product, asked live with the login of any account that works."""
    product_id = call.data[ATTR_PRODUCT_ID]
    last_error: AhError | None = None
    for account in _accounts(call.hass):
        try:
            return {"product": await account.client.async_product(product_id)}
        except AhError as err:
            last_error = err
    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="product_failed",
        translation_placeholders={"product_id": str(product_id), "error": str(last_error)},
    ) from last_error


def async_register_services(hass: HomeAssistant) -> None:
    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _async_refresh)
    hass.services.async_register(DOMAIN, SERVICE_SET_CATEGORY, _async_set_category, schema=SET_CATEGORY_SCHEMA)
    for name, handler, schema in (
        (SERVICE_GET_RECEIPTS, _async_get_receipts, GET_RECEIPTS_SCHEMA),
        (SERVICE_GET_RECEIPT, _async_get_receipt, GET_RECEIPT_SCHEMA),
        (SERVICE_GET_PREVIOUSLY_BOUGHT, _async_get_previously_bought, GET_PREVIOUSLY_BOUGHT_SCHEMA),
        (SERVICE_GET_PRODUCT, _async_get_product, GET_PRODUCT_SCHEMA),
    ):
        hass.services.async_register(DOMAIN, name, handler, schema=schema, supports_response=SupportsResponse.ONLY)
