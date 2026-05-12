from __future__ import annotations

from datetime import date

import tracker.database as db_module
from tracker.database import (
    calculate_clv_points,
    get_all_bets,
    init_db,
    insert_bet,
    insert_pick,
    update_bet_clv,
)
from tracker.models import Bet, Pick


def test_calculate_clv_points_positive_when_line_beaten():
    assert calculate_clv_points(120, 110) == 0.1
    assert calculate_clv_points(-110, -120) == 0.0758


def test_update_bet_clv_persists_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "clv.db")
    init_db()
    pick_id = insert_pick(
        Pick(
            sport="nba",
            event="Lakers vs Warriors",
            bet_type="moneyline",
            selection="Lakers ML",
            american_odds=120,
            model_win_prob=0.5,
            ev=0.1,
            recommended_unit_pct=0.02,
            recommended_dollars=10,
            sportsbook="draftkings",
            game_date=date.today(),
        )
    )
    bet_id = insert_bet(Bet(pick_id=pick_id, amount_wagered=10, american_odds=120))

    clv = update_bet_clv(bet_id, closing_odds=110)
    bet = get_all_bets()[0]

    assert clv == 0.1
    assert bet["closing_odds"] == 110
    assert bet["clv_points"] == 0.1
    assert bet["closing_fetched"] == 1
