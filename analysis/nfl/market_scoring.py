"""Scoring a model against the markets a bet actually settles on.

P3 measured the margin distribution with CRPS and log loss. Those are proper
scores and they are the right instruments for asking whether a DISTRIBUTION is
good. They are the wrong instruments for asking whether a BET is good, and this
module exists because P3c asks the second question.

THE DIFFERENCE IS NOT PEDANTRY, IT IS 2.38 PERCENTAGE POINTS. A coin flip wins
50% of spread bets and loses money: at -110 both sides the breakeven rate is
11/21 = 52.3810%. So a model hitting 51% is a LOSING bet that reads like a
winning model, and a phase reporting "51% against a coin flip's 50%" would be
reporting a loss as a win. Every rate this module returns carries its breakeven
alongside it for that reason.

WHY THE ATS RULE LIVES HERE AND NOT IN THE DRIVER THAT FIRST WROTE IT.
`scripts/nfl_distribution_fit.py` grew the push-handling rule first, and P3c
needs the same rule plus a hit RATE the driver never computed. Two copies of one
rule is how one of them quietly loses a check — `markets.teaser_gain`,
`total_distribution.key_index` and `install_launchd.sh`'s LABELS array all
record what that has cost this repo. So the rule lives here once and the driver
calls it.
"""
from __future__ import annotations

import math
import random
from collections.abc import Sequence

import polars as pl

from .scoring import log_loss

# -110 both sides: risk 110 to win 100, so breakeven p solves 100p = 110(1-p).
# A NAMED CONSTANT rather than 0.5238 inline, because the whole failure mode
# this module guards against is somebody comparing a rate to 50%.
BREAKEVEN_AT_MINUS_110 = 11.0 / 21.0


def ats_outcomes(frame: pl.DataFrame, probabilities: Sequence[float],
                 line_column: str = "spread_line"):
    """``(kept_indices, kept_probabilities, outcomes)`` with pushes removed.

    EXTRACTED SO THE PUSH RULE HAS EXACTLY ONE IMPLEMENTATION. `ats_record`
    needs the aggregate; P3c's permutation null needs the per-game outcomes to
    shuffle. Computing the second in the driver would have put a second copy of
    "a push is excluded, never folded into a loss" one directory away from the
    first — which is the defect `markets.teaser_gain`, `key_index` and the
    launchd LABELS array each record separately.

    ``outcomes[i]`` is 1 when the MODEL was right about game ``kept[i]``: it
    takes the side it prices above even money, so a win is agreement between
    ``prob > 0.5`` and ``result > line``.
    """
    kept: list[int] = []
    kept_probs: list[float] = []
    outcomes: list[int] = []
    results = frame["result"].to_list()
    lines = frame[line_column].to_list()
    for index, (prob, result, line) in enumerate(zip(probabilities, results, lines)):
        if result == line:
            continue
        kept.append(index)
        kept_probs.append(float(prob))
        outcomes.append(1 if (float(prob) > 0.5) == (result > line) else 0)
    return kept, kept_probs, outcomes


def ats_record(frame: pl.DataFrame, probabilities: Sequence[float],
               line_column: str = "spread_line") -> dict:
    """ATS rate, log loss and push count against ``line_column``.

    THE PUSH IS EXCLUDED, NEVER FOLDED INTO A LOSS. It is reachable at every
    integer line, it is precisely the key-number mass P3 exists to model, and
    charging the model for the thing it got right would flatter the market by
    the same amount it penalises us. `markets.SpreadPrice` makes the same
    argument one level down and `scoring.log_loss` refuses an outcome outside
    {0, 1} so a caller cannot quietly forget.

    BREAKEVEN IS 52.3810% AT -110, not 50%. A rate between the two is a losing
    bet that reads like a winning model, which is the single easiest way to
    misreport this phase.
    """
    if len(probabilities) != frame.height:
        raise ValueError(
            f"{len(probabilities)} probabilities against {frame.height} games. "
            "They are positional, so a length mismatch silently prices one "
            "game with another's number rather than failing."
        )
    if line_column not in frame.columns:
        raise ValueError(
            f"{line_column!r} is not in {frame.columns}. A missing line column "
            "would otherwise be read as a line of zero, which prices every "
            "game as a pick'em."
        )

    kept, kept_probs, outcomes = ats_outcomes(frame, probabilities, line_column)
    pushes = frame.height - len(kept)
    graded = len(outcomes)
    if graded == 0:
        raise ValueError(
            f"all {frame.height} games pushed, so there is no rate to report. "
            "Returning 0 would read as 'the model lost every bet'."
        )

    # THE RATE IS THE MODEL'S SIDE, not the home side. The model bets the side
    # it prices above even money, so a rate below 50% would mean it was betting
    # the wrong side of its own number rather than that the side lost.
    wins = sum(outcomes)
    rate = wins / graded
    return {
        "n": frame.height,
        "graded": graded,
        "pushes": pushes,
        "wins": wins,
        "rate": rate,
        "breakeven": BREAKEVEN_AT_MINUS_110,
        "edge": rate - BREAKEVEN_AT_MINUS_110,
        "log_loss": log_loss(
            kept_probs,
            [1 if frame["result"].to_list()[i] > frame[line_column].to_list()[i]
             else 0 for i in kept],
        ),
    }


