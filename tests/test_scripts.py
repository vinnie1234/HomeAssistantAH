"""The login script: it reads the integration's constants and finds the code in what is pasted."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ah_login.py"
spec = importlib.util.spec_from_file_location("ah_login", SCRIPT)
ah_login = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ah_login)


def test_the_constants_are_the_integrations() -> None:
    const = ah_login.load_const()
    assert const.TOKEN_URL.endswith("/mobile-auth/v1/auth/token")
    assert const.CLIENT_ID == "appie"


@pytest.mark.parametrize(
    "pasted", ["appie://login-exit?code=abc", " 'appie://login-exit?code=abc' ", "code=abc;307;", "abc"]
)
def test_login_code(pasted: str) -> None:
    assert ah_login.login_code(pasted) == "abc"


@pytest.mark.parametrize("pasted", ["", "appie://login-exit?state=1", "two words"])
def test_no_login_code(pasted: str) -> None:
    with pytest.raises(SystemExit):
        ah_login.login_code(pasted)


def test_write_env_keeps_other_lines(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nAH_LOGIN_CODE=old\nAH_REFRESH_TOKEN=old\n", encoding="utf-8")
    monkeypatch.setattr(ah_login, "ENV_FILE", env)
    ah_login.write_env("new")
    assert env.read_text(encoding="utf-8") == "OTHER=1\nAH_REFRESH_TOKEN=new\n"


@pytest.mark.parametrize("readme", ["README.md", "README.nl.md"])
def test_the_readme_has_the_login_line_of_the_integration(readme: str) -> None:
    text = (SCRIPT.parent.parent / readme).read_text(encoding="utf-8")
    assert ah_login.load_const().LOGIN_SNIPPET in text
