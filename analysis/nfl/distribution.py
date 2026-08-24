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
# WHAT IS WORTH SOMETHING: against the same sigma with the tilt switched off,
# P(|margin| = 3) is 4.91% against a realised 15.01%. The tilt takes it to
# 14.42% and is worth 0.1766 of CRPS. A Normal misprices every 3-point line by
# a factor of three, which is what spec 4.3 says and this measures.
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
    "holdout_n": 1279,
    "holdout_crps": 7.3327,
    "holdout_crps_market": 7.0388,
    "holdout_crps_no_tilt": 7.5092,
    "holdout_crps_model_point_mass": 10.3339,
    "holdout_crps_market_point_mass": 9.7658,
    "holdout_ats_logloss": 0.7117,
    "holdout_ml_logloss": 0.6416,
    "holdout_pit_worst": 0.1931,
    # THE GATE. |3| passes at -0.59 points. |7| does NOT, at +1.41, and the
    # cause is measured rather than suspected: every pre-holdout window sits
    # near 9.4% (2002-2020: 9.46%, 2016-2020: 9.38%) while the holdout is
    # 7.82%. The break falls exactly on the holdout boundary, so NO training
    # window available to this phase can see it. Owed to a later phase, where
    # forward grading can.
    "spike_3": 0.144168,        # realised 0.150100, diff -0.005932
    "spike_7": 0.092318,        # realised 0.078200, diff +0.014118
    "spike_3_no_tilt": 0.049051,
    "spike_7_no_tilt": 0.045368,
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


# ---------------------------------------------------------------------------
# Fitting the shape. Tuning games only, and the refusal is structural.
# ---------------------------------------------------------------------------

# Where the coordinate ascent starts, and where the shrinkage target is drawn
# from. 13.2 is the MEASURED conditional dispersion — market residuals
# 1999-2020 have sd 13.3207 and P2d's model RMSE is 13.2453 — and deliberately
# NOT the 14.21 that MASTER_NOTES records for sigma(margin), which is the
# UNCONDITIONAL sd and would start the search 7% too wide.
SIGMA_INIT = 13.2

# Search bounds for sigma. Wide enough that the fitted value is never the
# bound, narrow enough that a degenerate corner cannot be reached: below ~8 the
# PMF prices every alternate line at 0 or 1, above ~20 the +/-80 support starts
# clipping real mass and Sheppard's identity stops holding.
SIGMA_BOUNDS = (8.0, 20.0)

# Pseudo-counts pulling kappa toward the UNTILTED model, expressed as a
# fraction of the sample. At 0 this is the plain maximum likelihood tilt; as it
# grows the fit matches the flat model instead, which is kappa == 1.
KAPPA_SHRINKAGE = 0.10

# The ascent is nested, not interleaved. The kappa EM converges at a LINEAR
# rate and needs hundreds of steps, but with sigma held its base matrix is
# fixed, so each step is one multiply over the tilt and costs nothing. Sigma's
# golden section is the expensive half — every evaluation rebuilds the whole
# n x 161 base — and it barely moves after the first outer pass. Interleaving
# them one-for-one, which an earlier draft did, hit the iteration cap at
# 40 with kappa still moving 1e-6 per step and took 27 s per fit.
# 150, not 30, and the difference was measured rather than guessed. A 50/50
# mixture of sigma 10 and sigma 19 — deliberately harder than any pair of real
# seasons — was still gaining 6.0e-06 nats per outer step at 30. The correct
# response to slow convergence is more steps, not a lower standard: loosening
# LOGLIK_RTOL until that case passed would have been tuning the tolerance to
# the test. Real fits settle in well under ten.
MAX_SIGMA_STEPS = 150
MAX_KAPPA_STEPS = 600

# 1e-5, measured rather than assumed. At n=1,600 the fitted sigma is identical
# to six decimals at 1e-7 and at 1e-5 (12.770529 vs 12.770528) while the fit is
# 22% faster; at 1e-4 it starts moving in the fourth decimal, which is the
# precision FITTED records. So this is the loosest value that cannot change a
# published number.
GOLDEN_TOL = 1e-5
KAPPA_TOL = 1e-10

