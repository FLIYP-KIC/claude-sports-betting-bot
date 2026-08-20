"""Layer 1a — opponent-adjusted team strength from play-by-play.

Pure functions over a pbp-shaped frame. No I/O, no network, no point-in-time
logic: the caller decides which plays to pass in, and analysis/nfl/asof.py is
what guarantees those plays were all observable. Keeping the math free of the
clock means it can be tested without a store.

Four design choices, each with a reason:

EARLY DOWNS ONLY (1st and 2nd). Third and fourth down are conversion-or-punt
spots dominated by situation rather than efficiency, and late-game garbage
time is mostly third down.

EPA BLENDED WITH SUCCESS RATE. EPA is explosive-play dominated and therefore
high variance; success rate stabilises faster. The composite beats either
alone in small samples, which is the entire NFL season.

PASS WEIGHTED ABOVE RUSH. Team rushing efficiency is close to noise as a
predictor of future performance.

DEFENSE IS SIGN-FLIPPED so that higher is always better on every one of the
four splits. Leaving it unsigned makes the worst defense look strongest and
flips every margin downstream.
"""
from __future__ import annotations

import polars as pl

# Weight on success rate in the EPA/SR composite. EPA carries the rest.
SUCCESS_WEIGHT = 0.35

# Relative weight of the pass and rush splits in a single team rating.
PASS_WEIGHT = 0.75
RUSH_WEIGHT = 0.25

# Opponent adjustment is a fixed-point iteration: subtract opponent strength,
# recompute, repeat. It converges fast on a connected schedule; the cap is a
# guard against a pathological frame, not a tuning knob.
_MAX_ITERATIONS = 25
_TOLERANCE = 1e-6

EARLY_DOWNS = (1, 2)
SCRIMMAGE_PLAYS = ("pass", "run")


def early_downs(df: pl.DataFrame) -> pl.DataFrame:
    """Early-down scrimmage plays with both teams identified.

    The null-team drop is explicit rather than incidental: pbp carries 33
    distinct posteam values and the 33rd is null. Today's filter happens to
    remove them all, but a rating for team `null` is the kind of bug that
    survives a long time.
    """
    if df.is_empty():
        return df
    return df.filter(
        pl.col("down").is_in(EARLY_DOWNS)
        & pl.col("play_type").is_in(SCRIMMAGE_PLAYS)
        & pl.col("posteam").is_not_null()
        & pl.col("defteam").is_not_null()
    )


def composite(epa: float, success_rate: float) -> float:
    """Blend EPA/play with success rate into one efficiency number.

    Success rate is centred on 0.45 — roughly league average — so the blend
    adds signal rather than a constant offset.
    """
    return (1 - SUCCESS_WEIGHT) * epa + SUCCESS_WEIGHT * (success_rate - 0.45)


def _side(df: pl.DataFrame, team_col: str, sign: float) -> pl.DataFrame:
    """Composite per (team, play_type) for one side of the ball."""
    grouped = df.group_by([team_col, "play_type"]).agg(
        pl.col("epa").mean().alias("epa"),
        pl.col("success").mean().alias("sr"),
        pl.len().alias("plays"),
    )
    return grouped.with_columns(
        (
            sign
            * ((1 - SUCCESS_WEIGHT) * pl.col("epa")
               + SUCCESS_WEIGHT * (pl.col("sr") - 0.45))
        ).alias("value")
    ).rename({team_col: "team"})


def _pivot(side: pl.DataFrame, pass_name: str, rush_name: str) -> pl.DataFrame:
    wide = side.pivot(on="play_type", index="team", values="value")
    for src, dst in (("pass", pass_name), ("run", rush_name)):
        wide = (
            wide.rename({src: dst})
            if src in wide.columns
            else wide.with_columns(pl.lit(0.0).alias(dst))
        )
    return wide.select(["team", pass_name, rush_name])


def raw_splits(df: pl.DataFrame) -> pl.DataFrame:
    """Unadjusted four-way splits: pass/rush × offense/defense.

    Defense is sign-flipped so higher is better on all four.
    """
    plays = early_downs(df)
    if plays.is_empty():
        return pl.DataFrame(
            schema={"team": pl.String, "pass_off": pl.Float64,
                    "rush_off": pl.Float64, "pass_def": pl.Float64,
                    "rush_def": pl.Float64}
        )

    off = _pivot(_side(plays, "posteam", 1.0), "pass_off", "rush_off")
    dfn = _pivot(_side(plays, "defteam", -1.0), "pass_def", "rush_def")
    return (
        off.join(dfn, on="team", how="full", coalesce=True)
        .fill_null(0.0)
        .sort("team")
    )


def opponent_adjusted(df: pl.DataFrame) -> pl.DataFrame:
    """Four-way splits adjusted for schedule strength.

    Raw EPA rewards an easy schedule. This subtracts the opponent's strength
    from every play and re-solves until the ratings stop moving: an offense
    that posted +0.20 against a defense holding everyone else to -0.40 ends up
    rated far above one that posted +0.20 against a defense everyone lights up.
    """
    plays = early_downs(df)
    if plays.is_empty():
        return raw_splits(plays)

    adjusted = plays
    previous: pl.DataFrame | None = None
    for _ in range(_MAX_ITERATIONS):
        current = raw_splits(adjusted)
        if previous is not None:
            joined = current.join(
                previous, on="team", how="inner", suffix="_prev"
            )
            deltas = [
                joined.select((pl.col(c) - pl.col(f"{c}_prev")).abs().max()).item()
                for c in ("pass_off", "rush_off", "pass_def", "rush_def")
            ]
            worst = max((d for d in deltas if d is not None), default=None)
            if worst is not None and worst < _TOLERANCE:
                break
        previous = current

        # Subtract the defense's strength from each offensive play, and the
        # offense's from each defensive play. Defense ratings are already
        # sign-flipped, so a strong defense subtracts a positive amount.
        def_strength = current.select(
            pl.col("team").alias("defteam"),
            ((pl.col("pass_def") + pl.col("rush_def")) / 2).alias("_def_adj"),
        )
        adjusted = (
            plays.join(def_strength, on="defteam", how="left")
            .with_columns(
                (pl.col("epa") + pl.col("_def_adj").fill_null(0.0)).alias("epa")
            )
            .drop("_def_adj")
        )

    return raw_splits(adjusted)


def team_rating(splits: pl.DataFrame) -> pl.DataFrame:
    """One number per team: pass-weighted offense plus defense."""
    if splits.is_empty():
        return splits.with_columns(pl.lit(0.0).alias("rating"))
    return splits.with_columns(
        (
            PASS_WEIGHT * (pl.col("pass_off") + pl.col("pass_def"))
            + RUSH_WEIGHT * (pl.col("rush_off") + pl.col("rush_def"))
        ).alias("rating")
    ).sort("rating", descending=True)
