"""Boxscore -> pitcher appearances (plan 2026-08-13 H1/H2).

Exists because the Baseball Reference path drops 18.6% of relief innings as
unsplittable multi-team rows. Boxscores list home and away pitchers separately,
so team attribution is exact and that bias disappears.

The guards below each corrupt SILENTLY if missed:
  * a position player mopping up a blowout is not bullpen quality, and one
    ugly inning badly distorts a team FIP;
  * pitchers[0] is the starter (no gamesStarted field in boxscores), and
    misreading it would put a starter's innings in the bullpen;
  * innings arrive as thirds notation strings ("4.1" = 4 1/3).
"""
from __future__ import annotations

import pytest

import scripts.harvest_boxscores as hb


def _player(pid, name, ip, *, positions=("P",), er=1, bb=1, so=3, hr=0):
    return {
        "person": {"id": pid, "fullName": name},
        "position": {"abbreviation": "P"},
        "allPositions": [{"abbreviation": p} for p in positions],
        "stats": {"pitching": {
            "inningsPitched": ip, "earnedRuns": er, "baseOnBalls": bb,
            "strikeOuts": so, "homeRuns": hr,
        }},
    }


def _boxscore(home_pitchers, away_pitchers):
    return {
        "home": {"pitchers": [p["person"]["id"] for p in home_pitchers],
                 "players": {f"ID{p['person']['id']}": p for p in home_pitchers}},
        "away": {"pitchers": [p["person"]["id"] for p in away_pitchers],
                 "players": {f"ID{p['person']['id']}": p for p in away_pitchers}},
    }


GAME = {"game_id": 1, "game_date": "2024-08-01", "season": 2024,
        "home_name": "Cleveland Guardians", "away_name": "Baltimore Orioles"}


def test_first_pitcher_is_the_starter():
    """Boxscores carry no gamesStarted; order is the only signal."""
    bs = _boxscore([_player(1, "Starter", "6.0"), _player(2, "Reliever", "1.0")],
                   [_player(3, "AwayStarter", "5.0")])

    rows = hb.parse_boxscore(bs, GAME)

    by_name = {r["pitcher_name"]: r for r in rows}
    assert by_name["Starter"]["is_starter"] == 1
    assert by_name["Reliever"]["is_starter"] == 0
    assert by_name["AwayStarter"]["is_starter"] == 1


def test_pitchers_are_attributed_to_the_correct_team():
    """This is the entire point of the harvest — exact attribution."""
    bs = _boxscore([_player(1, "Home", "6.0")], [_player(2, "Away", "6.0")])

    rows = hb.parse_boxscore(bs, GAME)

    assert {r["pitcher_name"]: r["team"] for r in rows} == {
        "Home": "Cleveland Guardians", "Away": "Baltimore Orioles",
    }


def test_innings_parsed_from_thirds_notation():
    bs = _boxscore([_player(1, "A", "4.1"), _player(2, "B", "1.2")], [])

    rows = hb.parse_boxscore(bs, GAME)

    innings = sorted(r["innings"] for r in rows)
    assert innings[0] == pytest.approx(1 + 2 / 3)
    assert innings[1] == pytest.approx(4 + 1 / 3)


def test_position_player_pitching_is_excluded_and_counted():
    """Enrique Hernandez (3B) pitched an inning in a real 2024 blowout; his
    allPositions was ['3B','P']. One such inning badly skews a team FIP."""
    bs = _boxscore(
        [_player(1, "RealStarter", "6.0"), _player(2, "Mop Up", "1.0", positions=("3B", "P"), er=5)],
        [],
    )

    rows = hb.parse_boxscore(bs, GAME)

    assert [r["pitcher_name"] for r in rows] == ["RealStarter"]
    assert hb.LAST_HARVEST_STATS["position_players_excluded"] == 1


def test_two_way_starter_is_kept():
    """A genuine two-way player STARTING is a real pitcher — the exclusion
    must not swallow him. Only non-starters are filtered."""
    bs = _boxscore([_player(1, "Two Way", "6.0", positions=("DH", "P"))], [])

    rows = hb.parse_boxscore(bs, GAME)

    assert [r["pitcher_name"] for r in rows] == ["Two Way"]


def test_zero_inning_appearance_is_kept():
    """A reliever who faces one batter and is pulled has 0.0 IP but real
    walks/homers; dropping him would lose those events."""
    bs = _boxscore([_player(1, "S", "6.0"), _player(2, "Wild", "0.0", bb=2)], [])

    rows = hb.parse_boxscore(bs, GAME)

    assert len(rows) == 2


def test_malformed_pitcher_entry_is_skipped_not_fatal():
    bs = _boxscore([_player(1, "Good", "6.0")], [])
    bs["home"]["pitchers"].append(999)          # id with no player record

    rows = hb.parse_boxscore(bs, GAME)

    assert [r["pitcher_name"] for r in rows] == ["Good"]


def test_missing_pitching_stats_are_skipped():
    broken = _player(2, "NoStats", "1.0")
    broken["stats"] = {}
    bs = _boxscore([_player(1, "Good", "6.0"), broken], [])

    rows = hb.parse_boxscore(bs, GAME)

    assert [r["pitcher_name"] for r in rows] == ["Good"]


# ── Failures found by the first full run ────────────────────────────────────

def test_schedule_is_chunked_not_one_giant_request(monkeypatch):
    """A whole-season schedule query with statsapi's default hydration is a
    large, slow request. The first full harvest died on a 503 'first byte
    timeout' fetching 2024 in one shot. Chunking keeps each request small."""
    calls = []

    def fake_schedule(start_date, end_date, **kw):
        calls.append((start_date, end_date))
        return []

    monkeypatch.setattr(hb.statsapi, "schedule", fake_schedule)

    hb.season_games(2024)

    assert len(calls) >= 6, f"expected monthly chunks, got {len(calls)} request(s)"


def test_one_failing_chunk_does_not_lose_the_others(monkeypatch):
    """A transient 503 on one month must not discard the whole season."""
    def flaky(start_date, end_date, **kw):
        if start_date.startswith("05"):
            raise RuntimeError("503 first byte timeout")
        return [{"game_id": int(start_date[:2]), "game_date": "2024-06-01",
                 "game_type": "R", "status": "Final",
                 "home_name": "A", "away_name": "B"}]

    monkeypatch.setattr(hb.statsapi, "schedule", flaky)

    games = hb.season_games(2024, retries=1)

    assert len(games) >= 5, "surviving chunks must still be returned"


def test_enumeration_failure_does_not_kill_remaining_seasons(monkeypatch):
    """The real crash: season_games raised, the exception escaped
    harvest_season, and seasons 2025/2026 were never attempted at all."""
    def boom(*a, **k):
        raise RuntimeError("503 first byte timeout")

    monkeypatch.setattr(hb, "season_games", boom)

    out = hb.harvest_season(2024, delay=0)

    assert out["games"] == 0
    assert out.get("enumeration_failed") is True
