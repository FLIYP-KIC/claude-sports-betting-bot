"""Preseason and in-season market priors from The Odds API.

WHY THIS IS TIER B, AND WHY IT IS URGENT

The Odds API has NO NFL season win-totals market — every candidate market key
returned 422 (verified 2026-08-20). Super Bowl outrights are the available
market-implied team-strength signal, and they cost 1 credit per call, not the
2 a game-odds call costs.

More importantly, a market prior is CURRENT STATE with no historical archive.
There is no 2021-2025 preseason board to buy at any price. That has two
consequences, and they pull in opposite directions:

  It cannot be backtested. P2b's backtestable preseason prior must come from
  Tier A alone — prior-2-season adjusted EPA, roster continuity, draft capital.

  It is unrecoverable if not captured. The 2026 board is live now and gone at
  Week 1, so every day not captured is a day of market history that cannot be
  reconstructed. Exactly the argument that forced P1a.

So this captures forward, for CLV attribution, and never claims to validate a
prior it cannot validate.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl

from analysis.nfl import teams
from config import NFL_FUTURES_SPORT_KEY
from pipeline.odds import OddsClient

from . import snapshot

TABLE = "futures_super_bowl"


def _name_to_franchise() -> dict[str, str]:
    """Full team name -> canonical franchise tag.

    Built from load_teams(), whose 36 rows collapse to 32 franchises through
    teams.canonical(). Verified 2026-08-20: no team_name maps to more than one
    franchise, and all 32 are reachable.
    """
    import nflreadpy as nfl

    out: dict[str, str] = {}
    for row in nfl.load_teams().iter_rows(named=True):
        out[row["team_name"]] = teams.canonical(row["team_abbr"])
    return out


def parse_outrights(payload: list[dict], snapshot_ts: datetime) -> pl.DataFrame:
    """Flatten the API payload to one row per (book, team).

    An unmappable team name RAISES rather than being dropped. A silently
    missing franchise looks exactly like a team nobody is quoting, and the
    resulting prior would be wrong for that team with nothing to show for it.
    """
    lookup = _name_to_franchise()
    rows: list[dict] = []
    unmapped: set[str] = set()
    for event in payload:
        for book in event.get("bookmakers", []):
            for market in book.get("markets", []):
                for outcome in market.get("outcomes", []):
                    name = outcome.get("name")
                    franchise = lookup.get(name)
                    if franchise is None:
                        unmapped.add(name)
                        continue
                    rows.append({
                        "season": snapshot_ts.year,
                        "team": franchise,
                        "team_name": name,
                        "book": book.get("key"),
                        "market": market.get("key"),
                        "decimal_odds": float(outcome.get("price")),
                        "book_last_update": book.get("last_update"),
                    })
    if unmapped:
        raise ValueError(
            f"unmapped team names from the odds feed: {sorted(unmapped)}. "
            "Dropping them would silently omit a franchise from the market "
            "prior. Add the name to analysis/nfl/teams.py."
        )
    return pl.DataFrame(rows)


def implied_strength(quotes: pl.DataFrame) -> pl.DataFrame:
    """Devigged championship probability per franchise, across books.

    Decimal odds -> raw implied probability -> normalised per book so the
    book's overround is removed -> averaged across books. The result is a
    market-implied strength ordering, not a calibrated probability.
    """
    if quotes.is_empty():
        return pl.DataFrame(schema={"team": pl.String, "market_prob": pl.Float64})

    per_book = quotes.with_columns(
        (1.0 / pl.col("decimal_odds")).alias("_raw")
    ).with_columns(
        (pl.col("_raw") / pl.col("_raw").sum().over("book")).alias("_devigged")
    )
    return (
        per_book.group_by("team")
        .agg(pl.col("_devigged").mean().alias("market_prob"))
        .sort("market_prob", descending=True)
    )


def capture(now: datetime | None = None, client: OddsClient | None = None) -> dict:
    """Fetch and store one snapshot of the futures board.

    Returns a report. An empty fetch is reported, never silently dropped — the
    budget guard returning [] and the API being down look identical otherwise.
    """
    stamp = now or datetime.now(timezone.utc)
    api = client or OddsClient()
    payload = api.get_outrights(NFL_FUTURES_SPORT_KEY)
    if not payload:
        return {"rows": 0, "written": False,
                "reason": api.last_block_reason or "empty response"}

    quotes = parse_outrights(payload, stamp)
    path = snapshot.write_snapshot(TABLE, quotes, stamp)
    return {
        "rows": quotes.height,
        "written": path is not None,
        "books": quotes["book"].n_unique(),
        "teams": quotes["team"].n_unique(),
    }


def should_capture_today(today: date, opener: date, last: date | None) -> bool:
    """Daily before the season opens, weekly once it has.

    ``today`` and ``last`` must both be UTC dates. snapshot_date is derived
    from snapshot_ts in UTC, so passing a local ``today`` compares two
    different calendars — in a negative-offset zone an evening capture stamps
    tomorrow, and the next day's run is silently skipped.

    The board moves most in the preseason, which is exactly when it matters as
    a prior; in-season it drifts slowly and weekly is enough to track it.
    """
    if last is None:
        return True
    if today < opener:
        return last < today
    return (today - last).days >= 7
