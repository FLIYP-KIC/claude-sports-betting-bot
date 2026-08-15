"""The offline calibration fitter (scripts/fit_calibration.py).

These functions produce the numbers that get shipped into live pricing, so the
properties worth locking are the ones that would silently misprice games:

  - fit_platt recovers a KNOWN planted slope (the whole claim rests on a<1
    meaning "over-confident", which is only true if the fit is unbiased)
  - the breakpoint form the live path reads reproduces the fitted curve
  - clamping keeps a thin-tail PAV block from emitting a 0.0/1.0 certainty

No network and no database: every test builds its own probabilities.
"""
from __future__ import annotations

import math

import pytest

from analysis.blend import logit, sigmoid
from analysis.calibration import _validate_breakpoints, apply_isotonic
from scripts.fit_calibration import (
    clamp_breakpoints,
    fit_platt,
    platt_breakpoints,
)


def _synthetic(a_true: float, b_true: float, n: int = 20000) -> tuple[list, list]:
    """Probabilities whose TRUE outcome rate is sigmoid(a*logit(p)+b).

    Outcomes are assigned deterministically in proportion to the true rate
    within each probability level, so the fit is tested against the intended
    relationship rather than against sampling noise.
    """
    probs, outcomes = [], []
    levels = 200
    per_level = n // levels
    for i in range(levels):
        p = 0.05 + (0.90 * i / (levels - 1))
        true_rate = sigmoid(a_true * logit(p) + b_true)
        wins = round(true_rate * per_level)
        probs.extend([p] * per_level)
        outcomes.extend([1] * wins + [0] * (per_level - wins))
    return probs, outcomes


# ── fit_platt: parameter recovery ────────────────────────────────────────────

def test_recovers_a_planted_overconfidence_slope():
    probs, outcomes = _synthetic(a_true=0.60, b_true=0.0)
    _apply, (a, b) = fit_platt(probs, outcomes)

    assert a == pytest.approx(0.60, abs=0.02)
    assert b == pytest.approx(0.0, abs=0.02)


def test_recovers_a_planted_intercept():
    probs, outcomes = _synthetic(a_true=1.0, b_true=0.25)
    _apply, (a, b) = fit_platt(probs, outcomes)

    assert a == pytest.approx(1.0, abs=0.03)
    assert b == pytest.approx(0.25, abs=0.03)


def test_well_calibrated_input_fits_the_identity():
    """A model that is already calibrated must not be 'corrected'."""
    probs, outcomes = _synthetic(a_true=1.0, b_true=0.0)
    _apply, (a, b) = fit_platt(probs, outcomes)

    assert a == pytest.approx(1.0, abs=0.03)
    assert b == pytest.approx(0.0, abs=0.02)


def test_slope_below_one_shrinks_toward_the_middle():
    probs, outcomes = _synthetic(a_true=0.55, b_true=0.0)
    apply, (a, _b) = fit_platt(probs, outcomes)

    assert a < 1.0
    assert 0.5 > apply(0.25) > 0.25      # long shot pulled up
    assert 0.5 < apply(0.80) < 0.80      # favourite pulled down


def test_output_is_clamped_into_the_alpha_range():
    probs, outcomes = _synthetic(a_true=3.0, b_true=0.0)   # very sharp curve
    apply, _params = fit_platt(probs, outcomes)

    assert 0.02 <= apply(0.001) <= 0.98
    assert 0.02 <= apply(0.999) <= 0.98


def test_degenerate_input_does_not_raise():
    """All-one-way outcomes make the likelihood unbounded — must not blow up."""
    apply, (a, b) = fit_platt([0.4, 0.5, 0.6] * 50, [1] * 150)

    assert math.isfinite(a) and math.isfinite(b)
    assert 0.02 <= apply(0.5) <= 0.98


# ── platt_breakpoints: the shipped form matches the fitted curve ─────────────

def test_breakpoints_reproduce_the_fitted_curve():
    a, b = 0.5737, 0.02465
    bps = platt_breakpoints(a, b)

    for p in (0.05, 0.2, 0.35, 0.5, 0.62, 0.75, 0.9):
        expected = sigmoid(a * logit(p) + b)
        assert apply_isotonic(p, bps) == pytest.approx(expected, abs=0.001)


def test_breakpoints_stay_accurate_in_the_tails():
    """A probability-space grid under-resolves here; a logit-space one does not.

    Sampling uniformly in p left a 0.0025 error at p=0.98, because a shrinking
    Platt curve climbs several times faster than the grid near the edges.
    """
    a, b = 0.5737, 0.02465
    bps = platt_breakpoints(a, b)

    for p in (0.02, 0.03, 0.05, 0.95, 0.97, 0.98):
        expected = sigmoid(a * logit(p) + b)
        assert apply_isotonic(p, bps) == pytest.approx(expected, abs=0.001)


def test_breakpoints_pass_the_live_loader_validation():
    """Whatever the fitter emits must survive analysis.calibration's checks."""
    bps = platt_breakpoints(0.5737, 0.02465)
    payload = [[x, v] for x, v in bps]

    assert _validate_breakpoints(payload) == [(x, v) for x, v in bps]


def test_breakpoints_are_monotone_and_in_range():
    bps = platt_breakpoints(0.5737, 0.02465)
    values = [v for _x, v in bps]

    assert values == sorted(values)
    assert all(0.02 <= v <= 0.98 for v in values)


def test_identity_params_give_a_near_identity_map():
    bps = platt_breakpoints(1.0, 0.0)

    for p in (0.1, 0.3, 0.5, 0.7, 0.9):
        assert apply_isotonic(p, bps) == pytest.approx(p, abs=0.002)


# ── clamp_breakpoints ────────────────────────────────────────────────────────

def test_clamp_pulls_degenerate_pav_blocks_into_range():
    """PAV can emit 0.0/1.0 from a thin tail; those must never reach the blend."""
    assert clamp_breakpoints([(0.1, 0.0), (0.5, 0.5), (0.9, 1.0)]) == [
        (0.1, 0.02), (0.5, 0.5), (0.9, 0.98),
    ]


def test_clamp_leaves_interior_values_untouched():
    bps = [(0.3, 0.42), (0.6, 0.55)]
    assert clamp_breakpoints(bps) == bps
