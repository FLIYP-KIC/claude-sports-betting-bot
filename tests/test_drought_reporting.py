"""A zero-pick run must name the gate that stopped the bet (drought fix).

Between 2026-08-13 and 2026-09-07 MLB placed no bets, and every run printed
the same line:

    [INFO] No sport data available today. Exiting.

On 2026-08-24 that was said of a slate with 10 games, 6 priced anchors and a
San Francisco Giants ML +160 at +4.36% EV that the 1% quarter-Kelly stake
floor had just discarded. Nothing upstream was broken; the message asserted
that something was, and cost an hour of looking at fetchers.

These tests run the real main() end-to-end with every network dependency
stubbed, on a slate whose gate outcome is dictated rather than staged, and
pin that the run says what actually happened.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import analysis.blend as blend_module
import analysis.mlb_alpha as mlb_alpha_module
import run_daily
import tracker.database as db_module
from pipeline.odds import BookQuote, OddsGame

FIXED_ET_DATE = date(2026, 8, 9)
FIXED_COMMENCE_UTC = datetime(2026, 8, 9, 23, 0, tzinfo=timezone.utc)

# Hand-derived, not observed (see tests/test_mlb_deterministic_path.py):
#   p_home = 0.599 @ -200 -> b=0.50, EV = -0.1015          -> ev_gate
#   p_away = 0.401 @ +160 -> b=1.60, EV = +0.0426,
#                            qKelly = 0.0426/6.40 = 0.666% -> stake_floor
DICTATED_P_HOME = 0.599


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "drought.db")


def _game_stub() -> SimpleNamespace:
    return SimpleNamespace(
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        home_pitcher="Ace Starter", away_pitcher="Weak Starter",
        venue="Comerica Park", game_date=FIXED_ET_DATE,
    )


def _odds_game() -> OddsGame:
    return OddsGame(
        game_id="drought-main-1", sport_key="baseball_mlb",
        commence_time=FIXED_COMMENCE_UTC,
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        h2h=[BookQuote(book="fanduel", home_odds=-200, away_odds=160)],
    )


def _wire_gated_slate(monkeypatch):
    """A live, healthy slate on which every candidate is gated."""
    monkeypatch.setattr(run_daily, "DRY_RUN", True)  # digest to stdout
    monkeypatch.setattr(run_daily, "today_et", lambda: FIXED_ET_DATE)
    monkeypatch.setattr(run_daily, "nba_games", lambda: [])
    monkeypatch.setattr(run_daily, "get_schedule", lambda *a, **k: [])
    monkeypatch.setattr(run_daily, "get_news_headlines", lambda *a, **k: [])
    monkeypatch.setattr(run_daily, "mlb_games", lambda: [_game_stub()])
    monkeypatch.setattr(
        run_daily, "get_pitcher_stats",
        lambda n: {"Ace Starter": {"fip": 3.1, "innings": 100.0},
                   "Weak Starter": {"fip": 4.6, "innings": 95.0}}.get(n, {}),
    )
    monkeypatch.setattr(
        mlb_alpha_module, "fetch_mlb_team_records",
        lambda: {"Detroit Tigers": {"w_pct": 0.58, "gp": 90},
                 "Kansas City Royals": {"w_pct": 0.42, "gp": 90}},
    )
    monkeypatch.setattr(blend_module, "logit_blend", lambda a, al, w: DICTATED_P_HOME)
    monkeypatch.setattr(run_daily.odds_client, "get_remaining_credits", lambda: 458)
    monkeypatch.setattr(
        run_daily.odds_client, "get_odds", Mock(return_value=[_odds_game()])
    )


def test_a_gated_slate_is_not_reported_as_missing_data(monkeypatch, capsys):
    """The exact line that misdirected the 2026-08-24 investigation."""
    _wire_gated_slate(monkeypatch)

    run_daily.main()

    out = capsys.readouterr().out
    assert "No sport data available today" not in out


def test_a_gated_slate_names_the_stake_floor_and_the_bet_it_killed(monkeypatch, capsys):
    _wire_gated_slate(monkeypatch)

    run_daily.main()

    out = capsys.readouterr().out
    assert "1 dropped at stake floor" in out
    assert "Kansas City Royals ML" in out
    assert "+160" in out
    assert "+4.26%" in out           # the EV the operator never used to see
    assert "0.67%" in out            # quarter-Kelly, against the 1.00% floor
    assert "6.40%" in out            # the EV this price actually required


def test_a_genuinely_empty_schedule_still_says_so(monkeypatch, capsys):
    """The counterpart guard: the new message must not cry 'gated' when the
    slate really is empty, or it becomes as useless as the old one."""
    _wire_gated_slate(monkeypatch)
    monkeypatch.setattr(run_daily, "mlb_games", lambda: [])
    monkeypatch.setattr(run_daily.odds_client, "get_odds", Mock(return_value=[]))

    run_daily.main()

    out = capsys.readouterr().out
    assert "no games on today's schedule" in out
    assert "stake floor" not in out
