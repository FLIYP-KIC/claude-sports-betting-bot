"""Model calibration helpers.

This module is intentionally data-light by default. The calibration script can
rewrite CALIBRATION_MULTIPLIERS after enough graded bets accumulate.

Phase 4 (T4.3) adds an isotonic-regression layer: ``fit_isotonic`` /
``apply_isotonic`` learn a monotone step mapping from predicted probability to
observed outcome rate via pure-Python pool-adjacent-violators (no sklearn
dependency). The mapping is a plain JSON-serializable breakpoint list, so it
can be fitted offline (scripts/backtest_mlb.py) and stored/shipped as data.
The pre-existing multiplier API above is untouched — the two mechanisms are
independent.

NOTE for maintainers: scripts/calibrate_models.py REGENERATES this file from a
template when it runs. If that script is ever used again, its template must
first be updated to include the isotonic functions below, or they would be
clobbered.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Sequence

CALIBRATION_MULTIPLIERS: dict[str, dict[str, float]] = {
    "nba": {},
    "mlb": {},
}


def clamp_probability(prob: float, low: float = 0.01, high: float = 0.99) -> float:
    return max(low, min(high, prob))


def apply_calibration(
    base_prob: float,
    context: str,
    sport: str,
    blend_weight: float = 0.25,
) -> float:
    """
    Blend the model probability toward observed historical win rate.

    CALIBRATION_MULTIPLIERS stores observed win rates by sport/context, not raw
    multiplicative factors. A 25% blend keeps calibration gradual while the bet
    sample is still small.
    """
    sport_key = sport.lower()
    context_key = context.lower()
    observed = CALIBRATION_MULTIPLIERS.get(sport_key, {}).get(context_key)
    if observed is None:
        return clamp_probability(base_prob)
    weight = clamp_probability(blend_weight, 0.0, 1.0)
    calibrated = (base_prob * (1 - weight)) + (observed * weight)
    return round(clamp_probability(calibrated), 4)


def compute_multipliers_from_history(
    history: Iterable[dict],
    min_samples: int = 1,
) -> dict[str, dict[str, float]]:
    grouped: dict[str, dict[str, list[bool]]] = defaultdict(lambda: defaultdict(list))
    for record in history:
        sport = str(record.get("sport", "")).lower()
        context = str(record.get("context", "")).lower()
        if not sport or not context:
            continue
        won = record.get("won")
        if won is None:
            status = str(record.get("status", "")).lower()
            won = status in {"won", "w", "win", "true"}
        grouped[sport][context].append(bool(won))

    result: dict[str, dict[str, float]] = {}
    for sport, contexts in grouped.items():
        for context, outcomes in contexts.items():
            if len(outcomes) < min_samples:
                continue
            result.setdefault(sport, {})[context] = round(sum(outcomes) / len(outcomes), 4)
    return result


# ── Phase 4 (T4.3): isotonic calibration — pure-Python PAV ───────────────────
#
# Additive. Nothing above this line changed; the multiplier API keeps working
# exactly as before. See module docstring for the regeneration caveat.


def fit_isotonic(
    probs: Sequence[float],
    outcomes: Sequence[float],
) -> list[tuple[float, float]]:
    """Fit a monotone (non-decreasing) step mapping prob -> calibrated prob.

    Pool-adjacent-violators (PAV) isotonic regression, pure Python — no
    sklearn dependency. ``probs`` are the model's predicted probabilities and
    ``outcomes`` the realized 0/1 results (any numeric works; binary is the
    intended use). Observations sharing the exact same predicted probability
    are pooled into one block up front (a function cannot map one input to
    two outputs), then adjacent blocks whose means violate monotonicity are
    merged until the block means are non-decreasing.

    Returns:
        Breakpoints as ``[(x_upper, value), ...]`` sorted ascending by
        ``x_upper`` with strictly non-decreasing values — a right-inclusive
        step function (see apply_isotonic). Plain floats only, so the list is
        JSON-serializable for offline storage.

    Raises:
        ValueError: on empty input or length mismatch. Callers should treat a
        sample of less than a few hundred observations as too small to fit —
        the Phase-4 plan gates activation on backtest sample size, not here.
    """
    if len(probs) != len(outcomes):
        raise ValueError(
            f"probs and outcomes must be the same length, got {len(probs)} and {len(outcomes)}"
        )
    if not probs:
        raise ValueError("cannot fit isotonic mapping on empty data")

    # Pool exact ties in predicted probability into single (x, sum, count)
    # groups, then walk in ascending-x order.
    grouped_sums: dict[float, list[float]] = {}
    for p, y in zip(probs, outcomes):
        x = float(p)
        entry = grouped_sums.setdefault(x, [0.0, 0.0])
        entry[0] += float(y)
        entry[1] += 1.0

    # Each block: [x_upper, sum_y, count]. Merging keeps the later (larger)
    # x_upper so the step boundaries stay sorted.
    blocks: list[list[float]] = []
    for x in sorted(grouped_sums):
        sum_y, count = grouped_sums[x]
        blocks.append([x, sum_y, count])
        while len(blocks) >= 2:
            prev, last = blocks[-2], blocks[-1]
            if prev[1] / prev[2] < last[1] / last[2]:
                break  # strictly increasing means -> monotone, stop merging
            merged = [last[0], prev[1] + last[1], prev[2] + last[2]]
            blocks[-2:] = [merged]

    return [(x, sum_y / count) for x, sum_y, count in blocks]


def apply_isotonic(p: float, breakpoints: Sequence[Sequence[float]]) -> float:
    """Map a probability through a fitted isotonic step function.

    ``breakpoints`` is the ``[(x_upper, value), ...]`` list from fit_isotonic
    (tuples or lists — a JSON round-trip yields lists and works unchanged).
    Returns the value of the first breakpoint whose ``x_upper >= p``; inputs
    above the last breakpoint get the last value (constant extrapolation on
    both tails, standard for isotonic mappings).

    Fail-open contract: an empty/None breakpoint list returns ``p``
    unchanged, so "no calibration fitted yet" is the identity — same spirit
    as apply_calibration's no-context passthrough.
    """
    if not breakpoints:
        return p
    for x_upper, value in breakpoints:
        if p <= x_upper:
            return value
    return breakpoints[-1][1]
