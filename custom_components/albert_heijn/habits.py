"""Shopping habits and the shopping advice that follows from them. Pure: receipts and offers in, advice out.

A habit is a product bought on at least four days, at least every six weeks. Its usual interval is the median number of
days between purchases, so one skipped week does not change it. A habit has stopped when the product is overdue by
more than its interval and more than two weeks. A habit is regular when it was bought at least five times and most
intervals are close to the usual one (weekly eggs, with a holiday in between), and it belongs to a bonus buyer when it
is almost only bought with a discount (eggs only when they are in the bonus).

The advice then has four reasons to put a product on the list:
- due: a regular habit whose interval has (nearly) passed;
- bonus: a product of a bonus buyer that is in the bonus now (an offer names it, or AH says the product is);
- stock up: a habit that is due within a week and is in the bonus now, so buy it while it is cheap;
- bonus box: an offer the user activated in their personal Bonus Box.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import pairwise
from statistics import median

from .categories import DEPOSIT, CategoryIndex, categorize, find_product
from .const import (
    ADVICE_LIMIT,
    BONUS_BUYER_MIN_SHARE,
    DUE_SHARE,
    HABIT_MAX_INTERVAL_DAYS,
    HABIT_MIN_PURCHASES,
    HABIT_REGULAR_MIN_PURCHASES,
    HABIT_REGULAR_SHARE,
    HABIT_STOPPED_GRACE_DAYS,
    STOCK_UP_DAYS,
)
from .models import Product, Promotion, Receipt
from .products import coverage, product_key, product_words, similarity

# An offer is about a product when it names at least this share of the product's words
PROMOTION_MATCH = 0.6

REASON_DUE = "due"
REASON_BONUS = "bonus"
REASON_STOCK_UP = "stock_up"
REASON_BONUS_BOX = "bonus_box"
# The order in which the advice lists them
REASON_ORDER = (REASON_DUE, REASON_BONUS, REASON_STOCK_UP, REASON_BONUS_BOX)


@dataclass(frozen=True, slots=True)
class Habit:
    key: str
    # The name of the latest purchase, as the receipt has it
    name: str
    category: str
    times_bought: int
    interval_days: float
    regular: bool
    last_bought: date
    next_due: date
    bonus_share: float
    usual_quantity: float
    usual_price: float | None
    # The product bought before it is, for its picture and its bonus of now
    product: Product | None
    # True when `product` came from a live product list with current bonus info (not an old cached search)
    bonus_known: bool = False

    @property
    def bonus_buyer(self) -> bool:
        return self.bonus_share >= BONUS_BUYER_MIN_SHARE


@dataclass(frozen=True, slots=True)
class Advice:
    name: str
    category: str | None
    reason: str
    due: date | None
    quantity: float | None
    promotion: Promotion | None
    product: Product | None

    @property
    def bonus_label(self) -> str | None:
        """The bonus that applies, in words: the offer's, else the product's own."""
        if self.promotion is not None:
            return self.promotion.label or self.promotion.title
        return self.product.bonus_label if self.product else None

    @property
    def image_url(self) -> str | None:
        if self.product is not None and self.product.image_url:
            return self.product.image_url
        return self.promotion.image_url if self.promotion else None


@dataclass(frozen=True, slots=True)
class _Day:
    """Everything of one product bought on one day."""

    day: date
    quantity: float
    amount: float
    discounted: bool
    name: str


def _purchase_days(receipts: tuple[Receipt, ...], index: CategoryIndex) -> dict[str, list[_Day]]:
    """Per product key, the days it was bought, oldest first. Deposit lines are not products."""
    by_key: dict[str, dict[date, _Day]] = defaultdict(dict)
    for receipt in sorted(receipts, key=lambda r: r.date_time):
        day = receipt.date_time.date()
        for line in receipt.lines:
            key = product_key(line.description)
            if not key or line.amount <= 0 or categorize(line.description, index) == DEPOSIT:
                continue
            earlier = by_key[key].get(day)
            by_key[key][day] = _Day(
                day=day,
                quantity=line.quantity + (earlier.quantity if earlier else 0),
                amount=line.amount + (earlier.amount if earlier else 0),
                discounted=line.discounted or bool(earlier and earlier.discounted),
                name=line.description,
            )
    return {key: sorted(days.values(), key=lambda d: d.day) for key, days in by_key.items()}


def _habit(key: str, days: list[_Day], index: CategoryIndex) -> Habit | None:
    if len(days) < HABIT_MIN_PURCHASES:
        return None
    intervals = [(later.day - earlier.day).days for earlier, later in pairwise(days)]
    interval = float(median(intervals))
    if interval <= 0 or interval > HABIT_MAX_INTERVAL_DAYS:
        return None
    usual = sum(1 for days_between in intervals if interval / 2 <= days_between <= interval * 2) / len(intervals)
    last = days[-1]
    quantities = [day.quantity for day in days]
    unit_prices = [day.amount / day.quantity for day in days if day.quantity > 0]
    product = find_product(last.name, index, last.amount / last.quantity if last.quantity else None)
    return Habit(
        key=key,
        name=last.name,
        category=categorize(last.name, index),
        times_bought=len(days),
        interval_days=interval,
        regular=len(days) >= HABIT_REGULAR_MIN_PURCHASES and usual >= HABIT_REGULAR_SHARE,
        last_bought=last.day,
        next_due=last.day + timedelta(days=round(interval)),
        bonus_share=round(sum(1 for day in days if day.discounted) / len(days), 2),
        usual_quantity=float(median(quantities)),
        usual_price=round(float(median(unit_prices)), 2) if unit_prices else None,
        product=product,
        bonus_known=product is not None and product.id in index.live_ids,
    )


def find_habits(receipts: tuple[Receipt, ...], index: CategoryIndex, today: date) -> tuple[Habit, ...]:
    """The habits that still hold."""
    habits = []
    for key, days in _purchase_days(receipts, index).items():
        habit = _habit(key, days, index)
        if habit is not None and not _stopped(habit, today):
            habits.append(habit)
    return tuple(sorted(habits, key=lambda habit: (habit.next_due, -habit.times_bought)))


def _stopped(habit: Habit, today: date) -> bool:
    overdue = (today - habit.next_due).days
    return overdue > max(habit.interval_days, HABIT_STOPPED_GRACE_DAYS)


def _brand_mismatch(product: Product, promotion: Promotion) -> bool:
    """True when the offer explicitly names AH's own brand for a product of another brand."""
    if not product.brand:
        return False
    offer_words = set(promotion.title.casefold().split())
    product_text = f"{product.brand} {product.title}".casefold().split()
    return "ah" in offer_words and "ah" not in product_text


