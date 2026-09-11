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
from collections.abc import Sequence

import polars as pl

from .scoring import log_loss

# -110 both sides: risk 110 to win 100, so breakeven p solves 100p = 110(1-p).
# A NAMED CONSTANT rather than 0.5238 inline, because the whole failure mode
# this module guards against is somebody comparing a rate to 50%.
BREAKEVEN_AT_MINUS_110 = 11.0 / 21.0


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

    kept_probs: list[float] = []
    outcomes: list[int] = []
    pushes = 0
    for prob, result, line in zip(probabilities,
                                  frame["result"].to_list(),
                                  frame[line_column].to_list()):
        if result == line:
            pushes += 1
            continue
        kept_probs.append(float(prob))
        outcomes.append(1 if result > line else 0)

    graded = len(outcomes)
    if graded == 0:
        raise ValueError(
            f"all {frame.height} games pushed, so there is no rate to report. "
            "Returning 0 would read as 'the model lost every bet'."
        )

    # THE RATE IS THE MODEL'S SIDE, not the home side. The model bets the side
    # it prices above even money, so a rate below 50% would mean it was betting
    # the wrong side of its own number rather than that the side lost.
    wins = sum(1 for prob, outcome in zip(kept_probs, outcomes)
               if (prob > 0.5) == bool(outcome))
    rate = wins / graded
    return {
        "n": frame.height,
        "graded": graded,
        "pushes": pushes,
        "wins": wins,
        "rate": rate,
        "breakeven": BREAKEVEN_AT_MINUS_110,
        "edge": rate - BREAKEVEN_AT_MINUS_110,
        "log_loss": log_loss(kept_probs, outcomes),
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
