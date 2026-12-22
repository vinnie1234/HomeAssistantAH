"""What an account spends and saves on groceries: per week, month, year and category. Pure: receipts in, totals out."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from .categories import CategoryIndex, categorize
from .models import Receipt

# Weeks and months over which the averages and the history go
AVERAGE_WEEKS = 12
HISTORY_MONTHS = 12
RECENT_DAYS = 90


@dataclass(frozen=True, slots=True)
class CategoryTotal:
    category: str
    amount: float


@dataclass(frozen=True, slots=True)
class MonthTotal:
    month: str  # "2026-12"
    amount: float
    saved: float
    receipts: int


@dataclass(frozen=True, slots=True)
class Savings:
    """What the discounts on the receipts took off. `personal` is the part of the Bonus Box and personal offers."""

    this_week: float
    this_month: float
    last_month: float
    this_year: float
    total: float
    personal_this_month: float
    personal_this_year: float
    personal_total: float


@dataclass(frozen=True, slots=True)
class SpendingSummary:
    this_week: float
    last_week: float
    this_month: float
    last_month: float
    # Over the last full weeks; None when there are no receipts that old yet
    average_week: float | None
    average_receipt: float | None
    saved: Savings
    receipts_this_month: int
    receipts_total: int
    first_receipt: date | None
    by_category_month: tuple[CategoryTotal, ...]
    by_category_recent: tuple[CategoryTotal, ...]
    months: tuple[MonthTotal, ...]
    # The store of most receipts of the last months, and how often it was visited
    usual_store: str | None
    usual_store_visits: int
    last_receipt: Receipt | None


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _previous_month_start(day: date) -> date:
    return _month_start(_month_start(day) - timedelta(days=1))


def _total(receipts: Iterable[Receipt]) -> float:
    return round(sum(receipt.total for receipt in receipts), 2)


def _saved(receipts: Iterable[Receipt]) -> float:
    return round(sum(receipt.discount_total for receipt in receipts), 2)


def _personal(receipts: Iterable[Receipt]) -> float:
    return round(sum(receipt.personal_discount for receipt in receipts), 2)


def _between(receipts: tuple[Receipt, ...], first: date, before: date) -> tuple[Receipt, ...]:
    return tuple(receipt for receipt in receipts if first <= receipt.date_time.date() < before)


def by_category(receipts: Iterable[Receipt], index: CategoryIndex) -> tuple[CategoryTotal, ...]:
    """The amount of the receipt lines per category, largest first. Discounts given separately are not taken off."""
    totals: dict[str, float] = defaultdict(float)
    for receipt in receipts:
        for line in receipt.lines:
            totals[categorize(line.description, index)] += line.amount
    ordered = sorted(totals.items(), key=lambda item: item[1], reverse=True)
    return tuple(CategoryTotal(category, round(amount, 2)) for category, amount in ordered)


def _months(receipts: tuple[Receipt, ...], today: date) -> tuple[MonthTotal, ...]:
    starts = [_month_start(today)]
    for _ in range(HISTORY_MONTHS - 1):
        starts.append(_previous_month_start(starts[-1]))
    months = []
    for start in reversed(starts):
        end = (start + timedelta(days=32)).replace(day=1)
        selected = _between(receipts, start, end)
        months.append(MonthTotal(start.strftime("%Y-%m"), _total(selected), _saved(selected), len(selected)))
    return tuple(months)


def _average_week(receipts: tuple[Receipt, ...], this_week: date) -> float | None:
    """The average of the full weeks before this one, from the first week with a receipt on."""
    first = this_week - timedelta(weeks=AVERAGE_WEEKS)
    selected = _between(receipts, first, this_week)
    if not selected:
        return None
    oldest_week = _week_start(min(receipt.date_time.date() for receipt in selected))
    weeks = max(1, (this_week - oldest_week).days // 7)
    return round(_total(selected) / weeks, 2)


def summarize(receipts: tuple[Receipt, ...], index: CategoryIndex, today: date) -> SpendingSummary:
    week = _week_start(today)
    month = _month_start(today)
    tomorrow = today + timedelta(days=1)
    this_month = _between(receipts, month, tomorrow)
    this_year = _between(receipts, today.replace(month=1, day=1), tomorrow)
    recent = _between(receipts, today - timedelta(days=RECENT_DAYS), tomorrow)
    stores = Counter(receipt.store for receipt in recent if receipt.store)
    usual_store, visits = stores.most_common(1)[0] if stores else (None, 0)
    return SpendingSummary(
        this_week=_total(_between(receipts, week, tomorrow)),
        last_week=_total(_between(receipts, week - timedelta(weeks=1), week)),
        this_month=_total(this_month),
        last_month=_total(_between(receipts, _previous_month_start(today), month)),
        average_week=_average_week(receipts, week),
        average_receipt=round(_total(recent) / len(recent), 2) if recent else None,
        saved=Savings(
            this_week=_saved(_between(receipts, week, tomorrow)),
            this_month=_saved(this_month),
            last_month=_saved(_between(receipts, _previous_month_start(today), month)),
            this_year=_saved(this_year),
            total=_saved(receipts),
            personal_this_month=_personal(this_month),
            personal_this_year=_personal(this_year),
            personal_total=_personal(receipts),
        ),
        receipts_this_month=len(this_month),
        receipts_total=len(receipts),
        first_receipt=min((receipt.date_time.date() for receipt in receipts), default=None),
        by_category_month=by_category(this_month, index),
        by_category_recent=by_category(recent, index),
        months=_months(receipts, today),
        usual_store=usual_store,
        usual_store_visits=visits,
        last_receipt=max(receipts, key=lambda receipt: receipt.date_time, default=None),
    )