def games_needed(rate: float, power: float = 0.80, alpha: float = 0.05) -> int:
    """Games required to demonstrate ``rate`` beats breakeven, at ``power``.

    THE NUMBER THIS PHASE IS MOST LIKELY TO BE MISREAD WITHOUT. A two-sided
    test at 5% and 80% power needs 2,861 games to establish a 55% ATS rate and
    1,499 for 56% — against a holdout of 1,279 and a tuning window of 961. So a
    150-game segment hitting 58% is not evidence, it is what a search over
    twenty segments produces from noise, and a null result here means "no edge
    this sample can see" rather than "no edge".

    Returned so the write-up cannot quote a rate without the sample size that
    would be needed to believe it.
    """
    edge = rate - BREAKEVEN_AT_MINUS_110
    if edge <= 0.0:
        raise ValueError(
            f"a rate of {rate} is at or below the {BREAKEVEN_AT_MINUS_110:.4%} "
            "breakeven, so no sample size demonstrates an edge — there is none "
            "to demonstrate. Report it as a losing rate instead."
        )
    z_alpha = _normal_quantile(1.0 - alpha / 2.0)
    z_beta = _normal_quantile(power)
    return math.ceil((z_alpha + z_beta) ** 2 * 0.25 / edge ** 2)


def _normal_quantile(p: float) -> float:
    """Inverse standard normal CDF, Acklam's rational approximation.

    Written out rather than pulled from scipy because this repo's analysis
    layer has no scipy dependency and one function does not justify adding it.
    Accurate to about 1.15e-9 across the open interval, which is six orders
    better than the two quantiles it is ever asked for.
    """
    if not 0.0 < p < 1.0:
        raise ValueError(f"p must lie in (0, 1), got {p!r}.")
    a = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
    b = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00)
    low, high = 0.02425, 1.0 - 0.02425
    if p < low:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
               ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
    if p > high:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / \
               ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
    q = p - 0.5
    r = q * q
    return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5])*q / \
           (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1.0)


