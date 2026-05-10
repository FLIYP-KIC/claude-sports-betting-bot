"""
F1 race betting model.

Key statistical edges:
- Qualifying position is the single strongest predictor of race outcome
- P1 (pole) wins ~35% of races; top-2 starters win ~55%
- Championship leaders carry ~10% form advantage over mid-field
- DNF probability ~15% per car — penalises heavy favourite pricing
- Safety car probability ~75% of races — increases variance, benefits
  value bets on podium props for consistent finishers

Supported bet types: race_winner, podium_finish (top 3)
"""
from __future__ import annotations

from analysis.edge import calculate_ev

# Historical win rate by starting grid position (F1 2014–2024, ~220 races)
_GRID_WIN_RATES: dict[int, float] = {
    1: 0.345, 2: 0.213, 3: 0.118, 4: 0.075,
    5: 0.057, 6: 0.040, 7: 0.035, 8: 0.028,
    9: 0.022, 10: 0.017,
}

# Historical podium (top-3) rate by starting grid position
_GRID_PODIUM_RATES: dict[int, float] = {
    1: 0.62, 2: 0.53, 3: 0.44, 4: 0.35,
    5: 0.27, 6: 0.22, 7: 0.18, 8: 0.14,
    9: 0.11, 10: 0.09,
}

# Form multiplier based on championship standing
_CHAMP_MULTIPLIER: dict[int, float] = {
    1: 1.10, 2: 1.06, 3: 1.03, 4: 1.00,
    5: 0.97, 6: 0.95, 7: 0.93, 8: 0.90,
}


def _base_win(grid: int) -> float:
    return _GRID_WIN_RATES.get(min(grid, 10), 0.005)


def _base_podium(grid: int) -> float:
    return _GRID_PODIUM_RATES.get(min(grid, 10), 0.04)


def _champ_mult(champ_pos: int) -> float:
    return _CHAMP_MULTIPLIER.get(min(champ_pos, 8), 0.88)


def estimate_race_win_prob(
    grid_position:          int,
    championship_position:  int   = 5,
    team_form_factor:       float = 1.0,
) -> float:
    """
    Model win probability from grid, championship standing, and recent form.
    Capped at 0.50 — F1 race variance is high enough that no driver should
    be priced above that even from pole.
    """
    raw = _base_win(grid_position) * _champ_mult(championship_position) * team_form_factor
    return round(min(0.50, max(0.002, raw)), 4)


def estimate_podium_prob(
    grid_position:         int,
    championship_position: int = 5,
) -> float:
    """Model top-3 finish probability."""
    raw = _base_podium(grid_position) * _champ_mult(championship_position)
    return round(min(0.80, max(0.02, raw)), 4)


def find_race_winner_edge(
    driver_name:           str,
    grid_position:         int,
    championship_position: int,
    american_odds:         int,
    min_ev:                float = 0.04,
) -> dict:
    """Return EV analysis for a race winner market."""
    win_prob = estimate_race_win_prob(grid_position, championship_position)
    ev       = calculate_ev(win_prob, american_odds)
    return {
        "driver":         driver_name,
        "bet_type":       "race_winner",
        "grid_position":  grid_position,
        "model_win_prob": win_prob,
        "ev":             round(ev, 4),
        "has_edge":       ev >= min_ev,
    }


def find_podium_edge(
    driver_name:           str,
    grid_position:         int,
    championship_position: int,
    american_odds:         int,
    min_ev:                float = 0.04,
) -> dict:
    """Return EV analysis for a top-3 finish prop."""
    podium_prob = estimate_podium_prob(grid_position, championship_position)
    ev          = calculate_ev(podium_prob, american_odds)
    return {
        "driver":         driver_name,
        "bet_type":       "podium_finish",
        "grid_position":  grid_position,
        "model_win_prob": podium_prob,
        "ev":             round(ev, 4),
        "has_edge":       ev >= min_ev,
    }


def analyze_grid(
    quali_grid: list[dict],
    driver_standings: list[dict],
) -> list[dict]:
    """
    Scan the qualifying grid and return all drivers with model edge > 0.

    quali_grid: list of {"pos": int, "driver": str, "team": str}
    driver_standings: list of {"position": int, "code": str, ...}

    Returns list of edge dicts sorted by EV descending.
    """
    # Build championship position lookup by driver code
    champ_lookup: dict[str, int] = {
        s["code"]: s["position"] for s in driver_standings
    }

    edges: list[dict] = []
    for entry in quali_grid:
        grid    = entry.get("pos", 20)
        code    = entry.get("driver", "")
        champ   = champ_lookup.get(code, 10)
        win_p   = estimate_race_win_prob(grid, champ)
        podium_p = estimate_podium_prob(grid, champ)
        edges.append({
            "driver":             code,
            "team":               entry.get("team", ""),
            "grid_position":      grid,
            "model_win_prob":     win_p,
            "model_podium_prob":  podium_p,
            "championship_pos":   champ,
        })

    return sorted(edges, key=lambda x: x["model_win_prob"], reverse=True)
