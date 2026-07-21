"""Phase 2 helper: a cached TIDAL session + catalog search via tidalapi.

The OAuth session is stored at ~/.config/tidalify/session.json. The first call
opens a browser for a one-time TIDAL login; every call after that reuses the
saved token (tidalapi refreshes it automatically).
"""
from __future__ import annotations

from pathlib import Path

import tidalapi

SESSION_FILE = Path.home() / ".config" / "tidalify" / "session.json"


def get_session(*, interactive: bool = True) -> tidalapi.Session:
    """Return a logged-in tidalapi Session.

    If ``interactive`` is False and no valid cached session exists, raises
    RuntimeError instead of launching the browser login flow.
    """
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    session = tidalapi.Session()

    if SESSION_FILE.exists():
        try:
            session.load_session_from_file(SESSION_FILE)
        except Exception:
            pass
    if session.check_login():
        return session

    if not interactive:
        raise RuntimeError(
            "No valid TIDAL session. Run `tidalify --login` once to sign in."
        )

    # One-time browser OAuth; saves the token to SESSION_FILE on success.
    session.login_session_file(SESSION_FILE)
    if not session.check_login():
        raise RuntimeError("TIDAL login did not complete.")
    return session


def _tracks_from_results(results) -> list:
    """tidalapi's search result is dict-like across versions; normalise it."""
    if isinstance(results, dict):
        return results.get("tracks", []) or []
    return getattr(results, "tracks", []) or []


def search_tracks(query: str, *, limit: int = 8, interactive: bool = True) -> list[dict]:
    """Search the TIDAL catalog, returning [{id, title, artist}] dicts."""
    session = get_session(interactive=interactive)
    results = session.search(query, models=[tidalapi.media.Track], limit=limit)

    out: list[dict] = []
    for t in _tracks_from_results(results):
        artist = ""
        if getattr(t, "artist", None) is not None:
            artist = t.artist.name or ""
        elif getattr(t, "artists", None):
            artist = ", ".join(a.name for a in t.artists if a and a.name)
        out.append({"id": str(t.id), "title": t.name or "", "artist": artist})
    return out


def login() -> None:
    """Force the interactive login flow (used by `tidalify --login`)."""
    get_session(interactive=True)
    print(f"TIDAL session saved to {SESSION_FILE}")
