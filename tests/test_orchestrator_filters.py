"""Tests for odds range filtering in the Python orchestrator."""
import pytest


def make_pick(american_odds: int, ev: float = 0.08) -> dict:
    return {
        "sport": "nba",
        "event": "Lakers vs Warriors",
        "bet_type": "moneyline",
        "selection": "Lakers ML",
        "american_odds": american_odds,
        "model_win_prob": 0.56,
        "ev": ev,
        "sportsbook": "draftkings",
        "reasoning": "test pick",
    }


def filter_odds_range(picks: list[dict]) -> list[dict]:
    """Import target — will fail until implemented."""
    from agents.orchestrator import filter_picks_by_odds_range
    return filter_picks_by_odds_range(picks)


def test_accepts_minus_150():
    picks = [make_pick(-150)]
    assert len(filter_odds_range(picks)) == 1


def test_accepts_plus_200():
    picks = [make_pick(200)]
    assert len(filter_odds_range(picks)) == 1


def test_accepts_minus_110():
    picks = [make_pick(-110)]
    assert len(filter_odds_range(picks)) == 1


def test_rejects_minus_151():
    picks = [make_pick(-151)]
    assert len(filter_odds_range(picks)) == 0


def test_rejects_plus_201():
    picks = [make_pick(201)]
    assert len(filter_odds_range(picks)) == 0


def test_rejects_plus_350():
    picks = [make_pick(350)]
    assert len(filter_odds_range(picks)) == 0


def test_filters_mixed_list():
    picks = [make_pick(-110), make_pick(350), make_pick(-200), make_pick(+150)]
    result = filter_odds_range(picks)
    assert len(result) == 2
    assert all(-150 <= p["american_odds"] <= 200 for p in result)
