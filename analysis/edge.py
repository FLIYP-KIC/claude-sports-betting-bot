from __future__ import annotations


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
