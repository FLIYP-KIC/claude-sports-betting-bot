# tests/test_nfl_feature_store.py
"""as_of(game_id, ts) is the only way to obtain a feature vector."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import features, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _ts(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=timezone.utc)


def _schedule_row() -> pl.DataFrame:
    return pl.DataFrame({
        "game_id": ["2026_01_KC_BUF"],
        "season": [2026],
        "week": [1],
        "gameday": ["2026-09-13"],
        "home_team": ["BUF"],
        "away_team": ["KC"],
        "roof": ["outdoors"],
        "result": [7],          # outcome — must never reach the vector
        "spread_line": [-2.5],  # closing line — must never reach the vector
    })


def _injury_rows(status: str) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [2026, 2026],
        "team": ["BUF", "KC"],
        "full_name": ["Player A", "Player B"],
        "report_status": [status, "Out"],
    })


def test_as_of_returns_game_context(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["game_id"] == "2026_01_KC_BUF"
    assert vec["home_team"] == "BUF"
    assert vec["week"] == 1


def test_as_of_never_returns_an_outcome_or_a_closing_line(monkeypatch):
    """The whole point. A vector carrying result or spread_line is a lie."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert "result" not in vec
    assert "spread_line" not in vec


def test_as_of_sees_only_snapshots_taken_at_or_before_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    snapshot.write_snapshot("injuries", _injury_rows("Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _injury_rows("Out"), _ts(11))

    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["injuries_snapshot_ts"] == _ts(9)


def test_as_of_reports_no_injury_snapshot_when_none_exists_yet(monkeypatch):
    """A source that has not started publishing must not crash a caller."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["injuries_snapshot_ts"] is None
    assert vec["home_injuries_out"] == 0


def test_as_of_counts_injuries_per_team_as_of_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    snapshot.write_snapshot("injuries", _injury_rows("Out"), _ts(9))

    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["home_injuries_out"] == 1   # BUF "Out"
    assert vec["away_injuries_out"] == 1   # KC "Out"


def test_as_of_raises_for_an_unknown_game(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(KeyError, match="not_a_game"):
        features.as_of("not_a_game", _ts(10))


def test_as_of_refuses_tier_b_for_a_pre_capture_era_season(monkeypatch):
    """Tier B before 2026 exists only as final state — it must not be served."""
    old = _schedule_row().with_columns(
        pl.lit(2019).alias("season"), pl.lit("2019_01_KC_BUF").alias("game_id")
    )
    monkeypatch.setattr(features._raw, "load_schedules", lambda: old)
    with pytest.raises(ValueError, match="Tier B"):
        features.as_of("2019_01_KC_BUF", datetime(2019, 9, 10, tzinfo=timezone.utc))


def test_as_of_requires_a_timezone_aware_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(ValueError, match="timezone-aware"):
        features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, 12))


def test_the_package_exports_only_as_of():
    assert features.__all__ == ["as_of"]
