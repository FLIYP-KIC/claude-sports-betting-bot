"""Model calibration helpers.

This module is intentionally data-light by default. The calibration script can
rewrite CALIBRATION_MULTIPLIERS after enough graded bets accumulate.

Phase 4 (T4.3) adds an isotonic-regression layer: ``fit_isotonic`` /
``apply_isotonic`` learn a monotone step mapping from predicted probability to
observed outcome rate via pure-Python pool-adjacent-violators (no sklearn
dependency). The mapping is a plain JSON-serializable breakpoint list, so it
can be fitted offline (scripts/fit_calibration.py) and stored/shipped as data.
The pre-existing multiplier API above is untouched — the two mechanisms are
independent.

``load_isotonic`` / ``calibrate_alpha`` put that layer on the live path: they
read a shipped map from CALIBRATION_MAP_DIR and apply it to a sport's alpha
before the market blend. Both fail open to the identity, so a missing or
malformed map cannot change a price.

NOTE for maintainers: scripts/calibrate_models.py REGENERATES this file from a
template when it runs. If that script is ever used again, its template must
first be updated to include the isotonic AND loader functions below, or they
would be clobbered.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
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


# ── Live path: load a shipped map and apply it to a sport's alpha ────────────
#
# Fitted offline by scripts/fit_calibration.py, committed as data, applied in
# run_daily before the market blend. Nothing here fits anything at runtime.

CALIBRATION_MAP_DIR = Path(__file__).resolve().parent / "calibration_maps"

# sport key -> (breakpoints, status). ONE cache holding both, deliberately:
# what prices bets and what the digest reports must not be able to drift
# apart. As two dicts the invariant held only by convention — load_isotonic's
# early return on a cache hit touched just one of them, so any code path that
# populated breakpoints without status would make the digest report
# UNCALIBRATED over calibrated pricing. A single entry makes that unsayable.
#
# Absence is cached as ([], reason) too: build_mlb_candidates calls this once
# per game, and a stat() per game for a file that is not there is pure waste.
_MAP_CACHE: dict[str, tuple[list[tuple[float, float]], str]] = {}

UNCALIBRATED = "UNCALIBRATED"


def _uncalibrated(reason: str) -> str:
    return f"{UNCALIBRATED} ({reason}) — prices carry the raw model"


def _clear_isotonic_cache() -> None:
    """Drop the loaded-map cache (test/ops hook)."""
    _MAP_CACHE.clear()


def _validate_breakpoints(raw: object) -> list[tuple[float, float]]:
    """Coerce a loaded payload into breakpoints, or return [] if it is not one.

    Rejects WHOLESALE rather than repairing. A calibration map that is not
    monotone, not sorted, or not in [0, 1] is not a calibration map — it is
    corruption or a fitter bug, and silently applying the salvageable half of
    it would misprice every game with no visible failure. The identity is the
    safe fallback; a wrong map is not.
    """
    if not isinstance(raw, list) or not raw:
        return []
    pairs: list[tuple[float, float]] = []
    for entry in raw:
        if isinstance(entry, (str, bytes)) or not isinstance(entry, (list, tuple)):
            return []
        if len(entry) != 2:
            return []
        x, value = entry
        if isinstance(x, bool) or isinstance(value, bool):
            return []
        if not isinstance(x, (int, float)) or not isinstance(value, (int, float)):
            return []
        if not 0.0 <= float(value) <= 1.0:
            return []
        pairs.append((float(x), float(value)))

    xs = [x for x, _ in pairs]
    values = [v for _, v in pairs]
    if any(b <= a for a, b in zip(xs, xs[1:])):          # x strictly ascending
        return []
    if any(b < a for a, b in zip(values, values[1:])):   # values non-decreasing
        return []
    return pairs


def _provenance(payload: dict) -> str:
    """One-line description of which curve is live and what produced it.

    A missing map is NOT a neutral failure — the alpha is systematically
    over-confident, so running uncalibrated by accident pushes prices away
    from the market and produces MORE picks. Fail-open is right; fail-open and
    silent is not, so a successful load says what it loaded rather than only
    failures speaking up.
    """
    bits = [str(payload.get("method") or "map")]
    params = payload.get("params")
    if isinstance(params, dict) and isinstance(params.get("a"), (int, float)):
        bits.append(f"a={float(params['a']):.4f}")
        if isinstance(params.get("b"), (int, float)):
            bits.append(f"b={float(params['b']):+.5f}")
    n_games = payload.get("n_games")
    if isinstance(n_games, int):
        bits.append(f"fitted on {n_games:,} games")
    generated = payload.get("generated")
    if generated:
        bits.append(f"generated {generated}")
    return " · ".join(bits)


def load_isotonic(sport: str) -> list[tuple[float, float]]:
    """Breakpoints for ``sport`` from CALIBRATION_MAP_DIR, or [] (identity).

    Reads ``<sport>.json``, whose ``breakpoints`` key holds the list produced
    by fit_isotonic. Every failure — no file, unreadable file, bad JSON,
    missing key, invalid map — returns [] rather than raising, because this
    runs inside the daily pick loop and a calibration problem must degrade to
    "uncalibrated", never to "no picks".
    """
    key = str(sport or "").strip().lower()
    if key in _MAP_CACHE:
        return _MAP_CACHE[key][0]

    breakpoints: list[tuple[float, float]] = []
    try:
        payload = json.loads((CALIBRATION_MAP_DIR / f"{key}.json").read_text())
        if isinstance(payload, dict):
            breakpoints = _validate_breakpoints(payload.get("breakpoints"))
            status = (
                _provenance(payload) if breakpoints
                else _uncalibrated("map present but INVALID")
            )
        else:
            status = _uncalibrated("map is not an object")
    except FileNotFoundError:
        status = _uncalibrated("no map shipped")
    except Exception as e:
        status = _uncalibrated(f"could not load map: {e}")

    print(f"  [calibration] {key}: {status}")

    # Cached, so this announcement happens once per process rather than once
    # per game — build_mlb_candidates calls calibrate_alpha in a loop.
    _MAP_CACHE[key] = (breakpoints, status)
    return breakpoints


def calibration_status(sport: str) -> str:
    """Human-readable description of the calibration live for ``sport``.

    For the run digest (pipeline/run_report.py), which is what actually gets
    read — the stdout line above only reaches a log file, and this repo has
    already lost five days to a failure nobody could see.

    Reads the SAME cache entry load_isotonic prices from, so this can never
    describe a calibration other than the one actually in force.

    Never raises, for the same reason load_isotonic never raises: this runs
    inside the daily pick loop, and a calibration detail must not be able to
    take the run down. Indexing _MAP_CACHE directly here once turned an
    unpopulated cache into a KeyError that killed the whole MLB path.
    """
    key = str(sport or "").strip().lower()
    try:
        load_isotonic(key)
    except Exception as e:                       # pragma: no cover - defensive
        return _uncalibrated(f"status unavailable: {e}")
    entry = _MAP_CACHE.get(key)
    return entry[1] if entry else _uncalibrated("status unavailable")


def calibrate_alpha(sport: str, alpha: float | None) -> float | None:
    """Map a model probability through ``sport``'s shipped calibration map.

    ``alpha is None`` passes straight through. That is the contract that keeps
    the abstention path intact: None means the model has no opinion, and a
    calibration map must never turn "no opinion" into a number — downstream,
    analysis.blend.logit_blend reads None as w=0 (pure market anchor, no
    pick), and manufacturing a probability here would manufacture bets out of
    missing data.

    With no map fitted, returns ``alpha`` unchanged.
    """
    if alpha is None:
        return None
    return apply_isotonic(alpha, load_isotonic(sport))
