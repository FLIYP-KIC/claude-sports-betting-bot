from __future__ import annotations


def test_apply_calibration_returns_clamped_probability():
    from analysis.calibration import apply_calibration

    result = apply_calibration(base_prob=0.55, context="home_favorite", sport="nba")

    assert 0.0 <= result <= 1.0


def test_apply_calibration_no_context_returns_base():
    from analysis.calibration import apply_calibration

    result = apply_calibration(base_prob=0.55, context="unknown_context", sport="nba")

    assert abs(result - 0.55) < 0.0001


def test_compute_calibration_multipliers_from_records():
    from analysis.calibration import compute_multipliers_from_history

    history = [
        {"context": "home_favorite", "sport": "nba", "won": True},
        {"context": "home_favorite", "sport": "nba", "won": True},
        {"context": "home_favorite", "sport": "nba", "won": False},
        {"context": "road_underdog", "sport": "nba", "won": False},
        {"context": "road_underdog", "sport": "nba", "won": False},
    ]

    multipliers = compute_multipliers_from_history(history)

    assert multipliers["nba"]["home_favorite"] == 0.6667
    assert multipliers["nba"]["road_underdog"] == 0.0
