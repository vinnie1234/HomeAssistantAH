"""Shared test setup: synthetic AH responses and a fake AH client."""

from __future__ import annotations

from collections.abc import Generator
import copy
from datetime import date, datetime, timedelta
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, create_autospec, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.albert_heijn.api import AhClient
from custom_components.albert_heijn.const import (
    CONF_ACCESS_TOKEN,
    CONF_EXPIRES_AT,
    CONF_MEMBER_ID,
    CONF_PERSON,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    RECEIPTS_PAGE_SIZE,
    SUBENTRY_ACCOUNT,
)
from custom_components.albert_heijn.models import AhTokens, Product, Receipt, ReceiptLine, ReceiptSummary
from custom_components.albert_heijn.parsing import (
    parse_bonus_box,
    parse_bonus_period,
    parse_member,
    parse_message_center,
    parse_previously_bought,
    parse_promotions,
    parse_stamps,
    parse_store,
    parse_subscription,
)

FIXTURES = Path(__file__).parent / "fixtures"
# A Tuesday in bonus week 52: the fixtures are around it
NOW = "2026-12-22 12:00:00+01:00"
TODAY = date(2026, 12, 22)
TOKENS = AhTokens(access_token="access-1", refresh_token="refresh-1", expires_at=4_000_000_000.0)


def load_fixture_json(name: str) -> Any:
    """A synthetic API response, as a fresh copy each time so a test can change it."""
    return copy.deepcopy(json.loads((FIXTURES / name).read_text(encoding="utf-8")))


def receipt(receipt_id: str, day: date, lines: list[tuple[str, float, bool]], store: str | None = None) -> Receipt:
    """A receipt of (description, amount, discounted) lines, each bought once."""
    return Receipt(
        id=receipt_id,
        date_time=datetime(day.year, day.month, day.day, 11, 0).astimezone(),
        total=round(sum(amount for _name, amount, _discounted in lines), 2),
        store=store,
        discount_total=0.5 if any(discounted for _name, _amount, discounted in lines) else 0.0,
        personal_discount=0.0,
        lines=tuple(ReceiptLine(name, 1.0, amount, discounted) for name, amount, discounted in lines),
    )


def weekly_receipts(prefix: str = "r", weeks: int = 6, today: date = TODAY) -> list[Receipt]:
    """Eggs every week; cola only with a discount, every other week."""
    receipts = []
    for week in range(weeks, 0, -1):
        day = today - timedelta(weeks=week)
        lines = [("AH SCHARREL EIEREN M", 3.49, False)]
        if week % 2 == 0:
            lines.append(("COCA-COLA ZERO 1,5L", 1.99, True))
        receipts.append(receipt(f"{prefix}{week}", day, lines, store="Winkelweg 5, Testdorp"))
    return receipts


def summaries(receipts: list[Receipt]) -> tuple[ReceiptSummary, ...]:
    """The receipt list, newest first."""
    ordered = sorted(receipts, key=lambda item: item.date_time, reverse=True)
    return tuple(ReceiptSummary(r.id, r.date_time, r.total, r.store) for r in ordered)


def product(product_id: int, title: str, category: str | None = None, bonus: str | None = None) -> Product:
    return Product(
        id=product_id,
        title=title,
        brand=None,
        category=category,
        unit_size=None,
        image_url=f"https://example.com/{product_id}.png",
        price_now=1.0,
        price_was=None,
        bonus_label=bonus,
        bonus_until=None,
    )


def receipt_pages(receipts: list[Receipt], page_size: int) -> Any:
    """The receipt list of the API, a page at a time."""
    listed = summaries(receipts)

    async def _page(offset: int = 0) -> tuple[ReceiptSummary, ...]:
        return listed[offset : offset + page_size]

    return _page


def make_client(member_fixture: dict[str, Any] | None = None, receipts: list[Receipt] | None = None) -> Any:
    """A fake AhClient that answers from the fixtures. Tests can change its return values."""
    receipts = weekly_receipts() if receipts is None else receipts
    by_id = {item.id: item for item in receipts}
    client = create_autospec(AhClient, instance=True)
    client.async_member = AsyncMock(return_value=parse_member(member_fixture or load_fixture_json("member.json")))
    client.async_premium = AsyncMock(return_value=parse_subscription(load_fixture_json("subscription.json")))
    client.async_messages = AsyncMock(
        return_value=parse_message_center(
            load_fixture_json("unread_messages.json"), load_fixture_json("messages.json"), 20
        )
    )
    client.async_stamps = AsyncMock(
        return_value=parse_stamps(load_fixture_json("stamp_balance.json"), load_fixture_json("stamp_transactions.json"))
    )
    client.async_favorite_store = AsyncMock(return_value=parse_store(load_fixture_json("store.json")))
    client.async_bonus_period = AsyncMock(return_value=parse_bonus_period(load_fixture_json("bonus_periods.json")))
    client.async_promotions = AsyncMock(return_value=parse_promotions(load_fixture_json("promotions.json")))
    client.async_bonus_box = AsyncMock(return_value=parse_bonus_box(load_fixture_json("bonus_box.json")))
    client.async_receipts = AsyncMock(side_effect=receipt_pages(receipts, RECEIPTS_PAGE_SIZE))
    client.async_receipt = AsyncMock(side_effect=lambda receipt_id: by_id[receipt_id])
    client.async_previously_bought = AsyncMock(
        return_value=parse_previously_bought(load_fixture_json("previously_bought.json"))
    )
    client.async_product = AsyncMock(return_value={"id": 1, "title": "AH Scharrel eieren M", "brand": "AH"})
    return client


@pytest.fixture(autouse=True)
def _enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant find custom_components/albert_heijn."""


@pytest.fixture(autouse=True)
def _frozen_time(freezer: Any) -> None:
    freezer.move_to(NOW)


@pytest.fixture
def mock_client() -> Generator[Any]:
    """The fake client of every account; `client_class.async_login` answers the login."""
    client = make_client()
    client_class = MagicMock(return_value=client)
    client_class.async_login = AsyncMock(return_value=TOKENS)
    with (
        patch("custom_components.albert_heijn.AhClient", client_class),
        patch("custom_components.albert_heijn.config_flow.AhClient", client_class),
    ):
        client.client_class = client_class
        yield client


def account_subentry(member_id: str = "1001", title: str = "Sam", person: str | None = None) -> Any:
    from homeassistant.config_entries import ConfigSubentryData

    data: dict[str, Any] = {
        CONF_MEMBER_ID: member_id,
        CONF_ACCESS_TOKEN: TOKENS.access_token,
        CONF_REFRESH_TOKEN: TOKENS.refresh_token,
        CONF_EXPIRES_AT: TOKENS.expires_at,
    }
    if person:
        data[CONF_PERSON] = person
    return ConfigSubentryData(data=data, subentry_type=SUBENTRY_ACCOUNT, title=title, unique_id=member_id)


def make_entry(accounts: list[Any] | None = None, options: dict[str, Any] | None = None) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Albert Heijn",
        unique_id=DOMAIN,
        data={},
        options=options or {},
        subentries_data=[account_subentry()] if accounts is None else accounts,
    )
