"""PRIVATE raw reads. Nothing outside pipeline/nfl/features/ may import this.

Enforced by tests/test_nfl_import_boundary.py, which AST-scans every module in
the repo. Python cannot make the wrong import impossible, only loud — the AST
test IS the enforcement, and it is named here so nobody mistakes the leading
underscore for a guarantee.

Everything in this module returns data with NO point-in-time filtering applied.
That is precisely why it is private: an unfiltered read is the leak this phase
exists to prevent, and the only legitimate consumer is as_of(), which applies
the filter.
"""
from __future__ import annotations

import polars as pl

from .. import nflverse, snapshot, tiers


def load_schedules() -> pl.DataFrame:
    """Raw schedules. Tier A, but carries outcomes and closing lines."""
    return nflverse.load_table("schedules")


def game_context(game_id: str) -> dict:
    """Pre-game context for ``game_id``, leaky columns removed.

    Raises KeyError for an unknown game — that is a programming error, not a
    runtime condition.
    """
    df = load_schedules()
    row = df.filter(pl.col("game_id") == game_id)
    if row.is_empty():
        raise KeyError(f"unknown game_id: {game_id!r}")

    keep = tiers.feature_safe_columns("schedules", row.columns)
    tiers.assert_no_leaky_columns("schedules", keep)  # belt and braces
    return row.select(keep).to_dicts()[0]


def injuries_as_of(ts) -> pl.DataFrame:
    """Injury rows observed at or before ``ts``. Empty if never captured."""
    return snapshot.read_snapshots("injuries", as_of=ts).collect()