def matching_promotion(
    name: str, promotions: tuple[Promotion, ...], product: Product | None = None
) -> Promotion | None:
    """The offer that is most about this product, if any is enough about it."""
    if product is not None:
        for promotion in promotions:
            if product.id in promotion.product_ids:
                return promotion
    words = product_words(f"{product.brand or ''} {product.title}" if product is not None else name)
    best_score, best = 0.0, None
    for promotion in promotions:
        if product is not None and _brand_mismatch(product, promotion):
            continue
        title_words = product_words(promotion.title)
        score = similarity(words, title_words)
        if score < PROMOTION_MATCH and product is not None and product.in_bonus and title_words:
            # When AH already says the product is in the bonus, a broader "Alle ..." offer fits too
            offer_words = f"{promotion.title} {promotion.subtitle or ''}".casefold().split()
            if "alle" in offer_words and coverage(title_words, words) == 1.0:
                score = PROMOTION_MATCH
        if score > best_score:
            best_score, best = score, promotion
    return best if best_score >= PROMOTION_MATCH else None


def _habit_advice(habit: Habit, promotions: tuple[Promotion, ...], today: date) -> Advice | None:
    product = habit.product
    if product is not None and habit.bonus_known and not product.in_bonus:
        promotion, in_bonus = None, False
    else:
        promotion = matching_promotion(habit.name, promotions, product)
        in_bonus = promotion is not None or bool(product and product.in_bonus)
    days_left = (habit.next_due - today).days
    due = habit.regular and (today - habit.last_bought).days >= habit.interval_days * DUE_SHARE
    if habit.bonus_buyer:
        reason = REASON_BONUS if in_bonus else None
    elif due:
        reason = REASON_DUE
    elif in_bonus and days_left <= STOCK_UP_DAYS:
        reason = REASON_STOCK_UP
    else:
        reason = None
    if reason is None:
        return None
    return Advice(habit.name, habit.category, reason, habit.next_due, habit.usual_quantity, promotion, habit.product)


def advise(
    habits: tuple[Habit, ...],
    promotions: tuple[Promotion, ...],
    activated_offers: tuple[Promotion, ...],
    today: date,
    advises: Callable[[str | None], bool] = lambda _category: True,
) -> tuple[Advice, ...]:
    """What to buy on the next visit, most urgent first.

    Habits are advised when `advises` says yes to their category (sweets need no reminder); activated Bonus Box
    offers always are, the user chose them.
    """
    advice = [item for habit in habits if advises(habit.category) and (item := _habit_advice(habit, promotions, today))]
    advised_offers = {item.promotion.id for item in advice if item.promotion}
    advice.extend(
        Advice(offer.title, offer.category, REASON_BONUS_BOX, offer.period_end, None, offer, None)
        for offer in activated_offers
        if offer.id not in advised_offers
    )
    advice.sort(key=lambda item: (REASON_ORDER.index(item.reason), item.due or date.max))
    return tuple(advice[:ADVICE_LIMIT])
