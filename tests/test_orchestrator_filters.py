"""Tests for per-sport odds range filtering in the Python orchestrator."""
import pytest

import config


def make_pick(american_odds: int, ev: float = 0.08, sport: str = "nba") -> dict:
    return {
        "sport": sport,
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
    from agents.orchestrator import filter_picks_by_odds_range
    return filter_picks_by_odds_range(picks)


def test_accepts_minus_200_default():
    assert len(filter_odds_range([make_pick(-200)])) == 1


def test_accepts_plus_300_default():
    assert len(filter_odds_range([make_pick(300)])) == 1


def test_accepts_minus_110_default():
    assert len(filter_odds_range([make_pick(-110)])) == 1


def test_rejects_minus_201_default():
    assert len(filter_odds_range([make_pick(-201)])) == 0


def test_rejects_plus_301_default():
    assert len(filter_odds_range([make_pick(301)])) == 0


def test_override_sport_accepts_price_above_the_default_ceiling(monkeypatch):
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert len(filter_odds_range([make_pick(800, sport="widesport")])) == 1


def test_override_sport_still_rejects_above_its_own_ceiling(monkeypatch):
    """+1001 must be rejected BY THE OVERRIDE, not by the default.

    The original version of this test used +1001 against a sport whose
    override ceiling was 1000 — but +1001 also exceeds the default +300, so it
    passed without ever exercising the override. Pinning the band explicitly
    makes the assertion mean what its name claims.
    """
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert len(filter_odds_range([make_pick(1001, sport="widesport")])) == 0


def test_nba_rejects_plus_800_no_override():
    assert len(filter_odds_range([make_pick(800, sport="nba")])) == 0


def test_filters_mixed_list_per_sport(monkeypatch):
    """One list, two bands: the override sport keeps +800, everyone else drops it."""
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    picks = [
        make_pick(-110, sport="nba"),        # keep
        make_pick(800, sport="nba"),         # drop (nba band max 300)
        make_pick(800, sport="widesport"),   # keep (widesport band max 1000)
        make_pick(-201, sport="mlb"),        # drop (below default min)
    ]
    result = filter_odds_range(picks)
    assert len(result) == 2
    kept = {(p["sport"], p["american_odds"]) for p in result}
    assert kept == {("nba", -110), ("widesport", 800)}
