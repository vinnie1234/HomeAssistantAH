"""The integration loaded: sensors, the receipt history, the household, the services and diagnostics."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
import threading
from typing import Any
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import pytest

from custom_components.albert_heijn.api import AhAuthError, AhConnectionError, AhDataError, AhGraphQlError
from custom_components.albert_heijn.archive import ArchiveData, archive_to_dict
from custom_components.albert_heijn.categories import categorize
from custom_components.albert_heijn.const import DOMAIN, RECEIPT_DETAILS_PER_REFRESH
from custom_components.albert_heijn.coordinator import BACKFILL_INTERVAL, RECEIPTS_INTERVAL
from custom_components.albert_heijn.diagnostics import async_get_config_entry_diagnostics

from .conftest import TODAY, account_subentry, make_client, make_entry, product, receipt, summaries, weekly_receipts

HOUSEHOLD = "sensor.albert_heijn_huishouden"
SAM = "sensor.albert_heijn_sam"


async def setup(hass: HomeAssistant, entry: Any) -> Any:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def respond(hass: HomeAssistant, service: str, data: dict[str, Any]) -> Any:
    return await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)


@pytest.fixture(autouse=True)
async def _dutch_time(hass: HomeAssistant) -> None:
    """The store's opening hours are Dutch times."""
    await hass.config.async_set_time_zone("Europe/Amsterdam")


def every_three_days(days: int, prefix: str = "h") -> list[Any]:
    return [
        receipt(f"{prefix}{n}", TODAY - timedelta(days=n), [("AH HALFVOLLE MELK", 1.19, n % 2 == 0)], "Winkel A")
        for n in range(1, days, 3)
    ]


async def test_sensors(hass: HomeAssistant, mock_client: Any) -> None:
    await setup(hass, make_entry([account_subentry(person="person.sam")]))

    assert hass.states.get(f"{SAM}_account").state == "Sam Tester"
    account_attrs = hass.states.get(f"{SAM}_account").attributes
    assert account_attrs["person"] == "person.sam"
    for secret_attr in ("email", "phone", "address", "date_of_birth"):
        assert secret_attr not in account_attrs
    assert hass.states.get(f"{SAM}_bonus_card").state == "2620000000001"
    assert hass.states.get(f"{SAM}_unread_messages").state == "2"
    assert hass.states.get(f"{SAM}_koopzegels").state == "530"
    assert hass.states.get(f"{SAM}_favourite_store").state == "Winkelweg 5, 1000AB Testdorp"
    assert hass.states.get(f"{SAM}_bonus_box_activated").state == "1"
    assert hass.states.get("binary_sensor.albert_heijn_sam_ah_premium").state == "on"
    assert hass.states.get("binary_sensor.albert_heijn_sam_favourite_store_open").state == "on"

    # The personal offer is in the Bonus Box, not in the household's bonus
    assert hass.states.get(f"{HOUSEHOLD}_bonus_week").state == "52"
    assert hass.states.get(f"{HOUSEHOLD}_bonus_offers").state == "2"

    assert hass.states.get(f"{HOUSEHOLD}_receipts").state == "6"
    assert float(hass.states.get(f"{HOUSEHOLD}_saved_in_total").state) == 1.5
    advice = hass.states.get(f"{HOUSEHOLD}_shopping_advice")
    items = {item["product"]: item for item in advice.attributes["items"]}
    assert items["AH SCHARREL EIEREN M"]["reason"] == "due"
    # The eggs are bought before and in the bonus: the advice has their picture and bonus
    assert items["AH SCHARREL EIEREN M"]["image"] == "https://example.com/eggs-medium.png"
    assert items["AH Halfvolle melk"]["reason"] == "bonus_box"

    in_bonus = hass.states.get(f"{SAM}_bought_before_in_the_bonus")
    assert in_bonus.state == "1"
    assert in_bonus.attributes["products"][0]["image"] == "https://example.com/eggs-medium.png"

    last = hass.states.get(f"{SAM}_last_receipt")
    assert last.attributes["lines"][0]["category"] == "Zuivel, eieren"


