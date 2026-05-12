from __future__ import annotations

import importlib
from datetime import date, datetime, timezone


def test_nfl_is_skipped_in_may():
    from run_daily import is_sport_in_season

    assert not is_sport_in_season("nfl", date(2026, 5, 11))


def test_active_sports_still_run_in_may():
    from run_daily import is_sport_in_season

    assert is_sport_in_season("nba", date(2026, 5, 11))
    assert is_sport_in_season("mlb", date(2026, 5, 11))
    assert is_sport_in_season("soccer", date(2026, 5, 11))


def test_game_date_filter_uses_eastern_calendar_day():
    from run_daily import filter_games_for_date

    games = [
        {"date": "2026-05-12T02:30:00Z", "name": "late on May 11 ET"},
        {"date": "2026-05-12T04:30:00Z", "name": "early on May 12 ET"},
        {"date": datetime(2026, 5, 11, 23, 30, tzinfo=timezone.utc), "name": "May 11 UTC and ET"},
    ]

    filtered = filter_games_for_date(games, date(2026, 5, 11))

    assert [g["name"] for g in filtered] == ["late on May 11 ET", "May 11 UTC and ET"]


def test_legacy_fallback_modules_import_without_api_sports_key():
    for module_name in ("pipeline.soccer", "pipeline.tennis", "pipeline.ufc"):
        assert importlib.import_module(module_name)


def test_api_check_lines_uses_monitor_module(monkeypatch):
    import monitor.line_monitor as line_monitor
    from api.main import check_lines

    monkeypatch.setattr(
        line_monitor,
        "run_line_check",
        lambda: {"alerts": [], "news": [], "message": None},
    )

    result = check_lines(None)

    assert result["status"] == "quiet"
