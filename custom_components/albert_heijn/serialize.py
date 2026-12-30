"""The records as plain dicts, for entity attributes and diagnostics."""

from __future__ import annotations

from typing import Any

from .categories import CategoryIndex, categorize, find_product, unit_price
from .habits import Advice, Habit
from .models import Message, OpeningDay, Product, Promotion, Receipt, StampTransaction
from .spending import CategoryTotal, MonthTotal, Savings

AH_URL = "https://www.ah.nl"


def promotion_to_dict(promotion: Promotion) -> dict[str, Any]:
    return {
        "id": promotion.id,
        "title": promotion.title,
        "subtitle": promotion.subtitle,
        "label": promotion.label,
        "category": promotion.category,
        "activated": promotion.activated,
        "segment": promotion.segment_type,
        "price_now": promotion.price_now,
        "price_was": promotion.price_was,
        "until": promotion.period_end.isoformat() if promotion.period_end else None,
        "store_only": promotion.store_only,
        "image": promotion.image_url,
        "url": f"{AH_URL}{promotion.web_path}" if promotion.web_path else None,
    }


def message_to_dict(message: Message) -> dict[str, Any]:
    return {
        "title": message.title,
        "category": message.category,
        "read": message.is_read,
        "urgent": message.is_urgent,
        "date": message.display_date,
        "until": message.end_date,
    }


def stamp_transaction_to_dict(transaction: StampTransaction) -> dict[str, Any]:
    return {
        "amount": transaction.amount,
        "date": transaction.date_time.isoformat() if transaction.date_time else None,
        "type": transaction.type,
    }


def opening_day_to_dict(day: OpeningDay) -> dict[str, Any]:
    return {"date": day.date.isoformat(), "opens": day.opens, "closes": day.closes}


def product_to_dict(product: Product) -> dict[str, Any]:
    return {
        "id": product.id,
        "title": product.title,
        "brand": product.brand,
        "category": product.category,
        "unit_size": product.unit_size,
        "image": product.image_url,
        "price_now": product.price_now,
        "price_was": product.price_was,
        "bonus": product.bonus_label,
        "bonus_until": product.bonus_until.isoformat() if product.bonus_until else None,
        "url": f"{AH_URL}/producten/product/wi{product.id}",
    }


def receipt_summary_to_dict(receipt: Receipt) -> dict[str, Any]:
    return {
        "id": receipt.id,
        "date": receipt.date_time.isoformat(),
        "store": receipt.store,
        "total": receipt.total,
        "discount": receipt.discount_total,
        "personal_discount": receipt.personal_discount,
        "products": len(receipt.lines),
    }


def receipt_to_dict(receipt: Receipt, index: CategoryIndex) -> dict[str, Any]:
    """A receipt with its lines, each with its category and, when known, the product with its picture."""
    lines = []
    for line in receipt.lines:
        product = find_product(line.description, index, unit_price(line))
        lines.append(
            {
                "product": line.description,
                "quantity": line.quantity,
                "amount": line.amount,
                "bonus": line.discounted,
                "category": categorize(line.description, index),
                "product_id": product.id if product else None,
                "image": product.image_url if product else None,
            }
        )
    return {**receipt_summary_to_dict(receipt), "lines": lines}


def savings_to_dict(savings: Savings) -> dict[str, float]:
    return {
        "this_week": savings.this_week,
        "this_month": savings.this_month,
        "last_month": savings.last_month,
        "this_year": savings.this_year,
        "total": savings.total,
        "personal_this_month": savings.personal_this_month,
        "personal_this_year": savings.personal_this_year,
        "personal_total": savings.personal_total,
    }


def category_totals(totals: tuple[CategoryTotal, ...]) -> dict[str, float]:
    return {total.category: total.amount for total in totals}


def months_to_dict(months: tuple[MonthTotal, ...]) -> dict[str, float]:
    return {month.month: month.amount for month in months}


def saved_months_to_dict(months: tuple[MonthTotal, ...]) -> dict[str, float]:
    return {month.month: month.saved for month in months}


def habit_to_dict(habit: Habit) -> dict[str, Any]:
    return {
        "product": habit.name,
        "category": habit.category,
        "times_bought": habit.times_bought,
        "every_days": round(habit.interval_days, 1),
        "regular": habit.regular,
        "bonus_share": habit.bonus_share,
        "bonus_buyer": habit.bonus_buyer,
        "last_bought": habit.last_bought.isoformat(),
        "next_due": habit.next_due.isoformat(),
        "usual_quantity": habit.usual_quantity,
        "usual_price": habit.usual_price,
        "product_id": habit.product.id if habit.product else None,
        "image": habit.product.image_url if habit.product else None,
        "in_bonus": bool(habit.product and habit.product.in_bonus),
    }


def advice_to_dict(advice: Advice) -> dict[str, Any]:
    promotion = advice.promotion
    return {
        "product": advice.name,
        "category": advice.category,
        "reason": advice.reason,
        "due": advice.due.isoformat() if advice.due else None,
        "quantity": advice.quantity,
        "bonus": advice.bonus_label,
        "bonus_title": promotion.title if promotion else None,
        "image": advice.image_url,
        "product_id": advice.product.id if advice.product else None,
    }
