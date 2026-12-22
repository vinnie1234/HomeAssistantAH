"""The GraphQL answers of the AH API as records."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest

from custom_components.albert_heijn.parsing import (
    parse_bonus_box,
    parse_bonus_period,
    parse_member,
    parse_message_center,
    parse_previously_bought,
    parse_product,
    parse_product_details,
    parse_promotions,
    parse_receipt,
    parse_receipt_page,
    parse_stamps,
    parse_store,
    without_typenames,
)

from .conftest import load_fixture_json


def test_member() -> None:
    member = parse_member(load_fixture_json("member.json"))
    assert member.id == "1001"
    assert member.name == "Sam Tester"
    assert member.bonus_card == "2620000000001"
    assert member.address.line == "Teststraat 1, 1000AA Testdorp"
    assert member.memberships == ("MEMBER", "PREMIUM", "AH_MILES")
    assert member.premium
    assert not replace(member, memberships=("MEMBER",)).premium


def test_messages_unread_and_urgent_first() -> None:
    center = parse_message_center(load_fixture_json("unread_messages.json"), load_fixture_json("messages.json"), 20)
    assert (center.unread, center.urgent_unread) == (2, 1)
    assert [message.id for message in center.messages] == ["m3", "m2", "m1"]


def test_stamps() -> None:
    stamps = parse_stamps(load_fixture_json("stamp_balance.json"), load_fixture_json("stamp_transactions.json"))
    assert (stamps.total_points, stamps.full_booklets, stamps.booklet_target) == (530, 1, 490)
    assert stamps.payout == 50.4
    assert stamps.transactions[0].amount == 12


def test_store() -> None:
    store = parse_store(load_fixture_json("store.json"))
    assert store.id == 1234
    assert store.opening_on(date(2026, 12, 22)).closes == "22:00"
    # The days come a week at a time
    assert store.opening_on(date(2026, 12, 28)).opens == "08:00"
    assert store.services == ("Ophaalpunt",)
    assert parse_store({"storesFavouriteStore": None}) is None


def test_bonus_period_is_the_first_of_the_list() -> None:
    period = parse_bonus_period(load_fixture_json("bonus_periods.json"))
    assert (period.start, period.end, period.week) == (date(2026, 12, 21), date(2026, 12, 27), 52)


def test_promotions() -> None:
    eggs = parse_promotions(load_fixture_json("promotions.json"))[0]
    assert (eggs.title, eggs.label) == ("AH Scharrel eieren", "2e halve prijs")
    assert (eggs.price_now, eggs.product_ids) == (2.99, (111,))
    assert eggs.web_path == "/bonus/p-eggs"


def test_bonus_box() -> None:
    box = parse_bonus_box(load_fixture_json("bonus_box.json"))
    assert box.max_activations == 3
    assert [offer.id for offer in box.activated] == ["box-1"]


def test_receipt_page_newest_first() -> None:
    page = parse_receipt_page(load_fixture_json("receipts_page.json"))
    assert [summary.id for summary in page] == ["r2", "r1"]
    assert page[0].store == "Winkelweg 5, Testdorp"
    assert page[0].total == 8.1


def test_receipt_lines_and_discounts() -> None:
    receipt = parse_receipt(load_fixture_json("receipt.json"))
    assert receipt.total == 8.1
    assert (receipt.discount_total, receipt.personal_discount) == (0.87, 0.5)
    lines = {line.description: line for line in receipt.lines}
    assert set(lines) == {"AH SCHARREL EIEREN M", "AH HALFVOLLE MELK", "STATIEGELD"}
    assert lines["AH SCHARREL EIEREN M"].discounted
    assert not lines["AH HALFVOLLE MELK"].discounted
    assert lines["AH HALFVOLLE MELK"].quantity == 2


def test_receipt_without_total_fails() -> None:
    data = load_fixture_json("receipt.json")
    del data["posReceiptDetails"]["total"]
    with pytest.raises(KeyError):
        parse_receipt(data)


def test_previously_bought_with_pictures_and_bonus() -> None:
    eggs, milk = parse_previously_bought(load_fixture_json("previously_bought.json"))
    assert (eggs.id, eggs.title, eggs.category) == (1, "AH Scharrel eieren M", "Zuivel, eieren/Eieren")
    assert eggs.image_url == "https://example.com/eggs-medium.png"
    assert (eggs.in_bonus, eggs.bonus_label, eggs.bonus_until) == (True, "2e halve prijs", date(2026, 12, 27))
    assert (eggs.price_now, eggs.price_was) == (2.99, 3.99)
    assert not milk.in_bonus
    assert milk.price_now == 1.19


def test_product_with_a_single_image_pack() -> None:
    product = parse_product({"id": 5, "title": "X", "imagePack": {"small": [{"url": "s.png"}]}})
    assert product.image_url == "s.png"


def test_product_details_without_typenames() -> None:
    details = parse_product_details(
        {"product": {"__typename": "Product", "id": 1, "tradeItem": {"__typename": "T", "gtin": "8710"}}}
    )
    assert details == {"id": 1, "tradeItem": {"gtin": "8710"}}
    with pytest.raises(KeyError):
        parse_product_details({"product": None})


def test_without_typenames_in_lists() -> None:
    assert without_typenames([{"__typename": "A", "b": [{"__typename": "C", "d": 1}]}]) == [{"b": [{"d": 1}]}]
