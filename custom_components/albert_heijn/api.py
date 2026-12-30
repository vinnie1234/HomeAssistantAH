"""Client of the API of the AH app: tokens, and the GraphQL queries of one account. Knows nothing of Home Assistant."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date
import logging
import time
from typing import Any

import aiohttp

from . import queries
from .auth import needs_refresh, tokens_from_response
from .const import (
    API_TIMEOUT_SECONDS,
    CLIENT_HEADERS,
    CLIENT_ID,
    FILTER_BONUS_BOX,
    GRAPHQL_URL,
    MESSAGES_LIMIT,
    PREVIOUSLY_BOUGHT_SIZE,
    PRODUCT_SEARCH_SIZE,
    RECEIPTS_PAGE_SIZE,
    REFRESH_URL,
    STAMP_TRANSACTIONS_LIMIT,
    TOKEN_REFRESH_MARGIN_SECONDS,
    TOKEN_URL,
)
from .models import (
    AhTokens,
    BonusBox,
    BonusPeriod,
    Member,
    MessageCenter,
    Product,
    Promotion,
    Receipt,
    ReceiptSummary,
    StampBalance,
    Store,
)
from .parsing import (
    parse_bonus_box,
    parse_bonus_period,
    parse_member,
    parse_message_center,
    parse_previously_bought,
    parse_product_details,
    parse_promotions,
    parse_receipt,
    parse_receipt_page,
    parse_stamps,
    parse_store,
)

_LOGGER = logging.getLogger(__name__)

# The web shop asks for this many previously bought products at most


class AhError(Exception):
    """Something went wrong talking to the AH API."""


class AhAuthError(AhError):
    """The login is no longer valid: the user has to log in again."""


class AhConnectionError(AhError):
    """The API could not be reached, timed out, or had an error of its own."""


class AhDataError(AhError):
    """The API answered with something that is not the expected shape."""


class AhGraphQlError(AhDataError):
    """The API answered a query with errors and no data."""


TokensListener = Callable[[AhTokens], None]


class AhClient:
    """One AH account. New tokens are handed to `on_tokens` so the caller can keep them."""

    def __init__(self, session: aiohttp.ClientSession, tokens: AhTokens, on_tokens: TokensListener) -> None:
        self._session = session
        self._tokens = tokens
        self._on_tokens = on_tokens
        # Two refreshes at once would use the same refresh token twice
        self._refresh_lock = asyncio.Lock()

    @staticmethod
    async def async_login(session: aiohttp.ClientSession, code: str) -> AhTokens:
        """Exchange the code of the login page for tokens."""
        return await _async_token_request(session, TOKEN_URL, {"clientId": CLIENT_ID, "code": code})

    @staticmethod
    async def async_login_with_refresh_token(session: aiohttp.ClientSession, refresh_token: str) -> AhTokens:
        """New tokens for a refresh token, for example one from scripts/ah_login.py. The old one stops working."""
        return await _async_token_request(session, REFRESH_URL, {"clientId": CLIENT_ID, "refreshToken": refresh_token})

    # --- Account ---

    async def async_member(self) -> Member:
        return _parse(parse_member, await self._query(queries.MEMBER))

    async def async_messages(self) -> MessageCenter:
        unread, messages = await asyncio.gather(self._query(queries.UNREAD_MESSAGES), self._query(queries.MESSAGES))
        return _parse(lambda value: parse_message_center(value[0], value[1], MESSAGES_LIMIT), (unread, messages))

    async def async_stamps(self) -> StampBalance:
        pagination = {"offset": 0, "limit": STAMP_TRANSACTIONS_LIMIT}
        balance, transactions = await asyncio.gather(
            self._query(queries.STAMP_BALANCE),
            self._query(queries.STAMP_TRANSACTIONS, {"pagination": pagination}),
        )
        return _parse(lambda value: parse_stamps(value[0], value[1]), (balance, transactions))

    async def async_favorite_store(self) -> Store | None:
        return _parse(parse_store, await self._query(queries.FAVORITE_STORE))

    # --- Bonus ---

    async def async_bonus_period(self, today: date) -> BonusPeriod:
        raw = await self._query(queries.BONUS_PERIODS, {"date": today.isoformat()})
        return _parse(parse_bonus_period, raw)

    async def async_promotions(self, period: BonusPeriod) -> tuple[Promotion, ...]:
        """Every bonus offer of the period, national and personal."""
        raw = await self._query(queries.BONUS_PROMOTIONS, _period_variables(period))
        return _parse(parse_promotions, raw)

    async def async_bonus_box(self, period: BonusPeriod) -> BonusBox:
        """The personal Bonus Box: its offers, and which of them are activated."""
        variables = {**_period_variables(period), "filterSet": FILTER_BONUS_BOX}
        return _parse(parse_bonus_box, await self._query(queries.BONUS_BOX, variables))

    # --- Receipts and products ---

    async def async_receipts(self, offset: int = 0) -> tuple[ReceiptSummary, ...]:
        """A page of receipts, newest first: `offset` receipts are skipped. A page is RECEIPTS_PAGE_SIZE long."""
        pagination = {"offset": offset, "limit": RECEIPTS_PAGE_SIZE}
        return _parse(parse_receipt_page, await self._query(queries.RECEIPTS_PAGE, {"pagination": pagination}))

    async def async_receipt(self, receipt_id: str) -> Receipt:
        return _parse(parse_receipt, await self._query(queries.RECEIPT_DETAILS, {"id": receipt_id}))

    async def async_previously_bought(self) -> tuple[Product, ...]:
        """The products the account bought before, with their picture, price and bonus of now."""
        variables = {"input": {"previouslyBought": True, "size": PREVIOUSLY_BOUGHT_SIZE}}
        return _parse(parse_previously_bought, await self._query(queries.PREVIOUSLY_BOUGHT, variables))

    async def async_search_products(
        self, text: str, previously_bought: bool, size: int = PRODUCT_SEARCH_SIZE
    ) -> tuple[Product, ...]:
        """AH's product search, for the name of a receipt line; only among products bought before, or all of them."""
        search: dict[str, Any] = {"query": text, "size": size}
        if previously_bought:
            search["previouslyBought"] = True
        return _parse(parse_previously_bought, await self._query(queries.PREVIOUSLY_BOUGHT, {"input": search}))

    async def async_product(self, product_id: int) -> dict[str, Any]:
        """Everything AH has of one product: ingredients, allergens, nutrition, origin, pictures, ..."""
        variables = {"productId": product_id, "virtualBundleProductsEnabled": False}
        return _parse(parse_product_details, await self._query(queries.PRODUCT_DETAILS, variables))

    # --- Transport ---

    async def _query(self, document: str, variables: dict[str, Any] | None = None) -> Any:
        tokens = await self._valid_tokens()
        try:
            return await self._post_query(tokens, document, variables)
        except AhAuthError:
            # The token may have been revoked before it ran out: one refresh, then give up
            tokens = await self._refresh(tokens)
            return await self._post_query(tokens, document, variables)

    async def _post_query(self, tokens: AhTokens, document: str, variables: dict[str, Any] | None) -> Any:
        body = {"query": document, "variables": variables or {}}
        raw = await _post_json(self._session, GRAPHQL_URL, body, bearer=tokens.access_token)
        return _graphql_data(raw)

    async def _valid_tokens(self) -> AhTokens:
        tokens = self._tokens
        if needs_refresh(tokens, time.time(), TOKEN_REFRESH_MARGIN_SECONDS):
            tokens = await self._refresh(tokens)
        return tokens

    async def _refresh(self, stale: AhTokens) -> AhTokens:
        async with self._refresh_lock:
            if self._tokens is not stale:
                # Another request refreshed while this one waited
                return self._tokens
            tokens = await self.async_login_with_refresh_token(self._session, stale.refresh_token)
            self._tokens = tokens
            self._on_tokens(tokens)
            return tokens


