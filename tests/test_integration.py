"""Integration smoke tests — full pipeline connects without crashing on empty data."""
import pytest
from datetime import date
from unittest.mock import patch

import tracker.database as db_module
from tracker.database import init_db, get_performance_summary
from analysis.edge import calculate_ev, has_edge
from analysis.bankroll import BankrollState, size_bet, is_drawdown_halted
from agents.orchestrator import orchestrate_daily_picks


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "smoke.db")
    init_db()


def test_orchestrator_empty_candidates():
    result = orchestrate_daily_picks({}, current_bankroll=500.0)
    assert result == []


def test_orchestrator_drawdown_halt():
    with patch("agents.orchestrator.STARTING_BANKROLL", 500.0):
        result = orchestrate_daily_picks(
            {"nba": [{"sport": "nba", "event": "Test", "selection": "X",
                      "american_odds": -110, "model_win_prob": 0.60, "ev": 0.07}]},
            current_bankroll=395.0,  # -21% drawdown
        )
    assert result == []


def test_edge_to_dollar_sizing_chain():
    assert has_edge(win_prob=0.58, american_odds=-110)
    ev = calculate_ev(0.58, -110)
    assert ev > 0.04
    state = BankrollState(current=500.0, starting=500.0)
    dollars = size_bet(0.58, -110, state)
    assert 5.00 <= dollars <= 15.00


def test_full_pipeline_no_crash():
    state = BankrollState(current=500.0, starting=500.0)
    assert not is_drawdown_halted(state)
    dollars = size_bet(0.56, -110, state)
    assert dollars > 0
    result = orchestrate_daily_picks({}, current_bankroll=500.0)
    assert isinstance(result, list)


def test_performance_summary_empty_db():
    perf = get_performance_summary()
    assert perf["total_bets"] == 0
    assert perf["roi_pct"] == 0.0
    assert perf["win_rate"] == 0.0
