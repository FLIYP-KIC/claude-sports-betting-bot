"""Model calibration helpers.

This module is intentionally data-light by default. The calibration script can
rewrite CALIBRATION_MULTIPLIERS after enough graded bets accumulate.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Iterable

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
