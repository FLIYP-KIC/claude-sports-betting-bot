"""Voiding ungradeable bets (2026-08-09).

A bet on a sport the grader cannot resolve (F1: "ESPN grading not supported")
sits status='pending' forever. It is rescanned by close-capture every night and
by auto-grade twice a night, and it can never contribute a result or a CLV
point. `void_bet()` retires those rows.

The subtle requirement is the performance math: get_performance_summary()
aggregates `WHERE status != 'pending'`, so a naive 'void' status would be
counted as a settled bet — inflating total_bets and, worse, adding its stake to
total_wagered and so silently deflating ROI. Voided rows must be excluded from
the summary while remaining in the table for history.
"""
from __future__ import annotations

from datetime import date

import pytest

import tracker.database as db
from tracker.models import Bet, Pick


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "void.db")
    db.init_db()


def _add_bet(sport: str, *, wagered: float, odds: int) -> int:
    pick_id = db.insert_pick(Pick(
        sport=sport, event="A vs B", bet_type="moneyline", selection="A ML",
        american_odds=odds, model_win_prob=0.55, ev=0.05,
        recommended_dollars=wagered, recommended_unit_pct=0.02,
        game_date=date(2026, 8, 9), sportsbook="dk", reasoning="t",
    ))
    return db.insert_bet(Bet(
        pick_id=pick_id, amount_wagered=wagered, american_odds=odds,
    ))


def test_void_bet_removes_it_from_pending_scans():
    bet_id = _add_bet("f1", wagered=10.0, odds=200)
    assert any(b["id"] == bet_id for b in db.get_pending_bets())

    db.void_bet(bet_id, reason="F1 not gradeable")

    assert not any(b["id"] == bet_id for b in db.get_pending_bets()), \
        "voided bet must drop out of close-capture / auto-grade scans"


def test_void_bet_records_status_and_reason():
    bet_id = _add_bet("f1", wagered=10.0, odds=200)

    db.void_bet(bet_id, reason="F1 not gradeable")

    row = next(b for b in db.get_all_bets() if b["id"] == bet_id)
    assert row["status"] == "void"
    assert "F1 not gradeable" in (row["actual_result"] or "")
    assert row["profit_loss"] == 0.0, "a void must never move the bankroll"


def test_voided_bets_excluded_from_performance_summary():
    # One real settled winner, plus a large voided stake that must not dilute ROI.
    won_id = _add_bet("mlb", wagered=10.0, odds=-110)
    db.update_bet_result(won_id, "won", 9.09, "W")
    void_id = _add_bet("f1", wagered=500.0, odds=200)

    before = db.get_performance_summary()
    db.void_bet(void_id, reason="ungradeable")
    after = db.get_performance_summary()

    assert after["total_bets"] == before["total_bets"] == 1
    assert after["total_wagered"] == before["total_wagered"] == 10.0
    assert after["roi_pct"] == pytest.approx(before["roi_pct"])


def test_void_is_idempotent_and_ignores_unknown_ids():
    bet_id = _add_bet("f1", wagered=10.0, odds=200)

    assert db.void_bet(bet_id, reason="r") is True
    assert db.void_bet(bet_id, reason="r") is False, "already void — no-op"
    assert db.void_bet(999_999, reason="r") is False
