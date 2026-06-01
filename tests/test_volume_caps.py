"""Tests for deterministic pick-volume and exposure caps."""
import pytest
from agents.orchestrator import apply_caps


def pick(sport: str, ev: float, dollars: float, odds: int = -110) -> dict:
    return {
        "sport": sport,
        "event": f"{sport} game",
        "selection": "x",
        "american_odds": odds,
        "model_win_prob": 0.55,
        "ev": ev,
        "recommended_dollars": dollars,
        "sportsbook": "draftkings",
    }


def test_caps_per_sport_to_five():
    picks = [pick("nba", ev=0.10 - i * 0.001, dollars=5.0) for i in range(8)]
    result = apply_caps(picks, bankroll=1000.0)
    assert len(result) == 5
    assert all(p["sport"] == "nba" for p in result)


def test_caps_total_to_twelve():
    picks = (
        [pick("nba", ev=0.20 - i * 0.001, dollars=5.0) for i in range(5)]
        + [pick("mlb", ev=0.18 - i * 0.001, dollars=5.0) for i in range(5)]
        + [pick("f1", ev=0.16 - i * 0.001, dollars=5.0, odds=500) for i in range(5)]
    )
    result = apply_caps(picks, bankroll=1000.0)
    assert len(result) == 12


def test_exposure_capped_at_twenty_pct():
    picks = [pick("nba", ev=0.20 - i * 0.001, dollars=60.0) for i in range(5)]
    result = apply_caps(picks, bankroll=1000.0)
    total = sum(p["recommended_dollars"] for p in result)
    assert total <= 1000.0 * 0.20  # 200.0 cap → at most 3 of the $60 picks


def test_empty_input_returns_empty():
    assert apply_caps([], bankroll=1000.0) == []
