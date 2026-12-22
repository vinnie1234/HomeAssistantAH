"""Spending per week, month and category."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from custom_components.albert_heijn.categories import build_index
from custom_components.albert_heijn.spending import summarize

from .conftest import TODAY, receipt

INDEX = build_index((), {})
RECEIPTS = (
    receipt("a", date(2026, 12, 22), [("AH HALFVOLLE MELK", 1.19, False), ("GOUDSE KAAS", 5.00, True)], "Winkel A"),
    receipt("b", date(2026, 12, 15), [("AH SCHARREL EIEREN", 3.49, False)], "Winkel A"),
    receipt("c", date(2026, 12, 2), [("HEINEKEN PILS", 10.00, True)], "Winkel B"),
    receipt("d", date(2026, 11, 20), [("BANANEN", 2.00, False)], "Winkel A"),
)


@pytest.fixture
def summary():
    return summarize(RECEIPTS, INDEX, TODAY)


def test_weeks_and_months(summary) -> None:
    assert summary.this_week == 6.19
    assert summary.last_week == 3.49
    assert summary.this_month == 19.68
    assert summary.last_month == 2.00
    assert summary.receipts_this_month == 3
    assert summary.receipts_total == 4
    assert summary.first_receipt == date(2026, 11, 20)


def test_savings(summary) -> None:
    saved = summary.saved
    assert (saved.this_week, saved.this_month, saved.last_month) == (0.5, 1.0, 0.0)
    assert (saved.this_year, saved.total) == (1.0, 1.0)
    assert summary.months[-1].saved == 1.0


def test_personal_savings_are_counted_apart() -> None:
    personal = replace(RECEIPTS[0], discount_total=2.0, personal_discount=1.5)
    saved = summarize((personal, *RECEIPTS[1:]), INDEX, TODAY).saved
    assert (saved.this_month, saved.personal_this_month, saved.personal_total) == (2.5, 1.5, 1.5)


def test_averages(summary) -> None:
    # Five full weeks, from the week of 16 November up to this week
    assert summary.average_week == pytest.approx(round((3.49 + 10 + 2) / 5, 2))
    assert summary.average_receipt == pytest.approx(round(21.68 / 4, 2))


def test_categories_of_this_month_largest_first(summary) -> None:
    totals = [(total.category, total.amount) for total in summary.by_category_month]
    assert totals[0] == ("Bier, wijn, aperitieven", 10.0)
    assert ("Zuivel, eieren", 4.68) in totals


def test_usual_store_and_last_receipt(summary) -> None:
    assert (summary.usual_store, summary.usual_store_visits) == ("Winkel A", 3)
    assert summary.last_receipt.id == "a"


def test_no_receipts() -> None:
    empty = summarize((), INDEX, TODAY)
    assert empty.this_month == 0
    assert empty.average_week is None
    assert empty.average_receipt is None
    assert empty.usual_store is None
    assert empty.last_receipt is None
    assert empty.saved.total == 0
    assert empty.first_receipt is None
