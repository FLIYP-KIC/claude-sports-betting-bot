from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev
from analysis.calibration import apply_calibration

PARK_FACTORS: dict[str, float] = {
    "Coors Field": 1.35,
    "Great American Ball Park": 1.10,
    "Fenway Park": 1.08,
    "Wrigley Field": 1.05,
    "PNC Park": 0.92,
    "T-Mobile Park": 0.90,
    "Oracle Park": 0.88,
    "Petco Park": 0.87,
}


def park_adjusted_total(base_total: float, venue: str) -> float:
    return round(base_total * PARK_FACTORS.get(venue, 1.0), 1)


def pitcher_quality_score(era: float, xfip: float | None, innings: float) -> float:
    if innings < 20:
        return 0.5
    metric = xfip if xfip else era
    return max(0.0, min(1.0, (5.0 - metric) / 3.0))


def estimate_mlb_win_prob(
    home_ml: int,
    away_ml: int,
    home_pitcher_score: float = 0.5,
    away_pitcher_score: float = 0.5,
) -> float:
    home_prob, _ = vig_adjusted_prob(home_ml, away_ml)
    pitcher_diff = home_pitcher_score - away_pitcher_score
    adjustment = pitcher_diff * 0.06
    adjusted = max(0.01, min(0.99, home_prob + adjustment))
    context = "home_favorite" if adjusted >= 0.5 else "home_underdog"
    return apply_calibration(adjusted, context=context, sport="mlb")


def first_five_value(
    home_f5_ml: int,
    away_f5_ml: int,
    home_pitcher_score: float,
    away_pitcher_score: float,
    min_ev: float = 0.04,
) -> dict:
    home_prob = estimate_mlb_win_prob(
        home_f5_ml, away_f5_ml, home_pitcher_score, away_pitcher_score
    )
    home_ev = calculate_ev(home_prob, home_f5_ml)
    away_ev = calculate_ev(1 - home_prob, away_f5_ml)
    if home_ev >= away_ev and home_ev >= min_ev:
        return {"side": "home", "ev": home_ev, "win_prob": home_prob}
    if away_ev >= min_ev:
        return {"side": "away", "ev": away_ev, "win_prob": 1 - home_prob}
    return {"side": "none", "ev": max(home_ev, away_ev), "win_prob": home_prob}
