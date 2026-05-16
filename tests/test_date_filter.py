"""
Tests for _date_from_value_et and filter_games_for_date in run_daily.py.

Covers YYYYMMDD compact format (used by nba_api GAME_DATE field), ISO formats,
datetime objects, and edge cases.
"""
from __future__ import annotations
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from run_daily import _date_from_value_et, filter_games_for_date


# ── _date_from_value_et ───────────────────────────────────────────────────────

def test_compact_yyyymmdd_parses_correctly():
    """YYYYMMDD strings from nba_api GAME_DATE field must parse to the correct date."""
    result = _date_from_value_et("20260513")
    assert result == date(2026, 5, 13)


def test_iso_date_string_still_works():
    """Existing ISO format (YYYY-MM-DD) must still parse correctly."""
    result = _date_from_value_et("2026-05-13")
    assert result == date(2026, 5, 13)


def test_iso_datetime_utc_returns_date():
    """ISO datetime with Z suffix must return a date (not None), accounting for ET conversion."""
    result = _date_from_value_et("2026-05-13T22:00:00Z")
    # 22:00 UTC = 18:00 ET (EDT, UTC-4) — still May 13
    assert result is not None
    assert isinstance(result, date)


def test_empty_string_returns_none():
    """Empty string must return None."""
    result = _date_from_value_et("")
    assert result is None


def test_none_returns_none():
    """None input must return None."""
    result = _date_from_value_et(None)
    assert result is None


def test_date_object_passes_through():
    """A bare date object must be returned as-is."""
    d = date(2026, 5, 13)
    result = _date_from_value_et(d)
    assert result == d


# ── filter_games_for_date ─────────────────────────────────────────────────────

def test_filter_games_for_date_with_compact_yyyymmdd():
    """filter_games_for_date must include games whose game_date is a YYYYMMDD string."""
    game_today = SimpleNamespace(game_date="20260513", home_team="Lakers", away_team="Heat")
    game_other = SimpleNamespace(game_date="20260514", home_team="Bulls", away_team="Celtics")
    target = date(2026, 5, 13)
    result = filter_games_for_date([game_today, game_other], target)
    assert len(result) == 1
    assert result[0].home_team == "Lakers"
