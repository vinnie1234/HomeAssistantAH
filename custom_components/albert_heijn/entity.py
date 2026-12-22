"""Base of the entities, and the devices they belong to: the household, and each account under it."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import DOMAIN
from .data import AccountRuntime, AhConfigEntry

MANUFACTURER = "Albert Heijn"
AH_URL = "https://www.ah.nl/mijn/account"


def person_name(hass: HomeAssistant, person: str | None) -> str | None:
    """The name of a person entity, or None when no person is linked."""
    if not person:
        return None
    state = hass.states.get(person)
    return state.name if state else person.split(".", 1)[-1].replace("_", " ").title()


def household_device(entry: AhConfigEntry) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=f"{MANUFACTURER} huishouden",
        manufacturer=MANUFACTURER,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=AH_URL,
    )


def account_device(hass: HomeAssistant, entry: AhConfigEntry, account: AccountRuntime) -> DeviceInfo:
    """'Albert Heijn Vincent', after the linked person, else after the account."""
    return DeviceInfo(
        identifiers={(DOMAIN, account.member_id)},
        name=f"{MANUFACTURER} {person_name(hass, account.person) or account.title}",
        manufacturer=MANUFACTURER,
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=AH_URL,
        via_device=(DOMAIN, entry.entry_id),
    )


class AhEntity[CoordinatorT: DataUpdateCoordinator](CoordinatorEntity[CoordinatorT]):
    """An entity of the household or of one account. `owner_id` makes the unique id: entry id or member id."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: CoordinatorT, device: DeviceInfo, owner_id: str, key: str, person: str | None = None
    ) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{owner_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = device
        self._person = person