# THE OUTER LOOP CONVERGES ON THE OBJECTIVE, NOT ON SIGMA. Two drafts tested
# how far sigma moved and both failed, for different reasons that are the same
# reason: sigma and the tilt are coupled, so the ascent approaches its fixed
# point at a LINEAR rate and any parameter threshold is a race between that
# rate and the iteration cap. At a tolerance of 1e-6 the fit ran all 30 outer
# steps and stopped with a last move of 1.523e-06 — the golden section's own
# resolution. At 1e-5 it ran all 30 and stopped at 2.624e-05. Picking a third
# number would have been picking a number.
#
# The objective is the thing being maximised, so "it stopped improving" is the
# question actually being asked — and the threshold is RELATIVE, because the
# objective's magnitude is proportional to the sample. An absolute 1e-8 was
# tried and failed for the third time in the same way: at n=6,000 the
# log-likelihood is around -25,000 nats, the residual gain per outer step
# settles at 1.7e-08, and float64 accumulation over 6,000 log terms is the same
# size. The fit was being asked to beat its own arithmetic noise.
#
# 1e-10 of the objective is roughly 2.5e-06 nats at that sample size, which is
# far below anything a price could carry and comfortably above the noise.
LOGLIK_RTOL = 1e-10

# How far the augmented log-likelihood may fall between half-steps before the
# ascent is treated as broken. Both half-steps maximise the SAME objective, so
# the only legitimate decrease is floating point.
ASCENT_TOL = 1e-8


def _base_matrix(means, sigma: float, support):
    """``base_probabilities`` for many means at once. The vectorised twin.

    `base_probabilities` is the readable one and this is the one a fit can
    afford; they are tested against each other, because a second
    implementation that is never compared is just a second chance to be wrong.
    """
    import numpy as np
    from scipy.special import ndtr

    grid = np.asarray(support, dtype=float)[None, :]
    centre = np.asarray(means, dtype=float)[:, None]
    return ndtr((grid + 0.5 - centre) / sigma) - ndtr((grid - 0.5 - centre) / sigma)


def _distance_index(support):
    """``|m|`` for each support point, clipped at KEY_MAX. The tilt's index."""
    import numpy as np
    return np.minimum(np.abs(np.asarray(support, dtype=int)), KEY_MAX)


def _tilted(base, kappa, index):
    """Row-normalised ``base * kappa(|m|)``, plus the un-normalised row sums."""
    import numpy as np
    weighted = base * np.asarray(kappa, dtype=float)[index][None, :]
    totals = weighted.sum(axis=1)
    if not np.all(totals > 0.0):
        raise ValueError(
            "a game's tilted mass summed to zero across the whole support, so "
            "its likelihood is undefined. A predicted margin far outside "
            "+/-SUPPORT is the likeliest cause."
        )
    return weighted / totals[:, None], totals


def _fold_matrix(index):
    """The (support x KEY_MAX+1) indicator that folds margins onto distances."""
    import numpy as np
    fold = np.zeros((len(index), KEY_MAX + 1))
    fold[np.arange(len(index)), index] = 1.0
    return fold


def _by_distance(probs, index):
    """Row-wise ``P(|M| = a)`` for a = 0..KEY_MAX, from probabilities over m.

    A MATRIX PRODUCT, not ``np.add.at``. The scatter-add is the obvious way to
    write this and it is unbuffered, so it runs an element at a time in Python-
    level C rather than through BLAS. Measured 2026-08-24: it was the dominant
    cost of the whole fit, and the fit is called once per candidate per band.
    The indicator is rebuilt per call rather than cached, because a cache keyed
    on a mutable array is how a stale fold matrix silently reshapes a result.
    """
    return probs @ _fold_matrix(index)


