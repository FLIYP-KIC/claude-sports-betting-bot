"""One-shot diagnostic: which bookmakers the Odds API actually returns, and
what a single get_odds() call really costs.

Answers two open questions recorded in MASTER_NOTES.md:

  1. Does the free tier return Pinnacle? config.SHARP_BOOKS lists it, but only
     fanduel and draftkings appear in production logs. If Pinnacle is absent,
     BOTH bots' anchors are soft-book consensus and their CLV is graded
     against a soft close.
  2. Why does a call cost ~7 credits? The documented formula is
     markets x regions, which predicts 2 for h2h,totals x us.

Costs roughly 2-7 credits. Run it once and record the output in MASTER_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

from config import (  # noqa: E402
    ODDS_API_KEY,
    ODDS_BOOKMAKERS,
    ODDS_MARKETS,
    ODDS_REGIONS,
)

BASE_URL = "https://api.the-odds-api.com/v4"
SPORT_KEY = "baseball_mlb"


def summarize_books(raw_games: list) -> dict[str, int]:
    """Count how many games each bookmaker key appears in.

    Defensive against every malformed shape the API might return — a missing
    'bookmakers' key, a null, or an entry without 'key' — because the whole
    point of a probe is to survive whatever it finds and report it.
    """
    counts: dict[str, int] = {}
    for game in raw_games or []:
        if not isinstance(game, dict):
            continue
        for book in game.get("bookmakers") or []:
            if not isinstance(book, dict):
                continue
            key = book.get("key")
            if key:
                counts[key] = counts.get(key, 0) + 1
    return counts


def _credits(resp: requests.Response) -> tuple[str, str, str]:
    h = resp.headers
    return (
        h.get("x-requests-remaining", "?"),
        h.get("x-requests-used", "?"),
        h.get("x-requests-last", "?"),
    )


def main() -> int:
    if not ODDS_API_KEY:
        print("ODDS_API_KEY not set — cannot probe.")
        return 1

    session = requests.Session()
    resp = session.get(
        f"{BASE_URL}/sports/{SPORT_KEY}/odds/",
        params={
            "apiKey": ODDS_API_KEY,
            "regions": ODDS_REGIONS,
            "markets": ODDS_MARKETS,
            "bookmakers": ODDS_BOOKMAKERS,
            "oddsFormat": "american",
        },
        timeout=15,
    )
    remaining, used, last = _credits(resp)

    print("=" * 60)
    print("ODDS API PROBE")
    print("=" * 60)
    print(f"  status        : {resp.status_code}")
    print(f"  markets       : {ODDS_MARKETS}")
    print(f"  regions       : {ODDS_REGIONS}")
    print(f"  bookmakers    : {ODDS_BOOKMAKERS}")
    print(f"  COST OF THIS CALL (x-requests-last) : {last}")
    print(f"  credits used  : {used}")
    print(f"  credits left  : {remaining}")

    if resp.status_code != 200:
        print(f"  body: {resp.text[:300]}")
        return 1

    games = resp.json()
    counts = summarize_books(games)
    print(f"  games returned: {len(games)}")
    print("  books returned:")
    for book, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"    {book:<16} {n} games")

    print()
    for sharp in ("pinnacle", "lowvig", "betonlineag"):
        verdict = "PRESENT" if sharp in counts else "ABSENT"
        print(f"  sharp book {sharp:<14} {verdict}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
