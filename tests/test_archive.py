"""The receipt archive: everything is kept, receipts are queued and read once."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from custom_components.albert_heijn.archive import (
    ArchiveData,
    ReceiptArchive,
    archive_from_dict,
    archive_to_dict,
    merge_archives,
    with_all_queued,
    with_pending,
    with_receipts,
    with_unreadable,
)

from .conftest import product, summaries, weekly_receipts


def test_archive_round_trip() -> None:
    receipts = weekly_receipts()
    data = ArchiveData(
        receipts=tuple(receipts[3:]),
        pending=summaries(receipts[:3]),
        started=datetime(2026, 1, 1, 10, 0).astimezone(),
        history_done="12",
        overrides={"eieren scharrel": "Ontbijt"},
        product_overrides={"spekreepjes": product(221032, "Meester & Zn. Spekreepjes 300g", "Vlees")},
        searched={"half waldk": product(10, "AH Waldkorn volkoren half", "Bakkerij/Brood"), "maaltijd": None},
        unreadable=frozenset({"odd"}),
    )
    assert archive_from_dict(archive_to_dict(data)) == data


def test_queued_receipts_are_read_and_leave_the_queue() -> None:
    receipts = weekly_receipts()
    queued = with_pending(ArchiveData(), list(summaries(receipts)))
    assert len(queued.pending) == 6
    assert with_pending(queued, list(summaries(receipts))) == queued

    read = with_receipts(queued, receipts[:2])
    assert {r.id for r in read.receipts} == {receipts[0].id, receipts[1].id}
    assert len(read.pending) == 4
    # A receipt read already is not queued again
    assert with_pending(read, list(summaries(receipts[:2]))) == read


def test_an_unreadable_receipt_is_not_queued_until_a_new_list_version() -> None:
    receipts = weekly_receipts()
    queued = with_pending(ArchiveData(), list(summaries(receipts)))
    skipped = with_unreadable(queued, {receipts[0].id})
    assert receipts[0].id not in {summary.id for summary in skipped.pending}
    assert with_pending(skipped, list(summaries(receipts))) == skipped

    again = with_all_queued(skipped, list(summaries(receipts)))
    assert again.unreadable == frozenset()
    assert receipts[0].id in {summary.id for summary in again.pending}


def test_old_receipts_are_kept() -> None:
    old = replace(weekly_receipts()[0], date_time=datetime(2015, 1, 1, 12, 0).astimezone())
    assert with_receipts(ArchiveData(), [old]).receipts == (old,)


def test_a_receipt_of_two_accounts_counts_once() -> None:
    shared = weekly_receipts()
    first = ArchiveData(receipts=tuple(shared), overrides={"a": "A"}, product_overrides={"a": product(1, "A")})
    second = ArchiveData(receipts=tuple(shared[:3]) + tuple(weekly_receipts(prefix="other")), overrides={"b": "B"})
    merged = merge_archives([first, second])
    assert len(merged.receipts) == 12
    assert merged.overrides == {"a": "A", "b": "B"}
    assert list(merged.product_overrides) == ["a"]
    assert [r.date_time for r in merged.receipts] == sorted((r.date_time for r in merged.receipts), reverse=True)


async def test_store_round_trip(hass) -> None:
    archive = ReceiptArchive(hass, "1001")
    assert await archive.async_load() == ArchiveData()
    data = ArchiveData(receipts=tuple(weekly_receipts()))
    await archive.async_save(data)
    assert await ReceiptArchive(hass, "1001").async_load() == data
    await archive.async_remove()
    assert await ReceiptArchive(hass, "1001").async_load() == ArchiveData()
