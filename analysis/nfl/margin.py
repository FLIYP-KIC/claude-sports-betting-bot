"""Rating edge -> expected margin, in POINTS: the scale, and the constant on top.

WHY THIS EXISTS. Every number P2a through P2c reported is a CORRELATION, and
correlation is invariant under ``x -> a*x + b`` for a > 0. That was deliberate
— those phases modelled ordering, not points. But it means the instrument
could not see either of the two quantities this module supplies:

    margin = hfa + points_per_rating * edge

because ``points_per_rating`` is exactly that ``a`` and ``hfa`` is exactly that
``b``. Measured on the shipped model, corr(edge + c, result) is +0.3650997432
for c = 0, 2.3, 100 and -50 — identical to ten decimal places. So P2d's first
job was not to model home advantage but to build the eye that can see it.

WHAT THIS IS NOT. A conditional MEAN, not a distribution. P3 owes the margin
PMF with its spikes at |3| and |7|, sigma ~= 14.2, totals, and the derivation
of every market from them. Nothing here prices a bet.

THE CONSTANT IS FITTED, NEVER IMPORTED. MASTER_NOTES records a league home
advantage of ~2.3 points and that number is deliberately not used here: it was
measured over 2002-2019 AND 2021-2025, and 2021-2025 is the holdout. Importing
it would be a leak that reads like prudence. What ships is fitted on the
tuning window alone, and `fit_scale` raises rather than accept a holdout row.

HOME ADVANTAGE IS A CONSTANT, MEASURED AND NOT ASSUMED. See `hfa_components`.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from . import backtest

# 2020 was played in empty or near-empty stadiums, and it is the only season
# in the modern record that was. Measured 2026-08-15: HFA was +0.17 that year
# against +2.41 in 2011-2019 and +2.25 in 2021-2025. It sits inside the tuning
# window, so leaving it in drags the fitted constant from 1.87 to 1.45 — a
# 0.43-point error in the one coefficient this module exists to get right.
#
# This is an exclusion on a KNOWN exogenous fact about the tuning window, not
# a choice made by looking at the holdout. That distinction is the whole
# difference between a covariate and a peek.
EMPTY_STADIUM_SEASONS = (2020,)

# Mirrors fit.HOLDOUT_SEASONS. Duplicated as a default rather than imported so
# that `fit_scale` has no reason to import the parameter search, and stated
# rather than implied so the guard below is legible at the call site.
HOLDOUT_SEASONS = (2021, 2025)


@dataclass(frozen=True)
class MarginParams:
    """The two coefficients correlation is blind to."""

    hfa: float                # points, when two equally rated teams meet
    points_per_rating: float  # points per unit of rating edge

    def __post_init__(self) -> None:
        for name in ("hfa", "points_per_rating"):
            value = getattr(self, name)
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError(f"{name} must be finite, got {value!r}")
        if self.points_per_rating == 0.0:
            raise ValueError(
                "points_per_rating of 0 predicts the same margin for every "
                "game, which is a rating switched off rather than a scale. A "
                "NEGATIVE value is allowed: it means the rating is "
                "anti-predictive, which is a result worth reporting honestly "
                "rather than a state worth forbidding."
            )


def fit_scale(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
) -> MarginParams:
    """Least squares of realised margin on rating edge, over TUNING games only.

    The holdout guard is structural, not advisory: a frame carrying even one
    season inside ``holdout`` raises. `fit.py` enforces the same direction for
    the filter's parameters by handing `select` a mapping it cannot widen;
    this is the same idea for a frame, which can be.
    """
    for column in ("season", "edge", "result"):
        if column not in priced.columns:
            raise ValueError(
                f"fit_scale needs a {column!r} column; the frame carries "
                f"{sorted(priced.columns)}. Pass the output of "
                "backtest.rating_edges()."
            )
    lo, hi = holdout
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_scale was handed games from held-out season(s) {leaked}. The "
            "scale and the home-field constant would then be fitted on the "
            "games they are later reported on, which is the P2a mistake in "
            "different clothes."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a line needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    edge = backtest.require_finite(frame, "edge")
    result = backtest.require_finite(frame, "result")
    # DEGENERACY IS TESTED ON THE STORED VALUES, not on a derived sum, which
    # is the same test `correlation()` makes and for the same reason. Measured
    # 2026-08-21: polars sums Float64 pairwise, so the mean of three stored
    # 0.1s is 0.10000000000000002, every deviation is -1.39e-17 instead of
    # 0.0, and the sum of their squares is 5.78e-34. A `spread == 0.0` guard
    # therefore does not fire on a perfectly degenerate rating, and the slope
    # becomes a real division by a denormal — 0.0 when the margins happen to
    # be constant too, and astronomically large when they are not. Either one
    # then multiplies every edge into a price.
    if edge.n_unique() < 2:
        raise ValueError(
            f"`edge` takes one value across all {frame.height} games, so the "
            "slope is undefined rather than flat. Dividing by the spread here "
            "would produce a number that propagates into every price."
        )
    mean_edge, mean_result = edge.mean(), result.mean()
    spread = float(((edge - mean_edge) ** 2).sum())
    slope = float(((edge - mean_edge) * (result - mean_result)).sum()) / spread
    return MarginParams(
        hfa=float(mean_result) - slope * float(mean_edge),
        points_per_rating=slope,
    )


def predict(
    priced: pl.DataFrame,
    params: MarginParams,
    column: str = "predicted",
) -> pl.DataFrame:
    """``priced`` with a points prediction added, leaving ``edge`` untouched.

    A new column rather than a rewrite, for the reason `qb.apply_to` keeps
    `qb_adjustment`: a price that cannot be decomposed cannot be explained,
    and P4 will ask how much of an edge came from where.
    """
    if column in priced.columns:
        raise ValueError(
            f"{column!r} is already a column of the priced frame. Overwriting "
            "it would silently discard whichever prediction got there first, "
            "and both would keep reading like the current one."
        )
    backtest.require_finite(priced, "edge")
    return priced.with_columns(
        (params.hfa + params.points_per_rating * pl.col("edge")).alias(column)
    )
