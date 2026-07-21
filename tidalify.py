#!/usr/bin/env python3
"""tidalify — open a Spotify link (or pasted text containing one) in the
running TIDAL desktop app.

Pipeline
--------
1. Extract the Spotify URL from the input (works on a whole pasted Slack message).
2. Ask Odesli (song.link) for the equivalent TIDAL entity — an exact ISRC match.
3a. Match found  -> open  tidal://track|album|playlist|artist/<id>   (zero auth)
3b. Odesli miss  -> fall back to tidalapi catalog search + on-device apfel
                    disambiguation, then open the deep link            (Phase 2)

Phase 1 (steps 1-3a) is pure stdlib and needs no credentials. The Phase 2
fallback lazily imports tidalapi and shells out to `apfel`; if either is
missing it degrades to printing candidates for a manual pick.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request

ODESLI_API = "https://api.song.link/v1-alpha.1/links"

# A Spotify URL anywhere in a blob of text (handles the /intl-xx/ locale prefix
# and drops any ?si=... tracking query).
SPOTIFY_URL_RE = re.compile(
    r"https?://open\.spotify\.com/(?:intl-[a-z]{2}/)?"
    r"(track|album|playlist|artist)/([A-Za-z0-9]+)"
)

# Odesli reports the matched entity as e.g. "TIDAL_SONG::450298202".
TIDAL_ENTITY_RE = re.compile(r"TIDAL_([A-Z]+)::(.+)")

# Odesli entity kind  ->  tidal:// path segment used by the desktop app.
KIND_TO_PATH = {
    "SONG": "track",
    "ALBUM": "album",
    "PLAYLIST": "playlist",
    "ARTIST": "artist",
}


class TidalifyError(Exception):
    """A user-facing failure with a clean message (no traceback)."""


# --------------------------------------------------------------------------- #
# Input parsing
# --------------------------------------------------------------------------- #
def extract_spotify_url(text: str) -> str | None:
    """Return the first Spotify URL found in ``text``, or None."""
    m = SPOTIFY_URL_RE.search(text or "")
    return m.group(0) if m else None


# --------------------------------------------------------------------------- #
# Odesli (song.link) lookup
# --------------------------------------------------------------------------- #
def odesli_lookup(spotify_url: str, country: str = "US") -> dict:
    query = urllib.parse.urlencode({"url": spotify_url, "userCountry": country})
    req = urllib.request.Request(
        f"{ODESLI_API}?{query}", headers={"User-Agent": "tidalify/1.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise TidalifyError("Odesli has no data for that link.") from e
        if e.code == 429:
            raise TidalifyError("Odesli rate-limited us — try again in a minute.") from e
        raise TidalifyError(f"Odesli request failed (HTTP {e.code}).") from e
    except urllib.error.URLError as e:
        raise TidalifyError(f"Could not reach Odesli: {e.reason}") from e


def source_metadata(data: dict) -> tuple[str | None, str | None]:
    """Best-effort (title, artist) of the *source* (Spotify) entity."""
    entity = data.get("entitiesByUniqueId", {}).get(data.get("entityUniqueId", ""), {})
    return entity.get("title"), entity.get("artistName")


def tidal_deeplink(data: dict) -> str | None:
    """Build a tidal:// deep link from an Odesli response, or None on a miss."""
    tidal = data.get("linksByPlatform", {}).get("tidal")
    if not tidal:
        return None
    m = TIDAL_ENTITY_RE.match(tidal.get("entityUniqueId", ""))
    if m:
        path = KIND_TO_PATH.get(m.group(1))
        if path:
            return f"tidal://{path}/{m.group(2)}"
    # Fall back to parsing the numeric id out of the https URL.
    url = tidal.get("url", "")
    m = re.search(r"/(track|album|playlist|artist)/([A-Za-z0-9-]+)", url)
    if m:
        return f"tidal://{m.group(1)}/{m.group(2)}"
    return None


# --------------------------------------------------------------------------- #
# Phase 2 fallback: tidalapi search + apfel disambiguation
# --------------------------------------------------------------------------- #
def fallback_deeplink(title: str | None, artist: str | None, *, limit: int = 8) -> str | None:
    """Search TIDAL's catalog and let apfel pick the best match.

    Returns a tidal://track/<id> deep link, or None if we can't confidently
    resolve one (in which case candidates are printed for a manual pick).
    """
    if not title:
        raise TidalifyError("Odesli returned no TIDAL match and no metadata to search with.")

    try:
        from tidal_session import search_tracks  # local module (Phase 2)
    except ImportError:
        raise TidalifyError(
            "No TIDAL match via Odesli. The search fallback needs tidalapi. "
            "Run:  ./setup.sh  then  ./tidalify --login  once."
        )

    query = " ".join(x for x in (title, artist) if x)
    try:
        # interactive=False: never hijack a normal run with a browser login.
        candidates = search_tracks(query, limit=limit, interactive=False)
    except RuntimeError as e:
        raise TidalifyError(str(e)) from e
    if not candidates:
        raise TidalifyError(f"No TIDAL search results for {query!r}.")

    pick = apfel_pick(title, artist, candidates)
    if pick:
        chosen = next((c for c in candidates if str(c["id"]) == pick), None)
        # Trust apfel's ranking, but never auto-open a track that doesn't
        # deterministically resemble the source metadata (guards against the
        # small model confabulating a confident-but-wrong pick).
        if chosen and verify_match(chosen, title, artist):
            return f"tidal://track/{pick}"

    # Low confidence / apfel unavailable / failed the guard — show the options.
    sys.stderr.write("Could not confidently auto-pick. TIDAL candidates:\n")
    for c in candidates:
        sys.stderr.write(f"  {c['id']:>12}  {c['artist']} — {c['title']}\n")
    return None


