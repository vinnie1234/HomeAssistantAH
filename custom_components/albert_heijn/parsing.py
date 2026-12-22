"""Turning the GraphQL answers of the AH API into the records of models.py. Pure: data in, records out.

A missing required field raises KeyError or TypeError; the client turns that into AhDataError.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .models import (
    Address,
    BonusBox,
    BonusPeriod,
    Member,
    Message,
    MessageCenter,
    OpeningDay,
    Product,
    Promotion,
    Receipt,
    ReceiptLine,
    ReceiptSummary,
    StampBalance,
    StampTransaction,
    Store,
)
from .products import product_words, similarity

# A discount line on a receipt belongs to a product when their words overlap at least this much
DISCOUNT_MATCH = 0.5


def _amount(money: Any) -> float | None:
    """The amount of a Money object, or None when there is none."""
    if not isinstance(money, dict) or money.get("amount") is None:
        return None
    return float(money["amount"])


def _date(value: Any) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def _datetime(value: Any) -> datetime | None:
    if not value:
        return None
    parsed = dt_util.parse_datetime(value)
    if parsed is None:
        raise ValueError(f"not a date and time: {value!r}")
    return dt_util.as_local(parsed) if parsed.tzinfo else parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)


def _text(value: Any) -> str | None:
    return str(value) if value not in (None, "") else None


def parse_address(raw: Any) -> Address | None:
    if not raw:
        return None
    return Address(
        street=_text(raw.get("street")),
        house_number=_text(raw.get("houseNumber")),
        house_number_extra=_text(raw.get("houseNumberExtra")),
        postal_code=_text(raw.get("postalCode")),
        city=_text(raw.get("city")),
        country_code=_text(raw.get("countryCode")),
    )


def parse_member(data: Any) -> Member:
    raw = data["member"]
    name = raw.get("name") or {}
    cards = raw.get("cards") or {}
    return Member(
        id=str(raw["id"]),
        first_name=_text(name.get("first")),
        last_name=_text(name.get("last")),
        email=_text(raw.get("emailAddress")),
        phone=_text(raw.get("phoneNumber")),
        date_of_birth=_text(raw.get("dateOfBirth")),
        gender=_text(raw.get("gender")),
        family_size=raw.get("familySize"),
        address=parse_address(raw.get("address")),
        bonus_card=_text(cards.get("bonus")),
        airmiles_card=_text(cards.get("airmiles")),
        gall_card=_text(cards.get("gall")),
        memberships=tuple(str(item) for item in raw.get("memberships") or ()),
        is_b2b=bool(raw.get("isB2B")),
    )


def _parse_message(raw: Any) -> Message:
    content = raw.get("content") or {}
    period = raw.get("period") or {}
    return Message(
        id=str(raw["id"]),
        title=content.get("title") or "",
        category=_text(content.get("category")),
        is_read=bool(raw.get("isRead")),
        is_urgent=bool(raw.get("isUrgent")),
        display_date=_text(period.get("displayDate") or period.get("startDate")),
        end_date=_text(period.get("endDate")),
        deeplink=_text(content.get("deeplink")),
    )


def parse_message_center(unread_data: Any, messages_data: Any, limit: int) -> MessageCenter:
    info = unread_data["messageCenterGetUnreadMessagesInfo"] or {}
    messages = [_parse_message(raw) for raw in messages_data["messageCenterGetMessages"] or ()]
    # Unread and urgent first, then the newest
    messages.sort(key=lambda message: message.display_date or "", reverse=True)
    messages.sort(key=lambda message: (message.is_read, not message.is_urgent))
    return MessageCenter(
        unread=int(info.get("unreadMessagesAmount") or 0),
        urgent_unread=int(info.get("urgentUnreadMessagesAmount") or 0),
        messages=tuple(messages[:limit]),
    )


def parse_stamps(balance_data: Any, transactions_data: Any) -> StampBalance:
    raw = balance_data["purchaseStampBalance"] or {}
    points = raw.get("points") or {}
    money = raw.get("money") or {}
    target = ((raw.get("constants") or {}).get("fullBookletTarget") or {}).get("points")
    transactions = (transactions_data["purchaseStampTransactions"] or {}).get("transactions") or ()
    return StampBalance(
        total_points=int(points.get("totalPoints") or 0),
        booklet_points=int(points.get("currentBookletPoints") or 0),
        full_booklets=int(points.get("fullBooklets") or 0),
        booklet_target=int(target) if target is not None else None,
        invested=_amount(money.get("invested")),
        interest=_amount(money.get("interest")),
        payout=_amount(money.get("payout")),
        transactions=tuple(
            StampTransaction(
                amount=int(item.get("amount") or 0),
                date_time=_datetime(item.get("dateTime")),
                type=_text(item.get("type")),
            )
            for item in transactions
        ),
    )


def parse_store(data: Any) -> Store | None:
    raw = data["storesFavouriteStore"]
    if not raw:
        return None
    location = raw.get("geoLocation") or {}
    return Store(
        id=int(raw["id"]),
        address=parse_address(raw.get("address")) or Address(None, None, None, None, None, None),
        phone=_text(raw.get("phone")),
        store_type=_text(raw.get("storeType")),
        latitude=location.get("latitude"),
        longitude=location.get("longitude"),
        opening_days=tuple(
            OpeningDay(
                date=date.fromisoformat(day["date"]),
                opens=_text((day.get("openingHour") or {}).get("openFrom")),
                closes=_text((day.get("openingHour") or {}).get("openUntil")),
            )
            for day in _flat(raw.get("openingDays"))
        ),
        services=tuple(
            service.get("description") or service.get("code") for service in raw.get("services") or () if service
        ),
    )


def _flat(items: Any) -> list[Any]:
    """The items of a list, with the items of nested lists in it: the store gives its opening days per week."""
    flat: list[Any] = []
    for item in items or ():
        flat.extend(_flat(item) if isinstance(item, list) else (item,))
    return flat


def parse_bonus_period(data: Any) -> BonusPeriod:
    """The current bonus period. The API gives a list, the running period first."""
    periods = data["bonusPeriods"]
    raw = periods[0] if isinstance(periods, list) else periods
    return BonusPeriod(start=date.fromisoformat(raw["startDate"]), end=date.fromisoformat(raw["endDate"]))


def _label(raw: Any) -> str | None:
    labels = raw.get("rawPromotionLabels") or ()
    descriptions = [label.get("defaultDescription") for label in labels if label.get("defaultDescription")]
    return " / ".join(descriptions) or _text((raw.get("price") or {}).get("label")) or _text(raw.get("exampleText"))


def parse_promotion(raw: Any) -> Promotion:
    price = raw.get("price") or {}
    product = raw.get("product") or {}
    images = raw.get("images") or ()
    return Promotion(
        id=str(raw["id"]),
        title=raw.get("title") or "",
        subtitle=_text(raw.get("subtitle")),
        category=_text(raw.get("category")),
        label=_label(raw),
        activation_status=_text(raw.get("activationStatus")),
        segment_type=_text(raw.get("segmentType")),
        promotion_type=_text(raw.get("promotionType")),
        period_start=_date(raw.get("periodStart")),
        period_end=_date(raw.get("periodEnd")),
        price_now=_amount(price.get("now")),
        price_was=_amount(price.get("was")),
        product_ids=(int(product["id"]),) if product.get("id") is not None else (),
        image_url=_text(images[0].get("url")) if images else None,
        web_path=_text(raw.get("webPath")),
        store_only=bool(raw.get("storeOnly")),
    )


def parse_promotions(data: Any) -> tuple[Promotion, ...]:
    return tuple(parse_promotion(raw) for raw in data["bonusPromotions"] or ())


def parse_bonus_box(data: Any) -> BonusBox:
    bundles = data.get("bonusPersonalPromotionBundles")
    bundle = (bundles[0] if bundles else None) if isinstance(bundles, list) else bundles
    maximum = (bundle or {}).get("maximumActivations")
    return BonusBox(
        max_activations=int(maximum) if maximum is not None else None,
        promotions=parse_promotions(data),
    )


def _store_line(raw: Any) -> str | None:
    if not raw:
        return None
    street = " ".join(part for part in (raw.get("street"), _text(raw.get("houseNumber"))) if part)
    return ", ".join(part for part in (street, raw.get("city")) if part) or None


def parse_receipt_page(data: Any) -> tuple[ReceiptSummary, ...]:
    receipts = (data["posReceiptsPage"] or {}).get("posReceipts") or ()
    summaries = [
        ReceiptSummary(
            id=str(raw["id"]),
            date_time=_datetime(raw["dateTime"]),
            total=_amount(raw.get("totalAmount")),
            store=_store_line(raw.get("storeAddress")),
        )
        for raw in receipts
    ]
    return tuple(sorted(summaries, key=lambda receipt: receipt.date_time, reverse=True))


def _discounted_lines(products: list[tuple[str, float, float]], discount_names: list[str]) -> tuple[ReceiptLine, ...]:
    """Receipt lines, each marked when a discount line on the receipt names the same product."""
    discount_words = [product_words(name) for name in discount_names]
    return tuple(
        ReceiptLine(
            description=description,
            quantity=quantity,
            amount=amount,
            discounted=any(similarity(product_words(description), words) >= DISCOUNT_MATCH for words in discount_words),
        )
        for description, quantity, amount in products
    )


def parse_receipt(data: Any) -> Receipt:
    raw = data["posReceiptDetails"]
    products = [
        (item["name"], float(item.get("quantity") or 1), _amount(item.get("amount")) or 0.0)
        for item in raw.get("products") or ()
        if item.get("name")
    ]
    discount_names = [item["name"] for item in raw.get("discounts") or () if item.get("name")]
    total = _amount(raw.get("total"))
    if total is None:
        raise KeyError("total")
    return Receipt(
        id=str(raw["id"]),
        date_time=_datetime((raw.get("transaction") or {})["dateTime"]),
        total=total,
        store=None,
        discount_total=abs(_amount(raw.get("discountTotal")) or 0.0),
        personal_discount=abs(_amount((raw.get("discountPersonal") or {}).get("amount")) or 0.0),
        lines=_discounted_lines(products, discount_names),
    )


def _image_url(image_pack: Any) -> str | None:
    """The picture of a product: the front (HERO) when there is one, medium sized."""
    packs = image_pack if isinstance(image_pack, list) else [image_pack] if image_pack else []
    packs = sorted(packs, key=lambda pack: (pack or {}).get("angle") != "HERO")
    for pack in packs:
        for size in ("medium", "large", "small"):
            rendition = (pack or {}).get(size)
            rendition = rendition[0] if isinstance(rendition, list) and rendition else rendition
            if isinstance(rendition, dict) and rendition.get("url"):
                return str(rendition["url"])
    return None


def _bonus(price: Any) -> tuple[str | None, date | None]:
    """The bonus of a product now, in words, and its last day. (None, None) when it is not in the bonus."""
    discount = price.get("discount") or None
    if not discount:
        return None, None
    tiers = ((price.get("promotionLabel") or {}).get("tiers")) or ()
    label = _text(discount.get("description")) or next(
        (_text(tier.get("description")) for tier in tiers if tier.get("description")), None
    )
    return label or "Bonus", _date((discount.get("availability") or {}).get("endDate"))


def parse_product(raw: Any) -> Product:
    price = raw.get("priceV2") or {}
    label, until = _bonus(price)
    return Product(
        id=int(raw["id"]),
        title=raw.get("title") or "",
        brand=_text(raw.get("brand")),
        category=_text(raw.get("category")),
        unit_size=_text(raw.get("salesUnitSize")),
        image_url=_image_url(raw.get("imagePack")),
        price_now=_amount(price.get("now")) or _amount(raw.get("listPrice")),
        price_was=_amount(price.get("was")),
        bonus_label=label,
        bonus_until=until,
    )


def parse_previously_bought(data: Any) -> tuple[Product, ...]:
    """The products the account bought before, with their picture, price and bonus of now."""
    products = (data["productSearch"] or {}).get("products") or ()
    return tuple(parse_product(raw) for raw in products if raw and raw.get("id") is not None)


def without_typenames(value: Any) -> Any:
    """An API answer without the `__typename` fields GraphQL adds: what is left is the data."""
    if isinstance(value, dict):
        return {key: without_typenames(item) for key, item in value.items() if key != "__typename"}
    if isinstance(value, list):
        return [without_typenames(item) for item in value]
    return value


def parse_product_details(data: Any) -> dict[str, Any]:
    """Everything AH has of one product, as the API gives it."""
    product = data["product"]
    if not product:
        raise KeyError("product")
    return without_typenames(product)
