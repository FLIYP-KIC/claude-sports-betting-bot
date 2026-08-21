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
    # ── Tier A — every row is anchored to a specific game or play, so the
    # state at any earlier timestamp is reconstructable by filtering on game
    # date. The anchor is what matters, NOT the presence of a `season` column:
    # participation has no season column and is still Tier A because it
    # carries nflverse_game_id and play_id (measured 2026-08-18).
    "schedules": TIER_A,
    "pbp": TIER_A,
    "player_stats": TIER_A,
    "teams": TIER_A,
    "participation": TIER_A,
    "ff_opportunity": TIER_A,
    "ftn_charting": TIER_A,
    "nextgen_stats": TIER_A,
    "pfr_advstats": TIER_A,
    "team_stats": TIER_A,
    "officials": TIER_A,
    # ── Tier B — describes the world right now, with no game anchor, so the
    # archive holds only the latest revision. Captured daily; barred from
    # pre-CAPTURE_ERA_START folds.
    "injuries": TIER_B,
    "snap_counts": TIER_B,
    "depth_charts": TIER_B,
    "rosters_weekly": TIER_B,
    # Weekly expert consensus, overwritten in place and archived nowhere. The
    # props-relevant one: an uncaptured week is gone.
    "ff_rankings": TIER_B,
    "players": TIER_B,
    "contracts": TIER_B,
}

# Market data is a different SOURCE (The Odds API, not nflverse), so it is
# registered separately — nflverse.LOADERS must keep matching TIER_MAP exactly,
# and a futures table has no nflverse loader. The TIER concept still applies:
# a market board is current state with no historical archive, so it is Tier B
# by the same argument as an injury report.
MARKET_TIER_MAP: dict[str, str] = {
    "futures_super_bowl": TIER_B,
}

ALL_TABLES = set(TIER_MAP)


def tier_of(table: str) -> str:
    """Tier for ``table``.

    Raises KeyError for an unregistered table rather than defaulting. A default
    of Tier A would silently admit a leaky feature the first time someone adds
    a loader and forgets to register it — exactly the failure this module
    exists to prevent.
    """
    if table in MARKET_TIER_MAP:
        return MARKET_TIER_MAP[table]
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


# ── Column-level leaks ───────────────────────────────────────────────────
# Tier is a property of a TABLE; these are properties of COLUMNS. A table can
# be legitimately Tier A — game-dated and reconstructable — and still carry
# values nobody could know before kickoff. schedules is exactly that case, and
# it is the one a backtest author is most likely to reach for.

# Outcomes. Never legitimate in a feature vector, for any season, ever.
# Derived empirically, not by hand: a column that is 100% null across the 272
# scheduled-but-unplayed games in load_schedules() is populated only after the
# game. Measured 2026-08-20. The first version of this set listed 5 columns and
# missed 11 — including home_qb_name and temp, which is how a vector for a game
# priced ten days out came to carry the QB who actually took the snap.
POST_GAME_COLUMNS: dict[str, set[str]] = {
    "schedules": {
        # outcomes
        "away_score",
        "home_score",
        "result",
        "total",
        "overtime",
        # the QB who actually played — worth 3-7 points of spread, and the
        # single most damaging thing on this list
        "away_qb_id",
        "away_qb_name",
        "home_qb_id",
        "home_qb_name",
        # realised conditions, not the forecast: the classic totals leak
        "temp",
        "wind",
        # assigned or cross-referenced after the fact
        "referee",
        "gsis",
        "nfl_detail_id",
        "pff",
        "ftn",
    },
}

# The market's final word. Barred from features for the same reason as an
# outcome — but unlike an outcome these are REQUIRED, because grading CLV means
# comparing our price against the close. Kept as a separate set so that
# "exclude from features" and "available for grading" stay independent.
#
# Treated as closing lines because MASTER_NOTES open question #2 — whether
# load_schedules().spread_line is the opening or the closing line — is
# unresolved. Conservative is the only safe reading: if it is the close, using
# it as a feature is leakage; if it is the open, we lose one weak feature.
CLOSING_LINE_COLUMNS: dict[str, set[str]] = {
    "schedules": {
        "spread_line",
        "total_line",
        "home_moneyline",
        "away_moneyline",
        "home_spread_odds",
        "away_spread_odds",
        "over_odds",
        "under_odds",
    },
}


# An ALLOWLIST, which is the only structure that fails closed. A denylist
# admits every column upstream adds next; that is not hypothetical here — the
# first version of POST_GAME_COLUMNS missed 11 real leaks, and nothing caught
# it because the vector was checked against the registry rather than against
# what is knowable before kickoff.
#
# Derived from measurement: every schedules column populated on unplayed games,
# minus the closing lines (which are barred from features but kept for CLV
# grading). A table absent from this map falls back to the denylist.
FEATURE_SAFE_COLUMNS: dict[str, set[str]] = {
    "schedules": {
        "game_id",
        "season",
        "game_type",
        "week",
        "gameday",
        "weekday",
        "gametime",
        "away_team",
        "home_team",
        "location",
        "away_rest",
        "home_rest",
        "div_game",
        "roof",
        "surface",
        "stadium",
        "stadium_id",
        "away_coach",
        "home_coach",
        "old_game_id",
        "espn",
        "pfr",
    },
}


def leaky_columns(table: str) -> set[str]:
    """Every column of ``table`` barred from a feature vector."""
    return POST_GAME_COLUMNS.get(table, set()) | CLOSING_LINE_COLUMNS.get(table, set())


def is_feature_safe(table: str, column: str) -> bool:
    """True if ``column`` may appear in a feature vector.

    Unregistered tables pass: absence of an entry means we have not found a
    leak, not that the table has no columns. The registry is a denylist, and it
    is checked by tests rather than trusted to be exhaustive.
    """
    return column not in leaky_columns(table)


def feature_safe_columns(table: str, columns: list[str]) -> list[str]:
    """The subset of ``columns`` that may enter a feature vector.

    Prefers the ALLOWLIST when the table has one, so a column added upstream is
    excluded until someone deliberately admits it. Falls back to removing the
    denylist for tables without an allowlist — weaker, and the reason the
    allowlist exists for the table a modeller actually reaches for.
    """
    allow = FEATURE_SAFE_COLUMNS.get(table)
    if allow is not None:
        return [c for c in columns if c in allow]
    leaky = leaky_columns(table)
    return [c for c in columns if c not in leaky]


def assert_no_leaky_columns(table: str, columns: list[str]) -> None:
    """Raise if any of ``columns`` may not enter a feature vector."""
    leaky = sorted(set(columns) & leaky_columns(table))
    if leaky:
        raise ValueError(
            f"{table!r} columns {leaky} cannot enter a feature vector: they are "
            f"not knowable before kickoff. Outcomes are never usable; closing "
            f"lines are available for CLV grading via "
            f"tiers.CLOSING_LINE_COLUMNS, not as features. "
            f"See pipeline/nfl/tiers.py."
        )
