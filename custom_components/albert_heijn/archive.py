"""The receipt archive of one account, kept in Home Assistant's storage so receipts are read from the API only once.

Every receipt stays: the archive is the user's own receipt history. Older receipts (the history chosen when the
account was added) are queued and read a batch per refresh.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import STORE_KEY_PREFIX, STORE_VERSION
from .models import Product, Receipt, ReceiptLine, ReceiptSummary


@dataclass(frozen=True, slots=True)
class ArchiveData:
    # Newest first
    receipts: tuple[Receipt, ...] = ()
    # Receipts in the list that are still to be read in full, newest first
    pending: tuple[ReceiptSummary, ...] = ()
    # When the account was added: without history, receipts from then on are read
    started: datetime | None = None
    # The history choice and list version ("12/v3") of which the whole receipt list was gone through
    history_done: str | None = None
    # Categories the user set, by product key
    overrides: dict[str, str] = field(default_factory=dict)
    # Products the user linked manually, by product key
    product_overrides: dict[str, Product] = field(default_factory=dict)
    # Receipt lines looked up in AH's search, by product key: the product found, or None when none fitted
    searched: dict[str, Product | None] = field(default_factory=dict)
    # Receipts AH sends that do not read as expected: not asked again until a new list version
    unreadable: frozenset[str] = frozenset()

    @property
    def found_products(self) -> tuple[Product, ...]:
        return tuple(product for product in self.searched.values() if product is not None)

    @property
    def receipt_ids(self) -> frozenset[str]:
        return frozenset(receipt.id for receipt in self.receipts)

    @property
    def known_ids(self) -> frozenset[str]:
        """Receipts read, queued or unreadable."""
        return self.receipt_ids | {summary.id for summary in self.pending} | self.unreadable


def receipt_to_dict(receipt: Receipt) -> dict[str, Any]:
    return {
        "id": receipt.id,
        "date_time": receipt.date_time.isoformat(),
        "total": receipt.total,
        "store": receipt.store,
        "discount_total": receipt.discount_total,
        "personal_discount": receipt.personal_discount,
        "lines": [[line.description, line.quantity, line.amount, line.discounted] for line in receipt.lines],
    }


def receipt_from_dict(raw: dict[str, Any]) -> Receipt:
    return Receipt(
        id=raw["id"],
        date_time=datetime.fromisoformat(raw["date_time"]),
        total=float(raw["total"]),
        store=raw.get("store"),
        discount_total=float(raw.get("discount_total") or 0),
        personal_discount=float(raw.get("personal_discount") or 0),
        lines=tuple(
            ReceiptLine(description=line[0], quantity=float(line[1]), amount=float(line[2]), discounted=bool(line[3]))
            for line in raw.get("lines") or ()
        ),
    )


def _summary_to_dict(summary: ReceiptSummary) -> dict[str, Any]:
    return {
        "id": summary.id,
        "date_time": summary.date_time.isoformat(),
        "total": summary.total,
        "store": summary.store,
    }


def _summary_from_dict(raw: dict[str, Any]) -> ReceiptSummary:
    total = raw.get("total")
    return ReceiptSummary(
        id=raw["id"],
        date_time=datetime.fromisoformat(raw["date_time"]),
        total=float(total) if total is not None else None,
        store=raw.get("store"),
    )


def archive_to_dict(data: ArchiveData) -> dict[str, Any]:
    return {
        "receipts": [receipt_to_dict(receipt) for receipt in data.receipts],
        "pending": [_summary_to_dict(summary) for summary in data.pending],
        "started": data.started.isoformat() if data.started else None,
        "history_done": data.history_done,
        "overrides": data.overrides,
        "product_overrides": {key: _product_to_dict(product) for key, product in data.product_overrides.items()},
        "searched": {key: _product_to_dict(product) if product else None for key, product in data.searched.items()},
        "unreadable": sorted(data.unreadable),
    }


def archive_from_dict(raw: dict[str, Any]) -> ArchiveData:
    started = raw.get("started")
    return ArchiveData(
        receipts=tuple(receipt_from_dict(item) for item in raw.get("receipts") or ()),
        pending=tuple(_summary_from_dict(item) for item in raw.get("pending") or ()),
        started=datetime.fromisoformat(started) if started else None,
        history_done=raw.get("history_done"),
        overrides=dict(raw.get("overrides") or {}),
        product_overrides={key: _product_from_dict(item) for key, item in (raw.get("product_overrides") or {}).items()},
        searched={key: _product_from_dict(item) if item else None for key, item in (raw.get("searched") or {}).items()},
        unreadable=frozenset(raw.get("unreadable") or ()),
    )


def _product_to_dict(product: Product) -> dict[str, Any]:
    """A product found by searching. Its bonus is left out: that changes every week."""
    return {
        "id": product.id,
        "title": product.title,
        "brand": product.brand,
        "category": product.category,
        "unit_size": product.unit_size,
        "image_url": product.image_url,
        "price_now": product.price_now,
        "price_was": product.price_was,
    }


def _product_from_dict(raw: dict[str, Any]) -> Product:
    return Product(
        id=int(raw["id"]),
        title=raw["title"],
        brand=raw.get("brand"),
        category=raw.get("category"),
        unit_size=raw.get("unit_size"),
        image_url=raw.get("image_url"),
        price_now=raw.get("price_now"),
        price_was=raw.get("price_was"),
        bonus_label=None,
        bonus_until=None,
    )


def _newest_first[T: (Receipt, ReceiptSummary)](items: dict[str, T]) -> tuple[T, ...]:
    return tuple(sorted(items.values(), key=lambda item: item.date_time, reverse=True))


def with_pending(data: ArchiveData, found: list[ReceiptSummary]) -> ArchiveData:
    """The archive with receipts of the list queued, unless they are read or queued already."""
    known = data.known_ids
    queued = {summary.id: summary for summary in data.pending}
    queued.update((summary.id, summary) for summary in found if summary.id not in known)
    return replace(data, pending=_newest_first(queued))


def with_all_queued(data: ArchiveData, found: list[ReceiptSummary]) -> ArchiveData:
    """The archive with every receipt of the list queued to be read again, the unreadable ones too.

    What was read stays until it is.
    """
    queued = {summary.id: summary for summary in (*data.pending, *found)}
    return replace(data, pending=_newest_first(queued), unreadable=frozenset())


def with_unreadable(data: ArchiveData, ids: set[str]) -> ArchiveData:
    """The archive with receipts that could not be read out of the queue, remembered so the list does not queue them."""
    if not ids:
        return data
    return replace(
        data,
        pending=tuple(summary for summary in data.pending if summary.id not in ids),
        unreadable=data.unreadable | ids,
    )


def with_receipts(data: ArchiveData, new: list[Receipt]) -> ArchiveData:
    """The archive with receipts read in full: they leave the queue."""
    by_id = {receipt.id: receipt for receipt in (*data.receipts, *new)}
    read = {receipt.id for receipt in new}
    return replace(
        data,
        receipts=_newest_first(by_id),
        pending=tuple(summary for summary in data.pending if summary.id not in read),
    )


def merge_archives(archives: list[ArchiveData]) -> ArchiveData:
    """The archives of a household as one. A receipt in two accounts (a shared bonus card) counts once."""
    by_id = {receipt.id: receipt for data in archives for receipt in data.receipts}
    pending = {summary.id: summary for data in archives for summary in data.pending if summary.id not in by_id}
    overrides = {key: category for data in archives for key, category in data.overrides.items()}
    product_overrides = {key: product for data in archives for key, product in data.product_overrides.items()}
    searched = {key: product for data in archives for key, product in data.searched.items() if product is not None}
    return ArchiveData(
        receipts=_newest_first(by_id),
        pending=_newest_first(pending),
        overrides=overrides,
        product_overrides=product_overrides,
        searched=searched,
    )


class ReceiptArchive:
    """Loading and saving the archive of one account. The key is the member id: it outlives a new login."""

    def __init__(self, hass: HomeAssistant, member_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(hass, STORE_VERSION, f"{STORE_KEY_PREFIX}_{member_id}")

    async def async_load(self) -> ArchiveData:
        raw = await self._store.async_load()
        return archive_from_dict(raw) if raw else ArchiveData()

    async def async_save(self, data: ArchiveData) -> None:
        await self._store.async_save(archive_to_dict(data))

    async def async_remove(self) -> None:
        await self._store.async_remove()
