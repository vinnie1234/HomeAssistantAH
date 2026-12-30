"""Diagnostics: what a user can attach to an issue, without tokens or personal details."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import Insights, ReceiptsCoordinator
from .data import AccountRuntime, AhConfigEntry


def _coordinator_state(coordinator: Any) -> dict[str, Any]:
    return {
        "last_update_success": coordinator.last_update_success,
        "update_interval_seconds": coordinator.update_interval.total_seconds() if coordinator.update_interval else None,
    }


def _insights_state(insights: Insights | None) -> dict[str, Any]:
    if insights is None:
        return {"analysed": False}
    return {
        "receipts": len(insights.receipts),
        "still_to_read": insights.pending,
        "catalog_products": len(insights.index.catalog),
        "own_categories": len(insights.index.overrides),
        "own_products": len(insights.index.product_overrides),
        "habits": len(insights.habits),
        "advice": len(insights.advice),
    }


def _receipts_state(receipts: ReceiptsCoordinator | None) -> dict[str, Any] | None:
    if receipts is None:
        return None
    return {**_coordinator_state(receipts), **_insights_state(receipts.data)}


def _account_state(account: AccountRuntime) -> dict[str, Any]:
    # Which parts are known, not what they hold: tokens are secrets, and the rest is personal
    data = account.account.data
    return {
        "person_linked": account.person is not None,
        "account": {
            **_coordinator_state(account.account),
            **{part: bool(data and getattr(data, part)) for part in ("messages", "stamps", "store", "bonus_box")},
        },
        "products": (
            None
            if account.products is None
            else {**_coordinator_state(account.products), "count": len(account.products.data or ())}
        ),
        "receipts": _receipts_state(account.receipts),
    }


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: AhConfigEntry) -> dict[str, Any]:
    runtime = entry.runtime_data
    bonus = runtime.bonus.data
    return {
        "bonus": {
            **_coordinator_state(runtime.bonus),
            "week": bonus.period.week if bonus else None,
            "offers": len(bonus.promotions) if bonus else None,
        },
        "settings": {**asdict(runtime.settings), "advice_categories": sorted(runtime.settings.advice_categories)},
        "household": _insights_state(runtime.household.data) if runtime.household else None,
        # Numbered, not by member id: that says whose account it is
        "accounts": [_account_state(account) for account in runtime.accounts.values()],
    }