def _augmented_loglik(base, kappa, index, observed_index, target, shrinkage) -> float:
    """The objective BOTH half-steps maximise, so the ascent is monotone on one.

        A = sum_i log P_i(m_i)  +  shrinkage * sum_i sum_a T_i(a) log R_i(a)

    The real games, plus ``shrinkage`` fractional observations PER GAME
    distributed like the shrinkage target ``T``. That is what makes the
    parameter a shrinkage rather than a slower road to the same answer.

    TWO EARLIER FORMS WERE WRONG, and both were caught by deriving the
    stationary point rather than by running them. Adding pseudo-counts to the
    update alone leaves the fixed point at ``expected == observed`` whatever
    the shrinkage, so the parameter changes only the speed of arrival. And
    scoring the pseudo-observations against ``log(mean_i R_i(a))`` — a log of
    an average rather than an average of logs — is not the objective whose
    derivative the update sets to zero, so the monotonicity check below would
    have been guarding the wrong quantity.

    The derivative of A with respect to log kappa(b) is
    ``(n_b + shrinkage * sum_i T_i(b)) - (1 + shrinkage) * E_b``, which is
    exactly what the multiplicative update in `fit_shape` drives to zero.
    """
    import numpy as np
    probs, _ = _tilted(base, kappa, index)
    real = float(np.log(np.maximum(probs[np.arange(len(observed_index)),
                                         observed_index], 1e-300)).sum())
    if shrinkage == 0.0:
        return real
    rows = _by_distance(probs, index)
    return real + shrinkage * float(
        (target * np.log(np.maximum(rows, 1e-300))).sum())


def _converge_kappa(base, kappa, index, counts, pseudo, shrinkage):
    """Run the multiplicative tilt update to a fixed point, sigma held.

    Returns ``(kappa, expected)``. Cheap: ``base`` does not change here, so
    each step is one multiply and a column sum. That is why the ascent is
    nested rather than interleaved.
    """
    import numpy as np
    for _ in range(MAX_KAPPA_STEPS):
        probs, _ = _tilted(base, kappa, index)
        expected = _by_distance(probs, index).sum(axis=0)
        if not np.all(expected > 0.0):
            raise ValueError(
                "a key distance has zero expected count, so its multiplicative "
                "update divides by zero. A kappa entry driven to 0 is the "
                "cause; raise `shrinkage` rather than clamping it here."
            )
        updated = kappa * (counts + pseudo) / (expected * (1.0 + shrinkage))
        moved = float(np.abs(np.log(np.maximum(updated, 1e-300))
                             - np.log(np.maximum(kappa, 1e-300))).max())
        kappa = updated
        if moved < KAPPA_TOL:
            return kappa, expected
    raise ValueError(
        f"the key profile did not converge in {MAX_KAPPA_STEPS} steps (last "
        f"move {moved:.3e} against a tolerance of {KAPPA_TOL:.0e}). Returning "
        "it anyway would ship a shape that is not a fixed point of its own "
        "update, and nothing downstream could tell."
    )


def _golden_section(objective, bounds: tuple[float, float], tol: float) -> float:
    """Maximise a unimodal 1-D objective. Hand-rolled so it can be read."""
    invphi = (math.sqrt(5.0) - 1.0) / 2.0
    lo, hi = bounds
    c, d = hi - invphi * (hi - lo), lo + invphi * (hi - lo)
    fc, fd = objective(c), objective(d)
    while hi - lo > tol:
        if fc > fd:
            hi, d, fd = d, c, fc
            c = hi - invphi * (hi - lo)
            fc = objective(c)
        else:
            lo, c, fc = c, d, fd
            d = lo + invphi * (hi - lo)
            fd = objective(d)
    # AN EQUIVALENT MUTANT LIVES HERE, and it is recorded rather than tested
    # around. The loop exits with `hi - lo < tol`, so returning `lo`, `hi` or
    # the midpoint differ by at most tol/2 — 5e-06 on sigma at the shipped
    # GOLDEN_TOL, which cannot move any number this repo reports to four
    # decimals. The 2026-08-24 sweep flagged `return lo` as a survivor; it is
    # not a defect, and inventing a test to distinguish two correct answers
    # would be a test that asserts an implementation detail.
    return (lo + hi) / 2.0


