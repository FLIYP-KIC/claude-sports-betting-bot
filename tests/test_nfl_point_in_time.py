"""Replaying the same instant must give the same answer, forever."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import features, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _sched() -> pl.DataFrame:
    return pl.DataFrame({
        "game_id": ["2026_01_KC_BUF"], "season": [2026], "week": [1],
        "gameday": ["2026-09-13"], "home_team": ["BUF"], "away_team": ["KC"],
    })


def _inj(status: str) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [2026], "week": [1], "team": ["BUF"], "full_name": ["A"],
        "report_status": [status],
    })


def test_a_later_capture_does_not_change_an_earlier_answer(monkeypatch):
    """The property that makes a backtest reproducible.

    If tomorrow's capture altered what yesterday's as_of returns, every
    measured result would silently drift with the store.
    """
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t9, t10, t11 = (datetime(2026, 9, d, tzinfo=timezone.utc) for d in (9, 10, 11))

    snapshot.write_snapshot("injuries", _inj("Questionable"), t9)
    before = features.as_of("2026_01_KC_BUF", t10)

    snapshot.write_snapshot("injuries", _inj("Out"), t11)
    after = features.as_of("2026_01_KC_BUF", t10)

    assert before == after


def test_as_of_is_inclusive_of_its_own_instant(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t = datetime(2026, 9, 9, 12, tzinfo=timezone.utc)
    snapshot.write_snapshot("injuries", _inj("Out"), t)
    assert features.as_of("2026_01_KC_BUF", t)["injuries_snapshot_ts"] == t


def test_the_latest_visible_capture_is_the_one_reported(monkeypatch):
    """Two captures both before ts — .max() and .min() must be distinguishable."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t8, t9 = (datetime(2026, 9, d, tzinfo=timezone.utc) for d in (8, 9))
    snapshot.write_snapshot("injuries", _inj("Questionable"), t8)
    snapshot.write_snapshot("injuries", _inj("Out"), t9)
    vec = features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, tzinfo=timezone.utc))
    assert vec["injuries_snapshot_ts"] == t9


def test_repeated_calls_are_identical(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t = datetime(2026, 9, 10, tzinfo=timezone.utc)
    snapshot.write_snapshot("injuries", _inj("Out"), datetime(2026, 9, 9, tzinfo=timezone.utc))
    assert features.as_of("2026_01_KC_BUF", t) == features.as_of("2026_01_KC_BUF", t)
