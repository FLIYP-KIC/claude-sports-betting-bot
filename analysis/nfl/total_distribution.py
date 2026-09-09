"""The TOTAL PMF: a base, a key-number tilt, and a location that is not its own.

WHY THIS IS NOT `distribution.py` WITH A WIDER SUPPORT. Three things differ,
and each of them is measured rather than assumed.

1. THE SUPPORT IS ONE-SIDED. A margin runs +/-80 about zero and is symmetric by
   construction. A total is non-negative and right-skewed: measured 2026-09-08
   over 1999-2026, the record runs 3 to 106, p99 is 80 and p99.9 is 94. So the
   support is 0..TOTAL_SUPPORT and the tilt is indexed by the total's OWN
   value, not by a distance from anything.

2. THE TILT IS FAR WEAKER, so the profile is not a spike table. The margin's
   |3| carries 2.83x the mass a Normal gives it. The strongest total, 44,
   carries 1.41x, and the top eight run 1.16x-1.49x. There is no field-goal
   analogue piling mass on one value. A fitter that expects margin-sized spikes
   here will read noise as structure, and the shrinkage that governs that is a
   later task's to choose.

3. THE PROFILE CLAMPS AT BOTH ENDS, where the margin's folds at one. `kappa`
   covers KEY_LOW..KEY_HIGH and anything outside takes the nearest end entry.
   The bounds are measured, not chosen for tidiness: over 2002-2025 REG weeks
   2+ (n=5,840) exactly 54 distinct totals carry 30 or more games, and they
   span 16 to 73. Below 16 and above 73 the per-value counts fit nothing but
   noise, and a free parameter there is a parameter fitted to one or two games.

THE LEAK GUARD IS AN ABSENT FIELD, as it was in P3 — but the ASSERTION FORM
differs, and copying P3's across would be worse than having no test at all.

P3 asserted reflection equivariance: `margin_pmf(-mu)` is the exact mirror of
`margin_pmf(+mu)`. For a total that is VACUOUS. There is no direction to
mirror, so the property holds trivially for any implementation, including one
that reads the market line straight into its mean. A test that cannot fail is
the decorative-guard failure P2d ran 45 mutations to find.

What must hold instead is that the LOCATION comes from `total.predict()` and
never from `total_line`. Conditioning the SHAPE on the line stays legitimate —
dispersion is knowable before kickoff, and `total_line` was settled as a
CLOSING total on 2026-09-08, so it exists before the game does. Conditioning
the MEAN on it makes the model a market echo, and "beats the market" then means
nothing at all.

Enforced structurally, the way `fit_scale` refuses a holdout row:

  * `TotalShape` carries `sigma` and `kappa` and NOTHING ELSE. No additive
    term, no offset, no line, no band label. There is nowhere to put a location.
  * `total_pmf(mean, shape, ...)` takes the mean as its own argument.
  * The assertion form is TRANSLATION EQUIVARIANCE of the base — shifting the
    mean by delta shifts the base distribution by exactly delta — together with
    invariance of the PMF to the market line at a fixed mean. Both are
    falsifiable; see tests.

TRUNCATION AT ZERO IS REAL AND IT IS NOT UNIFORM. Equivariance holds EXACTLY
for the unnormalised base (measured 2026-09-09: max |shifted - base| = 0.0) and
only APPROXIMATELY for the renormalised PMF, because the mass falling below 0
depends on where the mean sits. Measured at sigma 14, the base mass outside
0..120 is:

    mean 30 -> 1.4682%      mean 45 -> 0.0577%      mean 60 -> 0.0016%

Renormalisation redistributes that mass across the surviving support, all of
which lies ABOVE the discarded tail, so `expected_total` comes out slightly
higher than the mean it was given: +0.0284 at mean 45, and materially more at
low totals. A caller pricing a 30-point game must know this; a caller pricing a
45-point one can round it away. It is stated rather than hidden because the
margin PMF has no equivalent — its support is symmetric and its truncation
cancels.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .distribution import base_probabilities

# Widest total the PMF carries. The largest in the 1999-2026 record is 106
# (measured 2026-09-08), so this is not a clamp anyone reaches — it is the
# point past which mass is not worth carrying. `distribution.SUPPORT` sits at
# 80 against an observed maximum |margin| of 59, the same generous ratio.
TOTAL_SUPPORT = 120

# The range the key profile resolves, and both ends SATURATE. Measured over
# 2002-2025 REG weeks 2+ (n=5,840): 54 distinct totals carry 30 or more games
# and they span exactly this interval. Outside it a per-value multiplier would
# be fitted to a handful of games and priced as though it meant something.
KEY_LOW = 16
KEY_HIGH = 73
KEY_SPAN = KEY_HIGH - KEY_LOW + 1


def key_index(total: int) -> int:
    """Position of ``total`` in a key profile, clamped to both ends.

    A FUNCTION, not an inline expression, because the fitter and the pricing
    path must agree about what each entry means. `distribution.py` records what
    it cost when they did not: `multiplier` returned 1.0 beyond KEY_MAX while
    the fitter folded the tail into kappa[28], so one entry was fitted as "28
    or more" and priced as "exactly 28" — 3.4% of the mass, found by mutation.
    One implementation, read by both.
    """
    return min(max(int(total), KEY_LOW), KEY_HIGH) - KEY_LOW


@dataclass(frozen=True)
class TotalShape:
    """Everything about the total's distribution EXCEPT where it sits.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD. There is no location here and no
    market line, so a shape handed the total line has nowhere to put one. That
    is the same structural argument `MarginShape` makes, reached by a different
    route: a margin shape cannot express DIRECTION, and a total shape cannot
    express LEVEL.

    `kappa[key_index(t)]` multiplies the base probability at total ``t``, with
    both end entries covering everything beyond them. Because every support
    point draws a multiplier, the overall SCALE is absorbed by renormalisation
    and only the RATIOS carry meaning — all-1.0 is no tilt, and so is all-7.3.
    """

    sigma: float
    kappa: tuple[float, ...]

    def __post_init__(self) -> None:
        if not math.isfinite(self.sigma):
            raise ValueError(f"sigma must be finite, got {self.sigma!r}.")
        if self.sigma <= 0.0:
            raise ValueError(
                f"sigma must be positive, got {self.sigma!r}. At zero the base "
                "is a point mass at the mean and every alternate total prices "
                "at 0 or 1; negative, the interval mass comes out negative and "
                "the PMF still sums to 1 after renormalisation."
            )
        if len(self.kappa) != KEY_SPAN:
            raise ValueError(
                f"kappa has {len(self.kappa)} entries; the profile spans "
                f"{KEY_LOW}..{KEY_HIGH}, so it needs {KEY_SPAN}. A short "
                "profile would silently leave the tilt at 1.0 across totals "
                "that carry most of the mass."
            )
        for index, value in enumerate(self.kappa):
            if not math.isfinite(value):
                raise ValueError(
                    f"kappa[{index}] (total {index + KEY_LOW}) is {value!r}, "
                    "which is not finite."
                )
            if value < 0.0:
                raise ValueError(
                    f"kappa[{index}] (total {index + KEY_LOW}) is {value!r}. A "
                    "negative multiplier makes that probability negative, and "
                    "the PMF still sums to 1 afterwards — so it scores as a "
                    "distribution."
                )
        if not any(value > 0.0 for value in self.kappa):
            raise ValueError(
                "every kappa entry is 0, so the tilt annihilates all mass "
                f"within {KEY_LOW}..{KEY_HIGH} and the PMF becomes the tails "
                "alone — which is 2% of the games."
            )

    def multiplier(self, total: int) -> float:
        """The tilt at ``total``, saturating at both ends of the profile."""
        return self.kappa[key_index(total)]


def flat_shape(sigma: float) -> TotalShape:
    """A shape with no key-number tilt at all. The base, and the null model.

    The honest counterfactual for "what is the tilt worth" refits sigma with
    this shape rather than reusing the sigma the tilt was co-fitted with — P3
    had to be corrected into that, because only the PRODUCT of sigma and the
    tilt is identified, so a sigma fitted alongside a tilt is not a dispersion
    once the tilt is gone.
    """
    return TotalShape(sigma=sigma, kappa=(1.0,) * KEY_SPAN)


def total_pmf(
    mean: float,
    shape: TotalShape,
    support: int = TOTAL_SUPPORT,
) -> tuple[list[int], list[float]]:
    """Integer totals and their probabilities: ``base(t; mean, sigma) * kappa(t)``.

    Returns ``(support, probs)`` in the form `scoring.crps` consumes, summing to
    1.0 within floating tolerance.

    THE SUPPORT STARTS AT 0, not at -support. A total below zero is not a rare
    event, it is an impossible one, and carrying mass there would put real
    probability on scorelines that cannot happen while still normalising to a
    tidy 1.0.
    """
    if not math.isfinite(mean):
        raise ValueError(
            f"mean is {mean!r}. Every base probability comes back NaN, the sum "
            "is NaN, and the division below yields a PMF of NaNs that scores "
            "to NaN — which compares False against every threshold and so "
            "passes or fails a gate by enumeration order."
        )
    if mean < 0.0 or mean > support:
        raise ValueError(
            f"a mean of {mean} is outside the 0..{support} support, so the "
            "distribution is a truncated tail rather than the thing asked for. "
            "The margin PMF records the same failure measured: a mean past its "
            "support returned a valid, normalised PMF whose expectation was "
            "off by 34 points with 18.4% of the mass on one edge atom."
        )
    totals = list(range(0, support + 1))
    base = base_probabilities(mean, shape.sigma, totals)
    tilted = [b * shape.multiplier(t) for b, t in zip(base, totals)]
    mass = math.fsum(tilted)
    if mass <= 0.0:
        raise ValueError(
            f"the tilted base sums to {mass!r}, so there is nothing to "
            "normalise. Dividing by it would give infinities or NaNs that "
            "still sum to something and still read like a PMF."
        )
    return totals, [value / mass for value in tilted]


def expected_total(support: Sequence[int], probs: Sequence[float]) -> float:
    """``E[T]`` under the PMF. Not the mean it was GIVEN, and that is the point.

    A tilt on an asymmetric base moves the expectation: `distribution.py`
    records the margin equivalent, where the shipped bands rescale a mean of +7
    by 0.655x to 1.149x depending on which band the market spread selected. The
    same question has to be asked here rather than assumed away, so the
    quantity has a name and a caller can measure the drift.
    """
    if len(support) != len(probs):
        raise ValueError(
            f"{len(support)} support points against {len(probs)} probabilities. "
            "Zipping them would silently truncate to the shorter, and the "
            "expectation would be computed over part of the distribution."
        )
    return math.fsum(t * p for t, p in zip(support, probs))
