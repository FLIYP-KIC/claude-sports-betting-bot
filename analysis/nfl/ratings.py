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
# Measured: the previous cap of 25 was ALWAYS the exit condition — the
# tolerance never bound, on any season or walk-forward week, because the solve
# needs 27-28 passes. A cap that always fires is not a guard, it is an
# undocumented iteration count. 100 leaves real headroom, and an unconverged
# exit now raises instead of silently returning a partial answer.
_MAX_ITERATIONS = 100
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
    if "epa" in df.columns:
        bad = df.filter(pl.col("epa").is_infinite() | pl.col("epa").is_nan()).height
        if bad:
            # Not dropped: a silently discarded play is a silently wrong
            # rating. Measured 2026-08-20: real pbp has zero non-finite EPA on
            # early downs across five seasons, so this firing means the source
            # changed, and that is worth stopping for.
            raise ValueError(
                f"{bad} play(s) carry a non-finite epa. A NaN propagates into "
                "the rating, which then looks like a number and reaches every "
                "price downstream. Investigate the source rather than dropping."
            )
    return df.filter(
        pl.col("down").is_in(EARLY_DOWNS)
        & pl.col("play_type").is_in(SCRIMMAGE_PLAYS)
        & pl.col("posteam").is_not_null()
        & pl.col("defteam").is_not_null()
    )


# League-average early-down pass/run success rate, measured 2021-2025
# (0.4361, season range 0.4257-0.4397). Centring here means a split reads as
# "above/below average" rather than carrying a constant offset. The exact value
# cancels in team_rating (offense and defense centre against each other), so it
# affects how an individual split READS, not what the rating computes.
LEAGUE_SUCCESS_RATE = 0.4361


def composite(epa, success_rate):
    """Blend EPA/play with success rate into one efficiency number.

    Polymorphic over floats and polars expressions, so `_side` uses this exact
    function rather than a copy — a copy is how the tested version and the live
    version drift apart without anything failing.
    """
    return (1 - SUCCESS_WEIGHT) * epa + SUCCESS_WEIGHT * (
        success_rate - LEAGUE_SUCCESS_RATE
    )


def _side(df: pl.DataFrame, team_col: str, sign: float) -> pl.DataFrame:
    """Composite per (team, play_type) for one side of the ball."""
    grouped = df.group_by([team_col, "play_type"]).agg(
        pl.col("epa").mean().alias("epa"),
        pl.col("success").mean().alias("sr"),
        pl.len().alias("plays"),
    )
    # Calls composite() rather than reimplementing it. They had drifted apart
    # invisibly: composite() had no production caller, so every test of it was
    # testing dead code while the live formula sat inline here, untested.
    return grouped.with_columns(
        (sign * composite(pl.col("epa"), pl.col("sr"))).alias("value")
    ).rename({team_col: "team"})


def _pivot(side: pl.DataFrame, pass_name: str, rush_name: str) -> pl.DataFrame:
    """Wide splits plus the play counts behind them.

    The counts were previously computed in _side and dropped here — one layer
    too early. Without them nothing downstream can shrink a small sample, and a
    team with three early-down plays rates as confidently as one with three
    hundred. P2b's state-space layer needs exactly this to weight its updates.
    """
    wide = side.pivot(on="play_type", index="team", values="value")
    counts = side.pivot(on="play_type", index="team", values="plays")
    for src, dst in (("pass", pass_name), ("run", rush_name)):
        wide = (
            wide.rename({src: dst})
            if src in wide.columns
            else wide.with_columns(pl.lit(0.0).alias(dst))
        )
        cname = f"{dst}_plays"
        counts = (
            counts.rename({src: cname})
            if src in counts.columns
            else counts.with_columns(pl.lit(0, dtype=pl.UInt32).alias(cname))
        )
    return wide.select(["team", pass_name, rush_name]).join(
        counts.select(["team", f"{pass_name}_plays", f"{rush_name}_plays"]),
        on="team", how="left",
    )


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
    """Four-way splits adjusted for schedule strength, on BOTH sides.

    Raw EPA rewards an easy schedule. Each iteration re-derives offense from
    EPA credited back for the defenses faced, and defense from EPA debited for
    the offenses faced — both computed from the ORIGINAL play EPA using the
    previous iteration's ratings.

    That last detail is the whole correctness of it. An earlier version mutated
    one frame and recomputed both sides from it, so each defensive rating was
    derived from EPA its own previous rating had already adjusted — a per-team
    self-recursion, not a schedule solve. Measured: two defenses with identical
    raw allowed EPA, one having faced only elite offenses and the other only
    terrible ones, came out bit-identical. The defensive splits carried no
    schedule information at all while being labelled adjusted.
    """
    plays = early_downs(df)
    if plays.is_empty():
        return raw_splits(plays)

    current = raw_splits(plays)
    for iteration in range(_MAX_ITERATIONS):
        strength = current.select(
            pl.col("team"),
            ((pl.col("pass_off") + pl.col("rush_off")) / 2).alias("_off"),
            ((pl.col("pass_def") + pl.col("rush_def")) / 2).alias("_def"),
        )

        # Offense: credit back what the defenses faced suppressed.
        off_view = plays.join(
            strength.select(pl.col("team").alias("defteam"), pl.col("_def")),
            on="defteam", how="left",
        ).with_columns((pl.col("epa") + pl.col("_def").fill_null(0.0)).alias("epa"))

        # Defense: debit what the offenses faced would have gained anyway.
        def_view = plays.join(
            strength.select(pl.col("team").alias("posteam"), pl.col("_off")),
            on="posteam", how="left",
        ).with_columns((pl.col("epa") - pl.col("_off").fill_null(0.0)).alias("epa"))

        off = _pivot(_side(off_view, "posteam", 1.0), "pass_off", "rush_off")
        dfn = _pivot(_side(def_view, "defteam", -1.0), "pass_def", "rush_def")
        nxt = (
            off.join(dfn, on="team", how="full", coalesce=True)
            .fill_null(0.0)
            .sort("team")
        )

        joined = nxt.join(current, on="team", how="inner", suffix="_prev")
        deltas = [
            joined.select((pl.col(c) - pl.col(f"{c}_prev")).abs().max()).item()
            for c in ("pass_off", "rush_off", "pass_def", "rush_def")
        ]
        worst = max((d for d in deltas if d is not None), default=0.0)
        current = nxt
        if worst < _TOLERANCE:
            return current

    raise RuntimeError(
        f"opponent adjustment did not converge in {_MAX_ITERATIONS} iterations "
        f"(residual {worst:.2e} > {_TOLERANCE:.0e}). Returning a partial solve "
        "would be a silently wrong rating, so this raises instead."
    )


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
