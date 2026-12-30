"""Habits and shopping advice: what is bought regularly, and what only in the bonus."""

from __future__ import annotations

from datetime import timedelta

from custom_components.albert_heijn.categories import build_index
from custom_components.albert_heijn.habits import (
    REASON_BONUS,
    REASON_BONUS_BOX,
    REASON_DUE,
    REASON_STOCK_UP,
    advise,
    find_habits,
    matching_promotion,
)
from custom_components.albert_heijn.models import Promotion
from custom_components.albert_heijn.settings import Settings

from .conftest import TODAY, product, receipt, weekly_receipts

INDEX = build_index((), {})


def offer(offer_id: str, title: str, subtitle: str | None = None, status: str | None = None) -> Promotion:
    return Promotion(
        id=offer_id,
        title=title,
        subtitle=subtitle,
        category=None,
        label="2e halve prijs",
        activation_status=status,
        segment_type=None,
        promotion_type=None,
        period_start=TODAY,
        period_end=TODAY + timedelta(days=5),
        price_now=None,
        price_was=None,
        product_ids=(),
        image_url=None,
        web_path=None,
        store_only=False,
    )


EGGS = offer("eggs", "AH Scharrel eieren", "Alle AH eieren")
COLA = offer("cola", "Coca-Cola Zero", "2 flessen")


def habits_by_name(receipts=None, today=TODAY):
    found = find_habits(tuple(receipts or weekly_receipts()), INDEX, today)
    return {habit.name: habit for habit in found}


def test_weekly_eggs_are_a_regular_habit() -> None:
    eggs = habits_by_name()["AH SCHARREL EIEREN M"]
    assert eggs.interval_days == 7
    assert eggs.regular
    assert not eggs.bonus_buyer
    assert eggs.times_bought == 6
    assert eggs.next_due == TODAY
    assert eggs.usual_price == 3.49


# Eight weeks: cola every other week is bought four times, enough for a habit
EIGHT_WEEKS = weekly_receipts(weeks=8)


def test_cola_bought_only_with_a_discount_is_a_bonus_habit() -> None:
    cola = habits_by_name(EIGHT_WEEKS)["COCA-COLA ZERO 1,5L"]
    assert cola.interval_days == 14
    assert cola.bonus_buyer


def test_weekly_eggs_are_advised_every_week_even_without_a_bonus() -> None:
    advice = advise(tuple(habits_by_name().values()), (), (), TODAY)
    assert [(item.name, item.reason) for item in advice] == [("AH SCHARREL EIEREN M", REASON_DUE)]


def test_bonus_only_cola_is_advised_only_when_it_is_in_the_bonus() -> None:
    habits = tuple(habits_by_name(EIGHT_WEEKS).values())
    assert "COCA-COLA ZERO 1,5L" not in {item.name for item in advise(habits, (EGGS,), (), TODAY)}

    advice = {item.name: item for item in advise(habits, (COLA,), (), TODAY)}
    assert advice["COCA-COLA ZERO 1,5L"].reason == REASON_BONUS
    assert advice["COCA-COLA ZERO 1,5L"].promotion == COLA


def test_bonus_only_cola_is_advised_when_ah_says_the_product_is_in_the_bonus() -> None:
    index = build_index((product(7, "Coca-Cola Zero 1,5 liter", bonus="2 voor 3,00"),), {})
    habits = find_habits(tuple(EIGHT_WEEKS), index, TODAY)
    advice = {item.name: item for item in advise(habits, (), (), TODAY)}
    cola = advice["COCA-COLA ZERO 1,5L"]
    assert cola.reason == REASON_BONUS
    assert cola.bonus_label == "2 voor 3,00"
    assert cola.image_url == "https://example.com/7.png"


def test_due_advice_names_the_offer_when_there_is_one() -> None:
    advice = {item.name: item for item in advise(tuple(habits_by_name().values()), (EGGS,), (), TODAY)}
    assert advice["AH SCHARREL EIEREN M"].reason == REASON_DUE
    assert advice["AH SCHARREL EIEREN M"].promotion == EGGS


def test_stock_up_on_a_regular_product_in_the_bonus_that_is_due_soon() -> None:
    # The last eggs were bought two days ago: due in five days
    habits = tuple(habits_by_name(weekly_receipts(today=TODAY + timedelta(days=5))).values())
    assert [item.reason for item in advise(habits, (), (), TODAY)] == []
    advice = advise(habits, (EGGS,), (), TODAY)
    assert [(item.name, item.reason) for item in advice] == [("AH SCHARREL EIEREN M", REASON_STOCK_UP)]


def test_a_product_not_bought_for_a_long_time_is_no_habit_anymore() -> None:
    # More than three intervals: eggs weekly, cola every other week
    assert habits_by_name(today=TODAY + timedelta(weeks=6)) == {}


def test_fewer_than_three_purchases_are_no_habit() -> None:
    assert habits_by_name(weekly_receipts(weeks=2)) == {}


def test_deposit_lines_are_no_products() -> None:
    receipts = [
        receipt(f"d{week}", TODAY - timedelta(weeks=week), [("STATIEGELD", 0.25, False)]) for week in range(1, 5)
    ]
    assert habits_by_name(receipts) == {}


def test_two_lines_of_one_product_on_a_day_are_one_purchase() -> None:
    receipts = weekly_receipts()
    receipts.append(receipt("extra", receipts[-1].date_time.date(), [("AH Scharrel eieren M 10 st", 3.49, False)]))
    eggs = habits_by_name(receipts)["AH Scharrel eieren M 10 st"]
    assert eggs.times_bought == 6
    assert eggs.usual_quantity == 1


