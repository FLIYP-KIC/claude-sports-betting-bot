from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev

DIVISIONAL_ROAD_DOG_BOOST = 0.03


def weather_total_adjustment(base_total: float, wind_mph: float, precip_mm: float) -> float:
    adj = base_total
    if wind_mph >= 20:
        adj -= 3.0
    elif wind_mph >= 15:
        adj -= 1.5
    if precip_mm > 1.0:
        adj -= 2.0
    return max(adj, 30.0)


def line_movement_signal(open_ml: int, current_ml: int) -> str:
    """Positive number means line moved toward underdog (sharp action on dog)."""
    if current_ml > open_ml:
        return "sharp_on_dog"
    if current_ml < open_ml:
        return "sharp_on_favorite"
    return "neutral"


def estimate_nfl_win_prob(
    home_ml: int,
    away_ml: int,
    is_divisional: bool = False,
    away_is_dog: bool = False,
) -> float:
    home_prob, away_prob = vig_adjusted_prob(home_ml, away_ml)
    if is_divisional and away_is_dog:
        away_prob = min(0.99, away_prob + DIVISIONAL_ROAD_DOG_BOOST)
        home_prob = 1 - away_prob
    return home_prob
