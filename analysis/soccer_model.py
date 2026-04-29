from __future__ import annotations
import math
from analysis.edge import calculate_ev, vig_adjusted_prob


def poisson_prob(mean: float, k: int) -> float:
    return (math.exp(-mean) * mean ** k) / math.factorial(k)


def match_outcome_probs(home_xg: float, away_xg: float, max_goals: int = 8) -> dict:
    home_win = draw = away_win = 0.0
    for h in range(max_goals):
        for a in range(max_goals):
            p = poisson_prob(home_xg, h) * poisson_prob(away_xg, a)
            if h > a:
                home_win += p
            elif h == a:
                draw += p
            else:
                away_win += p
    return {"home_win": home_win, "draw": draw, "away_win": away_win}


def btts_probability(home_xg: float, away_xg: float) -> float:
    prob_home_scores = 1 - poisson_prob(home_xg, 0)
    prob_away_scores = 1 - poisson_prob(away_xg, 0)
    return prob_home_scores * prob_away_scores


def find_soccer_edge(
    home_xg: float,
    away_xg: float,
    home_ml: int,
    draw_odds: int,
    away_ml: int,
    btts_yes_odds: int,
    min_ev: float = 0.04,
) -> list[dict]:
    probs = match_outcome_probs(home_xg, away_xg)
    edges = []
    for side, odds, prob in [
        ("home_win", home_ml, probs["home_win"]),
        ("draw", draw_odds, probs["draw"]),
        ("away_win", away_ml, probs["away_win"]),
    ]:
        ev = calculate_ev(prob, odds)
        if ev >= min_ev:
            edges.append({"market": side, "ev": ev, "win_prob": prob})
    btts_prob = btts_probability(home_xg, away_xg)
    btts_ev = calculate_ev(btts_prob, btts_yes_odds)
    if btts_ev >= min_ev:
        edges.append({"market": "btts_yes", "ev": btts_ev, "win_prob": btts_prob})
    return edges
