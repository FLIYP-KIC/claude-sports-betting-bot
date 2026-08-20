"""No contributing row may have snapshot_ts > ts. CI gate."""
from datetime import datetime, timedelta, timezone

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
        "result": [7], "spread_line": [-2.5],
    })


def _inj(status: str) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [2026], "week": [1], "team": ["BUF"], "full_name": ["A"],
        "report_status": [status],
    })


@pytest.mark.parametrize("hours_before", [1, 6, 24, 72, 168])
def test_no_contributing_row_was_observed_after_ts(monkeypatch, hours_before):
    """Sampled across a week of bet times, nothing from the future leaks in."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    kickoff = datetime(2026, 9, 13, 17, tzinfo=timezone.utc)

    # A snapshot every 12h for a week before kickoff, plus one AFTER.
    for h in range(168, 0, -12):
        snapshot.write_snapshot("injuries", _inj("Questionable"),
                                kickoff - timedelta(hours=h))
    snapshot.write_snapshot("injuries", _inj("Out"),
                            kickoff + timedelta(hours=1))

    ts = kickoff - timedelta(hours=hours_before)
    vec = features.as_of("2026_01_KC_BUF", ts)
    assert vec["injuries_snapshot_ts"] <= ts, "a future row leaked into the vector"
    # The provenance stamp being honest is not enough — a mutant that counted
    # the unfiltered store kept this stamp correct while the counts were wrong.
    # Every pre-kickoff capture says Questionable; only the post-kickoff one
    # says Out. So 0 is the right answer, and a 1 here means the future row
    # reached the count even though the stamp looked clean.
    assert vec["home_injuries_out"] == 0, "the post-kickoff Out row leaked in"


def test_a_snapshot_taken_after_ts_is_never_the_one_reported(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    early, late = datetime(2026, 9, 9, tzinfo=timezone.utc), datetime(2026, 9, 12, tzinfo=timezone.utc)
    snapshot.write_snapshot("injuries", _inj("Questionable"), early)
    snapshot.write_snapshot("injuries", _inj("Out"), late)

    vec = features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, tzinfo=timezone.utc))
    assert vec["injuries_snapshot_ts"] == early


def test_the_vector_carries_no_registered_leaky_column(monkeypatch):
    from pipeline.nfl import tiers
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    vec = features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, tzinfo=timezone.utc))
    assert not (set(vec) & tiers.leaky_columns("schedules"))


def test_a_pre_capture_era_vector_carries_no_tier_b_key_at_all(monkeypatch):
    """The historical-fold guarantee, stated as a leakage property.

    Before 2026 nflverse serves only the FINAL injury designation, so any
    Tier B value in a historical vector is Friday's report on a Tuesday bet.
    Absence is the guarantee — a zero would be indistinguishable from real
    information, which is exactly how a backtest flatters itself.
    """
    old = _sched().with_columns(
        pl.lit(2019).alias("season"), pl.lit("2019_01_KC_BUF").alias("game_id")
    )
    monkeypatch.setattr(features._raw, "load_schedules", lambda: old)

    # A snapshot exists in the store; it must still not reach a 2019 vector.
    snapshot.write_snapshot("injuries", _inj("Out"),
                            datetime(2019, 9, 1, tzinfo=timezone.utc))

    vec = features.as_of("2019_01_KC_BUF", datetime(2019, 9, 10, tzinfo=timezone.utc))
    tier_b_keys = {"injuries_snapshot_ts", "home_injuries_out", "away_injuries_out"}
    assert not (set(vec) & tier_b_keys)
    assert vec["tier_b_available"] is False
