"""Logging in with the app's login page: reading the code the user copies, and the tokens it is exchanged for."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .const import CONF_ACCESS_TOKEN, CONF_EXPIRES_AT, CONF_REFRESH_TOKEN
from .models import AhTokens


class LoginCodeError(ValueError):
    """What the user pasted holds no login code."""


def extract_login_code(pasted: str) -> str:
    """The code of the address the login page ends on (appie://login-exit?code=...), or the code itself.

    The page's answer has ';307;' after the address; whatever follows a ';' is left out.
    """
    text = pasted.split(";", 1)[0].strip()
    if not text:
        raise LoginCodeError("nothing was pasted")
    if "code=" in text:
        query = urlsplit(text).query or text.split("?", 1)[-1]
        codes = parse_qs(query).get("code")
        if not codes or not codes[0].strip():
            raise LoginCodeError("the address has an empty code")
        return codes[0].strip()
    if "://" in text or " " in text:
        raise LoginCodeError("the address has no code")
    return text


def tokens_from_response(raw: Any, now: float) -> AhTokens:
    """The tokens of an answer of the token endpoint: {access_token, refresh_token, expires_in}."""
    access_token = raw["access_token"]
    refresh_token = raw["refresh_token"]
    if not access_token or not refresh_token:
        raise ValueError("the token answer has an empty token")
    return AhTokens(access_token, refresh_token, now + float(raw["expires_in"]))


def needs_refresh(tokens: AhTokens, now: float, margin_seconds: float) -> bool:
    return tokens.expires_at - margin_seconds <= now


def token_data(tokens: AhTokens) -> dict[str, str | float]:
    """The tokens as they are kept in the config entry."""
    return {
        CONF_ACCESS_TOKEN: tokens.access_token,
        CONF_REFRESH_TOKEN: tokens.refresh_token,
        CONF_EXPIRES_AT: tokens.expires_at,
    }


def tokens_from_data(data: Mapping[str, Any]) -> AhTokens:
    return AhTokens(data[CONF_ACCESS_TOKEN], data[CONF_REFRESH_TOKEN], float(data[CONF_EXPIRES_AT]))
