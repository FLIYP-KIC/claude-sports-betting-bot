from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev


def surface_adjusted_prob(
    player_a_ml: int,
    player_b_ml: int,
    player_a_surface_win_rate: float,
    player_b_surface_win_rate: float,
    average_win_rate: float = 0.50,
) -> float:
    a_prob, _ = vig_adjusted_prob(player_a_ml, player_b_ml)
    a_edge = player_a_surface_win_rate - average_win_rate
    b_edge = player_b_surface_win_rate - average_win_rate
    net_adjustment = (a_edge - b_edge) * 0.5
    return min(0.99, max(0.01, a_prob + net_adjustment))


def find_surface_edge(
    player_a_ml: int,
    player_b_ml: int,
    player_a_surface_win_rate: float,
    player_b_surface_win_rate: float,
    min_ev: float = 0.04,
) -> dict:
    a_prob = surface_adjusted_prob(
        player_a_ml, player_b_ml,
        player_a_surface_win_rate, player_b_surface_win_rate,
    )
    b_prob = 1 - a_prob
    a_ev = calculate_ev(a_prob, player_a_ml)
    b_ev = calculate_ev(b_prob, player_b_ml)
    if a_ev >= b_ev and a_ev >= min_ev:
        return {"player": "a", "ev": a_ev, "win_prob": a_prob}
    if b_ev >= min_ev:
        return {"player": "b", "ev": b_ev, "win_prob": b_prob}
    return {"player": "none", "ev": max(a_ev, b_ev), "win_prob": a_prob}
