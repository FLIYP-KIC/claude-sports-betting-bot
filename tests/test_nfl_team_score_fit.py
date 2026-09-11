"""P3b-2 Task 5: `fit_team_tilt` -- the shrunk lift, and the holdout refusal.

THE FIXTURE is deliberately degenerate in a way that makes the fit's
arithmetic checkable by hand: every game shares the same `predicted` (0.0)
and `predicted_total` (20.0), so the flat joint's own team-score marginal is
IDENTICAL across every row and the "expected" count for any score is just
N times that one marginal's own probability -- computed here with the same
`joint.score_joint` / `joint.team_marginal` primitives `fit_team_tilt` itself
calls, which is a partial integration check rather than a hand-derivation
from nothing, and is stated as such rather than dressed up as independent.

Every game draws home=5, away=5, so score 5 is drawn far more than the flat
model expects (a strong POSITIVE lift) while score 10 -- the single most
likely score under the flat model at this mean -- is never drawn at all (a
legal score at shrinkage/(1+shrinkage), never zero).
"""
from __future__ import annotations

import math

import polars as pl
import pytest

from analysis.nfl import distribution, joint, shape_fit, team_score, team_score_fit, total_distribution

_FLAT_MARGIN_SHAPE = shape_fit.BandedShape(
    edges=(), shapes=(distribution.flat_shape(9.0),)
)
_FLAT_TOTAL_SHAPE = total_distribution.flat_shape(10.0)

_N_GAMES = 20


def _dictated_frame(season: int = 2016, n: int = _N_GAMES) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [season] * n,
        "predicted": [0.0] * n,
        "predicted_total": [20.0] * n,
        "home_score": [5] * n,
        "away_score": [5] * n,
    })


def _reference_expected_count(score: int, n: int = _N_GAMES) -> float:
    """N times the flat joint's own P(team scores `score`), both sides pooled
    -- the SAME primitives `fit_team_tilt` calls, used directly rather than
    through the function under test.
    """
    scores = joint.score_joint(0.0, distribution.flat_shape(9.0), 20.0, _FLAT_TOTAL_SHAPE)
    home_keys, home_probs = joint.team_marginal(scores, "home")
    away_keys, away_probs = joint.team_marginal(scores, "away")
    p = dict(zip(home_keys, home_probs))[score] + dict(zip(away_keys, away_probs))[score]
    return n * p


def _fit(frame: pl.DataFrame, **kwargs) -> team_score.TeamScoreShape:
    return team_score_fit.fit_team_tilt(
        frame, _FLAT_TOTAL_SHAPE, margin_shape=_FLAT_MARGIN_SHAPE, **kwargs
    )


# ---------------------------------------------------------------------------
# The numeric core.
# ---------------------------------------------------------------------------

def test_fit_team_tilt_returns_a_valid_team_score_shape():
    shape = _fit(_dictated_frame())
    assert isinstance(shape, team_score.TeamScoreShape)
    assert len(shape.kappa) == team_score.KEY_SPAN


def test_fit_team_tilt_forces_the_impossible_score_to_zero_even_though_it_was_never_asked_to():
    """The fixture never mentions score 1 at all -- this confirms the
    override applies unconditionally, not merely when the data happens to
    agree with it.
    """
    shape = _fit(_dictated_frame())
    assert shape.multiplier(team_score.IMPOSSIBLE_SCORE) == 0.0


def test_fit_team_tilt_gives_the_massively_overdrawn_score_a_large_lift():
    """Score 5 is drawn on EVERY game (40 of 40 team-score draws) against a
    flat-model expectation of a few percent -- the shrunk formula must still
    show a strong positive lift.
    """
    shape = _fit(_dictated_frame())
    expected = _reference_expected_count(5)
    observed = 2 * _N_GAMES  # both sides, every game
    want = (observed + team_score_fit.TEAM_SCORE_SHRINKAGE * expected) / (
        expected * (1.0 + team_score_fit.TEAM_SCORE_SHRINKAGE)
    )
    assert shape.multiplier(5) == pytest.approx(want, rel=1e-9)
    assert shape.multiplier(5) > 5.0  # a large, unmistakable lift


