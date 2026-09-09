"""Rating contraction -> expected TOTAL, in points: the scale and the constant.

WHY THIS EXISTS, and why it is not `margin.py` with a sign flipped. The state
filter tracks four per-play efficiency slots per team, and `ratings.team_rating`
contracts them in the MARGIN direction — a team's own offense plus its own
defense, because both help that team win. A total wants the other contraction:
both offenses against both defenses, with defense taken OFF rather than added.
`backtest.total_edges` forms it; this module turns it into points.

    total = base + points_per_rating * total_edge

WHAT THIS IS NOT. A conditional MEAN, not a distribution. Nothing here prices a
bet, and P3b-1 Task 3 owes the PMF.

PACE IS THE KNOWN GAP, AND IT IS MEASURED RATHER THAN ASSUMED AWAY. Margin is
roughly pace-invariant: both teams get about the same number of drives, so a
slow game shrinks both sides and leaves the difference alone. A total is
efficiency TIMES pace, and there pace multiplies. The filter carries no pace —
`plays` enters `state.run_filter` only as the Kalman update weight and is never
tracked. Measured 2026-09-08 over 2015-2020 REG (n=1,536): plays per game has
sd 9.0 about a mean of 126.1, and corr(plays, total) is 0.3282, R^2 = 0.108.
For scale, the whole margin model correlates 0.3655 with the margin.

So an efficiency-only contraction is blind to a real component of the total,
and `scripts/nfl_total_fit.py` reports the efficiency-only fit against an
efficiency-plus-pace fit rather than choosing between them silently. Whatever
that comparison says, `state.FilterParams` is NOT refitted here: a pace term,
if it earns its place, is computed outside the filter.

THE CONSTANT IS FITTED, NEVER IMPORTED, for the same reason `margin.py` refuses
to import the league HFA: the mean total over 2021-2025 is 45.1102 and that
window is the holdout. `fit_scale` raises rather than accept a holdout row.

2020 IS EXCLUDED, AND FOR TOTALS THAT IS NOW MEASURED RATHER THAN INHERITED.
`margin.py` excludes it because empty stadiums removed home advantage. That
argument says nothing about totals, so it was re-measured: mean total in 2020
was 49.7250 against 45.3771 in 2011-2019 and 45.1102 in 2021-2025 — a 4.35
point outlier, larger in relative terms than the HFA effect that justified the
exclusion in the first place. It sits inside the tuning window, so leaving it
in would drag the fitted constant upward off a season nothing else resembles.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from . import backtest

# Re-stated rather than imported from margin.py, for the reason margin.py
# re-states them rather than importing from fit.py: the guard below should be
# legible at the call site, and a shared constant that moves for one caller's
# reason would move silently for the other's.
EMPTY_STADIUM_SEASONS = (2020,)
HOLDOUT_SEASONS = (2021, 2025)


# What scripts/nfl_total_fit.py chose on 2026-09-09, recorded with the
# CONDITIONS that produced it. Fitted on 2016-2020 excluding 2020, then scored
# ONCE on 2021-2025 (REG, weeks 2-18, n=1,279).
#
# THE HOLDOUT SAYS THE MODEL LOSES TO THE MARKET, by 0.2867 points per game:
#
#   efficiency only          MAE 10.5994
#   efficiency + pace        MAE 10.6532   <- WORSE, see below
#   market (total_line)      MAE 10.3127
#   constant (tuning mean)   MAE 10.9311
#
# It beats a constant, so the contraction carries real signal — corr held out
# is +0.1634, and the market itself correlates +0.6912 with it on tuning, which
# is the independent evidence the sign and weighting are right. But it does not
# beat the close. The margin model loses by 0.57; this loses by 0.29, so the
# total is CLOSER to the market than the margin is, not better than it.
#
# PACE WAS TESTED AND REJECTED, and the evidence that motivated it was
# hindsight. See MASTER_NOTES 2026-09-09.
FITTED = {
    "base": 42.3512,
    "points_per_rating": 25.8638,
    "tune_seasons": (2016, 2020),
    "exclude_seasons": (2020,),
    "holdout_seasons": (2021, 2025),
    "holdout_n": 1279,
    "holdout_mae": 10.5994,
    "market_mae": 10.3127,
    "holdout_corr": 0.1634,
}


@dataclass(frozen=True)
class TotalParams:
    """``total = base + points_per_rating * total_edge``.

    A conditional MEAN, not a distribution — Task 3 owes the PMF. Fitted on the
    tuning window alone; `fit_scale` raises rather than accept a holdout row,
    exactly as `margin.fit_scale` does, because a scale fitted on the games it
    is later reported on is the P2a mistake in different clothes.

    `base` rather than `hfa`: the constant here is the league's baseline
    scoring level, not a home-field term. Home advantage moves the MARGIN and
    very nearly cancels out of the total, which is the whole reason these are
    two modules and not one with a flag.
    """

    base: float = FITTED["base"]
    points_per_rating: float = FITTED["points_per_rating"]

    def __post_init__(self) -> None:
        """The guards `MarginParams` carries, which the first draft of this
        module dropped in the copy while its docstring claimed to mirror it.

        A zero slope is a rating switched OFF, not a flat one: it predicts the
        same total for every game in the league, and it does so while still
        returning a number that reads like a price. NaN is worse — `predict`
        checks `require_finite` on the EDGE and never on the params, so NaN
        coefficients produce a full column of plausible-looking NaN.

        Latent while the fit supplies these (the real fit gives +25.84), which
        is exactly why it matters: Task 7 pins FITTED constants into these
        defaults BY HAND, and that is the moment the guard exists to catch.
        """
        for name, value in (("base", self.base),
                            ("points_per_rating", self.points_per_rating)):
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError(
                    f"{name} must be finite, got {value}. It would reach every "
                    "predicted total and produce a column of numbers that still "
                    "read like prices."
                )
        if self.points_per_rating == 0.0:
            raise ValueError(
                "points_per_rating of 0 predicts the same total for every game, "
                "which is a rating switched off rather than a scale. "
                f"base={self.base}."
            )


def fit_scale(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
    edge_column: str = "total_edge",
    response_column: str = "total",
) -> TotalParams:
    """Least squares of the realised total on the contraction, TUNING only.

    The holdout guard is structural, not advisory: a frame carrying even one
    season inside ``holdout`` raises, and a backwards window raises BEFORE the
    membership test — `margin.fit_scale` records the measurement that made that
    ordering necessary, where holdout=(2025, 2021) matched nothing and let a
    fit run on pure holdout data without complaint.
    """
    for column in ("season", edge_column, response_column):
        if column not in priced.columns:
            raise ValueError(
                f"fit_scale needs a {column!r} column; the frame carries "
                f"{sorted(priced.columns)}. Pass the output of "
                "backtest.total_edges() over backtest.total_games()."
            )
    if priced["season"].null_count():
        raise ValueError(
            f"`season` is null in {priced['season'].null_count()} of "
            f"{priced.height} games. Both filters below compare against it and "
            "a null comparison is null, so those rows would be dropped from the "
            "fit by the season exclusion AND skipped by the leak check — "
            "neither counted nor checked, and silent either way."
        )
    lo, hi = holdout
    if lo > hi:
        raise ValueError(
            f"the holdout window {holdout} runs backwards, so is_between({lo}, "
            f"{hi}) matches nothing and the leak check below passes vacuously."
        )
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_scale was handed games from held-out season(s) {leaked}. The "
            "scale and the baseline would then be fitted on the games they are "
            "later reported on, which is the P2a mistake in different clothes."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a line needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    edge = backtest.require_finite(frame, edge_column)
    response = backtest.require_finite(frame, response_column)
    # Degeneracy is tested on the STORED values, not a derived sum — the same
    # test `margin.fit_scale` makes and for the same measured reason: polars
    # sums Float64 pairwise, so a `spread == 0.0` guard does not fire on a
    # perfectly degenerate rating and the slope becomes a division by a
    # denormal that then multiplies every edge into a price.
    if edge.n_unique() < 2:
        raise ValueError(
            f"`{edge_column}` takes one value across all {frame.height} games, "
            "so the slope is undefined rather than flat. Dividing by the spread "
            "here would produce a number that propagates into every price."
        )
    mean_edge, mean_response = edge.mean(), response.mean()
    spread = float(((edge - mean_edge) ** 2).sum())
    slope = float(((edge - mean_edge) * (response - mean_response)).sum()) / spread
    return TotalParams(
        base=float(mean_response) - slope * float(mean_edge),
        points_per_rating=slope,
    )


def predict(
    priced: pl.DataFrame,
    params: TotalParams,
    edge_column: str = "total_edge",
    column: str = "predicted_total",
) -> pl.DataFrame:
    """``priced`` with a total prediction added, leaving the edge untouched.

    A new column rather than a rewrite, for the reason `margin.predict` and
    `qb.apply_to` do the same: a price that cannot be decomposed cannot be
    explained, and P4 will ask how much of an edge came from where.
    """
    if column in priced.columns:
        raise ValueError(
            f"{column!r} is already a column of the priced frame. Overwriting "
            "it would silently discard whichever prediction got there first, "
            "and both would keep reading like the current one."
        )
    backtest.require_finite(priced, edge_column)
    return priced.with_columns(
        (params.base + params.points_per_rating * pl.col(edge_column)).alias(column)
    )
