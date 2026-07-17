"""Funnel integration tests for agents/orchestrator.py — deterministic path only.

No network, no LLM: ANTHROPIC_API_KEY is monkeypatched to "" so
`orchestrate_daily_picks` takes the `apply_caps(flat_picks, ...)` fallback
directly. Verifies the Phase 0 funnel fix (T0.3):

  (a) candidates whose size_bet(...) == 0.0 are DROPPED before selection,
      never reaching the caller with recommended_dollars == 0.0
  (b) an optional `report` (RunReport) records dropped_zero_stake,
      dropped_odds_band, final_picks, and best_rejected_ev per sport
  (c) `report` is fully optional — existing/omitted-report call sites are
      unaffected (backward compatible)
"""
from __future__ import annotations

from datetime import date

import pytest

import agents.orchestrator as orchestrator_module
import tracker.database as db_module
from agents.orchestrator import orchestrate_daily_picks
from pipeline.run_report import RunReport


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    # Repo convention (see tests/test_integration.py): orchestrate_daily_picks
    # calls get_performance_summary(), which needs real tables to query even
    # though this suite never inserts rows.
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "funnel.db")
    db_module.init_db()


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    # Deterministic path: no ANTHROPIC_API_KEY means orchestrate_daily_picks
    # returns apply_caps(flat_picks, ...) directly with no network call.
    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "")


def make_report() -> RunReport:
    return RunReport(run_date=date(2026, 7, 12), mode="dry-run")


def candidate(
    sport: str,
    model_win_prob: float,
    american_odds: int,
    ev: float = 0.05,
    event: str = "Test Game",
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


# ── Case 1: healthy candidate survives and is sized ─────────────────────────

def test_healthy_candidate_survives_and_is_sized():
    report = make_report()
    candidates = {"mlb": [candidate("mlb", 0.58, -110, ev=0.05)]}

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert len(result) == 1
    assert result[0]["recommended_dollars"] > 0
    assert report.sport("mlb").final_picks == 1
    assert report.sport("mlb").dropped_zero_stake == 0


# ── Case 2: sub-floor Kelly candidate dropped as $0 stake ───────────────────

def test_below_ev_floor_candidate_dropped_and_counted():
    report = make_report()
    # p=0.53 @ -110 -> recomputed EV +1.18% < DECISION_MIN_EV (3%) — dies at
    # the EV floor (before Kelly sizing is even consulted). The claimed
    # ev=0.01 is ignored; EV is always recomputed from (win_prob, odds).
    candidates = {"mlb": [candidate("mlb", 0.53, -110, ev=0.01)]}

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert result == []
    assert report.sport("mlb").dropped_ev_floor == 1
    assert report.sport("mlb").dropped_zero_stake == 0
    assert report.sport("mlb").final_picks == 0


def test_subfloor_kelly_candidate_dropped_as_zero_stake_and_report_counts_it():
    report = make_report()
    # p=0.26 @ +300 -> recomputed EV +4.0% (passes the 3% floor) but
    # quarter-Kelly = EV/(4b) = 4%/12 = 0.33% < 1% unit floor -> $0-stake drop.
    # Longshots are the only region where the floor passes but Kelly fails.
    candidates = {"mlb": [candidate("mlb", 0.26, 300, ev=0.04)]}

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert result == []
    assert report.sport("mlb").dropped_zero_stake == 1
    assert report.sport("mlb").dropped_ev_floor == 0
    assert report.sport("mlb").final_picks == 0


def test_zero_stake_candidates_never_appear_in_output():
    # No report passed at all — dropping must not depend on report being present.
    candidates = {"mlb": [candidate("mlb", 0.26, 300, ev=0.04)]}

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0)

    assert result == []
    assert all(p.get("recommended_dollars", 0) != 0.0 for p in result)


def test_no_edge_candidate_dropped_at_ev_floor():
    report = make_report()
    candidates = {"mlb": [candidate("mlb", 0.45, -110, ev=-0.05)]}

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert result == []
    assert report.sport("mlb").dropped_ev_floor == 1


# ── Case 3: candidate dropped by odds band ──────────────────────────────────

