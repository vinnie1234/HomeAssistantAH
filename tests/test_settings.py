"""The household's options."""

from __future__ import annotations

from datetime import date

import pytest

from custom_components.albert_heijn.settings import Settings, settings_from_options

ADDED = date(2026, 12, 1)


def test_defaults() -> None:
    assert settings_from_options({}) == Settings(
        read_receipts=True,
        shopping_advice=True,
        previously_bought=True,
        history="12",
        personal_details=frozenset(),
    )


def test_personal_details_filters_unknown() -> None:
    settings = settings_from_options({"personal_details": ["email", "phone", "unknown"]})
    assert settings.personal_details == frozenset({"email", "phone"})


@pytest.mark.parametrize(
    ("history", "today", "start"),
    [
        ("3", date(2026, 12, 22), date(2026, 9, 22)),
        ("12", date(2026, 12, 22), date(2025, 12, 22)),
        ("24", date(2026, 3, 31), date(2024, 3, 31)),
        ("3", date(2026, 5, 31), date(2026, 2, 28)),
        ("none", date(2026, 12, 22), ADDED),
        ("all", date(2026, 12, 22), None),
    ],
)
def test_history_start(history: str, today: date, start: date | None) -> None:
    assert settings_from_options({"history": history}).history_start(today, ADDED) == start


def test_unknown_history_fails() -> None:
    with pytest.raises(ValueError, match="history"):
        settings_from_options({"history": "7"})
