"""The margin PMF: a distribution around P2d's conditional mean.

WHAT P2D LEFT. `margin.py` ships ``margin = 1.8736 + 49.4637 * edge`` — a
conditional MEAN, which prices no bet. This wraps a distribution around it.
The mean is not refitted, blended or touched here; it arrives as a scalar
argument and leaves as the location.

THE LEAK, AND WHY IT IS CLOSED BY AN ABSENT FIELD. Spec 4.3 says condition the
margin PMF on the spread. That is legitimate for SHAPE — variance structure and
key-number mass are knowable before kickoff, and `spread_line` was verified on
2026-08-24 to be a CLOSING line that nflverse publishes days ahead of the game.
It is NOT legitimate for the MEAN, which must keep coming from the rating edge
or the model becomes a market echo and "beats the market" means nothing.

Being careful about that distinction is not a guard. This is:

    MarginShape carries `sigma` and a key profile indexed by ABSOLUTE margin.
    It has no location field, and a tilt symmetric about zero cannot express
    DIRECTION — which team is favoured, which is the entire content of a
    spread's location. A spread reaching this object has nowhere to put one.

The conditioning variable is therefore `abs_spread`, itself direction-free.
This is the same move `margin.fit_scale` makes when it refuses a holdout row:
the illegitimate input has nowhere to go, rather than being trusted not to.

THE TILT MULTIPLIES THE ABSOLUTE MARGIN, NOT THE RESIDUAL, and that is the
modelling decision the whole phase turns on. 3 is a field goal and 7 is a
touchdown regardless of who was favoured, so the spikes sit at fixed margins
and do not slide around with the mean. A tilt on the residual would put them at
mean+3 and mean+7, which misprices every buy-point and destroys teaser maths —
exactly the failure spec 4.3 warns a Normal produces, arriving by a different
road.

SIGMA IS 13.2, NOT 14.2. MASTER_NOTES and spec 10.2 both record
sigma(margin) ~= 14.21; that is the UNCONDITIONAL sd of the raw margin. A PMF's
sigma is the sd around a conditional mean and is smaller — market residuals
1999-2020 have sd 13.3207 (n=5,608) and P2d's own model RMSE is 13.2453.
Importing 14.21 here would make every distribution ~7% too wide. Recorded
2026-08-24 under Measured facts, because it is precisely the number a later
phase lifts out of a notes file without its conditions.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

# Widest margin the PMF carries, either way. The largest |margin| in the whole
# 1999-2025 record is 59 (measured 2026-08-24), so this is not a clamp anyone
# reaches; it is the point past which mass is not worth carrying. Truncation
# drops on the order of 1e-9 at sigma 13.2, which renormalisation redistributes.
SUPPORT = 80

# Beyond this |margin| the key-number tilt is 1.0 by definition. The football
# reasons for a spike — combinations of 3s and 7s — thin out well before here,
# and above it the observed counts are too few to fit anything but noise.
KEY_MAX = 28


def normal_cdf(z: float) -> float:
    """Standard normal CDF, via ``math.erf``. No dependency, exact to 1 ulp-ish.

    Named rather than inlined because the fitter needs a VECTORISED twin of the
    same arithmetic and the two are tested against each other. One
    implementation of a formula is evidence that it runs.
    """
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def base_probabilities(mean: float, sigma: float,
                       support: Sequence[int]) -> list[float]:
    """Interval mass of ``N(mean, sigma)`` on each integer of ``support``.

    THE INTERVAL, NOT THE DENSITY AT A POINT. ``P(m) = Phi((m + 0.5 - mean)/s)
    - Phi((m - 0.5 - mean)/s)`` is a proper discretisation of a continuous
    distribution onto integers; the density at ``m`` is an approximation to it
    that happens to be close (~1e-4 relative at sigma 13). The exact form costs
    one extra erf and needs no apology, which the approximation would.

    NOT renormalised — the caller does that after tilting, because normalising
    twice would hide a base that put no mass on the support at all.
    """
    return [
        normal_cdf((m + 0.5 - mean) / sigma) - normal_cdf((m - 0.5 - mean) / sigma)
        for m in support
    ]


@dataclass(frozen=True)
class MarginShape:
    """Everything about the distribution EXCEPT where it sits.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD. There is no location here, and
    `kappa` is indexed by ABSOLUTE margin, so the shape is symmetric by
    construction. Direction has nowhere to live, and direction is what a spread
    knows that the rating edge is supposed to supply independently.

    `kappa[a]` multiplies the base probability at ``|m| == a`` for
    ``a <= KEY_MAX``, and is 1.0 above it. Its overall scale is irrelevant —
    renormalisation absorbs it — so only the RATIOS between entries carry
    meaning, and 1.0 means "no tilt at all".
    """

    sigma: float
    kappa: tuple[float, ...]

    def __post_init__(self) -> None:
        if not math.isfinite(self.sigma):
            raise ValueError(f"sigma must be finite, got {self.sigma!r}.")
        if self.sigma <= 0.0:
            raise ValueError(
                f"sigma must be positive, got {self.sigma!r}. At zero the base "
                "is a point mass at the mean and every alternate line prices at "
                "0 or 1; negative, the interval mass comes out negative and the "
                "PMF still sums to 1 after renormalisation."
            )
        if len(self.kappa) != KEY_MAX + 1:
            raise ValueError(
                f"kappa has {len(self.kappa)} entries; KEY_MAX={KEY_MAX} needs "
                f"{KEY_MAX + 1}, one per |margin| from 0 to {KEY_MAX}. A short "
                "profile would silently leave the tilt at 1.0 for the key "
                "numbers it stops before, which is where the mass is."
            )
        for index, value in enumerate(self.kappa):
            if not math.isfinite(value):
                raise ValueError(f"kappa[{index}] is {value!r}, which is not finite.")
            if value < 0.0:
                raise ValueError(
                    f"kappa[{index}] is {value!r}. A negative multiplier makes "
                    "the probability at |m|={index} negative, and the PMF still "
                    "sums to 1 afterwards — so it scores as a distribution."
                )
        if not any(value > 0.0 for value in self.kappa):
            raise ValueError(
                "every kappa entry is 0, so the tilt annihilates all mass "
                f"within |m| <= {KEY_MAX} and the PMF becomes the tails alone."
            )

    def multiplier(self, margin: int) -> float:
        """The tilt at ``margin``. Reads |margin|, which is the whole point."""
        distance = abs(margin)
        return self.kappa[distance] if distance <= KEY_MAX else 1.0


def flat_shape(sigma: float) -> MarginShape:
    """A shape with no key-number tilt at all. The base, and the null model."""
    return MarginShape(sigma=sigma, kappa=(1.0,) * (KEY_MAX + 1))


def margin_pmf(mean: float, shape: MarginShape,
               support: int = SUPPORT) -> tuple[list[int], list[float]]:
    """Integer margins and their probabilities: ``base(m; mean, sigma) * kappa(|m|)``.

    Returns ``(support, probs)`` in the form `scoring.crps` consumes, summing to
    1.0 within floating tolerance.
    """
    if not math.isfinite(mean):
        raise ValueError(
            f"mean is {mean!r}. Every base probability comes back NaN, the sum "
            "is NaN, and the division below yields a PMF of NaNs that scores to "
            "NaN — which compares False against every threshold and so passes "
            "or fails a gate by enumeration order."
        )
    if support < KEY_MAX:
        raise ValueError(
            f"support={support} is narrower than KEY_MAX={KEY_MAX}, so the tilt "
            "would be defined at margins the PMF does not carry. The fitted key "
            "profile and the support would then describe different objects."
        )
    margins = list(range(-support, support + 1))
    base = base_probabilities(mean, shape.sigma, margins)
    tilted = [b * shape.multiplier(m) for b, m in zip(base, margins)]
    total = math.fsum(tilted)
    if not total > 0.0:
        raise ValueError(
            f"the distribution puts no mass on [-{support}, {support}] at all "
            f"(mean={mean!r}, sigma={shape.sigma!r}). Dividing by that total "
            "returns NaN or raises. The likeliest cause is a prediction far "
            "outside the support, which underflows every term."
        )
    return margins, [value / total for value in tilted]


def expected_margin(support: Sequence[int], probs: Sequence[float]) -> float:
    """``E[M]``. Used to MEASURE how far the tilt moves the location, not to fix it."""
    return math.fsum(m * p for m, p in zip(support, probs))


def cdf_bracket(support: Sequence[int], probs: Sequence[float],
                observed: int) -> tuple[float, float]:
    """``(F(observed - 1), F(observed))`` — what the non-randomized PIT consumes.

    Lives here rather than in `scoring` because it is a property of the PMF,
    and `scoring` is deliberately ignorant of what it is scoring.
    """
    below = 0.0
    at = 0.0
    found = False
    for m, p in zip(support, probs):
        if m < observed:
            below += p
            at += p
        elif m == observed:
            at += p
            found = True
    if not found:
        raise ValueError(
            f"a margin of {observed} is outside the support, so the PIT "
            "interval for it is empty. Silently returning (F, F) would make "
            "`scoring.pit_histogram` raise one step later with a message about "
            "zero probability, which points at the forecast rather than at the "
            "support being too narrow."
        )
    return below, at
