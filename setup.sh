#!/usr/bin/env bash
# One-time setup for the Phase 2 search fallback (tidalapi in a local venv).
# Phase 1 (Odesli -> tidal:// deep link) works without this.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip >/dev/null
./.venv/bin/python -m pip install tidalapi
echo
echo "Done. Next, sign in to TIDAL once:"
echo "  ./tidalify --login"
