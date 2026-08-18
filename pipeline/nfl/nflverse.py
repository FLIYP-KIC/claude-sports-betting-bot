"""Thin wrappers over nflreadpy loaders.

ONE RULE: never pass an explicit season.

nflreadpy validates the season argument against get_current_season(), which
only flips to the new year on the Thursday following Labor Day — 2026-09-10.
The 2026 Week 1 opener is 2026-09-09. In that window load_injuries([2026])
raises "Season must be between 2009 and 2025" while the data is live.

The no-argument form was verified to dodge the validation entirely and return
whatever nflverse currently considers latest. So: ask for current, and record
what actually arrived (the frame carries its own `season` column). Do not
request a season and do not infer one.

Every loader is wrapped so a single dead source returns an empty frame rather
than aborting a capture run — losing one table for a day is recoverable, but
an exception that kills the job loses every table for that day.
"""
from __future__ import annotations

import polars as pl

import nflreadpy as nfl

# table name -> zero-argument loader. Keys MUST match pipeline/nfl/tiers.TIER_MAP.
LOADERS = {
    "schedules": nfl.load_schedules,
    "pbp": nfl.load_pbp,
    "player_stats": nfl.load_player_stats,
    "teams": nfl.load_teams,
    "injuries": nfl.load_injuries,
    "snap_counts": nfl.load_snap_counts,
    "depth_charts": nfl.load_depth_charts,
    "rosters_weekly": nfl.load_rosters_weekly,
}


def load_table(table: str) -> pl.DataFrame:
    """Load ``table`` at its current state, or an empty frame on any failure.

    Raises KeyError for an unregistered table — that is a programming error,
    not a runtime condition, and should not be swallowed.
    """
    loader = LOADERS[table]
    try:
        df = loader()
    except Exception as e:  # noqa: BLE001 — one dead source must not kill the run
        print(f"  [nfl] {table}: loader failed ({type(e).__name__}: {e}) — skipping")
        return pl.DataFrame()
    if df is None:
        return pl.DataFrame()
    return df
