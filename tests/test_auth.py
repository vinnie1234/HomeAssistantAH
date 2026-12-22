"""Login codes and tokens."""

from __future__ import annotations

import pytest

from custom_components.albert_heijn.auth import (
    LoginCodeError,
    extract_login_code,
    needs_refresh,
    token_data,
    tokens_from_data,
    tokens_from_response,
)
from custom_components.albert_heijn.models import AhTokens


@pytest.mark.parametrize(
    "pasted",
    [
        "appie://login-exit?code=abc123",
        "  appie://login-exit?state=x&code=abc123  ",
        "appie://login-exit?code=abc123;307;",
        "abc123",
        "code=abc123",
    ],
)
def test_extract_login_code(pasted: str) -> None:
    assert extract_login_code(pasted) == "abc123"


@pytest.mark.parametrize("pasted", ["", "   ", "appie://login-exit?code=", "https://login.ah.nl/", "two words"])
def test_extract_login_code_without_a_code(pasted: str) -> None:
    with pytest.raises(LoginCodeError):
        extract_login_code(pasted)


def test_tokens_from_response() -> None:
    tokens = tokens_from_response({"access_token": "a", "refresh_token": "r", "expires_in": 600}, now=1000.0)
    assert tokens == AhTokens("a", "r", 1600.0)


def test_tokens_from_response_with_an_empty_token() -> None:
    with pytest.raises(ValueError, match="empty token"):
        tokens_from_response({"access_token": "", "refresh_token": "r", "expires_in": 600}, now=0)


def test_needs_refresh() -> None:
    tokens = AhTokens("a", "r", 1000.0)
    assert not needs_refresh(tokens, now=600.0, margin_seconds=300)
    assert needs_refresh(tokens, now=700.0, margin_seconds=300)


def test_token_data_round_trip() -> None:
    tokens = AhTokens("a", "r", 1234.5)
    assert tokens_from_data(token_data(tokens)) == tokens
