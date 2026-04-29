from __future__ import annotations
from scipy.stats import norm
from analysis.edge import vig_adjusted_prob, calculate_ev

B2B_PENALTY = 0.04


def b2b_fade_adjustment(base_prob: float, team_is_b2b: bool) -> float:
    if not team_is_b2b:
        return base_prob
    return max(0.01, base_prob - B2B_PENALTY)


def estimate_nba_win_prob(
    home_moneyline: int,
    away_moneyline: int,
    home_is_b2b: bool = False,
    away_is_b2b: bool = False,
) -> float:
    home_prob, _ = vig_adjusted_prob(home_moneyline, away_moneyline)
    home_prob = b2b_fade_adjustment(home_prob, home_is_b2b)
    if away_is_b2b:
        home_prob = min(0.99, home_prob + B2B_PENALTY)
    return home_prob


def find_prop_edge(
    player_name: str,
    stat: str,
    line: float,
    last_5_values: list[float],
    prop_over_odds: int,
    prop_under_odds: int,
    min_ev: float = 0.04,
) -> dict:
    avg = sum(last_5_values) / len(last_5_values)
    variance = sum((x - avg) ** 2 for x in last_5_values) / len(last_5_values)
    std = variance ** 0.5 or 1.0

    z_score = (avg - line) / std
    over_prob = float(norm.cdf(z_score))
    under_prob = 1.0 - over_prob

    over_ev = calculate_ev(over_prob, prop_over_odds)
    under_ev = calculate_ev(under_prob, prop_under_odds)

    if over_ev >= under_ev and over_ev >= min_ev:
        return {"direction": "over", "ev": over_ev, "win_prob": over_prob,
                "avg": avg, "line": line, "stat": stat, "player": player_name}
    if under_ev >= min_ev:
        return {"direction": "under", "ev": under_ev, "win_prob": under_prob,
                "avg": avg, "line": line, "stat": stat, "player": player_name}
    return {"direction": "none", "ev": max(over_ev, under_ev),
            "avg": avg, "line": line, "stat": stat, "player": player_name}
