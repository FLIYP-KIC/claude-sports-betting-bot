"""The raw store is append-only and point-in-time readable."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")
    return tmp_path / "raw"


def _frame(season: int, status: str) -> pl.DataFrame:
    return pl.DataFrame({"season": [season], "player": ["p1"], "status": [status]})


def _ts(day: int) -> datetime:
    return datetime(2026, 9, day, 12, 0, tzinfo=timezone.utc)


def test_write_then_read_round_trips():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    got = snapshot.read_snapshots("injuries").collect()
    assert got.height == 1
    assert got["status"][0] == "Questionable"


def test_a_second_snapshot_appends_rather_than_overwriting():
    """Immutability is the whole contract — a revision is a NEW row.

    If Friday's report overwrote Wednesday's we would have reproduced exactly
    the upstream limitation this store exists to escape.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))
    got = snapshot.read_snapshots("injuries").collect().sort("snapshot_date")
    assert got.height == 2
    assert got["status"].to_list() == ["Questionable", "Out"]


def test_as_of_excludes_later_snapshots():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))
    got = snapshot.read_snapshots("injuries", as_of=_ts(10)).collect()
    assert got.height == 1
    assert got["status"][0] == "Questionable"


def test_as_of_is_inclusive_of_its_own_timestamp():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    assert snapshot.read_snapshots("injuries", as_of=_ts(9)).collect().height == 1


def test_snapshot_ts_is_recorded_on_every_row():
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    got = snapshot.read_snapshots("injuries").collect()
    assert "snapshot_ts" in got.columns
    assert got["snapshot_ts"][0] is not None


def test_reading_a_table_with_no_snapshots_returns_empty_not_error():
    """A table not yet captured must not crash a caller mid-season."""
    assert snapshot.read_snapshots("injuries").collect().height == 0


def test_two_writes_on_the_same_day_do_not_clobber_each_other():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Doubtful"), _ts(9))
    got = snapshot.read_snapshots("injuries").collect()
    assert got.height == 2, "same-day revisions must both survive"


def test_writing_an_empty_frame_is_a_no_op():
    """Out-of-season loaders legitimately return nothing."""
    path = snapshot.write_snapshot("injuries", pl.DataFrame(), _ts(9))
    assert path is None
    assert snapshot.read_snapshots("injuries").collect().height == 0


def test_latest_snapshot_date_reports_the_most_recent_capture():
    assert snapshot.latest_snapshot_date("injuries") is None
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))
    assert snapshot.latest_snapshot_date("injuries") == _ts(11).date()
