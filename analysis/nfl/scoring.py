"""Scoring a DISTRIBUTION, written before there is a distribution to score.

WHY THIS EXISTS. P2d's instrument scores a point estimate: `backtest.mae` and
`backtest.rmse` reduce a forecast to one number and compare it to the realised
margin. Two distributions with the same mean therefore score IDENTICALLY under
both — which makes the shipped instrument exactly blind to everything P3
builds. "Do not fit against a metric that cannot see the thing you are
fitting" has now been earned twice in this repo, so the metric is built first,
before any distribution exists for it to flatter.

CRPS IS THE HEADLINE, and the reason is that it keeps the ladder continuous.
For a point mass at mu,

    CRPS(delta_mu, y) = |mu - y|

exactly — so P2d's held-out MAE of 10.3339 IS the CRPS of the degenerate
forecast, and the two phases' numbers sit on one axis. A log score has no such
bridge: it is infinite on a point mass and cannot be compared to anything P2d
reported.

BUT BEATING THE POINT MASS IS NOT A RESULT, and an earlier draft of this
docstring said it was. For a CORRECTLY CALIBRATED forecast,

    E|Y - mu|           = sigma * sqrt(2/pi) = 0.7979 sigma
    E[CRPS(N(mu,s), Y)] = sigma / sqrt(pi)   = 0.5642 sigma

so CRPS is BELOW the MAE of its own mean by a factor of 1/sqrt(2) = 0.7071,
for every distribution, as arithmetic rather than as skill. Measured on the
2026-08-24 holdout run: the model's point mass scores 10.3339 and its PMF
scores 7.3330, a ratio of 0.7096 — essentially all of that "improvement" is
the hedging bonus a proper score gives any distribution at all.

THE COMPARISONS THAT MEAN SOMETHING are therefore between two DISTRIBUTIONS:
model against market, each wearing a shape fitted to its own residuals, and
model against the same model with the key tilt switched off. Those isolate the
mean and the tilt respectively. A distribution scored against a point mass
isolates nothing.

IT IS IMPLEMENTED TWICE, and the two must agree. `crps` integrates the step
CDF; `crps_energy` uses the identity `E|X - y| - 0.5 * E|X - X'|`. They share
no line of arithmetic, so agreement is evidence rather than a hope. A single
implementation of a formula this easy to get subtly wrong is how a systematic
bias gets written into a docstring and read as noise, which is what happened
to the P2d sampling term.

THE PIT IS THE NON-RANDOMIZED ONE, and that is not a detail. The ordinary
probability integral transform of a DISCRETE forecast is non-uniform even when
the forecast is perfect, because the CDF jumps over the observation rather than
passing through it. A naive PIT would therefore report miscalibration on a
flawless model and send the next phase chasing it. The usual fix draws
`u ~ U(F(y-1), F(y))`, which restores uniformity at the cost of a seed — an
input that would have to be recorded with every number it produced, and this
repo has already lost two measurements to unrecorded inputs. The version below
(Czado, Gneiting and Held) integrates that uniform out analytically instead:
deterministic, seedless, and uniform in expectation under a correct forecast.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

# Probabilities are clamped this far from 0 and 1 before taking a log. An
# unclamped confident miss returns `inf`, which then swamps the mean and reads
# as "the model has no information" rather than as one bad game — the same
# failure `backtest.require_finite` refuses for a points metric, arriving in a
# different metric.
LOG_LOSS_EPS = 1e-15

# How far a probability vector may miss 1.0 before it is rejected. Loose enough
# to survive summing a few hundred floats, tight enough that an unnormalised
# distribution cannot pass.
NORMALISATION_TOL = 1e-9


def validated_distribution(support: Sequence[float],
                           probs: Sequence[float]) -> tuple[list[float], list[float]]:
    """``(support, probs)`` as lists, or a raise naming what is wrong.

    PUBLIC because `markets` needs the identical contract before integrating a
    distribution into a price, and a second copy of these checks would drift
    from this one in whichever direction was not being read at the time. The
    import points at `scoring` rather than at `distribution` because these
    checks know nothing about margins: an arbitrary strictly-increasing support
    of arbitrary atoms is exactly what CRPS is defined over.

    Every check here exists because its absence produces a NUMBER rather than
    an error, and a number is what gets written into a report.
    """
    x = list(support)
    p = list(probs)
    if len(x) != len(p):
        raise ValueError(
            f"support has {len(x)} points and probs has {len(p)}. Zipping them "
            "would silently truncate to the shorter, scoring a distribution "
            "nobody built."
        )
    if not x:
        raise ValueError(
            "an empty distribution scores to 0.0 by the integral below, which "
            "reads as a perfect forecast rather than as nothing having run."
        )
    for value in x:
        if not math.isfinite(value):
            raise ValueError(f"support carries a non-finite point {value!r}.")
    for j in range(1, len(x)):
        if x[j] <= x[j - 1]:
            raise ValueError(
                f"support is not strictly increasing at index {j} "
                f"({x[j - 1]!r} then {x[j]!r}). The CDF built from it would be "
                "non-monotone, and a non-monotone CDF still integrates to a "
                "finite score."
            )
    for value in p:
        if not math.isfinite(value):
            raise ValueError(f"probs carries a non-finite value {value!r}.")
        if value < 0.0:
            raise ValueError(
                f"probs carries a negative value {value!r}. A negative mass "
                "still sums and still scores, and it makes the forecast look "
                "sharper than any real one could be."
            )
    total = math.fsum(p)
    if abs(total - 1.0) > NORMALISATION_TOL:
        raise ValueError(
            f"probs sums to {total!r}, not 1.0. An unnormalised distribution "
            f"scores to a number: at sum {total:.3f} the CRPS below is wrong by "
            "roughly the same factor, in points, with nothing to show it."
        )
    return x, p


def crps(support: Sequence[float], probs: Sequence[float], observed: float) -> float:
    """Continuous ranked probability score, by the exact step-CDF integral.

    ``CRPS(F, y) = integral (F(x) - 1{x >= y})**2 dx``, in POINTS, lower better.

    The support may sit anywhere on the line and need not be integral, so a
    single atom at a fractional mean returns exactly ``|mean - observed|`` and
    the comparison against P2d's 10.3339 is literal rather than analogous.

    An observation OUTSIDE the support is scored exactly, not rejected. The
    tail beyond the last atom contributes its full length, which is the honest
    answer: a distribution that gave a 59-point margin no mass at all should be
    charged for the whole distance.
    """
    if not math.isfinite(observed):
        raise ValueError(
            f"observed is {observed!r}. A non-finite outcome propagates through "
            "the integral and reports a NaN score, which compares False against "
            "every threshold and so passes or fails a gate by accident."
        )
    x, p = validated_distribution(support, probs)

    # Below the first atom the CDF is 0, so the integrand is 1 exactly where
    # the indicator has already switched on: the interval [observed, x[0]).
    total = max(0.0, x[0] - observed)
    # Above the last atom the CDF is 1, so the integrand is 1 on
    # [x[-1], observed).
    total += max(0.0, observed - x[-1])

    cumulative = 0.0
    for j in range(len(x) - 1):
        cumulative += p[j]
        lo, hi = x[j], x[j + 1]
        if observed <= lo:
            total += (cumulative - 1.0) ** 2 * (hi - lo)
        elif observed >= hi:
            total += cumulative ** 2 * (hi - lo)
        else:
            total += cumulative ** 2 * (observed - lo)
            total += (cumulative - 1.0) ** 2 * (hi - observed)
    return total


def crps_energy(support: Sequence[float], probs: Sequence[float],
                observed: float) -> float:
    """The same quantity via ``E|X - y| - 0.5 * E|X - X'|``, for cross-checking.

    A SECOND IMPLEMENTATION, not a faster one. It shares no arithmetic with
    `crps` — no CDF, no interval decomposition — so the two agreeing is
    evidence that both are right, where one alone would only be evidence that
    it runs.

    Quadratic in the support size and therefore not the production path: at the
    161-point margin support that is ~26k terms per game. Use it on fixtures and
    on spot checks, and use `crps` for a full evaluation.
    """
    if not math.isfinite(observed):
        raise ValueError(f"observed is {observed!r}.")
    x, p = validated_distribution(support, probs)
    first = math.fsum(pj * abs(xj - observed) for xj, pj in zip(x, p))
    second = math.fsum(
        pj * pk * abs(xj - xk)
        for xj, pj in zip(x, p)
        for xk, pk in zip(x, p)
    )
    return first - 0.5 * second


def log_loss(probabilities: Sequence[float], outcomes: Sequence[int]) -> float:
    """Mean negative log likelihood of a binary market, in nats. Lower better.

    CRPS averages over the whole distribution; this scores the part of it that
    sits at the line, which is the part a bet is actually settled against. Both
    are reported, never one instead of the other.

    PUSHES ARE NOT THIS FUNCTION'S BUSINESS. A push is not an outcome in {0, 1}
    and scoring it as a loss would penalise the model for exactly the
    key-number mass the phase exists to model. The caller excludes them and
    reports the count separately; `outcomes` outside {0, 1} raises here so that
    exclusion cannot be forgotten silently.
    """
    p = list(probabilities)
    y = list(outcomes)
    if len(p) != len(y):
        raise ValueError(
            f"{len(p)} probabilities against {len(y)} outcomes. Zipping them "
            "would score the shorter prefix and report it as the sample."
        )
    if not p:
        raise ValueError(
            "log loss over 0 markets averages to NaN, which reads as 'no "
            "information' rather than 'nothing ran'."
        )
    for value in p:
        if not math.isfinite(value) or not 0.0 <= value <= 1.0:
            raise ValueError(
                f"probability {value!r} is not in [0, 1]. Outside it the log "
                "below returns NaN or a negative loss, and a negative loss "
                "wins every comparison."
            )
    for value in y:
        if value not in (0, 1):
            raise ValueError(
                f"outcome {value!r} is not 0 or 1. A push is the case this "
                "catches: it is not a loss, and folding it into one charges "
                "the model for the key-number mass it got right. Exclude "
                "pushes and report their count."
            )
    total = 0.0
    for prob, outcome in zip(p, y):
        clamped = min(max(prob, LOG_LOSS_EPS), 1.0 - LOG_LOSS_EPS)
        total -= math.log(clamped if outcome == 1 else 1.0 - clamped)
    return total / len(p)


def pit_histogram(cdf_below: Sequence[float], cdf_at: Sequence[float],
                  bins: int = 10) -> list[float]:
    """Non-randomized PIT (Czado, Gneiting, Held). 1.0 in every bin = calibrated.

    ``cdf_below[i]`` is ``F_i(y_i - 1)`` and ``cdf_at[i]`` is ``F_i(y_i)`` — the
    CDF immediately before and at the observed margin. For an integer-supported
    forecast those bracket the observation's own probability mass, and the
    transform below distributes each observation UNIFORMLY across the interval
    they span rather than picking one point inside it at random.

    Reading it: a middle-heavy histogram means the forecasts are too WIDE
    (observations land nearer the centre than the spread predicts); an
    edge-heavy one means too NARROW. A tilt means a location bias.
    """
    if bins < 2:
        raise ValueError(
            f"bins={bins} cannot show a shape: one bin is 1.0 for every "
            "forecast, calibrated or not."
        )
    below = list(cdf_below)
    at = list(cdf_at)
    if len(below) != len(at):
        raise ValueError(
            f"{len(below)} lower CDF values against {len(at)} upper ones."
        )
    if not below:
        raise ValueError(
            "a PIT over 0 games is flat, which is exactly what a calibrated "
            "one looks like."
        )
    for lo, hi in zip(below, at):
        # NO SEPARATE isfinite CHECK. It would be unreachable: every
        # comparison against NaN is False, so `not 0.0 <= nan <= 1.0` is True,
        # and inf fails the upper bound outright. Measured by mutation
        # 2026-08-24 — deleting an isfinite guard here left the full suite
        # green, which is the signature of a guard that cannot fire.
        if not 0.0 <= lo <= 1.0 or not 0.0 <= hi <= 1.0:
            raise ValueError(
                f"CDF values ({lo!r}, {hi!r}) leave [0, 1], which includes the "
                "non-finite case: every comparison against NaN is False, so a "
                "NaN arrives here rather than at a finiteness check."
            )
        if hi <= lo:
            raise ValueError(
                f"F(y-1)={lo!r} is not below F(y)={hi!r}, so the observed "
                "margin was given zero probability. The interval it spans is "
                "empty or inverted, and dividing by its width yields an "
                "infinite or negative contribution to a bin."
            )

    def bar(u: float) -> float:
        """Mean over games of the per-game PIT CDF at ``u``."""
        total = 0.0
        for lo, hi in zip(below, at):
            if u <= lo:
                continue
            total += 1.0 if u >= hi else (u - lo) / (hi - lo)
        return total / len(below)

    edges = [bar(j / bins) for j in range(bins + 1)]
    return [bins * (edges[j + 1] - edges[j]) for j in range(bins)]

# ---------------------------------------------------------------------------
# Distribution DIAGNOSTICS, as distinct from the proper scoring rules above.
# They live here rather than beside the tests that first exercised them
# because scripts/nfl_total_fit.py needs them and cannot import from tests/.
# The precedent is recorded in state.py: `composite()` once had no production
# caller, so every test of it was testing dead code while the live formula sat
# inline and drifted.
# ---------------------------------------------------------------------------

def odd_fraction(values) -> float:
    """Fraction of ``values`` that are odd. One job, so it can be falsified.

    An earlier version of this file exposed `parity_split(home, away)` returning
    the total's and the margin's odd-fraction as a pair, and claimed a lopsided
    fixture would catch a helper that computed one and reported it twice. It
    does not, and a mutation sweep on 2026-09-08 proved it: total + margin =
    2*home is a THEOREM, so the two are equal for EVERY possible (home, away)
    input, and no fixture built from scores can separate "computed both" from
    "computed one twice". The pair was untestable by construction.

    Split into one function over one list, the mutation dies: the tests below
    hand it lists whose answers DIFFER, which a constant cannot fake.
    """
    if not values:
        raise ValueError(
            "parity over 0 games is 0/0. An empty result reads as 'the two "
            "agree' rather than 'nothing was measured', which is the one "
            "failure this helper exists to make loud."
        )
    return sum(v % 2 != 0 for v in values) / len(values)


def key_number_lift(totals, expected) -> dict[int, float]:
    """Measured rate over expected rate, per total. 1.0 means no tilt at all.

    A RATIO, not a rate, because the rate alone cannot say whether a total is
    common for a football reason or merely because it sits near the mean. 44 is
    the most frequent total in the modern record AND the closest to the mean;
    only the lift separates those.
    """
    if not totals:
        raise ValueError(
            "lift over 0 games is 0/0, which reads as 'no tilt' rather than "
            "'nothing was measured'."
        )
    n = len(totals)
    lift = {}
    for value, rate in expected.items():
        if rate <= 0.0:
            raise ValueError(
                f"expected rate for total {value} is {rate}, so the lift is a "
                "division by zero that would propagate into the fitted tilt as "
                "an infinity rather than failing here."
            )
        lift[value] = (totals.count(value) / n) / rate
    return lift
