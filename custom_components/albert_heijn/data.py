"""What a loaded config entry (the household) holds: the shared bonus, and per account subentry its coordinators."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry

from .api import AhClient
from .coordinator import (
    AccountCoordinator,
    BonusCoordinator,
    HouseholdCoordinator,
    ProductsCoordinator,
    ReceiptsCoordinator,
)
from .settings import Settings


@dataclass
class AccountRuntime:
    subentry_id: str
    member_id: str
    title: str
    person: str | None
    client: AhClient
    account: AccountCoordinator
    # None when the option is off
    products: ProductsCoordinator | None
    receipts: ReceiptsCoordinator | None


@dataclass
class AhRuntimeData:
    settings: Settings
    bonus: BonusCoordinator
    # None when receipts are not read
    household: HouseholdCoordinator | None
    # By subentry id
    accounts: dict[str, AccountRuntime] = field(default_factory=dict)


type AhConfigEntry = ConfigEntry[AhRuntimeData]
