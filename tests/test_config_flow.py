"""Adding the household, more accounts, logging in again, and the options."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest

from custom_components.albert_heijn.api import AhAuthError, AhConnectionError
from custom_components.albert_heijn.const import DOMAIN, SUBENTRY_ACCOUNT
from custom_components.albert_heijn.parsing import parse_member

from .conftest import account_subentry, load_fixture_json, make_entry

CODE_URL = "appie://login-exit?code=abc"
OPTIONS = {
    "read_receipts": True,
    "history": "6",
    "shopping_advice": False,
    "advice_categories": ["Bakkerij", "Zuivel, eieren"],
    "previously_bought": True,
    "personal_details": ["email", "address"],
}


def member(member_id: int, first: str) -> Any:
    raw = load_fixture_json("member.json")
    raw["member"]["id"] = member_id
    raw["member"]["name"]["first"] = first
    return parse_member(raw)


async def test_install(hass: HomeAssistant, mock_client: Any) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["step_id"] == "user"
    assert "login.ah.nl" in result["description_placeholders"]["login_url"]

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"login_code": CODE_URL})
    assert result["step_id"] == "person"
    mock_client.client_class.async_login.assert_awaited_once()
    assert mock_client.client_class.async_login.await_args.args[1] == "abc"

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"person": "person.sam"})
    assert result["step_id"] == "options"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], OPTIONS)
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.title == "Albert Heijn"
    assert entry.options == OPTIONS
    (subentry,) = entry.subentries.values()
    assert (subentry.title, subentry.unique_id, subentry.subentry_type) == ("Sam", "1001", SUBENTRY_ACCOUNT)
    assert subentry.data["person"] == "person.sam"
    assert subentry.data["refresh_token"] == "refresh-1"


@pytest.mark.parametrize(
    ("pasted", "side_effect", "error"),
    [
        ("appie://login-exit?state=1", None, "no_code"),
        (CODE_URL, AhAuthError("no"), "invalid_code"),
        (CODE_URL, AhConnectionError("down"), "cannot_connect"),
    ],
)
async def test_login_errors(
    hass: HomeAssistant, mock_client: Any, pasted: str, side_effect: Exception | None, error: str
) -> None:
    mock_client.client_class.async_login.side_effect = side_effect
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"login_code": pasted})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_install_with_a_refresh_token(hass: HomeAssistant, mock_client: Any) -> None:
    login = mock_client.client_class.async_login_with_refresh_token = AsyncMock(
        return_value=mock_client.client_class.async_login.return_value
    )
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"login_token": " token-1 "})
    assert result["step_id"] == "person"
    assert login.await_args.args[1] == "token-1"
    mock_client.client_class.async_login.assert_not_awaited()


@pytest.mark.parametrize(
    ("user_input", "error"),
    [({}, "no_login"), ({"login_code": "  "}, "no_login"), ({"login_code": "abc", "login_token": "t"}, "two_logins")],
)
async def test_one_login_is_needed(
    hass: HomeAssistant, mock_client: Any, user_input: dict[str, str], error: str
) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input)
    assert result["errors"] == {"base": error}


async def test_a_used_refresh_token(hass: HomeAssistant, mock_client: Any) -> None:
    mock_client.client_class.async_login_with_refresh_token = AsyncMock(side_effect=AhAuthError("used"))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"login_token": "old"})
    assert result["errors"] == {"base": "invalid_token"}


async def test_one_household(hass: HomeAssistant, mock_client: Any) -> None:
    make_entry().add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_add_an_account(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    mock_client.async_member.return_value = member(2002, "Kim")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ACCOUNT), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"login_code": "abc"})
    assert result["step_id"] == "person"
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    titles = sorted(subentry.title for subentry in entry.subentries.values())
    assert titles == ["Kim", "Sam"]


async def test_an_account_is_added_once(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ACCOUNT), context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"login_code": "abc"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_changes_the_person(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry([account_subentry(person="person.sam")])
    entry.add_to_hass(hass)
    (subentry_id,) = entry.subentries
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ACCOUNT), context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"person": "person.kim"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.subentries[subentry_id].data["person"] == "person.kim"


async def test_reconfigure_with_a_new_login_uses_it_right_away(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    (subentry_id,) = entry.subentries
    mock_client.client_class.async_login.return_value = type(mock_client.client_class.async_login.return_value)(
        "access-new", "refresh-new", 4_000_000_000.0
    )
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ACCOUNT), context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"login_code": "abc"})
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    # The household was set up again, with a client on the new login
    tokens = mock_client.client_class.call_args.args[1]
    assert tokens.refresh_token == "refresh-new"


async def test_reconfigure_with_another_account_fails(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    (subentry_id,) = entry.subentries
    mock_client.async_member.return_value = member(2002, "Kim")
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_ACCOUNT), context={"source": SOURCE_RECONFIGURE, "subentry_id": subentry_id}
    )
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"login_code": "abc"})
    assert result["errors"] == {"base": "wrong_account"}


async def test_reauth_gives_the_account_new_tokens(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry([account_subentry(), account_subentry("2002", "Kim")])
    entry.add_to_hass(hass)
    mock_client.async_member.return_value = member(2002, "Kim")
    mock_client.client_class.async_login.return_value = type(mock_client.client_class.async_login.return_value)(
        "access-new", "refresh-new", 4_000_000_000.0
    )
    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    assert result["description_placeholders"]["accounts"] == "Sam, Kim"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"login_code": "abc"})
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    tokens = {subentry.title: subentry.data["refresh_token"] for subentry in entry.subentries.values()}
    assert tokens == {"Sam": "refresh-1", "Kim": "refresh-new"}


async def test_reauth_with_an_account_not_in_the_household(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    mock_client.async_member.return_value = member(3003, "Lou")
    result = await entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"login_code": "abc"})
    assert result["reason"] == "wrong_account"


async def test_options(hass: HomeAssistant, mock_client: Any) -> None:
    entry = make_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(result["flow_id"], OPTIONS)
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == OPTIONS
    # Reloaded with the new options: no advice
    assert not entry.runtime_data.settings.shopping_advice
    assert hass.states.get("sensor.albert_heijn_huishouden_shopping_advice") is None
    assert entry.runtime_data.settings.personal_details == frozenset({"email", "address"})
