"""Log in to Albert Heijn and get a refresh token to paste into the Home Assistant integration.

Needs only Python 3.11 or newer, no packages and no Home Assistant:

    python scripts/ah_login.py          # prints the refresh token
    python scripts/ah_login.py --env    # writes it to .env instead, for scripts/probe.py

The script opens the AH login page. After logging in, that page hands an address that starts with
appie://login-exit?code= to the AH app, and a browser on a computer drops it without a word. A line pasted into the
browser console catches it and shows it in a box; the script explains how. It exchanges the code for tokens and
prints the refresh token.

A refresh token works once: the integration (or the probe) that uses it gets a new one and keeps that. So paste it
in one place only, and run the script again when you need another.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType
import urllib.error
from urllib.parse import parse_qs, urlsplit
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"

HOW_TO_COPY = """
How to get the address (Chrome, Edge or Firefox):
  1. The AH login page opens in your browser. Do not log in yet. When you are logged in at AH in that
     browser already, the page skips the login: open the address above in a private window (Ctrl+Shift+N).
  2. Press F12 and open the Console tab.
  3. Paste this line into the console and press Enter. If the browser asks whether to allow pasting,
     type what it asks (for example: allow pasting) and paste again.

{snippet}

  4. Log in. A box appears with the address appie://login-exit?code=..., already selected. Press Ctrl+C.
  5. Paste it here. The code works once and only for a few minutes.
"""


def load_const() -> ModuleType:
    """The integration's constants (URLs, client id, app headers), without loading Home Assistant."""
    path = ROOT / "custom_components" / "albert_heijn" / "const.py"
    spec = importlib.util.spec_from_file_location("ah_const", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def login_code(pasted: str) -> str:
    """The code of a pasted appie://login-exit?code=... address, or the pasted code itself."""
    text = pasted.strip().strip("'\"").split(";", 1)[0]
    if "code=" in text:
        codes = parse_qs(urlsplit(text).query or text.split("?", 1)[-1]).get("code") or [""]
        text = codes[0].strip()
    if not text or "://" in text or " " in text:
        sys.exit("There is no login code in what you pasted. Paste the whole appie://login-exit?code=... address.")
    return text


def exchange(const: ModuleType, code: str) -> dict:
    body = json.dumps({"clientId": const.CLIENT_ID, "code": code}).encode()
    headers = {**const.CLIENT_HEADERS, "Content-Type": "application/json", "Accept": "application/json"}
    request = urllib.request.Request(const.TOKEN_URL, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=const.API_TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as err:
        if err.code in (400, 401, 403):
            sys.exit("AH did not accept the code. It works once and only for a few minutes: log in again.")
        sys.exit(f"AH answered HTTP {err.code}. Try again in a moment.")
    except urllib.error.URLError as err:
        sys.exit(f"Could not reach AH: {err.reason}")


def write_env(token: str) -> None:
    lines = [
        line
        for line in (ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else [])
        if not line.startswith(("AH_REFRESH_TOKEN=", "AH_LOGIN_CODE="))
    ]
    ENV_FILE.write_text("\n".join([*lines, f"AH_REFRESH_TOKEN={token}"]) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", action="store_true", help="write the token to .env for scripts/probe.py")
    parser.add_argument("--no-browser", action="store_true", help="only print the login page, do not open it")
    args = parser.parse_args()

    const = load_const()
    print(f"Log in to Albert Heijn on this page:\n  {const.LOGIN_URL}")
    print(HOW_TO_COPY.format(snippet=const.LOGIN_SNIPPET))
    if not args.no_browser:
        webbrowser.open(const.LOGIN_URL)
    tokens = exchange(const, login_code(input("Paste the appie://login-exit?code=... address here: ")))
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        sys.exit("AH answered without a refresh token. Log in again.")

    if args.env:
        write_env(refresh_token)
        print(f"\nLogged in. The refresh token is in {ENV_FILE}.")
        return
    print("\nLogged in. Paste this refresh token into the field 'Refresh token' of the Albert Heijn integration:\n")
    print(refresh_token)
    print("\nIt works once: keep it to yourself, and run this script again if you need another.")


if __name__ == "__main__":
    main()