def _tuning_frame(priced, holdout: tuple[int, int],
                  exclude_seasons: tuple[int, ...]):
    """``priced`` reduced to fittable games, or a raise naming the reason.

    The holdout refusal is STRUCTURAL and it is the same one
    `margin.fit_scale` makes, for the same reason and in the same order: a
    backwards window is rejected FIRST, because ``is_between`` on a reversed
    range matches nothing and every disjointness test against it passes
    vacuously.
    """
    import polars as pl

    for column in ("season", "predicted", "result"):
        if column not in priced.columns:
            raise ValueError(
                f"fit_shape needs a {column!r} column; the frame carries "
                f"{sorted(priced.columns)}. Pass margin.predict() applied to "
                "backtest.rating_edges()."
            )
    if priced["season"].null_count():
        raise ValueError(
            f"`season` is null in {priced['season'].null_count()} of "
            f"{priced.height} games. Both filters below compare against it and "
            "a null comparison is null, so those rows would be dropped from the "
            "fit by the season exclusion AND skipped by the leak check — "
            "neither counted nor checked, and silent either way."
        )
    lo, hi = holdout
    if lo > hi:
        raise ValueError(
            f"the holdout window {holdout} runs backwards, so is_between({lo}, "
            f"{hi}) matches nothing and the leak check below passes vacuously. "
            "margin.fit_scale and fit.assert_disjoint both reject a backwards "
            "window first, for exactly this reason."
        )
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_shape was handed games from held-out season(s) {leaked}. The "
            "key-number profile and the dispersion would then be fitted on the "
            "games they are later reported on, which is the P2a mistake in "
            "different clothes."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a shape needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    return frame


