"""Tests for scripts/auto_grade.py (T3.2): local ESPN-finals auto-grader.

Pure grading-logic helpers are tested directly (no I/O). `_fetch_final_scores`
is tested with an injected fake session (no network — same pattern as
pipeline/sport_keys.py's tests). `run_auto_grade` is tested end-to-end
against a tmp_path SQLite DB with `_fetch_final_scores` monkeypatched, and
`notifications.sender.send_message` is ALWAYS monkeypatched to a no-op
recorder so a test run can never place a real Telegram call.
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parent.parent))

import scripts.auto_grade as auto_grade
import tracker.database as db_module
from tracker.database import (
    get_all_bets,
    get_pending_bets,
    init_db,
    insert_bet,
    insert_odds_snapshot,
    insert_pick,
)
from tracker.models import Bet, OddsSnapshot, Pick


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "auto_grade.db")
    init_db()


@pytest.fixture(autouse=True)
def no_real_telegram(monkeypatch):
    """Hard safety net: no test may ever place a real Telegram call."""
    sent = []
    monkeypatch.setattr(auto_grade, "send_message", lambda text: sent.append(text))
    return sent


def make_pick(**kwargs) -> Pick:
    defaults = dict(
        sport="mlb",
        event="Los Angeles Dodgers vs San Diego Padres",
        bet_type="moneyline",
        selection="Los Angeles Dodgers ML",
        american_odds=-150,
        model_win_prob=0.61,
        ev=0.05,
        recommended_unit_pct=0.02,
        recommended_dollars=10.0,
        sportsbook="fanduel",
        game_date=date.today(),
    )
    defaults.update(kwargs)
    return Pick(**defaults)


def seed_bet(amount_wagered=10.0, **pick_kwargs) -> int:
    pick_id = insert_pick(make_pick(**pick_kwargs))
    american_odds = pick_kwargs.get("american_odds", -150)
    return insert_bet(Bet(pick_id=pick_id, amount_wagered=amount_wagered, american_odds=american_odds))


# ---------------------------------------------------------------------------
# _extract_point
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("selection,expected", [
    ("Lakers -3.5", -3.5),
    ("Lakers +3.5", 3.5),
    ("Over 220.5", 220.5),
    ("Under 8.5", 8.5),
    ("Philadelphia 76ers -3.5", -3.5),   # digit-in-team-name trap
    ("Los Angeles Dodgers ML", None),
    ("Lakers ML", None),
])
def test_extract_point(selection, expected):
    assert auto_grade._extract_point(selection) == expected


# ---------------------------------------------------------------------------
# _selection_is_team
# ---------------------------------------------------------------------------

def test_selection_is_team_matches_nickname_only():
    assert auto_grade._selection_is_team("lakers -3.5", "Los Angeles Lakers")


def test_selection_is_team_matches_full_name():
    assert auto_grade._selection_is_team(
        "los angeles dodgers ml", "Los Angeles Dodgers"
    )


def test_selection_is_team_false_when_absent():
    assert not auto_grade._selection_is_team("warriors -3.5", "Los Angeles Lakers")


def test_selection_is_team_does_not_match_on_city_alone():
    # "New York" alone must not satisfy either Yankees or Mets.
    assert not auto_grade._selection_is_team("new york -110", "New York Yankees")


# ---------------------------------------------------------------------------
# _teams_match / _match_game
# ---------------------------------------------------------------------------

def test_teams_match_requires_both_teams_present():
    event = "los angeles dodgers vs san diego padres"
    assert auto_grade._teams_match(event, "Los Angeles Dodgers", "San Diego Padres")
    assert not auto_grade._teams_match(event, "Los Angeles Dodgers", "New York Mets")


def test_match_game_returns_unique_match():
    finals = [
        {"home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres", "home_score": 5, "away_score": 2},
        {"home_team": "New York Yankees", "away_team": "Boston Red Sox", "home_score": 3, "away_score": 4},
    ]
    game = auto_grade._match_game("Los Angeles Dodgers vs San Diego Padres", finals)
    assert game["home_score"] == 5


def test_match_game_returns_none_when_no_match():
    finals = [{"home_team": "New York Yankees", "away_team": "Boston Red Sox", "home_score": 3, "away_score": 4}]
    assert auto_grade._match_game("Los Angeles Dodgers vs San Diego Padres", finals) is None


def test_match_game_returns_none_when_ambiguous():
    # Pathological fixture: two finals both satisfy the (weak) word-overlap
    # match — grading must refuse to guess rather than pick one.
    finals = [
        {"home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres", "home_score": 5, "away_score": 2},
        {"home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres", "home_score": 1, "away_score": 0},
    ]
    assert auto_grade._match_game("Los Angeles Dodgers vs San Diego Padres", finals) is None


# ---------------------------------------------------------------------------
# _grade_moneyline
# ---------------------------------------------------------------------------

def test_grade_moneyline_home_pick_wins():
    result = auto_grade._grade_moneyline(
        "Los Angeles Dodgers ML", "Los Angeles Dodgers", "San Diego Padres", 5, 2
    )
    assert result == "won"


def test_grade_moneyline_home_pick_loses():
    result = auto_grade._grade_moneyline(
        "Los Angeles Dodgers ML", "Los Angeles Dodgers", "San Diego Padres", 2, 5
    )
    assert result == "lost"


def test_grade_moneyline_away_pick_wins():
    result = auto_grade._grade_moneyline(
        "San Diego Padres ML", "Los Angeles Dodgers", "San Diego Padres", 2, 5
    )
    assert result == "won"


def test_grade_moneyline_tie_is_push():
    result = auto_grade._grade_moneyline(
        "Los Angeles Dodgers ML", "Los Angeles Dodgers", "San Diego Padres", 3, 3
    )
    assert result == "push"


def test_grade_moneyline_unmatched_selection_returns_none():
    result = auto_grade._grade_moneyline(
        "Some Other Team ML", "Los Angeles Dodgers", "San Diego Padres", 5, 2
    )
    assert result is None


# ---------------------------------------------------------------------------
# _grade_spread
# ---------------------------------------------------------------------------

def test_grade_spread_favorite_covers():
    # Lakers -3.5, win by 4 -> covers
    result = auto_grade._grade_spread(
        "Lakers -3.5", "Lakers", "Warriors", 104, 100, -3.5
    )
    assert result == "won"


def test_grade_spread_favorite_fails_to_cover():
    # Lakers -3.5, win by only 2 -> does not cover
    result = auto_grade._grade_spread(
        "Lakers -3.5", "Lakers", "Warriors", 102, 100, -3.5
    )
    assert result == "lost"


def test_grade_spread_underdog_covers_on_the_loss():
    # Warriors +3.5 as road dog, lose by 2 -> covers
    result = auto_grade._grade_spread(
        "Warriors +3.5", "Lakers", "Warriors", 100, 98, 3.5
    )
    assert result == "won"


def test_grade_spread_exact_push():
    result = auto_grade._grade_spread(
        "Lakers -3", "Lakers", "Warriors", 103, 100, -3.0
    )
    assert result == "push"


def test_grade_spread_digit_in_team_name_does_not_break_matching():
    result = auto_grade._grade_spread(
        "76ers -3.5", "Philadelphia 76ers", "Boston Celtics", 104, 100, -3.5
    )
    assert result == "won"


# ---------------------------------------------------------------------------
# _grade_total
# ---------------------------------------------------------------------------

def test_grade_total_over_hits():
    assert auto_grade._grade_total("Over 220.5", 115, 110) == "won"


def test_grade_total_over_misses():
    assert auto_grade._grade_total("Over 220.5", 100, 100) == "lost"


def test_grade_total_under_hits():
    assert auto_grade._grade_total("Under 220.5", 100, 100) == "won"


def test_grade_total_push_on_whole_number_line():
    assert auto_grade._grade_total("Over 220", 110, 110) == "push"


# ---------------------------------------------------------------------------
# _grade_selection dispatch
# ---------------------------------------------------------------------------

def test_grade_selection_dispatches_moneyline():
    result = auto_grade._grade_selection(
        "moneyline", "Los Angeles Dodgers ML", "Los Angeles Dodgers", "San Diego Padres", 5, 2
    )
    assert result == "won"


def test_grade_selection_dispatches_spread():
    result = auto_grade._grade_selection(
        "spread", "Lakers -3.5", "Lakers", "Warriors", 104, 100
    )
    assert result == "won"


def test_grade_selection_dispatches_total():
    result = auto_grade._grade_selection("total", "Over 220.5", "Lakers", "Warriors", 115, 110)
    assert result == "won"


@pytest.mark.parametrize("bet_type", ["prop", "f5", "btts", "method_of_victory"])
def test_grade_selection_refuses_unsupported_bet_types(bet_type):
    result = auto_grade._grade_selection(
        bet_type, "Anything", "Los Angeles Dodgers", "San Diego Padres", 5, 2
    )
    assert result is None


def test_grade_selection_sniffs_when_bet_type_missing():
    result = auto_grade._grade_selection(
        "", "Los Angeles Dodgers ML", "Los Angeles Dodgers", "San Diego Padres", 5, 2
    )
    assert result == "won"


# ---------------------------------------------------------------------------
# _profit_loss
# ---------------------------------------------------------------------------

def test_profit_loss_won_favorite():
    assert auto_grade._profit_loss("won", 10.0, -110) == pytest.approx(9.09, abs=0.01)


def test_profit_loss_won_underdog():
    assert auto_grade._profit_loss("won", 10.0, 150) == pytest.approx(15.0, abs=0.01)


def test_profit_loss_lost():
    assert auto_grade._profit_loss("lost", 10.0, -110) == -10.0


def test_profit_loss_push_is_zero():
    assert auto_grade._profit_loss("push", 10.0, -110) == 0.0


# ---------------------------------------------------------------------------
# _fetch_final_scores (fake session — no network)
# ---------------------------------------------------------------------------

class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code != 200:
            raise requests.HTTPError(f"status {self.status_code}")

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, response=None, exc=None):
        self.calls = []
        self._response = response
        self._exc = exc

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if self._exc is not None:
            raise self._exc
        return self._response


def _espn_event(home, away, home_score, away_score, completed=True):
    return {
        "competitions": [{
            "status": {"type": {"completed": completed}},
            "competitors": [
                {"homeAway": "home", "team": {"displayName": home}, "score": str(home_score)},
                {"homeAway": "away", "team": {"displayName": away}, "score": str(away_score)},
            ],
        }]
    }


def test_fetch_final_scores_returns_only_completed_games():
    payload = {"events": [
        _espn_event("Los Angeles Dodgers", "San Diego Padres", 5, 2, completed=True),
        _espn_event("New York Yankees", "Boston Red Sox", 1, 0, completed=False),
    ]}
    session = FakeSession(response=FakeResponse(payload))

    finals = auto_grade._fetch_final_scores("mlb", session=session)

    assert len(finals) == 1
    assert finals[0]["home_team"] == "Los Angeles Dodgers"
    assert finals[0]["home_score"] == 5
    assert finals[0]["away_score"] == 2


def test_fetch_final_scores_skips_malformed_events():
    payload = {"events": [
        _espn_event("Los Angeles Dodgers", "San Diego Padres", 5, 2, completed=True),
        {"competitions": [{"status": {"type": {"completed": True}}, "competitors": []}]},
    ]}
    session = FakeSession(response=FakeResponse(payload))

    finals = auto_grade._fetch_final_scores("mlb", session=session)

    assert len(finals) == 1  # malformed second event dropped, not raised


def test_fetch_final_scores_returns_empty_on_request_exception():
    session = FakeSession(exc=requests.exceptions.ConnectionError("offline"))
    assert auto_grade._fetch_final_scores("mlb", session=session) == []


def test_fetch_final_scores_returns_empty_on_http_error():
    session = FakeSession(response=FakeResponse({}, status_code=500))
    assert auto_grade._fetch_final_scores("mlb", session=session) == []


def test_fetch_final_scores_returns_empty_for_unknown_sport():
    session = FakeSession(response=FakeResponse({"events": []}))
    assert auto_grade._fetch_final_scores("curling", session=session) == []
    assert session.calls == []  # never even makes the request


# ---------------------------------------------------------------------------
# run_auto_grade — end to end against a tmp_path DB
# ---------------------------------------------------------------------------

def test_run_auto_grade_grades_moneyline_and_writes_snapshot(monkeypatch):
    bet_id = seed_bet(amount_wagered=15.0, american_odds=-150)

    def fake_fetch(sport, session=None):
        assert sport == "mlb"
        return [{
            "home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres",
            "home_score": 5, "away_score": 2,
        }]

    monkeypatch.setattr(auto_grade, "_fetch_final_scores", fake_fetch)

    summary = auto_grade.run_auto_grade(send_telegram=False)

    assert summary["graded"] == 1
    assert summary["skipped"] == 0

    bet = get_all_bets()[0]
    assert bet["id"] == bet_id
    assert bet["status"] == "won"
    assert bet["profit_loss"] == pytest.approx(10.0, abs=0.01)

    with db_module.get_connection() as conn:
        snap = conn.execute("SELECT * FROM bankroll_snapshots").fetchone()
    assert snap is not None
    assert snap["win_count"] == 1


def test_run_auto_grade_computes_clv_when_snapshots_exist(monkeypatch):
    bet_id = seed_bet(amount_wagered=10.0, american_odds=-150)
    insert_odds_snapshot(OddsSnapshot(
        sport="mlb", event="Los Angeles Dodgers vs San Diego Padres", market="moneyline",
        selection="Los Angeles Dodgers ML", sportsbook="fanduel", american_odds=-140,
        consensus_prob=0.55, commence_time="2026-07-12T23:05:00", phase="pick",
    ))
    insert_odds_snapshot(OddsSnapshot(
        sport="mlb", event="Los Angeles Dodgers vs San Diego Padres", market="moneyline",
        selection="Los Angeles Dodgers ML", sportsbook="fanduel", american_odds=-165,
        consensus_prob=0.61, commence_time="2026-07-12T23:05:00", phase="close",
    ))

    monkeypatch.setattr(auto_grade, "_fetch_final_scores", lambda sport, session=None: [{
        "home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres",
        "home_score": 5, "away_score": 2,
    }])

    auto_grade.run_auto_grade(send_telegram=False)

    bet = [b for b in get_all_bets() if b["id"] == bet_id][0]
    assert bet["clv_points"] == pytest.approx(0.06)
    assert bet["closing_odds"] == -165


def test_run_auto_grade_leaves_unmatched_bet_pending_with_reason(monkeypatch, capsys):
    seed_bet(event="Chicago Cubs vs St Louis Cardinals", selection="Chicago Cubs ML")

    monkeypatch.setattr(auto_grade, "_fetch_final_scores", lambda sport, session=None: [{
        "home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres",
        "home_score": 5, "away_score": 2,
    }])

    summary = auto_grade.run_auto_grade(send_telegram=False)

    assert summary["graded"] == 0
    assert summary["skipped"] == 1
    assert len(get_pending_bets()) == 1

    out = capsys.readouterr().out
    assert "SKIP" in out


def test_run_auto_grade_leaves_unsupported_bet_type_pending(monkeypatch):
    seed_bet(bet_type="prop", selection="Ohtani Over 1.5 Total Bases")

    monkeypatch.setattr(auto_grade, "_fetch_final_scores", lambda sport, session=None: [{
        "home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres",
        "home_score": 5, "away_score": 2,
    }])

    summary = auto_grade.run_auto_grade(send_telegram=False)

    assert summary["graded"] == 0
    assert summary["skipped"] == 1
    assert len(get_pending_bets()) == 1


def test_run_auto_grade_skips_future_games(monkeypatch):
    seed_bet(game_date=date.today() + timedelta(days=1))

    monkeypatch.setattr(
        auto_grade, "_fetch_final_scores",
        lambda sport, session=None: pytest.fail("should not fetch scores for a future game_date"),
    )

    summary = auto_grade.run_auto_grade(send_telegram=False)

    assert summary == {"graded": 0, "skipped": 0, "results": []}
    assert len(get_pending_bets()) == 1


def test_run_auto_grade_handles_no_gradable_bets(monkeypatch):
    summary = auto_grade.run_auto_grade(send_telegram=False)
    assert summary == {"graded": 0, "skipped": 0, "results": []}


def test_run_auto_grade_sends_telegram_summary_when_graded(monkeypatch, no_real_telegram):
    seed_bet(amount_wagered=10.0, american_odds=-150)

    monkeypatch.setattr(auto_grade, "_fetch_final_scores", lambda sport, session=None: [{
        "home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres",
        "home_score": 5, "away_score": 2,
    }])

    auto_grade.run_auto_grade(send_telegram=True)

    assert len(no_real_telegram) == 1
    assert "Dodgers" in no_real_telegram[0]
    assert "WON" in no_real_telegram[0]


def test_run_auto_grade_does_not_send_telegram_when_flag_false(monkeypatch, no_real_telegram):
    seed_bet(amount_wagered=10.0, american_odds=-150)

    monkeypatch.setattr(auto_grade, "_fetch_final_scores", lambda sport, session=None: [{
        "home_team": "Los Angeles Dodgers", "away_team": "San Diego Padres",
        "home_score": 5, "away_score": 2,
    }])

    auto_grade.run_auto_grade(send_telegram=False)

    assert no_real_telegram == []


def test_run_auto_grade_unknown_sport_never_calls_fetch(monkeypatch):
    seed_bet(sport="curling")

    monkeypatch.setattr(
        auto_grade, "_fetch_final_scores",
        lambda sport, session=None: pytest.fail("curling has no ESPN scoreboard path"),
    )

    summary = auto_grade.run_auto_grade(send_telegram=False)

    assert summary["skipped"] == 1
    assert len(get_pending_bets()) == 1


def test_main_guard_calls_run_auto_grade():
    # Re-exec'ing the module to test the __main__ block would create a
    # second, unpatched copy of every top-level import (including
    # send_message) — a real behavioral test risks a live Telegram call.
    # A source check is the safe way to pin "the guard exists and calls
    # run_auto_grade()" without executing the module a second time.
    source = Path(auto_grade.__file__).read_text()
    assert '__name__ == "__main__"' in source
    guard_idx = source.rindex('if __name__ == "__main__":')
    assert "run_auto_grade()" in source[guard_idx:]
