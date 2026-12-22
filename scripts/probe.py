"""Check the integration's queries against the live AH API, without showing personal data.

Every query runs once. The output is the shape of each answer: field names, types and list lengths, never values.
For the receipts, whose field names come from the app's Flutter code and are not certain, it also asks GraphQL
which fields the receipt types have (when the API allows that), and prints the error messages, which name the
fields and types that do not exist.

Log in first with `python scripts/ah_login.py --env`, which puts a refresh token in `.env` at the root of the
repository (it is gitignored). `AH_LOGIN_CODE=<address or code>` in `.env` works too.

A refresh token works once: the script writes the new one back to `.env`, so the next run works too.

    python scripts/probe.py            # shapes only
    python scripts/probe.py --record   # also save the raw answers in scripts/probe_output/ (personal data!)
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import date
import json
from pathlib import Path
import sys
import time
from typing import Any

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ah_login import write_env  # noqa: E402

from custom_components.albert_heijn import queries  # noqa: E402
from custom_components.albert_heijn.auth import extract_login_code, tokens_from_response  # noqa: E402
from custom_components.albert_heijn.const import (  # noqa: E402
    CLIENT_HEADERS,
    CLIENT_ID,
    FILTER_BONUS_BOX,
    GRAPHQL_URL,
    LOGIN_URL,
    REFRESH_URL,
    SUBSCRIPTION_PREMIUM,
    TOKEN_URL,
)

ENV_FILE = ROOT / ".env"
OUTPUT = Path(__file__).resolve().parent / "probe_output"
RECEIPT_TYPES_QUERY = """
query ReceiptTypes {
  __schema { queryType { fields { name args { name type { name kind ofType { name kind } } }
    type { name kind ofType { name kind ofType { name kind } } } } } }
}
"""
TYPE_QUERY = """
query TypeFields($name: String!) {
  __type(name: $name) { name kind fields { name type { name kind ofType { name kind ofType { name kind } } } } }
}
"""


def read_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}
    values = {}
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def shape(value: Any) -> Any:
    """The structure of an answer without its values."""
    if isinstance(value, dict):
        return {key: shape(item) for key, item in value.items()}
    if isinstance(value, list):
        return [f"{len(value)} items", shape(value[0])] if value else ["0 items"]
    return type(value).__name__


def type_name(raw: dict[str, Any] | None) -> str | None:
    """The named type under NON_NULL and LIST wrappers."""
    while raw:
        if raw.get("name"):
            return raw["name"]
        raw = raw.get("ofType")
    return None


class Probe:
    def __init__(self, session: aiohttp.ClientSession, access_token: str, record: bool) -> None:
        self._session = session
        self._token = access_token
        self._record = record

    async def post(self, document: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {**CLIENT_HEADERS, "Authorization": f"Bearer {self._token}", "Content-Type": "application/json"}
        async with self._session.post(
            GRAPHQL_URL, json={"query": document, "variables": variables or {}}, headers=headers
        ) as response:
            text = await response.text()
            try:
                return {"status": response.status, **json.loads(text)}
            except ValueError:
                return {"status": response.status, "errors": [{"message": f"not JSON: {text[:200]}"}]}

    async def run(self, name: str, document: str, variables: dict[str, Any] | None = None) -> dict[str, Any] | None:
        answer = await self.post(document, variables)
        data = answer.get("data")
        print(f"\n=== {name} (HTTP {answer['status']})")
        for error in answer.get("errors") or ():
            # Error messages name fields and types, not personal data
            print(f"  error: {error.get('message')} {json.dumps(error.get('extensions') or {})}")
        if data is not None:
            print(json.dumps(shape(data), indent=2))
            if self._record:
                OUTPUT.mkdir(exist_ok=True)
                (OUTPUT / f"{name}.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return data


async def log_in(session: aiohttp.ClientSession, env: dict[str, str]) -> str:
    """An access token, from the refresh token or the login code in .env. The new refresh token is kept."""
    if env.get("AH_REFRESH_TOKEN"):
        url, body = REFRESH_URL, {"clientId": CLIENT_ID, "refreshToken": env["AH_REFRESH_TOKEN"]}
    elif env.get("AH_LOGIN_CODE"):
        url, body = TOKEN_URL, {"clientId": CLIENT_ID, "code": extract_login_code(env["AH_LOGIN_CODE"])}
    else:
        sys.exit(f"Log in first: python scripts/ah_login.py --env (or log in at {LOGIN_URL})")
    async with session.post(url, json=body, headers={**CLIENT_HEADERS, "Content-Type": "application/json"}) as response:
        if response.status != 200:
            sys.exit(f"Login failed: HTTP {response.status}. A login code works once and only for a few minutes.")
        tokens = tokens_from_response(await response.json(content_type=None), time.time())
    write_env(tokens.refresh_token)
    print(f"Logged in; the new refresh token is in {ENV_FILE.name}.")
    return tokens.access_token


async def receipt_types(probe: Probe) -> None:
    """The fields of the receipt types, as GraphQL describes them."""
    schema = await probe.post(RECEIPT_TYPES_QUERY)
    fields = (((schema.get("data") or {}).get("__schema") or {}).get("queryType") or {}).get("fields")
    if not fields:
        print("\n=== Introspection is not allowed; the error messages above name what does not exist.")
        return
    seen: set[str] = set()
    todo = [type_name(field["type"]) for field in fields if "receipt" in field["name"].lower()]
    for field in fields:
        if "receipt" in field["name"].lower():
            args = ", ".join(f"{arg['name']}: {type_name(arg['type'])}" for arg in field["args"])
            print(f"\nQuery.{field['name']}({args}) -> {type_name(field['type'])}")
    while todo:
        name = todo.pop()
        if not name or name in seen or name.startswith("__"):
            continue
        seen.add(name)
        described = ((await probe.post(TYPE_QUERY, {"name": name})).get("data") or {}).get("__type") or {}
        if described.get("kind") != "OBJECT":
            continue
        print(f"\n{name}:")
        for field in described.get("fields") or ():
            print(f"  {field['name']}: {type_name(field['type'])}")
            todo.append(type_name(field["type"]))


async def main(record: bool) -> None:
    async with aiohttp.ClientSession() as session:
        probe = Probe(session, await log_in(session, read_env()), record)
        await probe.run("member", queries.MEMBER)
        await probe.run("subscription", queries.SUBSCRIPTION_SUMMARY, {"type": SUBSCRIPTION_PREMIUM})
        await probe.run("unread_messages", queries.UNREAD_MESSAGES)
        await probe.run("messages", queries.MESSAGES)
        await probe.run("stamp_balance", queries.STAMP_BALANCE)
        await probe.run("stamp_transactions", queries.STAMP_TRANSACTIONS, {"pagination": {"offset": 0, "limit": 5}})
        await probe.run("store", queries.FAVORITE_STORE)
        periods = await probe.run("bonus_periods", queries.BONUS_PERIODS, {"date": date.today().isoformat()})
        period = {}
        if periods and periods.get("bonusPeriods"):
            first = periods["bonusPeriods"][0]
            period = {"periodStart": first["startDate"], "periodEnd": first["endDate"]}
        await probe.run("promotions", queries.BONUS_PROMOTIONS, period)
        await probe.run("bonus_box", queries.BONUS_BOX, {**period, "filterSet": FILTER_BONUS_BOX})
        bought = await probe.run(
            "previously_bought",
            queries.PREVIOUSLY_BOUGHT,
            {"input": {"previouslyBought": True, "size": 5, "bonus": "ALL"}},
        )
        products = ((bought or {}).get("productSearch") or {}).get("products") or []
        if products:
            details = {"productId": products[0]["id"], "virtualBundleProductsEnabled": False}
            await probe.run("product_details", queries.PRODUCT_DETAILS, details)
        page = await probe.run("receipts_page", queries.RECEIPTS_PAGE, {"pagination": {"offset": 0, "limit": 5}})
        receipts = ((page or {}).get("posReceiptsPage") or {}).get("posReceipts") or []
        if receipts:
            await probe.run("receipt", queries.RECEIPT_DETAILS, {"id": receipts[0]["id"]})
        await receipt_types(probe)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--record", action="store_true", help="save the raw answers (personal data) for fixtures")
    asyncio.run(main(parser.parse_args().record))
