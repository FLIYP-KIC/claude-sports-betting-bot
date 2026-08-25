"""The margin PMF: a distribution around P2d's conditional mean.

WHAT P2D LEFT. `margin.py` ships ``margin = 1.8736 + 49.4637 * edge`` — a
conditional MEAN, which prices no bet. This wraps a distribution around it.
The mean is not refitted or blended here; it arrives as a scalar argument and
is the LOCATION PARAMETER of the base.

IT IS NOT THE MEAN OF THE RESULT, and an earlier draft of this docstring said
it was. A symmetric tilt applied to a base that is not centred on zero moves
E[M], and it moves it by a factor that depends on sigma and the profile.
Measured on the shipped shapes at mu = +7: E[M] is 4.5854, 6.2069 and 8.0445
across the three |spread| bands — 0.655x, 0.887x and 1.149x the mean it was
handed. On the 2021-2025 holdout the drift has mean +0.019, sd 0.940 and
reaches 2.94 points, exceeding half a point in 53.7% of games.

THAT MATTERS FOR THE LEAK ARGUMENT BELOW, so read the two together: the shape
cannot express DIRECTION, and it demonstrably does rescale MAGNITUDE. The
guard is narrower than "the spread cannot reach the location". Whether an
|spread|-dependent magnitude scale is acceptable at all is a question for P4,
which consumes these prices; it is recorded, not resolved, here.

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
    spread's SIGN. A spread reaching this object has nowhere to put one.

THE GUARD STOPS AT THE SIGN. It does not stop the shape rescaling |E[M]| —
see the note at the top of this module, and `expected_margin`, which exists to
measure exactly that.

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

# The last |margin| the key profile resolves. `kappa[KEY_MAX]` governs
# "KEY_MAX OR MORE", not exactly KEY_MAX: the fitter bins every |margin| >= 28
# into that entry and the pricing path reads it the same way, so the tail is
# one parameter rather than a cliff. The football reasons for a spike —
# combinations of 3s and 7s — thin out well before here, and beyond it the
# observed counts fit nothing but noise.
#
# THE TWO PATHS MUST AGREE, and for a while they did not. `multiplier` returned
# 1.0 beyond KEY_MAX while `_distance_index` and `counts` folded the tail into
# kappa[28] — so kappa[28] was FITTED as "28 or more" and PRICED as "exactly
# 28". At sigma 13.2 that is 3.4% of the mass, and it also broke the claim that
# kappa's scale is absorbed by renormalisation: scaling kappa moved the balance
# between the tilted body and an untilted tail, which changed every price.
# Found by mutation 2026-08-24, when removing the post-fit normalisation left
# the suite green — the normalisation was not cosmetic, it was corrupting the
# fixed point the ascent had just converged to.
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


# What scripts/nfl_distribution_fit.py chose on 2026-08-24, recorded with the
# CONDITIONS that produced it — the form and the window travel with the scores,
# because this repo has now paid three times for a number without them.
#
# Selection was two-stage and neither stage touched the holdout. The form
# (lookback, conditioning) went by inner-split CRPS; the shrinkage went by
# key-number reproduction on the same inner window, because CRPS cannot see it:
# measured, shrinkage 0 -> 1.0 moves holdout CRPS by 0.0002 and holdout
# P(|margin| = 3) by 2.3 points. A first run selected it on CRPS, took 1.0 on
# that 0.0002 margin, and failed the gate by 2.5 points as a direct result.
#
# WHAT THE HOLDOUT SAYS, and none of it is flattering:
#
#   the model loses to the market on every distributional metric, by the same
#   margin P2d found on points — CRPS 7.3327 against 7.0388, ATS log loss
#   0.7117 against 0.6926, moneyline 0.6416 against 0.6095;
#
#   beating the POINT MASS is not evidence. CRPS sits below the MAE of its own
#   mean by 1/sqrt(2) for any calibrated forecast, and 7.3327/10.3339 = 0.7096
#   is exactly that. See scoring.py;
#
#   the PIT is middle-heavy at 0.193, so the distributions are slightly too
#   WIDE. Consistent with fitting on 2006-2020, where the model's residual sd
#   is 13.927, and scoring on 2021-2025, where it is 13.248.
#
# WHAT IS WORTH SOMETHING, against an HONEST counterfactual. Switching the tilt
# off while KEEPING the sigma it was co-fitted with is a strawman — this module
# says two paragraphs down that only their product is identified, so a sigma
# fitted alongside a tilt is not a dispersion once the tilt is gone. Refitting
# sigma by maximum likelihood with kappa flat gives 13.9631 / 13.6585 / 14.2849,
# which match the raw residual sds (13.963 / 13.646 / 14.159) almost exactly.
#
# Against THAT baseline the tilt is worth 0.0987 of CRPS, not the 0.1766 the
# strawman reports, and it takes P(|margin| = 3) from 5.23% to 14.42% against a
# realised 15.01% — a factor of 2.8. The CRPS number shrank by 44%; the
# key-number number is the one that was always the point, and it survives.
FITTED = {
    "lookback": 15,
    "conditioning": "abs_spread",
    "shrinkage": 0.1,
    "band_edges": (3.0, 7.0),
    "fit_seasons": (2006, 2020),
    "fit_n": 3601,
    # Per band of |spread|: [0, 3), [3, 7), [7, inf). These are NOT the raw
    # residual sds, which are flat at 13.963 / 13.646 / 14.159 on the fit
    # window. sigma and the tilt trade off — a wider base with a sharper tilt
    # is the same distribution as a narrower base with a milder one — and only
    # their product is identified. Do not read a band sigma as a dispersion.
    "sigmas": (17.5675, 14.7325, 13.0176),
    # The 29-entry key profile per band. WITHOUT THIS, FITTED records a
    # dispersion and no tilt, so nothing downstream can rebuild the model
    # that produced the scores below — P4 would have to re-run the fit to
    # price a bet. P2d shipped two floats because its model was two floats;
    # this one is three sigmas and three profiles, and all of it ships.
    "kappas": (
        (0.1162, 0.6177, 0.6694, 2.2797, 0.9008, 0.6061, 1.0700, 1.5410, 0.7355, 0.3014,
         1.0618, 0.4773, 0.2960, 0.5668, 0.9618, 0.3152, 0.4140, 0.7928, 0.5950, 0.2958,
         0.5871, 0.8614, 0.2801, 0.3653, 0.6904, 0.3693, 0.2662, 0.4934, 0.3357),
        (0.0807, 0.5731, 0.5727, 2.1885, 0.7402, 0.5065, 0.9523, 1.4784, 0.5832, 0.2893,
         0.9742, 0.4303, 0.3235, 0.5374, 1.0410, 0.3877, 0.5959, 0.7700, 0.6430, 0.2702,
         0.6505, 1.0112, 0.3403, 0.5108, 1.0927, 0.4329, 0.3519, 0.7182, 0.6523),
        (0.1005, 0.4676, 0.5386, 1.8797, 0.6715, 0.3970, 0.7711, 1.3930, 0.5321, 0.2514,
         0.9429, 0.4138, 0.3027, 0.5158, 1.1889, 0.3840, 0.5678, 0.8548, 0.7121, 0.4829,
         0.8009, 1.2888, 0.5268, 0.4624, 1.4715, 0.7460, 0.4953, 0.9384, 1.2466),
    ),
    "holdout_n": 1279,
    "holdout_crps": 7.3327,
    "holdout_crps_market": 7.0388,
    # Sigma REFIT with the tilt off — see the note above. The strawman that
    # keeps the co-fitted sigma reports 7.5092 and a tilt worth 0.1766.
    "holdout_crps_no_tilt": 7.4314,
    "holdout_crps_model_point_mass": 10.3339,
    "holdout_crps_market_point_mass": 9.7658,
    "holdout_ats_logloss": 0.7117,
    "holdout_ml_logloss": 0.6416,
    "holdout_pit_worst": 0.1931,
    # THE GATE. |3| passes at -0.59 points. |7| misses by +1.41 — but at
    # n=1,279 that is NOT distinguishable from sampling noise: the realised
    # 7.82% carries a 95% interval of [6.41%, 9.43%] and the model's 9.23%
    # falls INSIDE it (binomial p = 0.082). An earlier draft called the miss
    # "measured rather than suspected" and said the break falls exactly on the
    # holdout boundary; neither survives the arithmetic — 2014 (5.83%) and 2017
    # (6.64%) sit inside the training window and below the holdout mean. The
    # direction is real and worth chasing forward, the significance is not
    # there yet. Owed to a later phase; see MASTER_NOTES.
    "spike_3": 0.144168,        # realised 0.150100, diff -0.005932
    "spike_7": 0.092318,        # realised 0.078200, diff +0.014118
    "spike_3_no_tilt": 0.052300,
    "spike_7_no_tilt": 0.047800,
    "no_tilt_sigmas": (13.9631, 13.6585, 14.2849),
}


@dataclass(frozen=True)
class MarginShape:
    """Everything about the distribution EXCEPT where it sits.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD. There is no location here, and
    `kappa` is indexed by ABSOLUTE margin, so the shape is symmetric by
    construction. Direction has nowhere to live, and direction is what a spread
    knows that the rating edge is supposed to supply independently.

    `kappa[a]` multiplies the base probability at ``|m| == a``, with the last
    entry covering ``|m| >= KEY_MAX``. Because every support point draws a
    multiplier from the profile, the overall SCALE is absorbed by
    renormalisation and only the RATIOS between entries carry meaning — a
    profile of all-1.0 is no tilt at all, and so is a profile of all-7.3.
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
        """The tilt at ``margin``. Reads |margin|, which is the whole point.

        SATURATES at KEY_MAX rather than falling back to 1.0, because that is
        what the fitter estimates: `_distance_index` folds every |margin| >= 28
        into kappa[28] and `counts` bins the observations the same way. A
        fallback of 1.0 here would price a model nobody fitted.
        """
        return self.kappa[min(abs(margin), KEY_MAX)]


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
    if abs(mean) > support:
        raise ValueError(
            f"a mean of {mean} is outside the +/-{support} support, so the "
            "distribution is a truncated tail rather than the thing asked for. "
            "Measured 2026-08-24: margin_pmf(110.0, shape) returned a valid, "
            "normalised PMF with E[M] = 75.995 — off by 34 points — and 18.4% "
            "of its mass piled on the single atom at +80. `fit_shape` has "
            "guarded this on its own inputs since the same day; this is the "
            "PRICING entry point, which is the one P4 will call on an "
            "unbounded linear function of a rating."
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
