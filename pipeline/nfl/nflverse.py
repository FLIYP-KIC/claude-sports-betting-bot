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
from nflreadpy.config import CacheMode, get_config, update_config


def use_shared_cache() -> None:
    """Cache nflverse downloads on DISK instead of pinning them in RAM.

    nflreadpy defaults to ``cache_mode="memory"``, which keeps every loaded
    frame in a module-level dict for 24 hours — so a frame stays resident long
    after the caller has dropped its last reference. Measured 2026-08-21 on
    eight seasons of pbp: 0.80 GB still pinned after `del df`, versus 0.00 GB
    on filesystem. Full history is 2.59 GB, and this repo routinely runs
    several loaders at once, which is how a 16 GB machine reached "your system
    has run out of application memory".

    The second effect is larger in practice. A memory cache is per-process, so
    every new process re-downloads: measured 40.2 s then 35.7 s across two
    processes. On disk the same pair is 36.4 s then **0.5 s** — the cache is
    shared, so a backtest sweep stops paying for the download every time.

    The cost is honest and worth stating: filesystem mode has a HIGHER peak
    during the load itself (1.93 GB vs 1.30 GB on the eight-season test),
    because the frame is written out and read back. What it removes is the
    SUSTAINED retention, which is the part that compounds across concurrent
    processes and the part that actually exhausted the machine.

    Idempotent, and safe to call from every entry point.
    """
    # The ENUM, not the string. update_config stores whatever it is handed,
    # and CacheMode is a str-enum so a bare string happens to compare equal
    # today — but that is a property of the library's base class, not of our
    # call, and it is not ours to rely on.
    update_config(cache_mode=CacheMode.FILESYSTEM)


def cache_mode() -> str:
    """The mode nflreadpy is currently using. For tests and for the report."""
    mode = get_config().cache_mode
    return getattr(mode, "value", mode)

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


# Upstream's own embedded history, re-serialised in full on every capture.
# See _load_contracts_current_state.
_CONTRACTS_HISTORY_COLS = ("season_history", "contract_history")


def _load_contracts_current_state() -> pl.DataFrame:
    """Current deal state, without upstream's embedded history columns.

    Measured 2026-08-18: contracts is 17.90 MB of a 21.60 MB daily capture —
    83% of the whole job — and 91% of contracts is two nested List(Struct)
    columns, season_history and contract_history.

    Dropping them is principled rather than merely cheap. Those columns are
    upstream's OWN history, and re-snapshotting an entire history every single
    day is precisely what Tier B capture is not for: we snapshot to BUILD our
    own history, and the snapshot series already carries the change record
    those columns duplicate.

    Current deal state — value, apy, years, is_active, guaranteed, year_signed
    — is fully retained, which is what a pricing model would read.

    Takes the daily job from 21.60 MB to ~5.3 MB (7.9 GB/yr -> 1.9 GB/yr).
    Dropping is tolerant: if upstream renames or removes a column, the rest
    still captures rather than the table failing.
    """
    df = nfl.load_contracts()
    present = [c for c in _CONTRACTS_HISTORY_COLS if c in df.columns]
    return df.drop(present) if present else df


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
    "contracts": _load_contracts_current_state,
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
