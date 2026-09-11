"""Does an ``|M|``-dependent conditional for ``P(T | M)`` earn its place?

Task 1 measured that the score lattice ALONE — parity plus the floor
``total >= abs(margin)`` — induces a correlation between ``|M|`` and ``T`` of
**+0.1150** (pooled, as shipped) or **+0.1011** (pooled, both marginals
calibrated to the tuning window) against a REALISED **+0.0745** (bootstrap sd
0.0127, 95% CI [0.0502, 0.0992]) — a gap of roughly **1.7-2.1 sigma**,
marginal rather than settled, but consistently in the direction of the
lattice OVER-explaining the dependence, not under-explaining it. See
``joint.py`` and MASTER_NOTES 2026-09-09.

That is the premise this module tests: does a fitted ``|M|``-dependent sigma
multiplier on ``P(T | M)`` earn its place over the flat conditional the joint
already ships, or does the lattice already account for everything real?

``BandedConditional`` stores a POOLED sigma for the total residual (fitted on
TUNING alone, the way ``total.fit_scale`` fits the total's mean) and a
per-band MULTIPLIER on that pooled sigma, banded by ``|predicted margin|``.
A flat conditional is exactly this object with every multiplier at 1.0 — the
null model the module's docstring says is expected to win.

THE BAND EDGES ARE THE SHIPPED MARGIN SHAPE'S OWN, (3.0, 7.0), rather than a
fresh choice, because Task 1's review measured that the lattice-induced
dependence inherits a discontinuity from `shape_fit.shipped_shape()`'s own
non-monotone sigma (17.5675 / 14.7325 / 13.0176 — band 0 is WIDER than band
1): corr(|M|, T) at a fixed total mean and sigma runs 0.10826 at |spread|=2.90,
DROPS to 0.09163 at 3.00, then climbs back to 0.11215 at 6.90 and 0.11119 at
7.00. A term fitted as though that relationship were smooth would be fit
against a quantity that is neither monotone nor continuous on the window that
matters; reusing the shipped shape's own edges at least puts the discontinuity
where the margin shape already has one, rather than inventing a second one
the margin side has no matching seam for.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import polars as pl

from . import backtest
from .distribution import FITTED as MARGIN_FITTED
from .total import EMPTY_STADIUM_SEASONS, HOLDOUT_SEASONS

# The shipped margin shape's own band edges — see the module docstring for
# why this module does not choose its own.
BAND_EDGES: tuple[float, ...] = MARGIN_FITTED["band_edges"]


@dataclass(frozen=True)
class BandedConditional:
    """A pooled total-residual sigma, plus one multiplier on it per band of
    ``|predicted margin|``. Returned by `fit_conditional_bands` and built
    directly by `flat_conditional` for the null model — see either for the
    reasoning; this object is deliberately just the numbers.
    """

    pooled_sigma: float
    edges: tuple[float, ...]
    multipliers: tuple[float, ...]

    def __post_init__(self) -> None:
        if not math.isfinite(self.pooled_sigma) or self.pooled_sigma <= 0.0:
            raise ValueError(
                f"pooled_sigma must be finite and positive, got "
                f"{self.pooled_sigma!r}. A non-positive sigma makes every "
                "band's dispersion a division by zero or a negative width."
            )
        if len(self.multipliers) != len(self.edges) + 1:
            raise ValueError(
                f"{len(self.edges)} edges define {len(self.edges) + 1} bands "
                f"but {len(self.multipliers)} multipliers were given."
            )
        for j in range(1, len(self.edges)):
            if self.edges[j] <= self.edges[j - 1]:
                raise ValueError(
                    f"edges are not strictly increasing at {j}: "
                    f"{self.edges[j - 1]} then {self.edges[j]}. A band that "
                    "cannot be reached is a multiplier that is never used."
                )
        for edge in self.edges:
            if not math.isfinite(edge):
                raise ValueError(
                    f"edge {edge!r} is not finite. `sigma_for` compares "
                    "`abs_predicted_margin < edge`, and every comparison "
                    "against NaN is False, so a NaN edge would pass both "
                    "the ordering check above and the negativity check "
                    "below and leave its band's multiplier permanently "
                    "unreachable rather than raising."
                )
            if edge < 0.0:
                raise ValueError(
                    f"edge {edge} is negative, so it cuts a variable "
                    "(|predicted margin|) that is always non-negative and "
                    "produces an unreachable band."
                )
        for index, value in enumerate(self.multipliers):
            if not math.isfinite(value) or value <= 0.0:
                raise ValueError(
                    f"multipliers[{index}] is {value!r}. A non-positive "
                    "multiplier makes that band's sigma zero or negative, "
                    "and a zero-or-negative sigma is a point mass or an "
                    "invalid distribution, not a wide or narrow one."
                )

    def sigma_for(self, abs_predicted_margin: float) -> float:
        """The total's sigma at this ``|predicted margin|``.

        Raises on a negative input for the same reason
        `shape_fit.BandedShape.shape_for` does: this conditioning variable is
        an ABSOLUTE predicted margin by construction, and a signed one would
        let the band carry direction, which is location information a
        dispersion multiplier may never see.
        """
        if not math.isfinite(abs_predicted_margin):
            raise ValueError(
                f"the conditioning value is {abs_predicted_margin!r}."
            )
        if abs_predicted_margin < 0.0:
            raise ValueError(
                f"the conditioning value {abs_predicted_margin} is negative. "
                "This variable is an ABSOLUTE predicted margin by "
                "construction; a signed one would let the band carry "
                "direction, which is the location information a dispersion "
                "multiplier may never see."
            )
        for edge, multiplier in zip(self.edges, self.multipliers):
            if abs_predicted_margin < edge:
                return self.pooled_sigma * multiplier
        return self.pooled_sigma * self.multipliers[-1]


def flat_conditional(pooled_sigma: float,
                     edges: tuple[float, ...] = BAND_EDGES) -> BandedConditional:
    """The null model: every band gets the SAME sigma. What "flat wins" means.

    Not a special case inside `BandedConditional` — a flat conditional IS a
    `BandedConditional` whose multipliers are all 1.0, so scoring "flat vs
    fitted" is scoring the same object under two different multiplier
    tuples, not two different code paths that could quietly drift apart.
    """
    return BandedConditional(
        pooled_sigma=pooled_sigma, edges=edges, multipliers=(1.0,) * (len(edges) + 1)
    )


def fit_conditional_bands(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
) -> BandedConditional:
    """Sigma multipliers for P(T | M), banded by |predicted margin|.

    THE NULL MODEL IS FLAT, AND FLAT IS EXPECTED TO WIN. The lattice constraint
    alone induces corr(|M|, T) = +0.1150 pooled as shipped (+0.1011 pooled,
    both marginals calibrated) in Task 1's measurement across the real game
    set, against a realised +0.0745 (bootstrap sd 0.0127) — a gap of roughly
    1.7-2.1 sigma, so a fitted term has little left to capture, and may have
    to push NEGATIVE to correct an overshoot. Anything this finds that is
    large and positive is a bug or an overfit, not a discovery.

    THE CONDITIONER IS THE PREDICTED MARGIN, NEVER THE REALISED ONE. This repo
    has twice reversed a conclusion on exactly this: sigma(margin) by tercile of
    the REALISED total is monotone (+2.76) and by tercile of `total_line` is
    flat (+0.43); corr(plays, total) is 0.3282 same-game and 0.0711 prior-week.
    A conditioner measured on the outcome beats one measured on the market every
    time, and means nothing.

    Refuses a holdout row, exactly as `margin.fit_scale` and `total.fit_scale`
    do — the structural refusal, not a filter a caller can forget.
    """
    # ``priced`` needs `season`, `predicted` (margin.predict()'s own column —
    # never `spread_line`, never the realised margin), `total` (the realised
    # game total) and `predicted_total` (total.predict()'s own column). Fixed
    # names rather than parameters, matching the plan's own signature above:
    # this function has exactly the two arguments the plan gives it.
    margin_column, total_column, predicted_total_column = (
        "predicted", "total", "predicted_total",
    )
    edges, exclude_seasons = BAND_EDGES, EMPTY_STADIUM_SEASONS
    for column in ("season", margin_column, total_column, predicted_total_column):
        if column not in priced.columns:
            raise ValueError(
                f"fit_conditional_bands needs a {column!r} column; the frame "
                f"carries {sorted(priced.columns)}. Pass the output of "
                "margin.predict() and total.predict() over "
                "backtest.total_edges(backtest.rating_edges(backtest.total_games()))."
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
            f"{hi}) matches nothing and the leak check below passes vacuously. "
            "fit.assert_disjoint rejects a backwards window first, for exactly "
            "this reason."
        )
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_conditional_bands was handed games from held-out season(s) "
            f"{leaked}. The pooled sigma and the per-band multipliers would "
            "then be fitted on the games they are later reported on, which is "
            "the P2a mistake in different clothes."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a sigma needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    backtest.require_finite(frame, total_column)
    backtest.require_finite(frame, predicted_total_column)
    backtest.require_finite(frame, margin_column)
    residual = (
        frame.select((pl.col(total_column) - pl.col(predicted_total_column))
                     .alias("_residual"))
        ["_residual"]
    )
    pooled_sigma = residual.std()
    if pooled_sigma is None or not math.isfinite(pooled_sigma) or pooled_sigma <= 0.0:
        raise ValueError(
            f"the pooled total residual has sd {pooled_sigma!r} over "
            f"{frame.height} games, which is not a usable dispersion. A "
            "constant residual — every game predicted exactly right, or every "
            "game predicted with the same error — is not what real data "
            "produces and would make every band's multiplier a division by "
            "zero."
        )
    abs_margin = frame.select(pl.col(margin_column).abs().alias("_abs_margin"))["_abs_margin"]
    multipliers: list[float] = []
    for lower, upper in zip((0.0,) + edges, edges + (math.inf,)):
        mask = (abs_margin >= lower) & (abs_margin < upper) if math.isfinite(upper) \
            else (abs_margin >= lower)
        band = frame.filter(mask)
        if band.height < 2:
            raise ValueError(
                f"band [{lower}, {upper}) of |{margin_column}| holds "
                f"{band.height} games. An empty or single-game band fits "
                "noise and then prices with it; widen the edges rather than "
                "letting it through."
            )
        band_residual = (
            band.select((pl.col(total_column) - pl.col(predicted_total_column))
                        .alias("_residual"))
            ["_residual"]
        )
        band_sigma = band_residual.std()
        if band_sigma is None or not math.isfinite(band_sigma) or band_sigma <= 0.0:
            raise ValueError(
                f"band [{lower}, {upper}) of |{margin_column}| has residual sd "
                f"{band_sigma!r}, which is not a usable dispersion."
            )
        multipliers.append(float(band_sigma) / float(pooled_sigma))
    return BandedConditional(
        pooled_sigma=float(pooled_sigma), edges=tuple(edges),
        multipliers=tuple(multipliers),
    )