def test_longshot_candidate_dropped_by_odds_band_and_counted():
    report = make_report()
    # nba has no odds-band override -> default band is (-200, 300); +450 sits
    # outside it. Stake itself is healthy (positive Kelly), isolating this as
    # a pure band drop, not a zero-stake drop.
    candidates = {"nba": [candidate("nba", 0.60, 450, ev=0.15)]}

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert result == []
    assert report.sport("nba").dropped_odds_band == 1
    assert report.sport("nba").dropped_zero_stake == 0


def test_band_drop_and_zero_stake_drop_are_tracked_independently():
    report = make_report()
    candidates = {
        "nba": [
            candidate("nba", 0.26, 300, ev=0.04, event="Game A"),    # zero-stake drop
            candidate("nba", 0.53, -110, ev=0.01, event="Game C"),   # EV-floor drop
            candidate("nba", 0.60, 450, ev=0.15, event="Game B"),    # band drop
        ]
    }

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert result == []
    assert report.sport("nba").dropped_zero_stake == 1
    assert report.sport("nba").dropped_ev_floor == 1
    assert report.sport("nba").dropped_odds_band == 1


# ── Case 4: caps still respected with report wired in ───────────────────────

def test_caps_still_respected_with_report_present():
    report = make_report()
    # 8 healthy nba candidates -> MAX_PICKS_PER_SPORT (5) caps the sport.
    candidates = {
        "nba": [
            candidate("nba", 0.60, -110, ev=0.10 - i * 0.001, event=f"NBA Game {i}")
            for i in range(8)
        ]
    }

    result = orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert len(result) == 5  # MAX_PICKS_PER_SPORT
    assert report.sport("nba").final_picks == 5
    assert report.sport("nba").dropped_zero_stake == 0
    assert report.sport("nba").dropped_odds_band == 0


def test_caps_respected_across_multiple_sports_with_report():
    # win_prob=0.548 @ -110 -> quarter-Kelly ~1.3% (~$12.65 at $1000), so the
    # 12-pick day cap binds BEFORE the 20% exposure cap ($200). With stronger
    # candidates every stake hits the 3% ceiling ($30) and exposure would cap
    # the day at floor(0.20/0.03)=6 picks — which is correct behavior, but not
    # what this test is about.
    report = make_report()
    candidates = {
        "nba": [candidate("nba", 0.548, -110, ev=0.20 - i * 0.001, event=f"g{i}") for i in range(5)],
        "mlb": [candidate("mlb", 0.548, -110, ev=0.18 - i * 0.001, event=f"g{i}") for i in range(5)],
        # f1 at -110 like the others: at +500 the RECOMPUTED EV (+228%) would
        # rank f1 first and its 3%-capped stakes would hit the exposure limit
        # before the day cap — correct behavior, but not what this test pins.
        "f1": [candidate("f1", 0.548, -110, ev=0.16 - i * 0.001, event=f"g{i}") for i in range(5)],
    }

    result = orchestrate_daily_picks(candidates, current_bankroll=1000.0, report=report)

    assert len(result) == 12  # MAX_PICKS_PER_DAY
    assert sum(p["recommended_dollars"] for p in result) <= 1000.0 * 0.20 + 1e-9
    assert report.final_picks_total == 0  # orchestrator does not set the report-level total (run_daily's job)
    total_final = sum(sr.final_picks for sr in report.sports.values())
    assert total_final == 12


# ── Case 5: best_rejected_ev recorded correctly ─────────────────────────────

def test_best_rejected_ev_takes_max_across_zero_stake_drops():
    report = make_report()
    candidates = {
        "mlb": [
            candidate("mlb", 0.53, -110, ev=0.012, event="Game A"),  # floor drop, recomputed +1.18%
            candidate("mlb", 0.54, -110, ev=0.030, event="Game B"),  # zero-stake drop, recomputed +3.09%
        ]
    }

    orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert report.sport("mlb").best_rejected_ev == pytest.approx(0.0309, abs=1e-3)


