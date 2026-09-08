"""close-capture must run, and record the whole slate, on days with no bets.

Measured 2026-09-07: capture_closing_snapshots() returned early whenever there
were no pending bets, so across the 2026-08-13 -> 09-07 drought it stored
NOTHING — 25 days in which the market was never observed at all, and it cost
nothing to observe it because we never asked. And when it did run it paid for
the full slate (~15 games, 2 credits) and stored only the 1-2 games we bet.

The closing anchor lands on model_evaluations, beside the morning price it is
compared against — not in odds_snapshots, whose rows are keyed by bet
selection and exist only for games we bet, which is the exact selection bias
model_evaluations was created to escape.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from unittest.mock import Mock

import pytest

import scripts.capture_closing as cc
from pipeline.odds import BookQuote, OddsGame
from tracker import database
from tracker.models import ModelEvaluation

GAME_DATE = "2026-08-15"


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    monkeypatch.setattr(cc, "_today_et", lambda: date(2026, 8, 15))


def _odds_game(home="Detroit Tigers", away="Kansas City Royals") -> OddsGame:
    return OddsGame(
        game_id="cc-1", sport_key="baseball_mlb",
        commence_time=datetime(2026, 8, 15, 23, 0, tzinfo=timezone.utc),
        home_team=home, away_team=away,
        h2h=[BookQuote(book="fanduel", home_odds=-140, away_odds=120)],
    )


def _evaluation(event="Detroit Tigers vs Kansas City Royals", **kw):
    base = dict(
        sport="mlb", event=event, game_date=GAME_DATE,
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        commence_time="2026-08-15T23:00:00+00:00",
        anchor_home=0.49, alpha_raw_home=0.72, alpha_cal_home=0.64,
        p_final_home=0.528, blend_weight=0.25, captured_at="2026-08-15T14:00:00Z",
    )
    base.update(kw)
    return ModelEvaluation(**base)


def _client(games):
    return Mock(get_odds=Mock(return_value=games))


def test_the_slate_is_captured_with_no_pending_bets_at_all(monkeypatch):
    """The drought failure mode. This is the whole point of the change."""
    database.insert_model_evaluation(_evaluation())
    monkeypatch.setattr(cc, "get_gradable_bets", lambda **k: [])
    client = _client([_odds_game()])

    cc.capture_closing_snapshots(odds_client=client)

    assert client.get_odds.call_count == 1, "no fetch happened at all"
    row = database.get_model_evaluations()[0]
    assert row["closing_anchor_home"] is not None


def test_a_game_we_never_bet_still_gets_its_close(monkeypatch):
    database.insert_model_evaluation(_evaluation())
    monkeypatch.setattr(cc, "get_gradable_bets", lambda **k: [])

    cc.capture_closing_snapshots(odds_client=_client([_odds_game()]))

    row = database.get_model_evaluations()[0]
    assert row["became_pick"] == 0
    assert 0.0 < row["closing_anchor_home"] < 1.0


def test_the_close_is_the_home_side_anchor_matching_the_morning_one(monkeypatch):
    """Both columns must describe the SAME side or the comparison is garbage."""
    database.insert_model_evaluation(_evaluation())
    monkeypatch.setattr(cc, "get_gradable_bets", lambda **k: [])
    game = _odds_game()

    cc.capture_closing_snapshots(odds_client=_client([game]))

    row = database.get_model_evaluations()[0]
    assert row["closing_anchor_home"] == pytest.approx(game.consensus_home_prob)


def test_a_game_absent_from_the_slate_keeps_a_null_close(monkeypatch):
    """A day game already underway is gone from the fetch. It must stay NULL,
    never be filled from some other game's price."""
    database.insert_model_evaluation(_evaluation())
    monkeypatch.setattr(cc, "get_gradable_bets", lambda **k: [])

    cc.capture_closing_snapshots(odds_client=_client([_odds_game("Other", "Teams")]))

    assert database.get_model_evaluations()[0]["closing_anchor_home"] is None


def test_no_evaluations_and_no_bets_costs_no_credits(monkeypatch):
    """Nothing to attach a close to — do not spend the reserve on nothing."""
    monkeypatch.setattr(cc, "get_gradable_bets", lambda **k: [])
    client = _client([_odds_game()])

    cc.capture_closing_snapshots(odds_client=client)

    assert client.get_odds.call_count == 0


def test_an_evaluation_capture_failure_does_not_stop_bet_clv(monkeypatch):
    """Bet CLV is the money path; the slate capture is instrumentation."""
    database.insert_model_evaluation(_evaluation())
    monkeypatch.setattr(cc, "get_gradable_bets", lambda **k: [])
    monkeypatch.setattr(
        database, "set_evaluation_closing_anchor",
        Mock(side_effect=RuntimeError("disk full")),
    )

    cc.capture_closing_snapshots(odds_client=_client([_odds_game()]))  # must not raise