async def _async_token_request(session: aiohttp.ClientSession, url: str, body: dict[str, Any]) -> AhTokens:
    raw = await _post_json(session, url, body, auth_failure=True)
    return _parse(lambda value: tokens_from_response(value, time.time()), raw)


def _period_variables(period: BonusPeriod) -> dict[str, Any]:
    return {"periodStart": period.start.isoformat(), "periodEnd": period.end.isoformat()}


def _graphql_data(raw: Any) -> Any:
    """The data of a GraphQL answer. Errors next to data are logged; errors without data fail."""
    if not isinstance(raw, dict):
        raise AhDataError("AH API answered with something that is not a GraphQL response")
    errors = raw.get("errors") or []
    if any(_is_auth_error(error) for error in errors):
        raise AhAuthError("AH API rejected the login")
    if raw.get("data") is None:
        raise AhGraphQlError(f"AH API refused the query: {_messages(errors)}")
    if errors:
        _LOGGER.debug("AH API answered with partial data: %s", _messages(errors))
    return raw["data"]


def _is_auth_error(error: Any) -> bool:
    code = (error.get("extensions") or {}).get("code") if isinstance(error, dict) else None
    return code in ("UNAUTHENTICATED", "FORBIDDEN")


# Too many requests, or too slow: asking again later works
RETRY_LATER_STATUSES = frozenset({408, 429})


def _messages(errors: list[Any]) -> str:
    return "; ".join(str(error.get("message", error)) if isinstance(error, dict) else str(error) for error in errors)


async def _post_json(
    session: aiohttp.ClientSession,
    url: str,
    body: dict[str, Any],
    *,
    bearer: str | None = None,
    auth_failure: bool = False,
) -> Any:
    """POST a JSON body. With `auth_failure` a 400 is a login failure too: the token endpoints say so to a bad code."""
    headers = {**CLIENT_HEADERS, "Content-Type": "application/json", "Accept": "application/json"}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    try:
        async with session.post(
            url, json=body, headers=headers, timeout=aiohttp.ClientTimeout(total=API_TIMEOUT_SECONDS)
        ) as response:
            if response.status in (401, 403) or (auth_failure and response.status == 400):
                raise AhAuthError(f"AH API rejected the login (HTTP {response.status})")
            if response.status >= 500 or response.status in RETRY_LATER_STATUSES:
                raise AhConnectionError(f"AH API error (HTTP {response.status})")
            if response.status >= 400:
                raise await _refused(response)
            return await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError) as err:
        raise AhConnectionError(f"Could not reach the AH API: {err}") from err
    except ValueError as err:
        # A maintenance or error page instead of an answer: it passes
        raise AhConnectionError(f"AH API answered with invalid JSON: {err}") from err


async def _refused(response: aiohttp.ClientResponse) -> AhDataError:
    """The error of a refused request. GraphQL says why a query is refused; trying again gives the same answer."""
    try:
        raw = await response.json(content_type=None)
    except ValueError:
        raw = None
    errors = raw.get("errors") if isinstance(raw, dict) else None
    if errors:
        return AhGraphQlError(f"AH API refused the query (HTTP {response.status}): {_messages(errors)}")
    return AhDataError(f"AH API refused the request (HTTP {response.status})")


def _parse(parser, raw):
    try:
        return parser(raw)
    except (KeyError, TypeError, ValueError, IndexError) as err:
        _LOGGER.debug("Unexpected AH response", exc_info=True)
        raise AhDataError(f"Unexpected AH response: {type(err).__name__}: {err}") from err
