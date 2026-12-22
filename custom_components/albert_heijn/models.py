"""The data of an AH account, as plain immutable records. Parsing is in parsing.py, behaviour in the services."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True, slots=True)
class AhTokens:
    access_token: str
    refresh_token: str
    # Seconds since the epoch at which the access token runs out
    expires_at: float


@dataclass(frozen=True, slots=True)
class Address:
    street: str | None
    house_number: str | None
    house_number_extra: str | None
    postal_code: str | None
    city: str | None
    country_code: str | None

    @property
    def line(self) -> str:
        """'Stationsplein 1a, 1012 AB Amsterdam', leaving out what is not known."""
        number = f"{self.house_number or ''}{self.house_number_extra or ''}"
        street = " ".join(part for part in (self.street, number) if part)
        place = " ".join(part for part in (self.postal_code, self.city) if part)
        return ", ".join(part for part in (street, place) if part)


@dataclass(frozen=True, slots=True)
class Member:
    id: str
    first_name: str | None
    last_name: str | None
    email: str | None
    phone: str | None
    date_of_birth: str | None
    gender: str | None
    family_size: int | None
    address: Address | None
    bonus_card: str | None
    airmiles_card: str | None
    gall_card: str | None
    memberships: tuple[str, ...]
    is_b2b: bool

    @property
    def name(self) -> str:
        return " ".join(part for part in (self.first_name, self.last_name) if part) or self.id


@dataclass(frozen=True, slots=True)
class Subscription:
    """AH Premium: whether it runs now, and whether there ever was one."""

    active: bool
    code: str | None
    had_subscription: bool


@dataclass(frozen=True, slots=True)
class Message:
    id: str
    title: str
    category: str | None
    is_read: bool
    is_urgent: bool
    display_date: str | None
    end_date: str | None
    deeplink: str | None


@dataclass(frozen=True, slots=True)
class MessageCenter:
    unread: int
    urgent_unread: int
    messages: tuple[Message, ...]


@dataclass(frozen=True, slots=True)
class StampTransaction:
    amount: int
    date_time: datetime | None
    type: str | None


@dataclass(frozen=True, slots=True)
class StampBalance:
    """Koopzegels: the stamps saved, and the money in them."""

    total_points: int
    booklet_points: int
    full_booklets: int
    booklet_target: int | None
    invested: float | None
    interest: float | None
    payout: float | None
    transactions: tuple[StampTransaction, ...]


@dataclass(frozen=True, slots=True)
class OpeningDay:
    date: date
    opens: str | None
    closes: str | None


@dataclass(frozen=True, slots=True)
class Store:
    id: int
    address: Address
    phone: str | None
    store_type: str | None
    latitude: float | None
    longitude: float | None
    opening_days: tuple[OpeningDay, ...]
    services: tuple[str, ...]

    def opening_on(self, day: date) -> OpeningDay | None:
        """The opening hours of a day, when the API gave them."""
        return next((opening for opening in self.opening_days if opening.date == day), None)


@dataclass(frozen=True, slots=True)
class BonusPeriod:
    start: date
    end: date

    @property
    def week(self) -> int:
        """The bonus week: AH numbers its weeks like the ISO weeks of their Monday."""
        return self.start.isocalendar().week


@dataclass(frozen=True, slots=True)
class Promotion:
    id: str
    title: str
    subtitle: str | None
    category: str | None
    # The discount in words, for example "1+1 gratis" or "25% korting"
    label: str | None
    activation_status: str | None
    segment_type: str | None
    promotion_type: str | None
    period_start: date | None
    period_end: date | None
    price_now: float | None
    price_was: float | None
    product_ids: tuple[int, ...]
    image_url: str | None
    web_path: str | None
    store_only: bool

    @property
    def activated(self) -> bool:
        return self.activation_status == "ACTIVATED"


@dataclass(frozen=True, slots=True)
class BonusBox:
    """The personal offers of the account, and how many of them can be activated."""

    max_activations: int | None
    promotions: tuple[Promotion, ...]

    @property
    def activated(self) -> tuple[Promotion, ...]:
        return tuple(promotion for promotion in self.promotions if promotion.activated)


@dataclass(frozen=True, slots=True)
class Product:
    """A product of AH, as the list of products bought before has it: with its picture, price and bonus."""

    id: int
    title: str
    brand: str | None
    # AH's category path, for example "Zuivel, eieren/Eieren"
    category: str | None
    unit_size: str | None
    image_url: str | None
    price_now: float | None
    price_was: float | None
    # The bonus in words when the product is in the bonus now, for example "2e halve prijs"
    bonus_label: str | None
    bonus_until: date | None

    @property
    def in_bonus(self) -> bool:
        return self.bonus_label is not None


@dataclass(frozen=True, slots=True)
class ReceiptSummary:
    """A receipt in the list: enough to know whether it is new."""

    id: str
    date_time: datetime
    total: float | None
    store: str | None


@dataclass(frozen=True, slots=True)
class ReceiptLine:
    description: str
    quantity: float
    amount: float
    # The line had a bonus or another discount
    discounted: bool


@dataclass(frozen=True, slots=True)
class Receipt:
    id: str
    date_time: datetime
    total: float
    store: str | None
    # Everything taken off, as a positive amount; the personal part (Bonus Box, personal offers) is in it too
    discount_total: float
    personal_discount: float
    lines: tuple[ReceiptLine, ...]