async def test_the_history_is_read_in_batches(hass: HomeAssistant, mock_client: Any) -> None:
    receipts = every_three_days(800)
    client = make_client(receipts=receipts)
    mock_client.client_class.return_value = client
    entry = await setup(hass, make_entry(options={"history": "12"}))
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts

    within_a_year = [r for r in receipts if r.date_time.date() >= TODAY.replace(year=TODAY.year - 1)]
    assert len(coordinator.archived.receipts) == RECEIPT_DETAILS_PER_REFRESH
    assert len(coordinator.archived.pending) == len(within_a_year) - RECEIPT_DETAILS_PER_REFRESH
    assert coordinator.update_interval == BACKFILL_INTERVAL
    # It stopped at the page that went past a year ago
    offsets = [call.args[0] for call in client.async_receipts.await_args_list]
    assert offsets == [0, 50, 100]

    while coordinator.archived.pending:
        await coordinator.async_refresh()
    assert {r.id for r in coordinator.archived.receipts} == {r.id for r in within_a_year}
    assert coordinator.update_interval == RECEIPTS_INTERVAL

    # Afterwards only the first page is asked
    client.async_receipts.reset_mock()
    await coordinator.async_refresh()
    assert [call.args[0] for call in client.async_receipts.await_args_list] == [0]


async def test_without_history_only_new_receipts(hass: HomeAssistant, mock_client: Any) -> None:
    entry = await setup(hass, make_entry(options={"history": "none"}))
    assert hass.states.get(f"{HOUSEHOLD}_receipts").state == "0"
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts

    new = receipt("today", TODAY, [("AH SCHARREL EIEREN", 3.49, False)])
    mock_client.async_receipts.side_effect = None
    mock_client.async_receipts.return_value = summaries([new, *weekly_receipts()])
    mock_client.async_receipt.side_effect = lambda receipt_id: new
    await coordinator.async_refresh()
    assert [r.id for r in coordinator.archived.receipts] == ["today"]


async def test_a_receipt_that_cannot_be_read_is_skipped(hass: HomeAssistant, mock_client: Any) -> None:
    receipts = weekly_receipts()
    by_id = {r.id: r for r in receipts}

    def _read(receipt_id: str) -> Any:
        if receipt_id == "r3":
            raise AhDataError("odd receipt")
        return by_id[receipt_id]

    mock_client.async_receipt.side_effect = _read
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    assert len(coordinator.archived.receipts) == 5
    assert coordinator.archived.pending == ()
    assert coordinator.archived.unreadable == {"r3"}

    # The next refresh finds it on the list again, but does not ask it again
    mock_client.async_receipt.reset_mock()
    await coordinator.async_refresh()
    mock_client.async_receipt.assert_not_awaited()
    assert coordinator.archived.pending == ()


async def test_a_refused_receipt_query_keeps_the_receipts_queued(hass: HomeAssistant, mock_client: Any) -> None:
    mock_client.async_receipt.side_effect = AhGraphQlError("must have a selection of subfields")
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    assert coordinator.archived.receipts == ()
    assert len(coordinator.archived.pending) == len(weekly_receipts())


async def test_an_older_list_version_goes_through_the_whole_list_again(
    hass: HomeAssistant, mock_client: Any, hass_storage
) -> None:
    receipts = weekly_receipts()
    # Read with an older version, which skipped the receipts it could not read
    hass_storage["albert_heijn_receipts_1001"] = {
        "version": 1,
        "key": "albert_heijn_receipts_1001",
        "data": archive_to_dict(
            ArchiveData(receipts=(receipts[0],), started=datetime(2026, 1, 1).astimezone(), history_done="12")
        ),
    }
    mock_client.async_receipt.reset_mock()
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    assert {r.id for r in coordinator.archived.receipts} == {r.id for r in receipts}
    # The one read before is read again too: an older version may have read it the wrong way
    assert receipts[0].id in [call.args[0] for call in mock_client.async_receipt.await_args_list]


