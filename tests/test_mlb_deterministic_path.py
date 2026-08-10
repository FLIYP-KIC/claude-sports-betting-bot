"""T2.4 — run_daily's deterministic MLB path (no LLM, no network)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import run_daily
from pipeline.odds import BookQuote, OddsGame
from pipeline.run_report import RunReport


# Both the game stub and the odds stub must land on the SAME ET calendar day,
# because build_mlb_candidates() runs each list through filter_games_for_date().
# These used to be wall-clock derived (game_date=today_et(), commence=now+6h),
# which silently broke after ~18:00 ET: now+6h rolled past ET midnight, the
# odds game was filtered to "tomorrow", no game matched, and the tests failed
# with an empty candidate list. Pinning both to one fixed instant makes the
# suite deterministic at any hour. 23:00 UTC = 19:00 EDT, safely mid-evening
# on FIXED_ET_DATE. Nothing downstream gates on commence_time being future.
FIXED_ET_DATE = date(2026, 8, 9)
FIXED_COMMENCE_UTC = datetime(2026, 8, 9, 23, 0, tzinfo=timezone.utc)


def _mlb_game_stub() -> SimpleNamespace:
    return SimpleNamespace(
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        home_pitcher="Ace Starter",
        away_pitcher="Weak Starter",
        venue="Comerica Park",
        game_date=FIXED_ET_DATE,
    )


def _odds_game() -> OddsGame:
    return OddsGame(
        game_id="t24-1",
        sport_key="baseball_mlb",
        commence_time=FIXED_COMMENCE_UTC,
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        h2h=[
            BookQuote(book="draftkings", home_odds=-102, away_odds=-108),
            BookQuote(book="fanduel", home_odds=100, away_odds=-110),
        ],
    )


RECORDS = {
    "Detroit Tigers": {"w_pct": 0.58, "gp": 90},
    "Kansas City Royals": {"w_pct": 0.42, "gp": 90},
}
PITCHERS = {
    "Ace Starter": {"fip": 3.10, "innings": 100.0},
    "Weak Starter": {"fip": 4.60, "innings": 95.0},
}


def _wire(monkeypatch, records, pitchers):
    # Pin "today" so filter_games_for_date() agrees with the pinned stubs above
    # no matter what hour the suite runs at.
    monkeypatch.setattr(run_daily, "today_et", lambda: FIXED_ET_DATE)
    monkeypatch.setattr(run_daily, "mlb_games", lambda: [_mlb_game_stub()])
    monkeypatch.setattr(
        run_daily.odds_client, "get_odds", lambda sport_key: [_odds_game()]
    )
    monkeypatch.setattr(
        run_daily, "get_pitcher_stats", lambda name: pitchers.get(name, {})
    )
    import analysis.mlb_alpha as mlb_alpha
    monkeypatch.setattr(mlb_alpha, "fetch_mlb_team_records", lambda: records)


def test_planted_edge_produces_one_candidate_with_counters(monkeypatch):
    _wire(monkeypatch, RECORDS, PITCHERS)
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert len(cands) == 1
    assert cands[0]["selection"] == "Detroit Tigers ML"
    assert cands[0]["sport"] == "mlb"
    assert cands[0]["ev"] >= 0.03
    sr = report.sport("mlb")
    assert sr.games_found == 1 and sr.odds_matched == 1


def test_missing_pitchers_abstain_no_candidates_with_note(monkeypatch):
    _wire(monkeypatch, RECORDS, {})  # pitcher lookups all miss -> {}
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert cands == []
    notes = " ".join(report.sport("mlb").notes)
    assert "alpha abstained" in notes


def test_standings_failure_abstains_everywhere(monkeypatch):
    _wire(monkeypatch, {}, PITCHERS)  # standings fetch failed -> {}
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert cands == []
    assert "standings fetch failed" in " ".join(report.sport("mlb").notes)
