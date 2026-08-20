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
    """Mirrors the real injuries schema: season, week, team, report_status."""
    return pl.DataFrame({
        "season": [2026, 2026],
        "week": [1, 1],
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


def test_as_of_omits_tier_b_when_no_snapshot_exists_yet(monkeypatch):
    """Being in the capture era does not mean a capture EXISTS.

    The job can go live mid-season or die. Reporting available-with-zero here
    fabricates "no injuries" inside the capture era — the same lie the pre-era
    omission prevents, on the other side of the boundary. An earlier version of
    this test asserted home_injuries_out == 0 and so pinned the defect in place.
    """
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["tier_b_available"] is False
    assert "injuries_snapshot_ts" not in vec
    assert "home_injuries_out" not in vec


def test_defaulting_an_absent_tier_b_key_to_zero_is_refused(monkeypatch):
    """vec.get(key, 0) is the natural consumer line, and it must not fabricate."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    with pytest.raises(KeyError, match="indistinguishable from"):
        vec.get("home_injuries_out", 0)


def test_only_the_latest_capture_is_counted(monkeypatch):
    """The job rewrites the WHOLE season table daily, so counting across every
    capture summed them. Measured on real data: 693 where the truth was 2."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    for day in (7, 8, 9):
        snapshot.write_snapshot("injuries", _injury_rows("Out"), _ts(day))
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["home_injuries_out"] == 1, "three captures must not count as three"


def test_a_different_week_is_not_counted(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    other = _injury_rows("Out").with_columns(pl.lit(9, dtype=pl.Int64).alias("week"))
    snapshot.write_snapshot("injuries", pl.concat([_injury_rows("Out"), other]), _ts(9))
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["home_injuries_out"] == 1, "week 9 rows must not reach a week 1 game"


def test_as_of_counts_only_OUT_not_everyone_on_the_report(monkeypatch):
    """Questionable and Doubtful are not Out, and null is not Out."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    mixed = pl.DataFrame({
        "season": [2026] * 4,
        "week": [1] * 4,
        "team": ["BUF", "BUF", "BUF", "KC"],
        "full_name": ["A", "B", "C", "D"],
        "report_status": ["Out", "Questionable", None, "Out"],
    })
    snapshot.write_snapshot("injuries", mixed, _ts(9))

    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["home_injuries_out"] == 1   # BUF: only the "Out" one
    assert vec["away_injuries_out"] == 1   # KC


def test_as_of_raises_for_an_unknown_game(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(KeyError, match="not_a_game"):
        features.as_of("not_a_game", _ts(10))


def test_a_pre_capture_era_game_gets_tier_a_but_no_tier_b(monkeypatch):
    """Tier B before 2026 exists only as final state, so it is OMITTED.

    Not refused outright: the store is the only way to obtain features, so
    refusing the whole game would make the P2-P4 backtest impossible. The rule
    is "no Tier B in a pre-capture-era fold", not "no historical games".

    Omitted rather than zeroed, because a zero reads as "no injuries" and would
    be indistinguishable from real information.
    """
    old = _schedule_row().with_columns(
        pl.lit(2019).alias("season"), pl.lit("2019_01_KC_BUF").alias("game_id")
    )
    monkeypatch.setattr(features._raw, "load_schedules", lambda: old)
    vec = features.as_of("2019_01_KC_BUF", datetime(2019, 9, 10, tzinfo=timezone.utc))

    assert vec["tier_b_available"] is False
    assert vec["home_team"] == "BUF"           # Tier A still served
    assert "injuries_snapshot_ts" not in vec   # Tier B absent, not zero
    assert "home_injuries_out" not in vec


def test_a_capture_era_game_with_a_snapshot_reports_tier_b_as_available(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    snapshot.write_snapshot("injuries", _injury_rows("Out"), _ts(9))
    assert features.as_of("2026_01_KC_BUF", _ts(10))["tier_b_available"] is True


def test_as_of_requires_a_timezone_aware_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(ValueError, match="timezone-aware"):
        features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, 12))


def test_the_package_exports_only_as_of():
    assert features.__all__ == ["as_of"]


def test_a_post_kickoff_ts_is_refused_by_default(monkeypatch):
    """Almost always a harness bug — the close time, or an off-by-one week.

    The vector would still be honestly as-of ts, so this is not a leak in
    itself. It is a vector nobody could have acted on, which is worse to get
    silently than loudly.
    """
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(ValueError, match="after kickoff"):
        features.as_of("2026_01_KC_BUF", _ts(20))


def test_post_kickoff_is_allowed_when_explicitly_requested(monkeypatch):
    """CLV grading legitimately reads after the game."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(20), allow_post_kickoff=True)
    assert vec["game_id"] == "2026_01_KC_BUF"


def test_kickoff_uses_the_published_eastern_gametime(monkeypatch):
    """gametime is Eastern with no zone marker; 20:20 ET is 00:20Z next day."""
    row = _schedule_row().with_columns(pl.lit("20:20").alias("gametime"))
    monkeypatch.setattr(features._raw, "load_schedules", lambda: row)

    # 2026-09-13 23:00Z is 19:00 ET — before a 20:20 ET kickoff.
    before = datetime(2026, 9, 13, 23, 0, tzinfo=timezone.utc)
    assert features.as_of("2026_01_KC_BUF", before)["game_id"]

    # 2026-09-14 01:00Z is 21:00 ET — after it.
    with pytest.raises(ValueError, match="after kickoff"):
        features.as_of("2026_01_KC_BUF", datetime(2026, 9, 14, 1, 0, tzinfo=timezone.utc))
