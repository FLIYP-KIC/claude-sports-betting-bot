"""Grading the per-game evaluation capture (feeds the blend-weight fit).

Separate from bet grading: the capture covers every game the engine priced,
and all but a handful were never bet. A statsapi failure must leave rows
ungraded for the next run rather than raise — the dataset is cumulative, so
a missed night costs nothing but a crash costs the whole autograde job.
"""
from __future__ import annotations

import pytest

import scripts.auto_grade as ag
from tracker import database
from tracker.models import ModelEvaluation


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()


FINALS = [{
    "home_team": "Detroit Tigers", "away_team": "Kansas City Royals",
    "home_score": 5, "away_score": 3,
}]


def _row(event="Detroit Tigers vs Kansas City Royals", **kw):
    base = dict(
        sport="mlb", event=event, game_date="2026-08-15",
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        commence_time="2026-08-15T23:00:00+00:00",
        anchor_home=0.49, alpha_raw_home=0.72, alpha_cal_home=0.64,
        p_final_home=0.528, blend_weight=0.25,
        calibration_method="platt", calibration_a=0.5097, calibration_b=0.0364,
        captured_at="2026-08-15T14:00:00+00:00",
    )
    base.update(kw)
    return ModelEvaluation(**base)


def test_home_win_is_recorded(monkeypatch):
    database.insert_model_evaluation(_row())
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: FINALS)

    assert ag.grade_model_evaluations() == 1
    assert database.get_model_evaluations()[0]["home_win"] == 1


def test_away_win_is_recorded(monkeypatch):
    database.insert_model_evaluation(_row())
    away = [dict(FINALS[0], home_score=2, away_score=6)]
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: away)

    ag.grade_model_evaluations()
    assert database.get_model_evaluations()[0]["home_win"] == 0


def test_unfinished_game_is_left_ungraded(monkeypatch):
    database.insert_model_evaluation(_row())
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: [])

    assert ag.grade_model_evaluations() == 0
    assert database.get_model_evaluations()[0]["home_win"] is None


def test_a_tie_is_left_ungraded(monkeypatch):
    """A moneyline has no home_win on a tie; storing 0 would record a loss."""
    database.insert_model_evaluation(_row())
    tie = [dict(FINALS[0], home_score=4, away_score=4)]
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: tie)

    assert ag.grade_model_evaluations() == 0
    assert database.get_model_evaluations()[0]["home_win"] is None


def test_a_fetch_failure_does_not_raise(monkeypatch):
    database.insert_model_evaluation(_row())

    def boom(game_date):
        raise RuntimeError("statsapi down")

    monkeypatch.setattr(ag, "_fetch_finals", boom)
    assert ag.grade_model_evaluations() == 0


def test_each_date_is_fetched_once_not_once_per_game(monkeypatch):
    """15 games a night must not become 15 network calls."""
    for i in range(3):
        database.insert_model_evaluation(
            _row(event=f"Home{i} vs Away{i}", home_team=f"Home{i}", away_team=f"Away{i}")
        )
    calls: list[str] = []

    def counting(game_date):
        calls.append(game_date)
        return []

    monkeypatch.setattr(ag, "_fetch_finals", counting)
    ag.grade_model_evaluations()
    assert calls == ["2026-08-15"]


def test_already_graded_rows_are_not_refetched(monkeypatch):
    database.insert_model_evaluation(_row())
    database.grade_model_evaluation(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", home_win=1
    )
    calls: list[str] = []
    monkeypatch.setattr(ag, "_fetch_finals", lambda d: calls.append(d) or [])

    assert ag.grade_model_evaluations() == 0
    assert calls == []


# ── Wiring: evaluation grading must not sit behind the bet-grading gate ──────

def test_evaluations_are_graded_even_with_no_pending_bets(monkeypatch):
    """The drought failure mode, again.

    run_auto_grade() returns early when there are no gradable BETS — and
    capture_closing.py's identical early return is why 25 days of drought
    stored no closing lines at all. The evaluation capture exists precisely
    to accumulate on days we do not bet, so its grading must run before that
    gate, not after it.
    """
    database.insert_model_evaluation(_row())
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: FINALS)
    monkeypatch.setattr(ag, "get_gradable_bets", lambda *a, **k: [])

    ag.run_auto_grade(send_telegram=False)

    assert database.get_model_evaluations()[0]["home_win"] == 1


def test_evaluation_grading_failure_does_not_stop_bet_grading(monkeypatch):
    """Instrumentation must never take down the job that grades real money."""
    monkeypatch.setattr(ag, "get_gradable_bets", lambda *a, **k: [])

    def boom():
        raise RuntimeError("evaluation grading exploded")

    monkeypatch.setattr(ag, "grade_model_evaluations", boom)

    result = ag.run_auto_grade(send_telegram=False)  # must not raise
    assert result["graded"] == 0
