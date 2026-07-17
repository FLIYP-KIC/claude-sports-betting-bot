"""Tests for analysis/blend.py — logit-space anchor/alpha blending (T2.2).

Pure math, no I/O. Properties locked here (per the rebuild plan §3):

  w=0          -> exactly p_market (identity, not merely approximate)
  p_model None -> exactly p_market (abstention passes the anchor through)
  w=1          -> p_model within 1e-9 (after clamping)
  monotone in p_model; symmetric around 0.5
"""
from __future__ import annotations

import math

import pytest

from analysis.blend import _clamp_prob, logit, logit_blend, sigmoid


# ── _clamp_prob ──────────────────────────────────────────────────────────────

def test_clamp_prob_passes_through_interior_values():
    assert _clamp_prob(0.5) == 0.5
    assert _clamp_prob(0.01) == 0.01
    assert _clamp_prob(0.99) == 0.99


def test_clamp_prob_floors_low_values():
    assert _clamp_prob(0.0) == 0.01
    assert _clamp_prob(-3.0) == 0.01


def test_clamp_prob_caps_high_values():
    assert _clamp_prob(1.0) == 0.99
    assert _clamp_prob(7.0) == 0.99


def test_clamp_prob_honors_custom_bounds():
    assert _clamp_prob(0.5, lo=0.6, hi=0.9) == 0.6
    assert _clamp_prob(0.95, lo=0.6, hi=0.9) == 0.9


# ── logit / sigmoid ──────────────────────────────────────────────────────────

def test_logit_half_is_zero():
    assert logit(0.5) == pytest.approx(0.0, abs=1e-15)


def test_logit_known_value():
    assert logit(0.54) == pytest.approx(math.log(0.54 / 0.46), abs=1e-15)


def test_sigmoid_zero_is_half():
    assert sigmoid(0.0) == pytest.approx(0.5, abs=1e-15)


def test_sigmoid_inverts_logit_across_grid():
    for p in [0.01, 0.1, 0.25, 0.5, 0.54, 0.75, 0.9, 0.99]:
        assert sigmoid(logit(p)) == pytest.approx(p, abs=1e-12)


def test_sigmoid_complement_symmetry():
    for x in [0.1, 1.0, 3.7]:
        assert sigmoid(-x) == pytest.approx(1.0 - sigmoid(x), abs=1e-12)


def test_sigmoid_numerically_stable_at_extremes():
    # Naive 1/(1+exp(-x)) overflows for x <~ -709; ours must not raise.
    assert sigmoid(-1000.0) == pytest.approx(0.0, abs=1e-12)
    assert sigmoid(1000.0) == pytest.approx(1.0, abs=1e-12)


# ── logit_blend: pass-through branches ───────────────────────────────────────

def test_blend_w_zero_returns_market_exactly():
    assert logit_blend(0.4907, 0.72, 0.0) == 0.4907


def test_blend_negative_w_returns_market_exactly():
    assert logit_blend(0.4907, 0.72, -0.25) == 0.4907


def test_blend_none_model_returns_market_exactly():
    assert logit_blend(0.4907, None, 0.25) == 0.4907


def test_blend_none_model_bypasses_clamping():
    # Abstention must pass the anchor through UNCHANGED, even when the anchor
    # sits outside the [0.01, 0.99] clamp window used for blending inputs.
    assert logit_blend(0.995, None, 0.25) == 0.995


# ── logit_blend: w=1 recovers the (clamped) model ────────────────────────────

def test_blend_w_one_returns_model_within_tolerance():
    assert logit_blend(0.50, 0.72, 1.0) == pytest.approx(0.72, abs=1e-9)


def test_blend_w_one_with_extreme_model_returns_clamped_model():
    assert logit_blend(0.50, 0.9999, 1.0) == pytest.approx(0.99, abs=1e-9)


# ── logit_blend: interior behavior ───────────────────────────────────────────

def test_blend_quarter_weight_known_value():
    # logit(0.5) = 0, so the blend reduces to sigmoid(0.25 * logit(0.7)).
    expected = 1.0 / (1.0 + math.exp(-0.25 * math.log(0.7 / 0.3)))
    assert logit_blend(0.5, 0.7, 0.25) == pytest.approx(expected, abs=1e-12)
    assert logit_blend(0.5, 0.7, 0.25) == pytest.approx(0.5528, abs=1e-4)


def test_blend_lands_between_market_and_model():
    p = logit_blend(0.49, 0.72, 0.25)
    assert 0.49 < p < 0.72


def test_blend_monotone_in_p_model():
    results = [logit_blend(0.5, pm, 0.25) for pm in [0.1, 0.3, 0.5, 0.6, 0.8, 0.9]]
    assert results == sorted(results)
    assert len(set(results)) == len(results)  # strictly increasing


def test_blend_monotone_in_w_toward_model():
    market, model = 0.49, 0.72
    results = [logit_blend(market, model, w) for w in [0.0, 0.1, 0.25, 0.5, 0.75, 1.0]]
    assert results == sorted(results)


def test_blend_symmetric_around_half():
    # logit_blend(1-pm, 1-pa, w) == 1 - logit_blend(pm, pa, w): flipping which
    # team is "home" flips the blended probability exactly.
    for pm, pa, w in [(0.49, 0.72, 0.25), (0.3, 0.6, 0.4), (0.55, 0.45, 0.7)]:
        assert logit_blend(1 - pm, 1 - pa, w) == pytest.approx(
            1.0 - logit_blend(pm, pa, w), abs=1e-12
        )


def test_blend_clamps_degenerate_inputs_instead_of_raising():
    p = logit_blend(1.0, 0.0, 0.5)
    assert 0.0 < p < 1.0