def test_best_rejected_ev_takes_max_across_zero_stake_and_band_drops():
    report = make_report()
    candidates = {
        "nba": [
            candidate("nba", 0.53, -110, ev=0.012, event="Game A"),  # dropped: EV floor
            candidate("nba", 0.60, 450, ev=0.20, event="Game B"),    # dropped: band; recomputed +230%
        ]
    }

    orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert report.sport("nba").best_rejected_ev == pytest.approx(2.30, abs=1e-2)


def test_best_rejected_ev_is_none_when_nothing_dropped():
    report = make_report()
    candidates = {"mlb": [candidate("mlb", 0.58, -110, ev=0.05)]}

    orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert report.sport("mlb").best_rejected_ev is None


def test_best_rejected_ev_kept_separate_per_sport():
    report = make_report()
    candidates = {
        "mlb": [candidate("mlb", 0.53, -110, ev=0.05, event="MLB Game")],  # floor: +1.18%
        "nba": [candidate("nba", 0.54, -110, ev=0.02, event="NBA Game")],  # zero-stake: +3.09%
    }

    orchestrate_daily_picks(candidates, current_bankroll=500.0, report=report)

    assert report.sport("mlb").best_rejected_ev == pytest.approx(0.0118, abs=1e-3)
    assert report.sport("nba").best_rejected_ev == pytest.approx(0.0309, abs=1e-3)


# ── Backward compatibility: report is optional everywhere ───────────────────

def test_report_kwarg_is_optional_and_defaults_to_none():
    candidates = {"mlb": [candidate("mlb", 0.58, -110, ev=0.05)]}
    result = orchestrate_daily_picks(candidates, current_bankroll=500.0)
    assert len(result) == 1
    assert result[0]["recommended_dollars"] > 0


def test_empty_candidates_with_report_returns_empty_list():
    report = make_report()
    result = orchestrate_daily_picks({}, current_bankroll=500.0, report=report)
    assert result == []


def test_drawdown_halt_returns_empty_before_touching_report(monkeypatch):
    report = make_report()
    monkeypatch.setattr(orchestrator_module, "STARTING_BANKROLL", 500.0)

    result = orchestrate_daily_picks(
        {"mlb": [candidate("mlb", 0.60, -110, ev=0.07)]},
        current_bankroll=395.0,  # -21% drawdown
        report=report,
    )

    assert result == []
    assert report.sports == {}


# ── max_daily_exposure_dollars uses config constant, not hardcoded 0.10 ────

def test_bankroll_context_exposure_uses_config_constant(monkeypatch):
    """bankroll_context["max_daily_exposure_dollars"] must be derived from
    config.MAX_DAILY_EXPOSURE_PCT (0.20), not the old hardcoded 0.10.

    This test overrides the no_llm fixture for one call: it forces the LLM
    branch with a fully faked client/tracing so the JSON payload Claude would
    have received can be inspected directly, with no real network call.
    """
    import json
    from types import SimpleNamespace
    import config

    captured: dict = {}

    class FakeMessages:
        def create(self, **kwargs):
            return SimpleNamespace(content=[SimpleNamespace(text="[]")])

    class FakeClient:
        messages = FakeMessages()

    def fake_traced_generation(*, name, model, input_payload, metadata, call):
        captured["input_payload"] = input_payload
        return call()

    monkeypatch.setattr(orchestrator_module, "ANTHROPIC_API_KEY", "dummy-key-for-test")
    monkeypatch.setattr(orchestrator_module, "_get_client", lambda: FakeClient())
    monkeypatch.setattr(orchestrator_module, "traced_generation", fake_traced_generation)
    # Phase 2 (T2.7): the LLM branch this test inspects is now opt-in.
    monkeypatch.setenv("ORCHESTRATOR_LLM", "1")

    candidates = {"mlb": [candidate("mlb", 0.58, -110, ev=0.05)]}
    orchestrate_daily_picks(candidates, current_bankroll=500.0)

    content = captured["input_payload"]["messages"][0]["content"]
    start = content.find("{")
    end = content.find("}\n\nCandidate picks") + 1
    bankroll_context = json.loads(content[start:end])

    expected = round(500.0 * config.MAX_DAILY_EXPOSURE_PCT, 2)
    assert bankroll_context["max_daily_exposure_dollars"] == expected
    assert bankroll_context["max_daily_exposure_dollars"] != round(500.0 * 0.10, 2)
