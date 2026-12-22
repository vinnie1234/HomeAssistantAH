"""Binary sensors of each account: AH Premium, and whether the favourite store is open now."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .coordinator import AccountCoordinator
from .data import AccountRuntime, AhConfigEntry
from .entity import AhEntity, account_device
from .models import Store

# The store opens and closes between refreshes of the account, so the state is checked this often
OPEN_CHECK_INTERVAL = timedelta(minutes=1)


def _time_of_day(value: str) -> time:
    """'08:00', '08:00:00', or '24:00' for midnight at the end of the day."""
    return time.max if value.startswith("24") else time.fromisoformat(value)


def store_is_open(store: Store, now: datetime) -> bool | None:
    """Whether the store is open at a moment; None when its hours of that day are not known."""
    day = store.opening_on(now.date())
    if day is None:
        return None
    if not day.opens or not day.closes:
        # Known day without hours: closed
        return False
    opens, closes = _time_of_day(day.opens), _time_of_day(day.closes)
    return opens <= now.time() < closes


class AhPremiumSensor(AhEntity[AccountCoordinator], BinarySensorEntity):
    _attr_icon = "mdi:crown"

    def __init__(self, hass: HomeAssistant, entry: AhConfigEntry, account: AccountRuntime) -> None:
        device = account_device(hass, entry, account)
        super().__init__(account.account, device, account.member_id, "premium", account.person)

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data.premium is not None

    @property
    def is_on(self) -> bool:
        return self.coordinator.data.premium.active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        premium = self.coordinator.data.premium
        return {"subscription": premium.code, "had_subscription": premium.had_subscription}


class AhStoreOpenSensor(AhEntity[AccountCoordinator], BinarySensorEntity):
    _attr_icon = "mdi:store-clock"

    def __init__(self, hass: HomeAssistant, entry: AhConfigEntry, account: AccountRuntime) -> None:
        device = account_device(hass, entry, account)
        super().__init__(account.account, device, account.member_id, "store_open", account.person)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(self.hass, self._async_check_open, OPEN_CHECK_INTERVAL))

    @callback
    def _async_check_open(self, _now: datetime) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        store = self.coordinator.data.store if super().available else None
        return store is not None and store_is_open(store, dt_util.now()) is not None

    @property
    def is_on(self) -> bool | None:
        return store_is_open(self.coordinator.data.store, dt_util.now())


async def async_setup_entry(
    hass: HomeAssistant, entry: AhConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    for account in entry.runtime_data.accounts.values():
        async_add_entities(
            [AhPremiumSensor(hass, entry, account), AhStoreOpenSensor(hass, entry, account)],
            config_subentry_id=account.subentry_id,
        )