def test_activated_bonus_box_offers_are_advised_once() -> None:
    habits = tuple(habits_by_name().values())
    box_eggs = offer("eggs", "AH Scharrel eieren", status="ACTIVATED")
    milk = offer("milk", "AH Halfvolle melk", status="ACTIVATED")
    advice = advise(habits, (box_eggs,), (box_eggs, milk), TODAY)
    assert [(item.name, item.reason) for item in advice] == [
        ("AH SCHARREL EIEREN M", REASON_DUE),
        ("AH Halfvolle melk", REASON_BONUS_BOX),
    ]


def test_matching_promotion_needs_enough_of_the_product() -> None:
    assert matching_promotion("AH SCHARREL EIEREN M", (COLA, EGGS)) == EGGS
    assert matching_promotion("AH HALFVOLLE MELK", (COLA, EGGS)) is None


def bought_on(name: str, days_ago: list[int]) -> list:
    return [receipt(f"{name}{n}", TODAY - timedelta(days=n), [(name, 2.0, False)]) for n in days_ago]


def test_a_holiday_does_not_make_weekly_bread_irregular() -> None:
    bread = bought_on("WITTE BOLLEN", [7, 14, 21, 49, 56, 63, 70])
    assert habits_by_name(bread)["WITTE BOLLEN"].regular
    assert [item.reason for item in advise(tuple(find_habits(tuple(bread), INDEX, TODAY)), (), (), TODAY)] == [
        REASON_DUE
    ]


def test_a_product_bought_every_few_months_is_no_habit() -> None:
    # Lipton every 105 days, or chicken snacks every 155: four times a year is not a pattern
    lipton = bought_on("LIPTON SPARK", [100, 205, 310, 415])
    assert habits_by_name(lipton, TODAY) == {}


def test_four_purchases_are_a_habit_but_not_yet_a_regular_one() -> None:
    assert not habits_by_name(bought_on("AH TIRAMISU", [7, 14, 21, 28]))["AH TIRAMISU"].regular
    assert habits_by_name(bought_on("AH TIRAMISU", [7, 14, 21, 28, 35]))["AH TIRAMISU"].regular


def test_a_product_overdue_for_long_has_stopped_and_leaves_the_list() -> None:
    weekly_then_stopped = bought_on("BABI PANGANG", [30, 37, 44, 51, 58])
    assert advise(find_habits(tuple(weekly_then_stopped), INDEX, TODAY), (), (), TODAY) == ()
    # Overdue by a week and a half is still on it
    a_bit_late = bought_on("RED BULL", [18, 25, 32, 39, 46])
    assert [item.name for item in advise(find_habits(tuple(a_bit_late), INDEX, TODAY), (), (), TODAY)] == ["RED BULL"]


def test_only_the_chosen_categories_are_advised() -> None:
    sweets = bought_on("HARIBO GOLDBEREN", [7, 14, 21, 28, 35])
    bread = bought_on("WITTE BOLLEN", [7, 14, 21, 28, 35])
    catalog = (product(1, "Haribo Goldbären", "Koek, snoep, chocolade"), product(2, "AH Witte bollen", "Bakkerij"))
    index = build_index(catalog, {})
    habits = find_habits(tuple(sweets + bread), index, TODAY)
    settings = Settings(True, True, True, "12", frozenset({"Bakkerij"}))
    assert [item.name for item in advise(habits, (), (), TODAY, settings.advises)] == ["WITTE BOLLEN"]
    # A Bonus Box offer the user activated is advised whatever its category
    box = offer("box", "Haribo zakken", status="ACTIVATED")
    reasons = [item.reason for item in advise(habits, (), (box,), TODAY, settings.advises)]
    assert reasons == [REASON_DUE, REASON_BONUS_BOX]


def test_unrelated_bonus_offer_with_shared_word_does_not_match() -> None:
    from dataclasses import replace

    meester = replace(product(221032, "Meester & Zn. Spekreepjes 300g", "Vlees"), brand="Meester & Zn.", price_now=3.49)
    turkey_offer = offer("turkey", "AH Magere spekreepjes kalkoen")
    # Bought 2 days ago on a weekly habit (due in 5 days, within STOCK_UP_DAYS)
    spek = bought_on("SPEKREEPJES", [2, 9, 16, 23, 30])

    # Known live product not in bonus: not advised as stock_up and no wrong bonus_title
    live_habits = find_habits(tuple(spek), build_index((meester,), {}), TODAY)
    assert advise(live_habits, (turkey_offer,), (), TODAY) == ()

    # Cached product (bonus_known=False) and unknown product: text match still rejects the turkey offer
    cached_habits = find_habits(tuple(spek), build_index((), {}, cached_products=(meester,)), TODAY)
    assert advise(cached_habits, (turkey_offer,), (), TODAY) == ()
    assert matching_promotion("SPEKREEPJES", (turkey_offer,)) is None
    assert matching_promotion("SPEKREEPJES", (turkey_offer,), meester) is None


def test_matching_promotion_uses_product_id_and_broad_offers() -> None:
    from dataclasses import replace

    lays = replace(product(42, "Lay's Paprika", bonus="2e halve prijs"), brand="Lay's")
    broad = offer("lays", "Alle Lay's", "Alle varianten")
    assert matching_promotion("LAYS PAPRIKA", (broad,), lays) == broad

    by_id = replace(offer("exact", "Weekactie chips"), product_ids=(42,))
    assert matching_promotion("CHIPS", (broad, by_id), lays) == by_id
