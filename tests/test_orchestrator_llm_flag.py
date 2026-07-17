"""Tests for the ORCHESTRATOR_LLM opt-in flag (Phase 2, T2.7).

Plan decision D3: deterministic selection (drawdown halt -> $0 drop -> odds
band -> caps) is the DEFAULT path. The Opus prompt path runs only when the
environment variable ORCHESTRATOR_LLM == "1" — read at CALL time, so the
flag can flip without reimporting the module.

DB/monkeypatch patterns mirror tests/test_orchestrator_funnel.py.
"""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

import agents.orchestrator as orchestrator_module
import tracker.database as db_module
from agents.orchestrator import orchestrate_daily_picks
from pipeline.run_report import RunReport

INFO_LINE = "[INFO] Deterministic selection (ORCHESTRATOR_LLM off)"


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    # Same convention as tests/test_orchestrator_funnel.py: the legacy LLM
    # branch calls get_performance_summary(), which needs real tables.
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "flag.db")
    db_module.init_db()


@pytest.fixture(autouse=True)
def flag_unset(monkeypatch):
    # Baseline for every test: flag absent. Tests that need the LLM path
    # setenv explicitly.
    monkeypatch.delenv("ORCHESTRATOR_LLM", raising=False)


def make_report() -> RunReport:
    return RunReport(run_date=date(2026, 7, 12), mode="dry-run")


def candidate(
    sport: str = "mlb",
    model_win_prob: float = 0.58,
    american_odds: int = -110,
    ev: float = 0.05,
    event: str = "Original Candidate Game",
) -> dict:
    return {
        "sport": sport,
        "event": event,
        "bet_type": "moneyline",
        "selection": "Home ML",
        "american_odds": american_odds,
        "model_win_prob": model_win_prob,
        "ev": ev,
        "sportsbook": "draftkings",
        "reasoning": "test candidate",
    }


def install_client_guard(monkeypatch) -> list:
    """Record (and fail on) any attempt to construct the anthropic client."""
    calls: list = []

    def _boom():
        calls.append("constructed")
        raise AssertionError("anthropic client must not be constructed on this path")

    monkeypatch.setattr(orchestrator_module, "_get_client", _boom)
    return calls


def install_fake_llm(monkeypatch, response_text: str) -> dict:
    """Fake client + tracing so the LLM branch runs with no network."""
    captured: dict = {}

    class FakeMessages:
        def create(self, **kwargs):
            captured["create_kwargs"] = kwargs
            return SimpleNamespace(content=[SimpleNamespace(text=response_text)])

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setattr(orchestrator_module, "_get_client", lambda: FakeClient())

    def fake_traced_generation(*, name, model, input_payload, metadata, call):
        captured["name"] = name
        captured["model"] = model
        captured["input_payload"] = input_payload
        return call()

    monkeypatch.setattr(orchestrator_module, "traced_generation", fake_traced_generation)
    return captured


# ── (a) flag unset: deterministic default, key present, client never built ──

def test_flag_unset_never_constructs_client_even_with_key(monkeypatch, capsys):
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    calls = install_client_guard(monkeypatch)

    result = orchestrate_daily_picks(
        {"mlb": [candidate()]}, current_bankroll=500.0
    )

    assert calls == []  # client constructor untouched
    assert len(result) == 1
    assert result[0]["recommended_dollars"] > 0
    out = capsys.readouterr().out
    assert INFO_LINE in out
    assert "[WARN] Orchestrator error" not in out  # no swallowed LLM attempt


