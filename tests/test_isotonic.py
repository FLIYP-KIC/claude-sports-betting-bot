"""Tests for the Phase-4 isotonic layer in analysis/calibration.py (T4.3).

Pure math, no I/O. Locks the PAV properties that matter downstream:

  - monotone non-decreasing fitted values (the whole point of isotonic)
  - exact ties in predicted prob pooled into one block
  - training-set mean preservation (sum of fitted == sum of outcomes)
  - JSON-serializable breakpoints; apply works after a JSON round trip
  - fail-open apply: empty breakpoints == identity

The pre-existing multiplier API (apply_calibration etc.) is additionally
pinned as untouched by tests/test_calibration.py.
"""
from __future__ import annotations

import json
import random

import pytest

from analysis.calibration import apply_isotonic, fit_isotonic


# ── fit_isotonic: PAV pooling on known cases ─────────────────────────────────

def test_fit_classic_violator_pooling():
    # ys [0, 1, 0, 1]: the middle (1, 0) pair violates monotonicity and pools
    # to 0.5; the ends survive as pure blocks.
    bps = fit_isotonic([0.1, 0.2, 0.3, 0.4], [0, 1, 0, 1])

    assert bps == [(0.1, 0.0), (0.3, 0.5), (0.4, 1.0)]


def test_fit_already_monotone_data_compacts_equal_mean_runs():
    bps = fit_isotonic([0.1, 0.2, 0.3, 0.4], [0, 0, 1, 1])

    assert bps == [(0.2, 0.0), (0.4, 1.0)]


def test_fit_anti_monotone_data_collapses_to_global_mean():
    bps = fit_isotonic([0.1, 0.2, 0.3], [1, 1, 0])

    assert len(bps) == 1
    x, value = bps[0]
    assert x == 0.3
    assert value == pytest.approx(2 / 3)


def test_fit_exact_prob_ties_pool_into_one_block():
    bps = fit_isotonic([0.5, 0.5], [0, 1])

    assert bps == [(0.5, 0.5)]


def test_fit_single_observation():
    assert fit_isotonic([0.7], [1]) == [(0.7, 1.0)]


def test_fit_values_are_non_decreasing_on_random_data():
    rng = random.Random(42)
    probs = [rng.random() for _ in range(300)]
    outcomes = [1 if rng.random() < p else 0 for p in probs]

    bps = fit_isotonic(probs, outcomes)

    values = [v for _, v in bps]
    xs = [x for x, _ in bps]
    assert values == sorted(values)
    assert xs == sorted(xs)
    assert all(0.0 <= v <= 1.0 for v in values)


def test_fit_preserves_training_mean_through_apply():
    # Every training point maps to its block's mean, so the fitted values
    # must re-aggregate to exactly the observed win total.
    rng = random.Random(7)
    probs = [rng.random() for _ in range(200)]
    outcomes = [1 if rng.random() < 0.4 + 0.4 * p else 0 for p in probs]

    bps = fit_isotonic(probs, outcomes)

    fitted_total = sum(apply_isotonic(p, bps) for p in probs)
    assert fitted_total == pytest.approx(sum(outcomes), abs=1e-6)


def test_fit_learns_a_known_miscalibration():
    # Model says 0.6 but reality is 0.3; says 0.8 but reality is 0.7.
    probs = [0.6] * 10 + [0.8] * 10
    outcomes = [1, 1, 1, 0, 0, 0, 0, 0, 0, 0] + [1] * 7 + [0] * 3

    bps = fit_isotonic(probs, outcomes)

    assert apply_isotonic(0.6, bps) == pytest.approx(0.3)
    assert apply_isotonic(0.8, bps) == pytest.approx(0.7)


def test_fit_raises_on_length_mismatch():
    with pytest.raises(ValueError):
        fit_isotonic([0.5, 0.6], [1])


def test_fit_raises_on_empty_input():
    with pytest.raises(ValueError):
        fit_isotonic([], [])


def test_fit_breakpoints_are_json_serializable():
    bps = fit_isotonic([0.1, 0.2, 0.3, 0.4], [0, 1, 0, 1])

    round_tripped = json.loads(json.dumps(bps))

    assert round_tripped == [[0.1, 0.0], [0.3, 0.5], [0.4, 1.0]]


# ── apply_isotonic: step-function semantics ──────────────────────────────────

BPS = [(0.2, 0.1), (0.6, 0.5), (0.9, 0.8)]


def test_apply_below_first_breakpoint_gets_first_value():
    assert apply_isotonic(0.05, BPS) == 0.1


def test_apply_on_a_breakpoint_is_right_inclusive():
    assert apply_isotonic(0.2, BPS) == 0.1
    assert apply_isotonic(0.6, BPS) == 0.5


def test_apply_between_breakpoints_steps_up_to_the_next():
    assert apply_isotonic(0.4, BPS) == 0.5
    assert apply_isotonic(0.7, BPS) == 0.8


def test_apply_above_last_breakpoint_gets_last_value():
    assert apply_isotonic(0.95, BPS) == 0.8


def test_apply_is_monotone_across_a_grid():
    grid = [i / 100 for i in range(101)]
    mapped = [apply_isotonic(p, BPS) for p in grid]
    assert mapped == sorted(mapped)


def test_apply_empty_breakpoints_is_identity():
    assert apply_isotonic(0.37, []) == 0.37
    assert apply_isotonic(0.37, None) == 0.37


def test_apply_accepts_json_round_tripped_lists():
    lists = json.loads(json.dumps(BPS))
    assert apply_isotonic(0.4, lists) == 0.5
    assert apply_isotonic(0.05, lists) == 0.1
