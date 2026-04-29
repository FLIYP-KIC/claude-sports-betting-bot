from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev

GRAPPLER_VS_STRIKER_EDGE = 0.05


def estimate_ufc_win_prob(
    fighter_a_ml: int,
    fighter_b_ml: int,
    fighter_a_is_grappler: bool = False,
    fighter_b_is_striker: bool = False,
) -> float:
    a_prob, _ = vig_adjusted_prob(fighter_a_ml, fighter_b_ml)
    if fighter_a_is_grappler and fighter_b_is_striker:
        a_prob = min(0.99, a_prob + GRAPPLER_VS_STRIKER_EDGE)
    return a_prob


def method_of_victory_ev(
    finish_rate: float,
    finish_odds: int,
    min_ev: float = 0.04,
) -> dict:
    ev = calculate_ev(finish_rate, finish_odds)
    return {"has_edge": ev >= min_ev, "ev": ev, "win_prob": finish_rate}