def fit_shape(
    priced,
    holdout: tuple[int, int] = (2021, 2025),
    exclude_seasons: tuple[int, ...] = (2020,),
    shrinkage: float = KAPPA_SHRINKAGE,
    pseudo_shape: "MarginShape | None" = None,
) -> MarginShape:
    """Coordinate ascent on sigma and the key profile, over TUNING games only.

    ``priced`` needs `season`, `predicted` (P2d's conditional mean, in points)
    and `result`. The mean is READ and never refitted: this fits only what
    surrounds it.

    ``pseudo_shape`` is where the shrinkage pulls TOWARD. Left None it is the
    untilted model at `SIGMA_INIT`, so a large ``shrinkage`` returns kappa == 1.
    A banded fit passes the POOLED shape instead, which is how the bands are
    smoothed toward one another without a kernel bandwidth becoming yet another
    input nobody records.
    """
    import numpy as np

    frame = _tuning_frame(priced, holdout, exclude_seasons)
    if shrinkage < 0.0 or not math.isfinite(shrinkage):
        raise ValueError(
            f"shrinkage={shrinkage!r} must be finite and non-negative. A "
            "negative one pushes the tilt AWAY from the flat model, sharpening "
            "every spike past what the data says."
        )
    from . import backtest
    means = backtest.require_finite(frame, "predicted").cast(float).to_numpy()
    results = backtest.require_finite(frame, "result").cast(int).to_numpy()
    if np.abs(results).max() > SUPPORT:
        raise ValueError(
            f"a realised margin of {int(np.abs(results).max())} is outside the "
            f"+/-{SUPPORT} support, so its probability is structurally zero and "
            "its log-likelihood is -inf. Widen SUPPORT rather than dropping the "
            "game — the largest margin in the 1999-2025 record is 59."
        )

    if np.abs(means).max() > SUPPORT:
        raise ValueError(
            f"a predicted margin of {float(np.abs(means).max()):.1f} is outside "
            f"the +/-{SUPPORT} support, so that game's whole distribution "
            "underflows. Measured 2026-08-24: without this the failure surfaces "
            "as the monotonicity check tripping on the sigma step, which points "
            "at the ascent rather than at the input that broke it."
        )

    support = list(range(-SUPPORT, SUPPORT + 1))
    index = _distance_index(support)
    observed_index = results + SUPPORT
    counts = np.bincount(np.minimum(np.abs(results), KEY_MAX),
                         minlength=KEY_MAX + 1).astype(float)

    # Pseudo-counts, fixed once. Drawn from the shrinkage target's marginal
    # over |m| and scaled to `shrinkage` times the sample, so the objective
    # below does not move between iterations.
    reference = pseudo_shape if pseudo_shape is not None else flat_shape(SIGMA_INIT)
    reference_probs, _ = _tilted(
        _base_matrix(means, reference.sigma, support), reference.kappa, index)
    target = _by_distance(reference_probs, index)      # T_i(a), one row per game
    pseudo = target.sum(axis=0) * shrinkage            # what the update adds

    sigma = SIGMA_INIT
    kappa = np.ones(KEY_MAX + 1)
    base = _base_matrix(means, sigma, support)
    previous = _augmented_loglik(base, kappa, index, observed_index,
                                 target, shrinkage)

    def check(stage: str, value: float, was: float) -> float:
        if value < was - ASCENT_TOL:
            raise ValueError(
                f"the augmented log-likelihood FELL by {was - value:.3e} on the "
                f"{stage} step ({was!r} -> {value!r}). Both half-steps maximise "
                "the same objective, so a decrease is a defect in one of them "
                "and not a numerical accident. A coordinate ascent that goes "
                "downhill is invisible without this check."
            )
        return value

    converged = False
    gained = math.inf
    for _ in range(MAX_SIGMA_STEPS):
        opened = previous
        # kappa, to convergence, with sigma held. `base` is fixed here, so each
        # step is one multiply and a column sum.
        kappa, expected = _converge_kappa(base, kappa, index, counts, pseudo,
                                          shrinkage)
        previous = check("kappa", _augmented_loglik(
            base, kappa, index, observed_index, target, shrinkage), previous)

        # sigma: golden section on the same objective, with kappa held.
        def objective(candidate: float) -> float:
            return _augmented_loglik(
                _base_matrix(means, candidate, support), kappa, index,
                observed_index, target, shrinkage)

        sigma = _golden_section(objective, SIGMA_BOUNDS, GOLDEN_TOL)
        base = _base_matrix(means, sigma, support)
        previous = check("sigma", _augmented_loglik(
            base, kappa, index, observed_index, target, shrinkage), previous)

        gained = previous - opened
        if gained < LOGLIK_RTOL * max(1.0, abs(opened)):
            converged = True
            break
    if not converged:
        raise ValueError(
            f"the ascent was still gaining {gained:.3e} nats per outer step "
            f"after {MAX_SIGMA_STEPS} of them. A shape returned from here is "
            "not a fixed point of its own update, and nothing downstream could "
            "tell the difference."
        )

    # ONE LAST KAPPA PASS AT THE SETTLED SIGMA. The loop above ends on a sigma
    # step, so without this the returned kappa is a fixed point of its update
    # at the PREVIOUS sigma — close, but not the thing the docstring claims.
    # Measured 2026-08-24 before this pass: expected and observed counts
    # differed by up to 2.4e-03 over the 29 distances at n=1,200. After it,
    # they agree to the update's own tolerance.
    kappa, expected = _converge_kappa(base, kappa, index, counts, pseudo,
                                      shrinkage)

    # SCALE IS COSMETIC — but only because `multiplier` saturates at KEY_MAX so
    # that every support point draws from the profile. While it fell back to
    # 1.0 beyond KEY_MAX this line silently changed the model: scaling kappa
    # moved the balance between a tilted body and an untilted tail, i.e. it
    # walked the fit off the fixed point it had just converged to. See KEY_MAX.
    #
    # The choice of constant still moves the numbers a human reads, and the
    # obvious one is wrong: pinning kappa[KEY_MAX] to 1.0 divides the whole
    # profile by its NOISIEST entry, because |margin| >= 28 is the rarest bin.
    # Measured 2026-08-24 over 5 seeds at n=6,000, that pushed every fitted
    # entry up by 3-6% — kappa[5] and kappa[11] both came back near 1.05
    # against a dictated truth of exactly 1.00. Weighting by the fitted expected
    # counts uses the whole sample, so the divisor is the most precisely
    # estimated quantity available.
    kappa = kappa * float(expected.sum()) / float((expected * kappa).sum())
    return MarginShape(sigma=float(sigma), kappa=tuple(float(k) for k in kappa))


