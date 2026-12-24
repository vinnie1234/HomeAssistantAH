"""The AH client: tokens, refreshing them, and how errors come out."""

from __future__ import annotations

import time
from typing import Any

from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.albert_heijn.api import AhAuthError, AhClient, AhConnectionError, AhDataError, AhGraphQlError
from custom_components.albert_heijn.const import GRAPHQL_URL, REFRESH_URL, TOKEN_URL
from custom_components.albert_heijn.models import AhTokens

from .conftest import load_fixture_json

NEW_TOKENS = {"access_token": "access-2", "refresh_token": "refresh-2", "expires_in": 3600}


def client_for(aioclient_mock: AiohttpClientMocker, hass: Any, tokens: AhTokens, kept: list[AhTokens]) -> AhClient:
    return AhClient(async_get_clientsession(hass), tokens, kept.append)


def valid_tokens() -> AhTokens:
    return AhTokens("access-1", "refresh-1", time.time() + 3600)


async def test_login(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(TOKEN_URL, json=load_fixture_json("token.json"))
    tokens = await AhClient.async_login(async_get_clientsession(hass), "code-1")
    assert (tokens.access_token, tokens.refresh_token) == ("access-1", "refresh-1")
    assert tokens.expires_at > time.time() + 3000
    assert aioclient_mock.mock_calls[0][2] == {"clientId": "appie", "code": "code-1"}


async def test_login_with_a_bad_code(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(TOKEN_URL, status=400)
    with pytest.raises(AhAuthError):
        await AhClient.async_login(async_get_clientsession(hass), "bad")


async def test_query_sends_the_token_and_the_app_headers(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(GRAPHQL_URL, json={"data": load_fixture_json("member.json")})
    member = await client_for(aioclient_mock, hass, valid_tokens(), []).async_member()
    assert member.id == "1001"
    headers = aioclient_mock.mock_calls[0][3]
    assert headers["Authorization"] == "Bearer access-1"
    assert headers["x-client-name"] == "appie-android"


async def test_an_expiring_token_is_refreshed_first_and_kept(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(REFRESH_URL, json=NEW_TOKENS)
    aioclient_mock.post(GRAPHQL_URL, json={"data": load_fixture_json("member.json")})
    kept: list[AhTokens] = []
    await client_for(aioclient_mock, hass, AhTokens("access-1", "refresh-1", time.time() + 10), kept).async_member()
    assert [tokens.refresh_token for tokens in kept] == ["refresh-2"]
    assert aioclient_mock.mock_calls[0][2] == {"clientId": "appie", "refreshToken": "refresh-1"}
    assert aioclient_mock.mock_calls[1][3]["Authorization"] == "Bearer access-2"


async def test_a_rejected_refresh_is_a_login_failure(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(REFRESH_URL, status=400)
    with pytest.raises(AhAuthError):
        await client_for(aioclient_mock, hass, AhTokens("a", "r", 0), []).async_member()


async def test_graphql_unauthenticated_refreshes_once(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(REFRESH_URL, json=NEW_TOKENS)
    aioclient_mock.post(GRAPHQL_URL, json={"errors": [{"message": "no", "extensions": {"code": "UNAUTHENTICATED"}}]})
    with pytest.raises(AhAuthError):
        await client_for(aioclient_mock, hass, valid_tokens(), []).async_member()
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [GRAPHQL_URL, REFRESH_URL, GRAPHQL_URL]


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"status": 500}, AhConnectionError),
        ({"status": 404}, AhDataError),
        ({"status": 400, "json": {"errors": [{"message": "must have a selection of subfields"}]}}, AhGraphQlError),
        ({"json": {"data": None, "errors": [{"message": "Cannot query field"}]}}, AhGraphQlError),
        ({"json": {"data": {"member": {"name": {}}}}}, AhDataError),
        ({"status": 429}, AhConnectionError),
        ({"status": 408}, AhConnectionError),
        ({"text": "<html>maintenance</html>"}, AhConnectionError),
        ({"exc": TimeoutError()}, AhConnectionError),
    ],
)
async def test_errors(hass, aioclient_mock: AiohttpClientMocker, kwargs: dict[str, Any], error: type) -> None:
    aioclient_mock.post(GRAPHQL_URL, **kwargs)
    with pytest.raises(error):
        await client_for(aioclient_mock, hass, valid_tokens(), []).async_member()


async def test_partial_data_is_used(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(
        GRAPHQL_URL, json={"data": load_fixture_json("member.json"), "errors": [{"message": "cards unavailable"}]}
    )
    assert (await client_for(aioclient_mock, hass, valid_tokens(), []).async_member()).id == "1001"


async def test_receipt_pages_ask_for_an_offset(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(GRAPHQL_URL, json={"data": load_fixture_json("receipts_page.json")})
    page = await client_for(aioclient_mock, hass, valid_tokens(), []).async_receipts(50)
    assert len(page) == 2
    assert aioclient_mock.mock_calls[0][2]["variables"] == {"pagination": {"offset": 50, "limit": 50}}


async def test_product_details(hass, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.post(GRAPHQL_URL, json={"data": {"product": {"__typename": "Product", "id": 7, "title": "X"}}})
    details = await client_for(aioclient_mock, hass, valid_tokens(), []).async_product(7)
    assert details == {"id": 7, "title": "X"}
    assert aioclient_mock.mock_calls[0][2]["variables"] == {"productId": 7, "virtualBundleProductsEnabled": False}
