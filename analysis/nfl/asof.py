"""Point-in-time ratings: what we knew before a given week kicked off.

The rating math in ratings.py has no clock on purpose. This module is the
only place that decides which plays existed yet, so the guarantee lives in
one function rather than being re-derived at every call site.

`pbp` is Tier A — every row is anchored to a game with a date — so a
point-in-time view is a filter, not a snapshot lookup. That is exactly what
Tier A means, and it is why pbp is not in the daily capture set.
"""
from __future__ import annotations

import polars as pl

from . import ratings


def plays_through(df: pl.DataFrame, season: int, week: int) -> pl.DataFrame:
    """Every play from before ``week`` of ``season`` kicked off.

    STRICTLY earlier: rating a Week 5 game uses Weeks 1-4, because Week 5 has
    not been played when the bet is placed. Earlier seasons are included whole.
    """
    if df.is_empty():
        return df
    return df.filter(
        (pl.col("season") < season)
        | ((pl.col("season") == season) & (pl.col("week") < week))
    )


def ratings_as_of(df: pl.DataFrame, season: int, week: int) -> pl.DataFrame:
    """Opponent-adjusted team ratings as they stood before ``week``."""
    return ratings.team_rating(
        ratings.opponent_adjusted(plays_through(df, season, week))
    )