@dataclass(frozen=True)
class BandedShape:
    """One shape per band of a DIRECTION-FREE conditioning variable.

    The variable is an ABSOLUTE value — |spread| or |predicted margin| — and
    `shape_for` raises on a negative one. That is the same guard as
    `MarginShape` having no location field, one level up: a banded shape could
    otherwise encode direction by keying on the signed spread, and a spread's
    sign is exactly the market's opinion about who wins.
    """

    edges: tuple[float, ...]
    shapes: tuple[MarginShape, ...]

    def __post_init__(self) -> None:
        if len(self.shapes) != len(self.edges) + 1:
            raise ValueError(
                f"{len(self.edges)} edges define {len(self.edges) + 1} bands "
                f"but {len(self.shapes)} shapes were given."
            )
        for j in range(1, len(self.edges)):
            if self.edges[j] <= self.edges[j - 1]:
                raise ValueError(
                    f"edges are not strictly increasing at {j}: "
                    f"{self.edges[j - 1]} then {self.edges[j]}. A band that "
                    "cannot be reached is a shape that is never used."
                )
        for edge in self.edges:
            if edge < 0.0:
                raise ValueError(
                    f"edge {edge} is negative, so it cuts a variable that is "
                    "always non-negative and produces an unreachable band."
                )

    def shape_for(self, abs_value: float) -> MarginShape:
        if not math.isfinite(abs_value):
            raise ValueError(f"the conditioning value is {abs_value!r}.")
        if abs_value < 0.0:
            raise ValueError(
                f"the conditioning value {abs_value} is negative. This variable "
                "is an ABSOLUTE spread or margin by construction; a signed one "
                "would let the band carry direction, which is the location "
                "information the shape may never see."
            )
        for edge, shape in zip(self.edges, self.shapes):
            if abs_value < edge:
                return shape
        return self.shapes[-1]


def fit_banded_shapes(
    priced,
    column: str,
    edges: tuple[float, ...],
    holdout: tuple[int, int] = (2021, 2025),
    exclude_seasons: tuple[int, ...] = (2020,),
    shrinkage: float = KAPPA_SHRINKAGE,
    band_shrinkage: float = 1.0,
) -> BandedShape:
    """A pooled fit, then one fit per band shrunk toward it.

    ``column`` must already be non-negative — the caller takes the absolute
    value, so the direction-free property is visible at the call site rather
    than buried here.
    """
    import polars as pl

    if column not in priced.columns:
        raise ValueError(f"{column!r} is not a column of the priced frame.")
    values = priced[column]
    if values.null_count() or float(values.min()) < 0.0:
        raise ValueError(
            f"{column!r} carries nulls or negative values. Band on an ABSOLUTE "
            "quantity: a signed conditioning variable smuggles direction into "
            "the shape, which is the one thing it may not carry."
        )
    pooled = fit_shape(priced, holdout, exclude_seasons, shrinkage)
    shapes = []
    for lower, upper in zip((0.0,) + edges, edges + (math.inf,)):
        band = priced.filter(
            (pl.col(column) >= lower) & (pl.col(column) < upper)
            if math.isfinite(upper) else (pl.col(column) >= lower)
        )
        if band.height < 2:
            raise ValueError(
                f"band [{lower}, {upper}) holds {band.height} games. An empty "
                "or single-game band fits noise and then prices with it; widen "
                "the edges rather than letting it through."
            )
        shapes.append(fit_shape(band, holdout, exclude_seasons,
                                band_shrinkage, pseudo_shape=pooled))
    return BandedShape(edges=tuple(edges), shapes=tuple(shapes))
