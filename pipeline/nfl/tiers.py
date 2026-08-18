"""Which NFL tables may enter a backtest, and which may not.

MEASURED, not assumed (2026-08-17): nflverse serves the CURRENT state of its
tables rather than a version history. In load_injuries([2024]), 6,211 of 6,213
player-weeks have exactly ONE row, carrying the final designation, and only 2
carry more than one distinct date_modified. The Wednesday-DNP -> Friday-
Questionable sequence — which is the actual signal, since a veteran rest-day
DNP is noise while a rookie's new DNP is not — simply is not in the archive.

So a backtest that reads load_injuries() for a 2019 game sees Friday's
designation on a Tuesday-priced bet. No amount of care in our own snapshot_ts
bookkeeping fixes that: the point-in-time data does not exist upstream.

TIER A  reconstructable point-in-time from game-dated facts -> backtestable
TIER B  only final-state available historically              -> live-only

Tier B is a DEFERRAL, not a deletion. These are among the highest-signal
inputs in NFL betting (a starter->backup QB swap is worth 3-7 points of
spread). They are captured from CAPTURE_ERA_START onward and earn model
weight from forward CLV attribution, never from a backtest.
"""
from __future__ import annotations

TIER_A = "A"
TIER_B = "B"

# The first season for which we hold our OWN point-in-time snapshots. Before
# this, Tier B tables exist only as final state and are unusable for backtest.
CAPTURE_ERA_START = 2026

TIER_MAP: dict[str, str] = {
    # Tier A — every value is dated by the game itself, so the state at any
    # earlier timestamp is reconstructable by filtering on game date.
    "schedules": TIER_A,
    "pbp": TIER_A,
    "player_stats": TIER_A,
    "teams": TIER_A,
    # Tier B — the archive holds only the final revision.
    "injuries": TIER_B,
    "snap_counts": TIER_B,
    "depth_charts": TIER_B,
    "rosters_weekly": TIER_B,
}

ALL_TABLES = set(TIER_MAP)


def tier_of(table: str) -> str:
    """Tier for ``table``.

    Raises KeyError for an unregistered table rather than defaulting. A default
    of Tier A would silently admit a leaky feature the first time someone adds
    a loader and forgets to register it — exactly the failure this module
    exists to prevent.
    """
    return TIER_MAP[table]


def assert_backtestable(table: str, season: int) -> None:
    """Raise if ``table`` may not be used in a backtest fold for ``season``.

    Tier A is always permitted. Tier B is permitted only from
    CAPTURE_ERA_START, the first season for which our own snapshots exist.
    """
    if tier_of(table) == TIER_A:
        return
    if season >= CAPTURE_ERA_START:
        return
    raise ValueError(
        f"{table!r} is Tier B (final-state only upstream) and cannot enter a "
        f"backtest fold for season {season}. Tier B is usable from "
        f"{CAPTURE_ERA_START}, the first season with our own snapshots. "
        f"See pipeline/nfl/tiers.py."
    )
