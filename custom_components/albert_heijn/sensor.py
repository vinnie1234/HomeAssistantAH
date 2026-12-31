"""Sensors of the household (bonus, spending and advice of all accounts) and of each account."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import ATTRIBUTE_PRODUCTS_LIMIT
from .coordinator import AccountData, BonusData, Insights
from .data import AhConfigEntry
from .entity import AhEntity, account_device, household_device
from .models import Product
from .serialize import (
    advice_to_dict,
    category_totals,
    habit_to_dict,
    message_to_dict,
    months_to_dict,
    opening_day_to_dict,
    product_to_dict,
    promotion_to_dict,
    receipt_to_dict,
    saved_months_to_dict,
    savings_to_dict,
    stamp_transaction_to_dict,
)

EURO = "EUR"
# Lists and personal details stay out of the recorder: they are large, and they are nobody's history but the user's
UNRECORDED = frozenset(
    {
        "email",
        "phone",
        "address",
        "date_of_birth",
        "airmiles_card",
        "gall_card",
        "messages",
        "transactions",
        "offers",
        "lines",
        "items",
        "habits",
        "months",
        "this_month",
        "last_90_days",
        "opening_days",
        "products",
        "saved_per_month",
    }
)


@dataclass(frozen=True, kw_only=True)
class AhSensorDescription[DataT](SensorEntityDescription):
    value_fn: Callable[[DataT], StateType]
    attrs_fn: Callable[[DataT], dict[str, Any]] | None = None
    # Parts of the account that may be missing on their own (stamps, messages, ...)
    available_fn: Callable[[DataT], bool] = lambda _data: True


def _money(description: AhSensorDescription) -> AhSensorDescription:
    """The same description as a euro amount."""
    return AhSensorDescription(
        key=description.key,
        icon=description.icon,
        value_fn=description.value_fn,
        attrs_fn=description.attrs_fn,
        available_fn=description.available_fn,
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=EURO,
        suggested_display_precision=2,
    )


def _member_attrs(data: AccountData, personal_details: frozenset[str] = frozenset()) -> dict[str, Any]:
    member = data.member
    optional = {
        "email": member.email,
        "phone": member.phone,
        "address": member.address.line if member.address else None,
        "date_of_birth": member.date_of_birth,
    }
    return {
        **{key: value for key, value in optional.items() if key in personal_details},
        "gender": member.gender,
        "family_size": member.family_size,
        "memberships": list(member.memberships),
        "business": member.is_b2b,
    }


def _store_attrs(data: AccountData) -> dict[str, Any]:
    store = data.store
    if store is None:
        return {}
    today = store.opening_on(dt_util.now().date())
    return {
        "store_id": store.id,
        "phone": store.phone,
        "type": store.store_type,
        "latitude": store.latitude,
        "longitude": store.longitude,
        "opens_today": today.opens if today else None,
        "closes_today": today.closes if today else None,
        "opening_days": [opening_day_to_dict(day) for day in store.opening_days],
        "services": list(store.services),
    }


ACCOUNT_SENSORS: tuple[AhSensorDescription[AccountData], ...] = (
    AhSensorDescription(
        key="member", icon="mdi:account", value_fn=lambda data: data.member.name, attrs_fn=_member_attrs
    ),
    AhSensorDescription(
        key="bonus_card",
        icon="mdi:card-account-details",
        value_fn=lambda data: data.member.bonus_card,
        attrs_fn=lambda data: {"airmiles_card": data.member.airmiles_card, "gall_card": data.member.gall_card},
    ),
    AhSensorDescription(
        key="unread_messages",
        icon="mdi:email",
        value_fn=lambda data: data.messages.unread,
        available_fn=lambda data: data.messages is not None,
        attrs_fn=lambda data: {
            "urgent": data.messages.urgent_unread,
            "messages": [message_to_dict(message) for message in data.messages.messages],
        },
    ),
    AhSensorDescription(
        key="stamps",
        icon="mdi:postage-stamp",
        native_unit_of_measurement="zegels",
        value_fn=lambda data: data.stamps.total_points,
        available_fn=lambda data: data.stamps is not None,
        attrs_fn=lambda data: {
            "full_booklets": data.stamps.full_booklets,
            "booklet_stamps": data.stamps.booklet_points,
            "booklet_target": data.stamps.booklet_target,
            "invested": data.stamps.invested,
            "interest": data.stamps.interest,
            "payout": data.stamps.payout,
            "transactions": [stamp_transaction_to_dict(item) for item in data.stamps.transactions],
        },
    ),
    AhSensorDescription(
        key="store",
        icon="mdi:store",
        value_fn=lambda data: data.store.address.line,
        available_fn=lambda data: data.store is not None,
        attrs_fn=_store_attrs,
    ),
    AhSensorDescription(
        key="bonus_box",
        icon="mdi:gift",
        value_fn=lambda data: len(data.bonus_box.activated),
        available_fn=lambda data: data.bonus_box is not None,
        attrs_fn=lambda data: {
            "max_activations": data.bonus_box.max_activations,
            "offers": [promotion_to_dict(promotion) for promotion in data.bonus_box.promotions],
        },
    ),
)

BONUS_SENSORS: tuple[AhSensorDescription[BonusData], ...] = (
    AhSensorDescription(
        key="bonus_week",
        icon="mdi:calendar-week",
        value_fn=lambda data: data.period.week,
        attrs_fn=lambda data: {"start": data.period.start.isoformat(), "end": data.period.end.isoformat()},
    ),
    AhSensorDescription(
        key="bonus_offers",
        icon="mdi:sale",
        native_unit_of_measurement="aanbiedingen",
        value_fn=lambda data: len(data.promotions),
        attrs_fn=lambda data: {"offers": [promotion_to_dict(promotion) for promotion in data.promotions]},
    ),
)


def _top_category(data: Insights) -> str | None:
    categories = data.spending.by_category_month
    return categories[0].category if categories else None


INSIGHT_SENSORS: tuple[AhSensorDescription[Insights], ...] = (
    _money(
        AhSensorDescription(
            key="spending_week",
            value_fn=lambda data: data.spending.this_week,
            attrs_fn=lambda data: {
                "last_week": data.spending.last_week,
                "average_week": data.spending.average_week,
            },
        )
    ),
    _money(
        AhSensorDescription(
            key="spending_month",
            value_fn=lambda data: data.spending.this_month,
            attrs_fn=lambda data: {
                "last_month": data.spending.last_month,
                "receipts": data.spending.receipts_this_month,
                "average_receipt": data.spending.average_receipt,
                "months": months_to_dict(data.spending.months),
            },
        )
    ),
    _money(
        AhSensorDescription(
            key="saved_month",
            icon="mdi:piggy-bank",
            value_fn=lambda data: data.spending.saved.this_month,
            attrs_fn=lambda data: savings_to_dict(data.spending.saved),
        )
    ),
    _money(
        AhSensorDescription(
            key="saved_year",
            icon="mdi:piggy-bank",
            value_fn=lambda data: data.spending.saved.this_year,
            attrs_fn=lambda data: {
                "personal": data.spending.saved.personal_this_year,
                "saved_per_month": saved_months_to_dict(data.spending.months),
            },
        )
    ),
    _money(
        AhSensorDescription(
            key="saved_total",
            icon="mdi:piggy-bank",
            value_fn=lambda data: data.spending.saved.total,
            attrs_fn=lambda data: {
                "personal": data.spending.saved.personal_total,
                "since": data.spending.first_receipt.isoformat() if data.spending.first_receipt else None,
            },
        )
    ),
    AhSensorDescription(
        key="receipts",
        icon="mdi:receipt-text",
        native_unit_of_measurement="bonnetjes",
        value_fn=lambda data: data.spending.receipts_total,
        attrs_fn=lambda data: {
            "still_to_read": data.pending,
            "first": data.spending.first_receipt.isoformat() if data.spending.first_receipt else None,
        },
    ),
    AhSensorDescription(
        key="top_category",
        icon="mdi:shape",
        value_fn=_top_category,
        attrs_fn=lambda data: {
            "this_month": category_totals(data.spending.by_category_month),
            "last_90_days": category_totals(data.spending.by_category_recent),
        },
    ),
    _money(
        AhSensorDescription(
            key="last_receipt",
            icon="mdi:receipt-text",
            value_fn=lambda data: data.spending.last_receipt.total if data.spending.last_receipt else None,
            attrs_fn=lambda data: (
                receipt_to_dict(data.spending.last_receipt, data.index) if data.spending.last_receipt else {}
            ),
        )
    ),
    AhSensorDescription(
        key="usual_store",
        icon="mdi:store-marker",
        value_fn=lambda data: data.spending.usual_store,
        attrs_fn=lambda data: {"visits_90_days": data.spending.usual_store_visits},
    ),
)

ADVICE_SENSORS: tuple[AhSensorDescription[Insights], ...] = (
    AhSensorDescription(
        key="shopping_advice",
        icon="mdi:cart-heart",
        native_unit_of_measurement="producten",
        value_fn=lambda data: len(data.advice),
        attrs_fn=lambda data: {"items": [advice_to_dict(item) for item in data.advice]},
    ),
    AhSensorDescription(
        key="habits",
        icon="mdi:repeat",
        native_unit_of_measurement="producten",
        value_fn=lambda data: len(data.habits),
        attrs_fn=lambda data: {"habits": [habit_to_dict(habit) for habit in data.habits]},
    ),
)


def _in_bonus(products: tuple[Product, ...]) -> list[Product]:
    return [product for product in products if product.in_bonus]


PRODUCT_SENSORS: tuple[AhSensorDescription[tuple[Product, ...]], ...] = (
    AhSensorDescription(
        key="bought_before_in_bonus",
        icon="mdi:tag-heart",
        native_unit_of_measurement="producten",
        value_fn=lambda data: len(_in_bonus(data)),
        attrs_fn=lambda data: {
            "bought_before": len(data),
            "products": [product_to_dict(product) for product in _in_bonus(data)[:ATTRIBUTE_PRODUCTS_LIMIT]],
        },
    ),
)


def _insight_sensors(with_advice: bool) -> tuple[AhSensorDescription[Insights], ...]:
    return INSIGHT_SENSORS + ADVICE_SENSORS if with_advice else INSIGHT_SENSORS


class AhSensor[DataT](AhEntity, SensorEntity):
    _unrecorded_attributes = UNRECORDED
    entity_description: AhSensorDescription[DataT]

    def __init__(
        self,
        coordinator: DataUpdateCoordinator[DataT],
        device: DeviceInfo,
        owner_id: str,
        description: AhSensorDescription[DataT],
        person: str | None = None,
    ) -> None:
        super().__init__(coordinator, device, owner_id, description.key, person)
        self.entity_description = description

    @property
    def available(self) -> bool:
        return super().available and self.entity_description.available_fn(self.coordinator.data)

    @property
    def native_value(self) -> StateType:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attrs_fn = self.entity_description.attrs_fn
        attributes = attrs_fn(self.coordinator.data) if attrs_fn else {}
        if self._person:
            attributes = {**attributes, "person": self._person}
        return attributes or None


def _account_sensors(personal_details: frozenset[str]) -> tuple[AhSensorDescription[AccountData], ...]:
    if not personal_details:
        return ACCOUNT_SENSORS
    return tuple(
        replace(description, attrs_fn=partial(_member_attrs, personal_details=personal_details))
        if description.key == "member"
        else description
        for description in ACCOUNT_SENSORS
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: AhConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    runtime = entry.runtime_data
    insight_sensors = _insight_sensors(runtime.settings.shopping_advice)
    account_sensors = _account_sensors(runtime.settings.personal_details)
    household = household_device(entry)
    entities: list[AhSensor] = [
        AhSensor(runtime.bonus, household, entry.entry_id, description) for description in BONUS_SENSORS
    ]
    if runtime.household is not None:
        entities.extend(
            AhSensor(runtime.household, household, entry.entry_id, description) for description in insight_sensors
        )
    async_add_entities(entities)
    created = [*entities]
    for account in runtime.accounts.values():
        device = account_device(hass, entry, account)
        owner, person = account.member_id, account.person
        own: list[AhSensor] = [
            AhSensor(account.account, device, owner, description, person) for description in account_sensors
        ]
        if account.products is not None:
            own.extend(AhSensor(account.products, device, owner, d, person) for d in PRODUCT_SENSORS)
        if account.receipts is not None:
            own.extend(AhSensor(account.receipts, device, owner, d, person) for d in insight_sensors)
        async_add_entities(own, config_subentry_id=account.subentry_id)
        created.extend(own)
    _async_remove_stale(hass, entry, {entity.unique_id for entity in created})


@callback
def _async_remove_stale(hass: HomeAssistant, entry: AhConfigEntry, current: set[str | None]) -> None:
    """Sensors of a part that was turned off in the options go, instead of staying behind as unavailable."""
    registry = er.async_get(hass)
    for registered in er.async_entries_for_config_entry(registry, entry.entry_id):
        if registered.domain == "sensor" and registered.unique_id not in current:
            registry.async_remove(registered.entity_id)
