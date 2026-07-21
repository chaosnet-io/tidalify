#!/usr/bin/env bash
# One-time setup for the Phase 2 search fallback.
#   - tidalapi (in a local venv)  -> TIDAL catalog search
#   - apfel    (Homebrew CLI)     -> on-device pick among search results
# Phase 1 (Odesli -> tidal:// deep link) works without any of this.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$DIR"

echo "› Setting up the tidalapi venv…"
python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip >/dev/null
./.venv/bin/python -m pip install tidalapi

echo
echo "› Checking for apfel (on-device disambiguation)…"
if command -v apfel >/dev/null 2>&1; then
  echo "  apfel present: $(apfel --version 2>/dev/null || echo installed)"
elif command -v brew >/dev/null 2>&1; then
  echo "  Installing apfel via Homebrew…"
  brew install apfel
else
  echo "  ⚠ Homebrew not found. apfel is optional — without it the fallback"
  echo "    lists candidates for a manual pick instead of auto-choosing."
  echo "    To enable it later: brew install apfel  (needs Apple Intelligence, macOS 26+)."
fi

echo
echo "Done. Next, sign in to TIDAL once:"
echo "  ./tidalify --login"