def test_flag_unset_caps_and_report_bookkeeping_still_work(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    install_client_guard(monkeypatch)
    report = make_report()
    candidates = {
        "mlb": [
            candidate(event="Healthy Game", model_win_prob=0.58, ev=0.05),
            candidate(event="Subfloor Game", model_win_prob=0.26, american_odds=300, ev=0.04),  # $0 stake
        ],
        "nba": [
            candidate(sport="nba", event="Longshot Game", american_odds=450, ev=0.15),  # band
        ],
    }

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert len(result) == 1
    assert result[0]["event"] == "Healthy Game"
    assert report.sport("mlb").final_picks == 1
    assert report.sport("mlb").dropped_zero_stake == 1
    assert report.sport("nba").dropped_odds_band == 1
    assert report.sport("mlb").best_rejected_ev == pytest.approx(0.04, abs=1e-3)   # recomputed 0.26@+300
    assert report.sport("nba").best_rejected_ev == pytest.approx(2.19, abs=1e-2)   # recomputed 0.58@+450


def test_flag_unset_respects_pick_caps(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    install_client_guard(monkeypatch)
    candidates = {
        "nba": [
            candidate(sport="nba", event=f"NBA Game {i}", model_win_prob=0.60, ev=0.10 - i * 0.001)
            for i in range(8)
        ]
    }

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0)

    assert len(result) == 5  # MAX_PICKS_PER_SPORT


@pytest.mark.parametrize("flag_value", ["0", "true", "yes", ""])
def test_only_exact_1_enables_llm_path(monkeypatch, flag_value, capsys):
    monkeypatch.setenv("ORCHESTRATOR_LLM", flag_value)
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    calls = install_client_guard(monkeypatch)

    result = orchestrate_daily_picks({"mlb": [candidate()]}, current_bankroll=500.0)

    assert calls == []
    assert len(result) == 1
    assert INFO_LINE in capsys.readouterr().out


def test_flag_unset_drawdown_halt_still_first(monkeypatch):
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    monkeypatch.setattr(orchestrator_module, "STARTING_BANKROLL", 500.0)
    install_client_guard(monkeypatch)
    report = make_report()

    result = orchestrate_daily_picks(
        {"mlb": [candidate()]}, current_bankroll=395.0, report=report  # -21% drawdown
    )

    assert result == []
    assert report.sports == {}


# ── (b) flag == "1": legacy Opus path attempted ─────────────────────────────

def test_flag_1_with_key_takes_llm_path_and_uses_its_selection(monkeypatch):
    monkeypatch.setenv("ORCHESTRATOR_LLM", "1")
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    llm_choice = {
        "sport": "mlb",
        "event": "LLM Selected Game",
        "bet_type": "moneyline",
        "selection": "Away ML",
        "american_odds": -110,
        "model_win_prob": 0.58,
        "ev": 0.05,
        "recommended_dollars": 10.0,
        "sportsbook": "draftkings",
        "reasoning": "canned",
    }
    captured = install_fake_llm(monkeypatch, json.dumps([llm_choice]))
    report = make_report()

    result = orchestrate_daily_picks(
        {"mlb": [candidate(event="Original Candidate Game")]},
        current_bankroll=500.0,
        report=report,
    )

    # Selection came from the model's canned response, not the input list.
    assert len(result) == 1
    assert result[0]["event"] == "LLM Selected Game"
    assert captured["name"] == "daily-pick-orchestrator"
    assert captured["model"] == orchestrator_module.ORCHESTRATOR_MODEL
    assert report.sport("mlb").final_picks == 1


def test_flag_1_llm_payload_contains_candidates_and_bankroll_context(monkeypatch):
    monkeypatch.setenv("ORCHESTRATOR_LLM", "1")
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")
    captured = install_fake_llm(monkeypatch, "[]")

    orchestrate_daily_picks({"mlb": [candidate()]}, current_bankroll=500.0)

    content = captured["input_payload"]["messages"][0]["content"]
    assert "Original Candidate Game" in content
    assert "current_bankroll" in content
    assert "max_daily_exposure_dollars" in content


def test_flag_1_llm_error_falls_back_to_caps(monkeypatch, capsys):
    monkeypatch.setenv("ORCHESTRATOR_LLM", "1")
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")

    def _boom():
        raise RuntimeError("api down")

    monkeypatch.setattr(orchestrator_module, "_get_client", _boom)

    result = orchestrate_daily_picks({"mlb": [candidate()]}, current_bankroll=500.0)

    assert len(result) == 1  # deterministic fallback kept the healthy pick
    assert result[0]["event"] == "Original Candidate Game"
    assert "[WARN] Orchestrator error" in capsys.readouterr().out


# ── (c) flag == "1" without a key: WARN + deterministic fallback ────────────

def test_flag_1_without_key_warns_and_returns_top_candidates(monkeypatch, capsys):
    monkeypatch.setenv("ORCHESTRATOR_LLM", "1")
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "")
    calls = install_client_guard(monkeypatch)
    report = make_report()

    result = orchestrate_daily_picks(
        {"mlb": [candidate()]}, current_bankroll=500.0, report=report
    )

    assert calls == []
    assert len(result) == 1
    assert result[0]["recommended_dollars"] > 0
    assert report.sport("mlb").final_picks == 1
    out = capsys.readouterr().out
    assert "[WARN] ANTHROPIC_API_KEY not set" in out


def test_no_key_warn_lives_only_in_flag_1_path(monkeypatch, capsys):
    # Flag off + no key -> deterministic INFO line, not the WARN.
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "")
    install_client_guard(monkeypatch)

    result = orchestrate_daily_picks({"mlb": [candidate()]}, current_bankroll=500.0)

    assert len(result) == 1
    out = capsys.readouterr().out
    assert INFO_LINE in out
    assert "[WARN] ANTHROPIC_API_KEY not set" not in out


# ── flag is read at call time, not import time ──────────────────────────────

def test_flag_read_at_call_time_flips_without_reimport(monkeypatch, capsys):
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "x")

    # Call 1: flag unset -> deterministic.
    guard_calls = install_client_guard(monkeypatch)
    result1 = orchestrate_daily_picks({"mlb": [candidate()]}, current_bankroll=500.0)
    assert guard_calls == []
    assert len(result1) == 1
    assert INFO_LINE in capsys.readouterr().out

    # Call 2 (same process, same module object): flag now "1" -> LLM path.
    monkeypatch.setenv("ORCHESTRATOR_LLM", "1")
    captured = install_fake_llm(monkeypatch, "[]")
    orchestrate_daily_picks({"mlb": [candidate()]}, current_bankroll=500.0)
    assert captured["name"] == "daily-pick-orchestrator"