async def test_receipt_lines_that_match_nothing_are_looked_up_once(hass: HomeAssistant, mock_client: Any) -> None:
    lines = [("WALDK HALF", 1.39, False), ("MAALTIJD", 6.49, False)]
    receipts = [receipt(f"w{n}", TODAY - timedelta(days=n), lines) for n in (1, 8, 15)]
    by_id = {r.id: r for r in receipts}
    mock_client.async_receipts.side_effect = None
    mock_client.async_receipts.return_value = summaries(receipts)
    mock_client.async_receipt.side_effect = lambda receipt_id: by_id[receipt_id]
    bread = replace(product(50, "AH Extra lang lekker waldkorn volkoren half", "Bakkerij/Brood"), price_now=1.39)
    cheese = replace(product(51, "De Zaanse Hoeve Mild 45+ geraspt", "Kaas/Geraspt"), price_now=2.19)

    async def _search(text: str, previously_bought: bool) -> tuple:
        return (bread,) if text == "WALDK HALF" else (cheese,)

    mock_client.async_search_products.side_effect = _search
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    assert coordinator.archived.searched == {"half waldk": bread, "maaltijd": None}
    assert coordinator.data.index.overrides == {}
    assert categorize("WALDK HALF", coordinator.data.index) == "Bakkerij"

    mock_client.async_search_products.reset_mock()
    await coordinator.async_refresh()
    mock_client.async_search_products.assert_not_awaited()


async def test_a_failing_product_search_keeps_the_receipts_read(
    hass: HomeAssistant, mock_client: Any, hass_storage
) -> None:
    mock_client.async_search_products.side_effect = AhConnectionError("timeout")
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    assert len(coordinator.archived.receipts) == len(weekly_receipts())
    assert len(hass_storage["albert_heijn_receipts_1001"]["data"]["receipts"]) == len(weekly_receipts())
    assert coordinator.update_interval == RECEIPTS_INTERVAL


async def test_a_connection_error_keeps_what_was_read(hass: HomeAssistant, mock_client: Any) -> None:
    receipts = weekly_receipts()
    by_id = {r.id: r for r in receipts}
    calls = []

    def _read(receipt_id: str) -> Any:
        calls.append(receipt_id)
        if len(calls) == 3:
            raise AhConnectionError("down")
        return by_id[receipt_id]

    mock_client.async_receipt.side_effect = _read
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    assert (len(coordinator.archived.receipts), len(coordinator.archived.pending)) == (2, 4)
    assert coordinator.last_update_success


async def test_the_household_counts_a_shared_receipt_once(hass: HomeAssistant, mock_client: Any) -> None:
    shared = weekly_receipts()
    sam = make_client(receipts=shared)
    kim = make_client(receipts=[*shared, *weekly_receipts(prefix="kim", weeks=3)])
    mock_client.client_class.side_effect = [sam, kim]
    await setup(hass, make_entry([account_subentry(), account_subentry("2002", "Kim")]))

    assert hass.states.get(f"{SAM}_receipts").state == "6"
    assert hass.states.get("sensor.albert_heijn_kim_receipts").state == "9"
    assert hass.states.get(f"{HOUSEHOLD}_receipts").state == "9"
    # Both accounts activated the same Bonus Box offer: it is advised once
    advice = hass.states.get(f"{HOUSEHOLD}_shopping_advice").attributes["items"]
    assert [item["product"] for item in advice].count("AH Halfvolle melk") == 1
    # The bonus is read once, with the first account
    assert sam.async_promotions.await_count == 1
    assert kim.async_promotions.await_count == 0


async def test_parts_turned_off(hass: HomeAssistant, mock_client: Any) -> None:
    options = {"read_receipts": False, "previously_bought": False, "shopping_advice": False}
    entry = await setup(hass, make_entry(options=options))
    assert entry.runtime_data.household is None
    assert hass.states.get(f"{HOUSEHOLD}_receipts") is None
    assert hass.states.get(f"{SAM}_bought_before_in_the_bonus") is None
    assert hass.states.get(f"{SAM}_account") is not None
    mock_client.async_receipts.assert_not_awaited()
    mock_client.async_previously_bought.assert_not_awaited()
    with pytest.raises(ServiceValidationError, match="receipts"):
        await respond(hass, "get_receipts", {})


