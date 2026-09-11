"""Fitting `team_score.TeamScoreShape` on TUNE, refusing a holdout row.

Split from `team_score.py` for the same reason `shape_fit.py` was split from
`distribution.py`: `team_score.py` is what a PRICE is made of — the shape and
its guards — while this module is the machinery that FITS one, and it is the
only file in this pair that needs `joint.py`, `polars`, or a season column.
Keeping the split avoids a real import cycle besides: `joint.py` imports
`TeamScoreShape` from `team_score.py` (to build `joint.tilt_team_scores`), and
this module needs `joint.score_joint` to build the base rate a fit is
measured against — putting the fit in `team_score.py` itself would have
`joint.py` importing this module and this module importing `joint.py`.

WHAT "EXPECTED" MEANS HERE, and why it is not the population mean of the
observed scores. Each TUNE game has its OWN margin mean, its OWN margin band
(via `shape_fit.shipped_shape().shape_for(|predicted margin|)`) and its OWN
total mean, so the FLAT joint — no team-score tilt, the model exactly as it
ships going into this task — predicts a slightly different team-score
distribution for every game. The fitter's "expected count" for a score `s` is
the SUM, across every TUNE game, of that game's own flat-joint probability of
a team scoring `s` (`joint.team_marginal`, both sides). The tilt this module
fits is the SHRUNK RATIO of what was actually drawn to what the flat model,
game by game, already expected — not a ratio against a single pooled Normal,
which is what the plan's own headline lift table used and which this module's
docstring flags as a DIFFERENT, looser baseline.

THE FIT IS A SHRUNK RATIO, NOT AN ITERATIVE MLE. `shape_fit.fit_shape` runs a
coordinate ascent to a joint fixed point because sigma and its tilt trade off
against each other and the objective is a single game's full-margin
likelihood. Nothing here trades off against anything else — `total_shape`
and `margin_shape` both arrive ALREADY FITTED (Task 4's own pooled sigma, and
the shipped margin shape), and the team-score tilt is the only free
quantity — so a one-shot EMPIRICAL-BAYES ratio is the right amount of
machinery for what is being asked, not a smaller version of a bigger tool.
For score `s` with observed count `o` and flat-model expected count `e`
(pooled over both team-score draws, summed across the fitting window):

    kappa(s) = (o + shrinkage * e) / (e * (1 + shrinkage))

At `shrinkage = 0` this is the raw empirical lift `o / e` — the unbiased MLE
ratio, and exactly zero at every score that went undrawn, which is precisely
the trap the module docstring in `team_score.py` names. As `shrinkage` grows
the ratio is pulled toward 1.0 (no tilt): it is a WEIGHTED AVERAGE of the raw
lift and 1.0, weighted `1 : shrinkage`. A legal, unobserved score therefore
comes back at `shrinkage / (1 + shrinkage)` — strictly positive for any
finite shrinkage, never the zero a raw ratio would give it. `IMPOSSIBLE_SCORE`
is the one exception, and it is not run through this formula at all: it is
overridden to exactly 0.0 after the loop, for the reason `team_score.py`'s
own docstring gives at length.

SHRINKAGE 0.10, REUSED RATHER THAN CHOSEN FRESH — the same move
`joint_fit.py` makes reusing the shipped margin shape's own band edges rather
than fitting new ones: `shape_fit.KAPPA_SHRINKAGE` is this repo's one existing
precedent for how hard to pull a key-number-style tilt toward its own null
model, and this fit has no larger tuning budget than Task 4's did to justify
inventing a second number that plays the same role.
"""
from __future__ import annotations

import math

import polars as pl

from . import backtest, joint, shape_fit
from .team_score import KEY_LOW, KEY_SPAN, IMPOSSIBLE_SCORE, TeamScoreShape, key_index
from .total import EMPTY_STADIUM_SEASONS, HOLDOUT_SEASONS
from .total_distribution import TotalShape

# Reused from `shape_fit.py` rather than chosen fresh — see the module
# docstring.
TEAM_SCORE_SHRINKAGE = shape_fit.KAPPA_SHRINKAGE

# The shipped margin shape, evaluated once at import time. `shape_fit.
# BandedShape` is a frozen dataclass, so a module-level default built from it
# cannot be mutated out from under a later call the way a mutable default
# argument could.
_SHIPPED_MARGIN_SHAPE = shape_fit.shipped_shape()


