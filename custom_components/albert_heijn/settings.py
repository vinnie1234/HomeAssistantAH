"""The options of the household: which parts are on, and how far back receipts are read."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from .categories import CATEGORIES
from .const import (
    CONF_ADVICE_CATEGORIES,
    CONF_HISTORY,
    CONF_PERSONAL_DETAILS,
    CONF_PREVIOUSLY_BOUGHT,
    CONF_READ_RECEIPTS,
    CONF_SHOPPING_ADVICE,
    DEFAULT_OPTIONS,
    HISTORY_ALL,
    HISTORY_CHOICES,
    HISTORY_NONE,
    PERSONAL_DETAIL_CHOICES,
)


@dataclass(frozen=True, slots=True)
class Settings:
    read_receipts: bool
    shopping_advice: bool
    previously_bought: bool
    # One of HISTORY_CHOICES
    history: str
    # The categories of which products are advised from habits; a category AH adds later is advised too
    advice_categories: frozenset[str] = frozenset(CATEGORIES)
    # Personal account details the user opted to expose on the account sensor
    personal_details: frozenset[str] = frozenset()

    def advises(self, category: str | None) -> bool:
        return category not in CATEGORIES or category in self.advice_categories

    def history_start(self, today: date, added: date) -> date | None:
        """The oldest day of which receipts are read. None: all of them.

        Without history only the receipts from the day the account was added on are read.
        """
        if self.history == HISTORY_ALL:
            return None
        if self.history == HISTORY_NONE:
            return added
        return _months_before(today, int(self.history))


def _months_before(day: date, months: int) -> date:
    month_index = day.year * 12 + day.month - 1 - months
    year, month = divmod(month_index, 12)
    # The 31st of a month that has fewer days becomes the last day of that month
    for last_day in (day.day, 30, 29, 28):
        try:
            return date(year, month + 1, last_day)
        except ValueError:
            continue
    raise AssertionError("every month has a 28th")


def settings_from_options(options: Mapping[str, Any]) -> Settings:
    merged = {**DEFAULT_OPTIONS, **options}
    history = str(merged[CONF_HISTORY])
    if history not in HISTORY_CHOICES:
        raise ValueError(f"unknown history choice: {history!r}")
    return Settings(
        read_receipts=bool(merged[CONF_READ_RECEIPTS]),
        shopping_advice=bool(merged[CONF_SHOPPING_ADVICE]),
        previously_bought=bool(merged[CONF_PREVIOUSLY_BOUGHT]),
        history=history,
        advice_categories=frozenset(merged.get(CONF_ADVICE_CATEGORIES, CATEGORIES)),
        personal_details=frozenset(
            detail for detail in merged.get(CONF_PERSONAL_DETAILS, ()) if detail in PERSONAL_DETAIL_CHOICES
        ),
    )