def test_fit_team_tilt_gives_the_never_drawn_legal_score_a_small_but_strictly_positive_multiplier():
    """Score 10 is the single most likely score under the flat model here
    and is drawn ZERO times -- exactly the trap the plan names. Whatever the
    expected count under the flat model, an observed count of 0 always gives
    `shrinkage / (1 + shrinkage)`: the shrinkage term is the only survivor.
    """
    shape = _fit(_dictated_frame())
    want = team_score_fit.TEAM_SCORE_SHRINKAGE / (1.0 + team_score_fit.TEAM_SCORE_SHRINKAGE)
    assert shape.multiplier(10) == pytest.approx(want, rel=1e-9)
    assert shape.multiplier(10) > 0.0

    # PIN THE CONSTANT AND THE VALUE IT DERIVES, because `want` above is
    # computed FROM `TEAM_SCORE_SHRINKAGE` and therefore tracks any change to
    # it instead of catching one. Measured 2026-09-09: moving the constant
    # 0.10 -> 0.50 left all 1,642 tests green while shifting this floor from
    # 0.0909 to 0.3333, a factor of 3.7, and pulling every other kappa five
    # times harder toward the flat model. That is the same self-referential
    # class as the parity test Task 2 shipped and the review caught.
    assert team_score_fit.TEAM_SCORE_SHRINKAGE == 0.10
    assert shape.multiplier(10) == pytest.approx(0.0909, abs=1e-4)


def test_fit_team_tilt_with_zero_shrinkage_raises_via_the_shapes_own_trap_2_guard():
    """The design's real justification, made an assertion: at shrinkage=0 the
    raw MLE ratio for the never-drawn score 10 is exactly 0.0, and
    `TeamScoreShape.__post_init__`'s own guard against a zeroed LEGAL score
    (see `test_nfl_team_score.py`) refuses to construct the result. Nonzero
    shrinkage is not a tuning nicety here; it is what keeps this fit from
    building an invalid shape at all.
    """
    with pytest.raises(ValueError, match="legal"):
        _fit(_dictated_frame(), shrinkage=0.0)


def test_fit_team_tilt_is_deterministic():
    frame = _dictated_frame()
    assert _fit(frame).kappa == _fit(frame).kappa


# ---------------------------------------------------------------------------
# Structural guards.
# ---------------------------------------------------------------------------

def test_fit_team_tilt_refuses_a_holdout_row():
    frame = _dictated_frame(season=2023)
    with pytest.raises(ValueError, match="held-out season"):
        _fit(frame)


def test_fit_team_tilt_refuses_a_backwards_holdout_window_before_the_membership_test():
    frame = _dictated_frame(season=2023)
    with pytest.raises(ValueError, match="runs backwards"):
        _fit(frame, holdout=(2025, 2021))


def test_fit_team_tilt_excludes_the_empty_stadium_season():
    """A 2020 row present alongside real TUNING rows must not move the fit --
    dropped by `exclude_seasons` before any counting happens."""
    frame = _dictated_frame()
    contaminated = pl.concat([
        frame,
        pl.DataFrame({
            "season": [2020] * 5,
            "predicted": [0.0] * 5,
            "predicted_total": [20.0] * 5,
            "home_score": [48] * 5,   # would swing kappa(48) hard if counted
            "away_score": [48] * 5,
        }),
    ])
    shape = _fit(contaminated)
    baseline = _fit(frame)
    assert shape.kappa == baseline.kappa


def test_fit_team_tilt_raises_on_a_null_season():
    frame = _dictated_frame().with_columns(
        pl.Series("season", [2016] * (_N_GAMES - 1) + [None])
    )
    with pytest.raises(ValueError, match="is null in"):
        _fit(frame)


def test_fit_team_tilt_raises_on_a_missing_column():
    """`season` specifically, not `predicted_total` or another column read
    later through `backtest.require_finite` -- THAT guard has its own
    missing-column check, so a fixture built around one of the columns it
    protects would pass even with THIS function's own check deleted (found
    by mutation: `joint_fit.py`'s review hit the identical trap for the
    identical reason). `season` is read directly (`priced["season"]`) and is
    the one required column with no downstream protection.
    """
    frame = _dictated_frame().drop("season")
    with pytest.raises(ValueError, match="season"):
        _fit(frame)


def test_fit_team_tilt_raises_on_a_thin_sample():
    frame = _dictated_frame(n=1)
    with pytest.raises(ValueError, match="at least 2 games"):
        _fit(frame)


