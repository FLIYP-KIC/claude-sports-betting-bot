"""Phase 3 wiring — pick/close snapshot writes feeding CLV (no network)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import run_daily
from pipeline.odds import BookQuote, OddsGame
from scripts.capture_closing import capture_closing_snapshots
from tracker import database
from tracker.models import Bet, Pick


def _setup_db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()


def _odds_game(home_odds=-105, away_odds=-115) -> OddsGame:
    return OddsGame(
        game_id="w1", sport_key="baseball_mlb",
        commence_time=datetime.now(timezone.utc) + timedelta(hours=3),
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        h2h=[BookQuote("draftkings", home_odds, away_odds),
             BookQuote("fanduel", home_odds + 2, away_odds - 2)],
    )


def test_pick_snapshot_written_with_consensus(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    game = _odds_game()
    run_daily._SNAPSHOT_CTX.clear()
    run_daily._SNAPSHOT_CTX["Detroit Tigers vs Kansas City Royals"] = {
        "home_team": "Detroit Tigers",
        "anchor_home": game.consensus_home_prob,
        "commence_time": game.commence_time,
    }
    pick = {"sport": "mlb", "event": "Detroit Tigers vs Kansas City Royals",
            "bet_type": "moneyline", "selection": "Detroit Tigers ML",
            "american_odds": -103, "sportsbook": "fanduel"}

    assert run_daily._write_pick_snapshots([pick]) == 1
    snap = database.latest_snapshot(pick["event"], pick["selection"], "pick")
    assert snap is not None
    assert snap["consensus_prob"] is not None and 0.4 < snap["consensus_prob"] < 0.6


def test_close_capture_and_clv_end_to_end(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    event = "Detroit Tigers vs Kansas City Royals"
    sel = "Detroit Tigers ML"
    pick_id = database.insert_pick(Pick(
        sport="mlb", event=event, bet_type="moneyline", selection=sel,
        american_odds=-103, model_win_prob=0.55, ev=0.05,
        recommended_unit_pct=0.02, recommended_dollars=10.0,
        sportsbook="fanduel", game_date=run_daily.today_et(), notes=""))
    bet_id = database.insert_bet(Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=-103))

    # pick leg at ~51% consensus
    run_daily._SNAPSHOT_CTX.clear()
    run_daily._SNAPSHOT_CTX[event] = {
        "home_team": "Detroit Tigers", "anchor_home": 0.51,
        "commence_time": datetime.now(timezone.utc) + timedelta(hours=3)}
    run_daily._write_pick_snapshots([{ "sport": "mlb", "event": event,
        "bet_type": "moneyline", "selection": sel, "american_odds": -103,
        "sportsbook": "fanduel"}])

    # close leg: market moved toward us (home now stronger)
    class StubClient:
        def __init__(self):
            self.phases = []

        def get_odds(self, sport_key, phase="picks"):
            self.phases.append(phase)
            return [_odds_game(home_odds=-125, away_odds=105)]

    stub = StubClient()
    assert capture_closing_snapshots(odds_client=stub) == 1
    # The close leg must draw on its own reserved allowance. Fetching as
    # "picks" would compete with the 07:00 run, which already spent it — the
    # exact regression that silently killed CLV.
    assert stub.phases == ["close"]
    clv = database.update_bet_clv_from_snapshots(bet_id, event, sel)
    assert clv is not None and clv > 0  # closing prob > pick prob = beat the close


def test_close_capture_skips_missing_market(monkeypatch, tmp_path):
    _setup_db(monkeypatch, tmp_path)
    pick_id = database.insert_pick(Pick(
        sport="mlb", event="Gone Game vs Nobody", bet_type="moneyline",
        selection="Gone Game ML", american_odds=100, model_win_prob=0.5, ev=0.03,
        recommended_unit_pct=0.01, recommended_dollars=5.0, sportsbook="dk",
        game_date=run_daily.today_et(), notes=""))
    database.insert_bet(Bet(pick_id=pick_id, amount_wagered=5.0, american_odds=100))

    class EmptyClient:
        def get_odds(self, sport_key, phase="picks"):
            return []  # game started or pulled

    assert capture_closing_snapshots(odds_client=EmptyClient()) == 0
