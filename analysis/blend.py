"""Logit-space blending of market (anchor) and model (alpha) probabilities.

Phase 2 of the Anchor + Alpha + Gate rebuild (T2.2, see
docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §3):

    p_final = sigmoid((1 - w) * logit(p_market) + w * logit(p_model))

The market consensus is the calibrated baseline; a per-sport alpha model
supplies independent divergence; ``w`` (config.BLEND_WEIGHTS) controls how far
the blend may move off the market. Blending in logit space (rather than a
linear mix of probabilities) keeps the update symmetric around 0.5 and
proportional in odds terms, so a fixed ``w`` means the same strength of
opinion for favorites and underdogs alike.

Abstention contract: ``p_model is None`` (or ``w <= 0``) returns ``p_market``
UNCHANGED — an abstaining alpha model can never move a price, which means the
gate downstream sees pure market consensus and (with coherent devigged books)
finds no edge. That property is what keeps "no data" from ever becoming a bet.

Pure math — no I/O, no config imports.
"""
from __future__ import annotations

import math

# Blend inputs are clamped into this window before logit() so degenerate
# probabilities (0.0 / 1.0 from upstream bugs or extreme markets) stay finite.
_PROB_CLAMP_LO = 0.01
_PROB_CLAMP_HI = 0.99


def _clamp_prob(p: float, lo: float = _PROB_CLAMP_LO, hi: float = _PROB_CLAMP_HI) -> float:
    """Clamp a probability into [lo, hi] so logit() stays finite."""
    return max(lo, min(hi, p))


def logit(p: float) -> float:
    """Log-odds of ``p``. Caller must supply p strictly inside (0, 1)."""
    return math.log(p / (1.0 - p))


def sigmoid(x: float) -> float:
    """Inverse of logit, numerically stable for large ``|x|``.

    The naive 1/(1+exp(-x)) overflows for x below about -709; branching on the
    sign keeps the exponent argument non-positive in both branches.
    """
    if x >= 0.0:
        return 1.0 / (1.0 + math.exp(-x))
    ex = math.exp(x)
    return ex / (1.0 + ex)


def logit_blend(p_market: float, p_model: float | None, w: float) -> float:
    """Blend market and model win probabilities in logit space.

    Args:
        p_market: anchor probability (consensus devigged market price).
        p_model: alpha model probability, or None when the model abstains.
        w: model weight in [0, 1]; (1 - w) stays on the market.

    Returns:
        ``p_market`` unchanged when ``p_model is None`` or ``w <= 0``;
        otherwise ``sigmoid((1-w)*logit(p_market) + w*logit(p_model))`` with
        both inputs clamped into [0.01, 0.99] first.
    """
    if p_model is None or w <= 0.0:
        return p_market
    blended_logit = (1.0 - w) * logit(_clamp_prob(p_market)) + w * logit(_clamp_prob(p_model))
    return sigmoid(blended_logit)