def _norm(s: str) -> str:
    """Normalise a title/artist for comparison: drop parentheticals, feat.,
    punctuation, and case."""
    s = (s or "").lower()
    s = re.sub(r"\(.*?\)|\[.*?\]", " ", s)      # (Live), (2011 Remaster), [Explicit]
    s = re.sub(r"\bfeat\.?\b.*|\bft\.?\b.*", " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)            # $uicideboy$ -> uicideboy
    return " ".join(s.split())


def _ratio(a: str, b: str) -> float:
    import difflib
    return difflib.SequenceMatcher(None, _norm(a), _norm(b)).ratio()


def verify_match(candidate: dict, title: str | None, artist: str | None) -> bool:
    """Deterministic sanity check that a chosen candidate really is the track."""
    title_ok = _ratio(candidate.get("title", ""), title or "") >= 0.5
    if artist:
        return title_ok and _ratio(candidate.get("artist", ""), artist) >= 0.6
    return _ratio(candidate.get("title", ""), title or "") >= 0.6


def apfel_pick(title: str, artist: str | None, candidates: list[dict]) -> str | None:
    """Ask on-device apfel to choose the best candidate id. Returns id or None."""
    import os
    import shutil
    import tempfile

    if not shutil.which("apfel"):
        return None

    schema = {
        "type": "object",
        "properties": {
            "best_id": {"type": "string"},
            "confidence": {"type": "number"},
        },
        "required": ["best_id", "confidence"],
    }
    lines = "\n".join(
        f"  {c['id']} = {c['title']!r} by {c['artist']!r}" for c in candidates
    )
    prompt = (
        f"Match this Spotify track to exactly one TIDAL candidate id.\n"
        f"Spotify: title={title!r} artist={artist!r}.\n"
        f"Candidates:\n{lines}\n"
        f"best_id MUST be one of the listed ids. Prefer the studio original "
        f"over live/remix/cover versions. If none clearly match, set confidence below 0.5."
    )

    tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    try:
        json.dump(schema, tmp)
        tmp.close()
        # NB: apfel --schema blocks on an open stdin — must redirect /dev/null.
        proc = subprocess.run(
            ["apfel", "-q", "--schema", tmp.name, "--temperature", "0", "--max-tokens", "80", prompt],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return None
    finally:
        os.unlink(tmp.name)

    if proc.returncode != 0:
        return None
    try:
        out = json.loads(proc.stdout.strip())
    except json.JSONDecodeError:
        return None

    valid_ids = {str(c["id"]) for c in candidates}
    best = str(out.get("best_id", ""))
    if best in valid_ids and float(out.get("confidence", 0)) >= 0.5:
        return best
    return None


# --------------------------------------------------------------------------- #
# Opening the deep link
# --------------------------------------------------------------------------- #
def open_deeplink(deeplink: str) -> None:
    subprocess.run(["open", deeplink], check=True)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def resolve(text: str, *, country: str = "US") -> tuple[str, str]:
    """Resolve input text to (deeplink, human_label). Raises TidalifyError."""
    spotify_url = extract_spotify_url(text)
    if not spotify_url:
        raise TidalifyError("No Spotify link found in the input.")

    data = odesli_lookup(spotify_url, country=country)
    title, artist = source_metadata(data)
    label = " — ".join(x for x in (artist, title) if x) or spotify_url

    deeplink = tidal_deeplink(data)
    if deeplink is None:
        deeplink = fallback_deeplink(title, artist)
        if deeplink is None:
            raise TidalifyError("Could not resolve a TIDAL track.")
    return deeplink, label


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="tidalify",
        description="Open a Spotify link in the running TIDAL desktop app.",
    )
    p.add_argument(
        "text",
        nargs="*",
        help="Spotify URL or text containing one. If omitted, read from stdin.",
    )
    p.add_argument(
        "-n", "--dry-run", action="store_true",
        help="Print the tidal:// deep link instead of opening it.",
    )
    p.add_argument(
        "-c", "--country", default="US",
        help="ISO country code for regional availability (default: US).",
    )
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress the status line.")
    p.add_argument(
        "--login", action="store_true",
        help="Run the one-time TIDAL browser login (needed for the search fallback).",
    )
    args = p.parse_args(argv)

    if args.login:
        try:
            from tidal_session import login
            login()
        except ImportError:
            sys.stderr.write("tidalify: tidalapi not installed. Run ./setup.sh first.\n")
            return 1
        except Exception as e:  # noqa: BLE001 — surface a clean message
            sys.stderr.write(f"tidalify: login failed: {e}\n")
            return 1
        return 0

    text = " ".join(args.text) if args.text else sys.stdin.read()

    try:
        deeplink, label = resolve(text, country=args.country)
    except TidalifyError as e:
        sys.stderr.write(f"tidalify: {e}\n")
        return 1

    if args.dry_run:
        print(deeplink)
        return 0

    open_deeplink(deeplink)
    if not args.quiet:
        print(f"▶ TIDAL: {label}\n  {deeplink}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
