from __future__ import annotations

import statistics


def american_to_decimal(american: int | float) -> float:
    if american > 0:
        return (american / 100) + 1.0
    return (100 / abs(american)) + 1.0


def decimal_to_implied_prob(decimal_odds: float) -> float:
    return 1.0 / decimal_odds


def implied_prob_from_american(american: int | float) -> float:
    return decimal_to_implied_prob(american_to_decimal(american))


def calculate_ev(win_prob: float, american_odds: int | float) -> float:
    """Expected value per unit wagered. Positive = profitable edge."""
    decimal = american_to_decimal(american_odds)
    profit_if_win = decimal - 1.0
    return (win_prob * profit_if_win) - ((1 - win_prob) * 1.0)


def has_edge(win_prob: float, american_odds: int | float, min_ev: float = 0.04) -> bool:
    return calculate_ev(win_prob, american_odds) >= min_ev


def vig_adjusted_prob(home_american: int | float, away_american: int | float) -> tuple[float, float]:
    """Remove bookmaker vig from two-way market to get true implied probabilities."""
    raw_home = implied_prob_from_american(home_american)
    raw_away = implied_prob_from_american(away_american)
    total = raw_home + raw_away
    return raw_home / total, raw_away / total


# ── Phase 1 (Anchor): devigging for coherent per-book consensus ─────────────
#
# novig_power() and consensus_probs() are additive — every function above
# this line is untouched and existing tests (tests/test_edge.py) still
# exercise them directly.

_BISECTION_LO = 0.25
_BISECTION_HI = 8.0
_BISECTION_TOL = 1e-9
_BISECTION_MAX_ITER = 200


def _normalize_pair(imp_a: float, imp_b: float) -> tuple[float, float]:
    """Multiplicative (proportional) normalization of two implied probabilities
    so they sum to exactly 1.0. This is the same math vig_adjusted_prob() uses
    internally, exposed here to operate on implied probabilities directly."""
    total = imp_a + imp_b
    return imp_a / total, imp_b / total


def novig_power(imp_a: float, imp_b: float) -> tuple[float, float]:
    """Power-method devig for a two-way market given raw implied probabilities.

    Finds k > 0 such that imp_a**(1/k) + imp_b**(1/k) == 1 via bisection over
    k in [0.25, 8], then returns (imp_a**(1/k), imp_b**(1/k)).

    Unlike simple multiplicative normalization (which scales both sides down
    by the same proportion), the power method removes vig asymmetrically —
    it strips relatively more implied probability from the longer price. This
    corrects for the favorite-longshot bias: bookmakers tend to shade
    longshot prices higher (relative to true probability) than favorite
    prices, so proportional devigging alone under-corrects the longshot.

    Falls back to multiplicative normalization when:
      - imp_a + imp_b <= 1.0 (no overround to remove — a synthetic or
        degenerate market), or
      - the bisection bracket [0.25, 8] does not straddle a root (can happen
        for extreme inputs, e.g. both probabilities very close to 1).

    Raises ValueError if either input is not strictly inside (0, 1).
    """
    if not (0.0 < imp_a < 1.0) or not (0.0 < imp_b < 1.0):
        raise ValueError(
            f"implied probabilities must be in (0, 1) exclusive, got ({imp_a}, {imp_b})"
        )

    if imp_a + imp_b <= 1.0:
        return _normalize_pair(imp_a, imp_b)

    def f(k: float) -> float:
        return imp_a ** (1.0 / k) + imp_b ** (1.0 / k) - 1.0

    lo, hi = _BISECTION_LO, _BISECTION_HI
    f_lo, f_hi = f(lo), f(hi)

    if f_lo == 0.0:
        return imp_a ** (1.0 / lo), imp_b ** (1.0 / lo)
    if f_hi == 0.0:
        return imp_a ** (1.0 / hi), imp_b ** (1.0 / hi)
    if (f_lo > 0) == (f_hi > 0):
        # Bracket does not straddle a root — extreme inputs. Fall back.
        return _normalize_pair(imp_a, imp_b)

    mid = (lo + hi) / 2.0
    for _ in range(_BISECTION_MAX_ITER):
        mid = (lo + hi) / 2.0
        f_mid = f(mid)
        if abs(f_mid) < _BISECTION_TOL or (hi - lo) < _BISECTION_TOL:
            break
        if (f_mid > 0) == (f_lo > 0):
            lo, f_lo = mid, f_mid
        else:
            hi, f_hi = mid, f_mid

    k = mid
    return imp_a ** (1.0 / k), imp_b ** (1.0 / k)


def consensus_probs(pairs: list[tuple[float, float]]) -> tuple[float, float] | None:
    """Median consensus of per-book devigged (home_prob, away_prob) pairs.

    Takes the median home probability and median away probability
    independently across books, then renormalizes the pair to sum to 1.0
    (the two medians need not come from the same book, so they are not
    guaranteed to already sum to 1.0). Returns None when given an empty list.
    """
    if not pairs:
        return None

    median_home = statistics.median(p[0] for p in pairs)
    median_away = statistics.median(p[1] for p in pairs)
    return _normalize_pair(median_home, median_away)
