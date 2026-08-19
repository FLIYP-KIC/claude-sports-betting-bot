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

def _load_ff_rankings_weekly() -> pl.DataFrame:
    """Weekly expert consensus — NOT the draft rankings.

    `load_ff_rankings` defaults to type="draft", which is season-long fantasy
    draft board data. Registering the zero-argument form captured that instead
    of the weekly consensus this table exists here to preserve, and it failed
    SILENTLY WRONG rather than empty: 5,849 plausible rows reported "ok" while
    the thing we actually needed went unrecorded. Found in review 2026-08-18.

    type="week" is the weekly slice: 809 rows carrying start_sit_grade,
    player_opponent, pos_rank, player_ecr_delta and recommendation — 19 columns
    the draft slice does not have.

    This does not break the module's one rule. `type` is not a season, and
    load_ff_rankings has no seasons parameter at all; load_table() still calls
    this with zero arguments.
    """
    return nfl.load_ff_rankings(type="week")


def _load_nextgen_stats_weekly_only() -> pl.DataFrame:
    """Per-week rows only, dropping the season-aggregate rows.

    Measured 2026-08-18: 42 of 605 rows carry week=0 and are FULL-SEASON
    totals, not a week. That breaks this table's Tier A promise — a
    point-in-time filter of the obvious shape (`season == S and week < W`)
    includes week=0 and so hands the model season totals that include games
    played after the bet. Filtering here keeps the table honestly Tier A.

    Unique to this table; the other six new Tier A tables have no week=0 rows.
    """
    return nfl.load_nextgen_stats().filter(pl.col("week") > 0)


# table name -> zero-argument loader. Keys MUST match pipeline/nfl/tiers.TIER_MAP.
LOADERS = {
    # Tier A — registered so they are tiered and available; not captured daily,
    # because capture.run_capture() defaults to Tier B and these stay
    # reconstructable from game-dated facts forever.
    "schedules": nfl.load_schedules,
    "pbp": nfl.load_pbp,
    "player_stats": nfl.load_player_stats,
    "teams": nfl.load_teams,
    "participation": nfl.load_participation,
    "ff_opportunity": nfl.load_ff_opportunity,
    "ftn_charting": nfl.load_ftn_charting,
    "nextgen_stats": _load_nextgen_stats_weekly_only,
    "pfr_advstats": nfl.load_pfr_advstats,
    "team_stats": nfl.load_team_stats,
    "officials": nfl.load_officials,
    # Tier B — captured daily.
    "injuries": nfl.load_injuries,
    "snap_counts": nfl.load_snap_counts,
    "depth_charts": nfl.load_depth_charts,
    "rosters_weekly": nfl.load_rosters_weekly,
    "ff_rankings": _load_ff_rankings_weekly,
    "players": nfl.load_players,
    "contracts": nfl.load_contracts,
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