def test_fit_team_tilt_raises_on_negative_shrinkage():
    """Even without this guard, a negative shrinkage on THIS fixture drives
    kappa(0) negative (0 drawn, shrinkage*expected < 0), which
    `TeamScoreShape.__post_init__`'s own negative-value check also catches --
    but with a DIFFERENT message, so this specific regex still discriminates
    "caught here" from "caught downstream" (confirmed by mutation).
    """
    with pytest.raises(ValueError, match="non-negative"):
        _fit(_dictated_frame(), shrinkage=-0.1)


def test_fit_team_tilt_raises_on_non_finite_shrinkage():
    """The regex is `shrinkage=nan` rather than the looser `finite`: a NaN
    shrinkage also produces a NaN kappa entry downstream, and
    `TeamScoreShape.__post_init__`'s own finiteness check ALSO mentions "not
    finite" -- a loose `match="finite"` therefore cannot tell "this guard
    fired" from "a different module's guard caught the fallout one call
    later" (found by mutation: deleting this guard left that looser regex
    passing, which is exactly the decorative-guard failure mode this repo
    has hit before). The message this function actually raises names the
    argument (`shrinkage=nan`); `team_score.py`'s downstream message never
    does.
    """
    with pytest.raises(ValueError, match=r"shrinkage=nan"):
        _fit(_dictated_frame(), shrinkage=float("nan"))


def test_fit_team_tilt_raises_on_zero_expected_mass():
    """A predicted total of 100 with a narrow total sigma concentrates the
    flat joint's mass around team score ~50 on each side, so scores in
    roughly 0..28 get expected mass that underflows to exactly 0.0 in
    float64 (confirmed directly against `joint.score_joint` while this test
    was written) -- a division by zero the fit must refuse rather than
    propagate as an infinite lift.
    """
    frame = pl.DataFrame({
        "season": [2016, 2016],
        "predicted": [0.0, 0.0],
        "predicted_total": [100.0, 100.0],
        "home_score": [50, 50],
        "away_score": [50, 50],
    })
    narrow_total_shape = total_distribution.flat_shape(2.0)
    narrow_margin_shape = shape_fit.BandedShape(
        edges=(), shapes=(distribution.flat_shape(3.0),)
    )
    with pytest.raises(ValueError, match="zero expected mass"):
        team_score_fit.fit_team_tilt(
            frame, narrow_total_shape, margin_shape=narrow_margin_shape
        )


def test_fit_team_tilt_selects_the_margin_band_from_each_game_s_own_predicted():
    """The band CONDITIONER is load-bearing, and nothing else here exercises it.

    `_dictated_frame` sets `predicted = 0.0` on every row and
    `_FLAT_MARGIN_SHAPE` carries a single band, so every other test in this
    file would pass with `shape_for(abs(margin_mean))` replaced by
    `shape_for(0.0)` -- measured 2026-09-09, that mutation left the FULL
    suite green while moving the fitted kappa by up to 0.1388 on real TUNE
    data (score 3: 2.1504 -> 2.2800, +6%). This is the same fixture
    degeneracy `joint_markets.py`'s own docstring warns about, one module
    over.

    Dictated: two games, one at |predicted| = 3.0 and one at 12.0, against a
    shape whose bands split at 7.0 and differ in sigma by 9 points. Fitting
    with the real conditioner must NOT equal fitting with every game forced
    into band 0, because game two genuinely belongs to band 1.
    """
    two_band = shape_fit.BandedShape(
        edges=(7.0,),
        shapes=(distribution.flat_shape(9.0), distribution.flat_shape(18.0)),
    )
    one_band = shape_fit.BandedShape(
        edges=(), shapes=(distribution.flat_shape(9.0),)
    )
    frame = pl.DataFrame({
        "season": [2016, 2016],
        "predicted": [3.0, 12.0],
        "predicted_total": [20.0, 20.0],
        "home_score": [5, 14],
        "away_score": [5, 2],
    })

    banded = team_score_fit.fit_team_tilt(
        frame, _FLAT_TOTAL_SHAPE, margin_shape=two_band)
    forced = team_score_fit.fit_team_tilt(
        frame, _FLAT_TOTAL_SHAPE, margin_shape=one_band)

    assert banded.kappa != forced.kappa
