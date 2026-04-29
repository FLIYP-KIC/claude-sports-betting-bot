import pytest
from datetime import date
from tracker.database import init_db, insert_pick, insert_bet, update_bet_result, get_pending_bets, get_performance_summary
from tracker.models import Pick, Bet
import tracker.database as db_module


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "test_bets.db")
    init_db()


def make_pick(**kwargs) -> Pick:
    defaults = dict(
        sport="nba", event="Lakers vs Warriors", bet_type="spread",
        selection="Lakers -3.5", american_odds=-110, model_win_prob=0.56,
        ev=0.06, recommended_unit_pct=0.02, recommended_dollars=10.0,
        sportsbook="draftkings", game_date=date.today(),
    )
    defaults.update(kwargs)
    return Pick(**defaults)


def test_insert_pick_returns_id():
    pick_id = insert_pick(make_pick())
    assert pick_id == 1


def test_insert_bet_shows_pending():
    pick_id = insert_pick(make_pick())
    insert_bet(Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=-110))
    pending = get_pending_bets()
    assert len(pending) == 1
    assert pending[0]["status"] == "pending"


def test_grade_bet_won():
    pick_id = insert_pick(make_pick())
    bet_id = insert_bet(Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=-110))
    update_bet_result(bet_id, "won", 9.09, "Lakers won 112-108")
    summary = get_performance_summary()
    assert summary["wins"] == 1
    assert summary["total_pl"] == pytest.approx(9.09, abs=0.01)


def test_grade_bet_lost():
    pick_id = insert_pick(make_pick())
    bet_id = insert_bet(Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=-110))
    update_bet_result(bet_id, "lost", -10.0, "")
    summary = get_performance_summary()
    assert summary["losses"] == 1
    assert summary["total_pl"] == pytest.approx(-10.0, abs=0.01)


def test_roi_calculation():
    pick_id = insert_pick(make_pick())
    bet_id = insert_bet(Bet(pick_id=pick_id, amount_wagered=100.0, american_odds=-110))
    update_bet_result(bet_id, "won", 90.90, "")
    summary = get_performance_summary()
    assert summary["roi_pct"] == pytest.approx(90.90, abs=0.1)


def test_empty_db_returns_zeros():
    summary = get_performance_summary()
    assert summary["total_bets"] == 0
    assert summary["roi_pct"] == 0.0