async def test_a_rejected_login_starts_reauth(hass: HomeAssistant, mock_client: Any) -> None:
    mock_client.async_member.side_effect = AhAuthError("expired")
    entry = await setup(hass, make_entry())
    assert entry.state is ConfigEntryState.LOADED
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_bonus_failing_on_one_account_uses_the_next(hass: HomeAssistant, mock_client: Any) -> None:
    broken, working = make_client(), make_client()
    broken.async_bonus_period.side_effect = AhConnectionError("down")
    mock_client.client_class.side_effect = [broken, working]
    await setup(hass, make_entry([account_subentry(), account_subentry("2002", "Kim")]))
    assert hass.states.get(f"{HOUSEHOLD}_bonus_week").state == "52"


async def test_services(hass: HomeAssistant, mock_client: Any) -> None:
    await setup(hass, make_entry([account_subentry(person="person.sam")]))

    listed = await respond(hass, "get_receipts", {"since": str(TODAY - timedelta(weeks=3))})
    assert listed["count"] == 3
    assert [item["id"] for item in listed["receipts"]] == ["r1", "r2", "r3"]

    one = await respond(hass, "get_receipt", {"receipt_id": "r2"})
    assert [line["product"] for line in one["lines"]] == ["AH SCHARREL EIEREN M", "COCA-COLA ZERO 1,5L"]
    assert one["lines"][0]["product_id"] == 1

    bought = await respond(hass, "get_previously_bought", {"person": "person.sam", "in_bonus": True})
    assert [item["title"] for item in bought["products"]] == ["AH Scharrel eieren M"]

    details = await respond(hass, "get_product", {"product_id": 1})
    assert details["product"]["title"] == "AH Scharrel eieren M"

    with pytest.raises(ServiceValidationError):
        await respond(hass, "get_receipt", {"receipt_id": "nope"})
    with pytest.raises(ServiceValidationError):
        await respond(hass, "get_receipts", {"person": "person.nobody"})
    mock_client.async_product.side_effect = AhConnectionError("down")
    with pytest.raises(HomeAssistantError):
        await respond(hass, "get_product", {"product_id": 1})


async def test_set_category(hass: HomeAssistant, mock_client: Any) -> None:
    await setup(hass, make_entry())
    await hass.services.async_call(
        DOMAIN, "set_category", {"product": "Coca-Cola Zero", "category": "Feest"}, blocking=True
    )
    await hass.async_block_till_done()
    one = await respond(hass, "get_receipt", {"receipt_id": "r2"})
    assert one["lines"][1]["category"] == "Feest"


async def test_a_category_set_during_a_refresh_stays(hass: HomeAssistant, mock_client: Any) -> None:
    entry = await setup(hass, make_entry())
    coordinator = entry.runtime_data.accounts[next(iter(entry.subentries))].receipts
    listed = asyncio.Event()
    release = asyncio.Event()
    pages = mock_client.async_receipts.return_value

    async def _slow_list(offset: int) -> Any:
        listed.set()
        await release.wait()
        return pages

    mock_client.async_receipts.side_effect = _slow_list
    refresh = hass.async_create_task(coordinator.async_refresh())
    await listed.wait()
    await coordinator.async_set_category("coca cola zero", "Feest")
    release.set()
    await refresh
    assert coordinator.archived.overrides == {"coca cola zero": "Feest"}


async def test_removing_an_account_removes_its_archive(hass: HomeAssistant, mock_client: Any, hass_storage) -> None:
    entry = await setup(hass, make_entry([account_subentry(), account_subentry("2002", "Kim")]))
    await hass.async_block_till_done()
    assert "albert_heijn_receipts_2002" in hass_storage
    kim = next(s for s in entry.subentries.values() if s.title == "Kim")
    hass.config_entries.async_remove_subentry(entry, kim.subentry_id)
    await hass.async_block_till_done()
    assert "albert_heijn_receipts_2002" not in hass_storage
    assert "albert_heijn_receipts_1001" in hass_storage


async def test_diagnostics_have_no_personal_data(hass: HomeAssistant, mock_client: Any) -> None:
    entry = await setup(hass, make_entry([account_subentry(person="person.sam")]))
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diagnostics)
    for secret in ("access-1", "refresh-1", "1001", "Sam", "sam@example.com", "2620000000001"):
        assert secret not in text
    assert diagnostics["household"]["receipts"] == 6
    assert diagnostics["accounts"][0]["products"]["count"] == 2


