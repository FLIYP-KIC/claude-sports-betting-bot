"""The raw store is append-only and point-in-time readable."""
from datetime import datetime, timezone
from pathlib import Path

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


def test_a_write_that_dies_midway_leaves_no_readable_parquet():
    """Atomicity: a reader sees a complete file or none, never a torn one.

    Without temp-then-rename, write_parquet writes STRAIGHT to foo.parquet, so
    a crash, OOM, or full disk leaves a truncated foo.parquet — which matches
    the read glob and makes polars raise ComputeError on every later read of
    that table until a human finds and deletes it.

    Note a `.tmp` file is not what this guards: `.tmp` never matched the glob.
    The hazard is debris at the FINAL path, which is what renaming prevents.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))

    def die_after_writing_garbage(self, path, **kw):
        Path(path).write_bytes(b"PAR1 truncated garbage")
        raise OSError("simulated: disk full mid-write")

    # A scoped context, NOT the test's monkeypatch fixture: that instance is
    # shared with the autouse `store` fixture, so undo() would also revert
    # RAW_ROOT to the real store and silently read the wrong directory.
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pl.DataFrame, "write_parquet", die_after_writing_garbage)
        with pytest.raises(OSError):
            snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))

    got = snapshot.read_snapshots("injuries").collect()
    assert got.height == 1, "the earlier good capture must still be readable"
    assert got["status"][0] == "Questionable"


def test_a_successful_write_leaves_no_temp_files():
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    assert list(snapshot.RAW_ROOT.rglob("*.tmp")) == []


def test_latest_snapshot_date_ignores_a_directory_with_no_data():
    """mkdir runs before write_parquet, so a failed write leaves an empty dir.

    Reporting that as a successful capture means the staleness check lies about
    precisely the failure it exists to catch.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    # The debris of a write that died after mkdir.
    (snapshot.RAW_ROOT / "injuries" / "season=2026" /
     "snapshot_date=2026-09-30").mkdir(parents=True)

    assert snapshot.latest_snapshot_date("injuries") == _ts(9).date()


def test_latest_snapshot_date_is_none_when_every_directory_is_empty():
    (snapshot.RAW_ROOT / "injuries" / "season=2026" /
     "snapshot_date=2026-09-30").mkdir(parents=True)
    assert snapshot.latest_snapshot_date("injuries") is None


def test_reading_a_never_captured_table_survives_being_filtered():
    """The empty LazyFrame needs a schema, or a filtering caller crashes.

    read_snapshots promises a caller mid-season is not crashed by a source
    that has not started publishing. Without a schema that holds only for a
    caller who does nothing but .collect(); anyone who filters gets
    ColumnNotFoundError. P1b's as_of(game_id, ts) filters.
    """
    lf = snapshot.read_snapshots("injuries")
    got = lf.filter(pl.col(snapshot.SNAPSHOT_TS_COL) <= _ts(9)).collect()
    assert got.height == 0


def test_the_empty_read_declares_the_columns_every_row_carries():
    schema = snapshot.read_snapshots("injuries").collect_schema()
    assert snapshot.SNAPSHOT_TS_COL in schema
    assert snapshot.SNAPSHOT_DATE_COL in schema


def test_as_of_still_excludes_later_snapshots_across_a_date_boundary():
    """The hive prefilter must not change as-of semantics.

    Filtering snapshot_date first is strictly coarser than filtering
    snapshot_ts, so the combined result is identical — this pins that.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(10))

    # Same calendar day as the second write, but earlier than it.
    midday = datetime(2026, 9, 10, 6, 0, tzinfo=timezone.utc)
    got = snapshot.read_snapshots("injuries", as_of=midday).collect()
    assert got.height == 1
    assert got["status"][0] == "Questionable"