def wilson_interval(wins: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    """Wilson score interval for a proportion, NOT the normal approximation.

    The normal approximation `p +/- z*sqrt(p(1-p)/n)` is wrong in exactly the
    regime this phase works in: small segments and proportions near an edge. It
    can return a bound below 0 or above 1, and at n=40 its coverage is visibly
    off. Wilson costs three more lines and does neither.

    P3c segments the holdout into buckets of a few hundred games and then asks
    whether any of them clears 52.3810%, so an interval that is too narrow at
    small n would manufacture exactly the finding the phase is trying not to
    manufacture.
    """
    if n <= 0:
        raise ValueError(
            f"n={n}. An interval over zero games is not wide, it is undefined, "
            "and returning (0, 1) would read as a measured certainty of nothing."
        )
    if not 0 <= wins <= n:
        raise ValueError(f"wins={wins} is outside 0..{n}.")
    p = wins / n
    d = 1.0 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return centre - half, centre + half


def mean_with_interval(values: Sequence[float], z: float = 1.959964) -> dict:
    """Mean, sd, standard error and a normal CI. Every mean this phase reports.

    A DIFFERENCE WITHOUT AN INTERVAL IS NOT A RESULT — recorded three times in
    P3b-2, and each time the conclusion softened or reversed when one was
    finally attached. The interval is returned beside the mean so a caller
    cannot quote the first without the second.
    """
    n = len(values)
    if n < 2:
        raise ValueError(f"a mean over {n} value(s) has no interval.")
    mean = math.fsum(values) / n
    var = math.fsum((v - mean) ** 2 for v in values) / (n - 1)
    se = math.sqrt(var / n)
    return {"n": n, "mean": mean, "sd": math.sqrt(var), "se": se,
            "lo": mean - z * se, "hi": mean + z * se}


def error_decomposition(predicted: Sequence[float],
                        observed: Sequence[float]) -> dict:
    """Split prediction error into LOCATION and DISPERSION, exactly.

    ``mse = bias**2 + variance`` is an identity, not an approximation, when the
    variance is the POPULATION one — so this returns `identity_residual` and a
    caller can assert it is zero rather than trust the arithmetic.

    **MAE DOES NOT DECOMPOSE THIS WAY AND THE P3c PLAN SAID IT DID.** The plan's
    Task 2 asked for "MAE decomposed into bias^2 and variance"; no such identity
    exists for an absolute loss. MAE is reported here because it is the number
    every prior phase quoted (margin 10.33 vs the market's 9.77), but the
    decomposition is of MSE, and conflating the two would have put an arithmetic
    error into the phase that is supposed to find them.

    Why it matters which one dominates: a BIAS is correctable arithmetic — a
    constant subtracted from every prediction fixes it. DISPERSION is a
    modelling limit, and no amount of recentring touches it.
    """
    if len(predicted) != len(observed):
        raise ValueError(
            f"{len(predicted)} predictions against {len(observed)} outcomes."
        )
    n = len(predicted)
    if n < 2:
        raise ValueError(f"a decomposition over {n} game(s) is not meaningful.")
    errors = [p - o for p, o in zip(predicted, observed)]
    bias = math.fsum(errors) / n
    pop_var = math.fsum((e - bias) ** 2 for e in errors) / n
    mse = math.fsum(e * e for e in errors) / n
    return {
        "n": n,
        "bias": bias,
        "sd": math.sqrt(pop_var),
        "mse": mse,
        "mae": math.fsum(abs(e) for e in errors) / n,
        "bias_squared": bias * bias,
        "variance": pop_var,
        "identity_residual": mse - (bias * bias + pop_var),
    }


def disagreement_buckets(frame: pl.DataFrame, probabilities: Sequence[float],
                         mean_column: str = "predicted",
                         line_column: str = "spread_line",
                         edges: Sequence[float] = (1.0, 3.0, 7.0)) -> list[dict]:
    """An `ats_record` per bucket of ``|mean_column - line_column|``.

    THE QUESTION THIS ANSWERS is whether the model is ever right when it
    disagrees LOUDLY with the close. A model that loses overall can still be
    right on its strong disagreements — or, far more likely given the margin
    model's ATS log loss of 0.7117 against a coin flip's 0.6931, be MOST wrong
    exactly there, which would be the cleanest available evidence that the
    market holds information we do not.

    Each bucket carries its own Wilson interval and the sample size that would
    be needed to resolve its rate, because a 40-game bucket at 60% is noise
    wearing a result's clothes.
    """
    if len(probabilities) != frame.height:
        raise ValueError(
            f"{len(probabilities)} probabilities against {frame.height} games."
        )
    gaps = [abs(m - line) for m, line in
            zip(frame[mean_column].to_list(), frame[line_column].to_list())]
    bounds = [0.0, *edges, float("inf")]
    out = []
    for lo, hi in zip(bounds, bounds[1:]):
        keep = [i for i, gap in enumerate(gaps) if lo <= gap < hi]
        if not keep:
            out.append({"bucket": f"[{lo}, {hi})", "n": 0, "empty": True})
            continue
        sub = frame[keep]
        record = ats_record(sub, [probabilities[i] for i in keep], line_column)
        record["bucket"] = f"[{lo}, {hi})"
        record["ci"] = wilson_interval(record["wins"], record["graded"])
        record["resolvable_at"] = (
            games_needed(record["rate"])
            if record["rate"] > BREAKEVEN_AT_MINUS_110 else None
        )
        out.append(record)
    return out


def best_segment_null(outcomes: Sequence[int], groups: Sequence[Sequence[int]],
                      draws: int = 2000, seed: int = 20260910,
                      two_sided: bool = True) -> dict:
    """The distribution of the BEST segment's ATS rate under no true effect.

    WHY A BARE BINOMIAL TEST IS WRONG HERE. Eight segments at two or three
    levels is about twenty comparisons, and the maximum of twenty noisy rates
    exceeds breakeven routinely with no edge present at all — measured on P3c's
    own tuning window, 3.82 levels were EXPECTED above breakeven under a true
    50% everywhere and exactly 4 were observed. Comparing the winner against
    52.3810% therefore answers a question nobody asked. This shuffles the
    per-game ATS outcomes, keeps the segment memberships and sizes fixed, and
    recomputes the best-of-k — so the reference distribution is the one the
    search itself generates.

    IT TAKES OUTCOMES, NOT RATES, AND THE PLAN'S SIGNATURE WAS WRONG. P3c's plan
    declared `best_segment_null(rates, sizes, ...)`; a permutation test cannot
    be run from summary statistics, because there is nothing to permute. The
    signature was corrected here and the plan synced to it rather than the
    reverse — see the phase's own deviation note.

    ``two_sided`` prices |rate − breakeven| rather than the raw rate, because a
    segment extreme in the LOSING direction is equally a product of the search.
    P3c Task 3 found exactly that: primetime at 45.41% was the only interval in
    nineteen that excluded breakeven, and it excluded it on the wrong side. A
    one-sided null would have called that unremarkable while flagging a weaker
    winner as notable.
    """
    if not groups:
        raise ValueError("no segment levels were supplied; there is no best of nothing.")
    n = len(outcomes)
    for members in groups:
        if any(i < 0 or i >= n for i in members):
            raise ValueError(
                "a segment level indexes a game outside the outcome list, so "
                "the permutation would score a different sample than the "
                "observed statistic did."
            )
    if draws < 1:
        raise ValueError(f"draws={draws} produces no null distribution.")

    def _best(values: Sequence[int]) -> float:
        best = None
        for members in groups:
            if not members:
                continue
            rate = sum(values[i] for i in members) / len(members)
            statistic = abs(rate - BREAKEVEN_AT_MINUS_110) if two_sided else rate
            if best is None or statistic > best:
                best = statistic
        if best is None:
            raise ValueError("every segment level was empty.")
        return best

    observed = _best(outcomes)
    shuffled = list(outcomes)
    rng = random.Random(seed)
    null = []
    for _ in range(draws):
        rng.shuffle(shuffled)
        null.append(_best(shuffled))
    null.sort()

    # A PERMUTATION P-VALUE INCLUDES THE OBSERVED DRAW, hence the +1s. Without
    # them a statistic more extreme than every one of `draws` shuffles reports
    # p = 0, which is not a probability anyone measured.
    at_least = sum(1 for value in null if value >= observed)
    return {
        "observed": observed,
        "draws": draws,
        "two_sided": two_sided,
        "null_median": null[len(null) // 2],
        "null_p95": null[int(0.95 * len(null)) - 1],
        "p_value": (at_least + 1) / (draws + 1),
    }


def binomial_tail_p(wins: int, n: int,
                    p0: float = BREAKEVEN_AT_MINUS_110) -> float:
    """One-sided exact P(X >= ``wins``) when X ~ Binomial(n, ``p0``).

    EXACT RATHER THAN NORMAL-APPROXIMATE, for the same reason `wilson_interval`
    is Wilson: the segments this phase confirms are a few hundred games with a
    rate near the threshold, which is where the approximation is worst and where
    it errs toward significance.

    ``p0`` defaults to breakeven, NOT to 0.5. Testing a betting rate against a
    coin flip answers whether the model beats a monkey, not whether it beats the
    vig — and it would call a 51% segment a winner.
    """
    if n <= 0:
        raise ValueError(f"n={n}: no trials, so no tail probability.")
    if not 0 <= wins <= n:
        raise ValueError(f"wins={wins} is outside 0..{n}.")
    return math.fsum(
        math.comb(n, k) * p0 ** k * (1.0 - p0) ** (n - k)
        for k in range(wins, n + 1)
    )