async def test_search_matches_and_link_product(hass: HomeAssistant, mock_client: Any) -> None:
    small = replace(product(20, "AH Witte bollen 6st", "Bakkerij/Brood"), price_now=1.59)
    large = replace(product(21, "AH Witte bollen 10st", "Bakkerij/Brood"), price_now=1.99)
    spek = replace(product(221032, "Meester & Zn. Spekreepjes 300g", "Vlees"), price_now=3.49)
    mock_client.async_previously_bought.return_value = (small, large)
    mock_client.async_search_products.return_value = (spek,)
    mock_client.async_product.return_value = {
        "id": 221032,
        "title": "Meester & Zn. Spekreepjes 300g",
        "brand": "Meester & Zn.",
        "category": "Vlees",
    }
    receipts = [receipt("w1", TODAY - timedelta(days=1), [("WITTE BOLLEN", 1.99, False), ("SPEKREEPJES", 3.49, False)])]
    mock_client.async_receipts.side_effect = None
    mock_client.async_receipts.return_value = summaries(receipts)
    mock_client.async_receipt.side_effect = lambda receipt_id: receipts[0]

    await setup(hass, make_entry())

    matches = await respond(hass, "get_product_matches", {})
    by_name = {item["product"]: item for item in matches["products"]}
    assert [option["id"] for option in by_name["WITTE BOLLEN"]["options"]] == [21, 20]

    search = await respond(hass, "search_products", {"query": "WITTE BOLLEN"})
    assert [item["id"] for item in search["matches"]] == [20, 21]
    assert [item["id"] for item in search["products"]] == [221032]

    await hass.services.async_call(DOMAIN, "set_product", {"product": "WITTE BOLLEN", "product_id": 20}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "set_product", {"product": "SPEKREEPJES", "product_id": 221032}, blocking=True
    )
    await hass.async_block_till_done()

    one = await respond(hass, "get_receipt", {"receipt_id": "w1"})
    assert [line["product_id"] for line in one["lines"]] == [20, 221032]
    assert (await respond(hass, "get_product_matches", {}))["count"] == 0

    # Clearing the override restores automatic matching
    await hass.services.async_call(DOMAIN, "set_product", {"product": "WITTE BOLLEN"}, blocking=True)
    await hass.async_block_till_done()
    one = await respond(hass, "get_receipt", {"receipt_id": "w1"})
    assert one["lines"][0]["product_id"] == 21


async def test_product_matching_runs_off_the_event_loop(hass: HomeAssistant, mock_client: Any) -> None:
    from custom_components.albert_heijn import categories

    threads: dict[str, list[bool]] = {"unknown": [], "matches": []}
    orig_unknown = categories.unknown_lines
    orig_candidates = categories.find_product_candidates

    def _track_unknown(*args: Any, **kwargs: Any) -> Any:
        threads["unknown"].append(threading.current_thread() is threading.main_thread())
        return orig_unknown(*args, **kwargs)

    def _track_candidates(*args: Any, **kwargs: Any) -> Any:
        threads["matches"].append(threading.current_thread() is threading.main_thread())
        return orig_candidates(*args, **kwargs)

    with (
        patch("custom_components.albert_heijn.coordinator.unknown_lines", side_effect=_track_unknown),
        patch("custom_components.albert_heijn.services.find_product_candidates", side_effect=_track_candidates),
    ):
        await setup(hass, make_entry())
        await respond(hass, "get_product_matches", {})
        await respond(hass, "search_products", {"query": "eieren"})

    assert threads["unknown"] and all(not on_main for on_main in threads["unknown"])
    assert threads["matches"] and all(not on_main for on_main in threads["matches"])


async def test_selected_personal_details_appear_on_account_sensor(hass: HomeAssistant, mock_client: Any) -> None:
    await setup(hass, make_entry(options={"personal_details": ["phone", "address"]}))
    attrs = hass.states.get(f"{SAM}_account").attributes
    assert attrs["phone"] == "0600000000"
    assert attrs["address"] == "Teststraat 1, 1000AA Testdorp"
    assert "email" not in attrs
    assert "date_of_birth" not in attrs
