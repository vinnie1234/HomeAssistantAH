#!/usr/bin/env bash
# Lint and test with the Home Assistant test environment in WSL: bash scripts/check.sh [pytest arguments]
set -e
cd "$(dirname "$0")/.."
VENV="${AH_VENV:-$HOME/ns-venv}"
"$VENV/bin/ruff" check --fix .
"$VENV/bin/ruff" format .
"$VENV/bin/python" -m pytest -q -p no:cacheprovider "$@"