def fit_team_tilt(
    priced: pl.DataFrame,
    total_shape: TotalShape,
    margin_shape: shape_fit.BandedShape = _SHIPPED_MARGIN_SHAPE,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
    shrinkage: float = TEAM_SCORE_SHRINKAGE,
) -> TeamScoreShape:
    """The shrunk lift of realised team scores over the flat joint's own
    prediction, fitted on TUNING games only.

    ``priced`` needs `season`, `predicted` (margin.predict()'s own column —
    never `spread_line`, never the realised margin), `predicted_total`
    (total.predict()'s own column — never `total_line`), `home_score` and
    `away_score`. ``total_shape`` is the FLAT total shape to build each
    game's base joint from — Task 4's own pooled sigma
    (`joint_fit.fit_conditional_bands(tune).pooled_sigma`, wrapped in
    `total_distribution.flat_shape`), not chosen or refit here, because the
    banded `|M|`-term Task 4 tried on top of it did not earn its place and
    flat is what ships going into this task.

    Refuses a holdout row, exactly as `margin.fit_scale`, `total.fit_scale`
    and `joint_fit.fit_conditional_bands` do — the structural refusal, not a
    filter a caller can forget.
    """
    required = ("season", "predicted", "predicted_total", "home_score", "away_score")
    missing = [c for c in required if c not in priced.columns]
    if missing:
        raise ValueError(
            f"fit_team_tilt needs {missing}; the frame carries "
            f"{sorted(priced.columns)}. Pass margin.predict() and "
            "total.predict() applied to backtest.total_edges(backtest."
            "rating_edges(backtest.total_games()))."
        )
    if priced["season"].null_count():
        raise ValueError(
            f"`season` is null in {priced['season'].null_count()} of "
            f"{priced.height} games. Both filters below compare against it "
            "and a null comparison is null, so those rows would be dropped "
            "from the fit by the season exclusion AND skipped by the leak "
            "check — neither counted nor checked, and silent either way."
        )
    lo, hi = holdout
    if lo > hi:
        raise ValueError(
            f"the holdout window {holdout} runs backwards, so is_between("
            f"{lo}, {hi}) matches nothing and the leak check below passes "
            "vacuously. `fit.assert_disjoint` rejects a backwards window "
            "first, for exactly this reason."
        )
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_team_tilt was handed games from held-out season(s) "
            f"{leaked}. The tilt would then be fitted on the games it is "
            "later reported on, which is the P2a mistake in different "
            "clothes."
        )
    if not math.isfinite(shrinkage) or shrinkage < 0.0:
        # MUTATION-TESTED 2026-09-09 AND FOUND REDUNDANT WITH DOWNSTREAM
        # GUARDS IN `team_score.py`, the way `joint_fit.py`'s pooled-residual
        # guard is: delete this check and a NaN or negative shrinkage still
        # produces a NaN or negative `kappa` entry a few lines down, which
        # `TeamScoreShape.__post_init__` then refuses to construct -- so
        # nothing gets past this function uncaught either way. Kept for
        # message specificity, not defence in depth: THIS message names the
        # actual input (`shrinkage={shrinkage!r}`), while the downstream one
        # only ever sees the fitted `kappa` value that input produced, and
        # cannot say which caller argument was responsible.
        raise ValueError(
            f"shrinkage={shrinkage!r} must be finite and non-negative. A "
            "negative shrinkage pulls the tilt AWAY from the flat model, "
            "sharpening every entry past what the data says, including the "
            "unobserved-but-legal scores this fit exists to protect."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a tilt needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    backtest.require_finite(frame, "predicted")
    backtest.require_finite(frame, "predicted_total")
    backtest.require_finite(frame, "home_score")
    backtest.require_finite(frame, "away_score")

    expected = [0.0] * KEY_SPAN
    observed = [0.0] * KEY_SPAN
    for row in frame.iter_rows(named=True):
        margin_mean = float(row["predicted"])
        this_margin_shape = margin_shape.shape_for(abs(margin_mean))
        total_mean = float(row["predicted_total"])
        scores = joint.score_joint(margin_mean, this_margin_shape, total_mean,
                                   total_shape)
        for side in ("home", "away"):
            keys, probs = joint.team_marginal(scores, side)
            for key, prob in zip(keys, probs):
                expected[key_index(key)] += prob
        observed[key_index(int(row["home_score"]))] += 1.0
        observed[key_index(int(row["away_score"]))] += 1.0

    impossible_index = key_index(IMPOSSIBLE_SCORE)
    kappa: list[float] = []
    for index in range(KEY_SPAN):
        if index == impossible_index:
            kappa.append(0.0)
            continue
        e, o = expected[index], observed[index]
        if not e > 0.0:
            raise ValueError(
                f"score {index + KEY_LOW} has zero expected mass under the "
                "flat joint across every fitting game, so its lift is a "
                "division by zero. A predicted margin or total far outside "
                "the joint's support is the likeliest cause."
            )
        kappa.append((o + shrinkage * e) / (e * (1.0 + shrinkage)))
    return TeamScoreShape(kappa=tuple(kappa))
