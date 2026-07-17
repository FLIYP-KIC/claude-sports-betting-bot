"""Tests for analysis/edge.py devig additions: novig_power and consensus_probs.

Existing edge.py functions (american_to_decimal, vig_adjusted_prob, etc.) are
covered by tests/test_edge.py and are untouched here — this file only exercises
the new Phase 1 (Anchor) devigging math.
"""
from __future__ import annotations

import pytest

from analysis.edge import (
    consensus_probs,
    implied_prob_from_american,
    novig_power,
    vig_adjusted_prob,
)


# ── novig_power ──────────────────────────────────────────────────────────────

def test_symmetric_market_gives_half_half_both_methods():
    """A perfectly symmetric -110/-110 market devigs to 0.5/0.5 under both the
    power method and the existing multiplicative method."""
    imp_home = implied_prob_from_american(-110)
    imp_away = implied_prob_from_american(-110)

    power_home, power_away = novig_power(imp_home, imp_away)
    mult_home, mult_away = vig_adjusted_prob(-110, -110)

    assert power_home == pytest.approx(0.5, abs=1e-6)
    assert power_away == pytest.approx(0.5, abs=1e-6)
    assert mult_home == pytest.approx(0.5, abs=1e-6)
    assert mult_away == pytest.approx(0.5, abs=1e-6)


def test_power_devig_gives_longshot_less_probability_than_multiplicative():
    """Favorite-longshot bias correction: on a -300/+240 market, the power
    method must strip relatively more probability from the longshot (away)
    side than simple multiplicative normalization does."""
    imp_home = implied_prob_from_american(-300)
    imp_away = implied_prob_from_american(240)

    power_home, power_away = novig_power(imp_home, imp_away)
    mult_home, mult_away = vig_adjusted_prob(-300, 240)

    assert power_home + power_away == pytest.approx(1.0, abs=1e-6)
    assert mult_home + mult_away == pytest.approx(1.0, abs=1e-6)

    assert power_away < mult_away
    assert power_home > mult_home


def test_novig_power_falls_back_when_sum_at_or_below_one():
    """Inputs with no overround (synthetic/degenerate market) skip bisection
    entirely and fall back to clean multiplicative normalization."""
    imp_a, imp_b = 0.3, 0.5  # sum = 0.8 <= 1.0

    home, away = novig_power(imp_a, imp_b)

    assert home == pytest.approx(0.3 / 0.8, rel=1e-9)
    assert away == pytest.approx(0.5 / 0.8, rel=1e-9)
    assert home + away == pytest.approx(1.0, abs=1e-9)


def test_novig_power_falls_back_at_exact_boundary_sum_one():
    imp_a, imp_b = 0.5, 0.5  # sum == 1.0 exactly, no overround to remove

    home, away = novig_power(imp_a, imp_b)

    assert home == pytest.approx(0.5, abs=1e-9)
    assert away == pytest.approx(0.5, abs=1e-9)


def test_novig_power_falls_back_when_bracket_fails_to_contain_root():
    """Extreme near-certain probabilities push the root outside the fixed
    [0.25, 8] bisection bracket; must fall back cleanly rather than return
    an unconverged/garbage result."""
    imp_a, imp_b = 0.99, 0.99

    home, away = novig_power(imp_a, imp_b)

    assert home == pytest.approx(0.5, abs=1e-9)
    assert away == pytest.approx(0.5, abs=1e-9)
    assert home + away == pytest.approx(1.0, abs=1e-9)


@pytest.mark.parametrize(
    "imp_a,imp_b",
    [
        (0.0, 0.5),
        (1.0, 0.5),
        (0.5, 0.0),
        (0.5, 1.0),
        (-0.1, 0.5),
        (0.5, 1.2),
    ],
)
def test_novig_power_raises_value_error_outside_open_unit_interval(imp_a, imp_b):
    with pytest.raises(ValueError):
        novig_power(imp_a, imp_b)


# ── consensus_probs ────────────────────────────────────────────────────────────

def test_consensus_probs_median_and_renormalize():
    pairs = [(0.52, 0.46), (0.55, 0.47), (0.58, 0.50)]
    # median home = 0.55, median away = 0.47, sum = 1.02 -> renormalize

    result = consensus_probs(pairs)

    assert result is not None
    home, away = result
    assert home == pytest.approx(0.55 / 1.02, rel=1e-9)
    assert away == pytest.approx(0.47 / 1.02, rel=1e-9)
    assert home + away == pytest.approx(1.0, abs=1e-9)


def test_consensus_probs_empty_list_returns_none():
    assert consensus_probs([]) is None


def test_consensus_probs_single_pair_passthrough_renormalized():
    result = consensus_probs([(0.6, 0.4)])
    assert result == pytest.approx((0.6, 0.4))
