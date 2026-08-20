"""One capture run: every table, failures isolated, a readable report."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import capture, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _ts():
    return datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


def test_capture_writes_every_requested_table(monkeypatch):
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: pl.DataFrame({"season": [2026], "t": [t]}),
    )
    result = capture.run_capture(tables=["injuries", "snap_counts"], now=_ts())
    assert result["injuries"]["rows"] == 1
    assert result["snap_counts"]["rows"] == 1
    assert snapshot.read_snapshots("injuries").collect().height == 1


def test_one_failing_table_does_not_stop_the_others(monkeypatch):
    """The whole point of isolation: a dead source costs one table, not the day."""
    def loader(t):
        if t == "injuries":
            return pl.DataFrame()
        return pl.DataFrame({"season": [2026], "t": [t]})

    monkeypatch.setattr(capture.nflverse, "load_table", loader)
    result = capture.run_capture(tables=["injuries", "snap_counts"], now=_ts())
    assert result["injuries"]["rows"] == 0
    assert result["snap_counts"]["rows"] == 1


def test_capture_defaults_to_the_tier_b_tables(monkeypatch):
    """Tier B is what actually needs capturing — Tier A is reconstructable."""
    from pipeline.nfl import tiers
    seen = []
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: (seen.append(t), pl.DataFrame({"season": [2026]}))[1],
    )
    capture.run_capture(now=_ts())
    assert set(seen) == {t for t, v in tiers.TIER_MAP.items() if v == tiers.TIER_B}


def test_capture_reports_rows_written_per_table(monkeypatch):
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: pl.DataFrame({"season": [2026, 2026]}),
    )
    result = capture.run_capture(tables=["injuries"], now=_ts())
    assert result["injuries"]["rows"] == 2
    assert result["injuries"]["written"] is True


def test_an_empty_table_is_reported_not_silently_dropped(monkeypatch):
    """Out-of-season is normal; a silent zero is how you lose a season."""
    monkeypatch.setattr(capture.nflverse, "load_table", lambda t: pl.DataFrame())
    result = capture.run_capture(tables=["injuries"], now=_ts())
    assert result["injuries"] == {"rows": 0, "written": False}


def test_a_failed_write_costs_one_table_not_the_whole_run(monkeypatch):
    """The module promises a dead source costs one table, not the day.

    load_table already isolated LOADER failures, but the write was unguarded —
    so one full disk aborted run_capture() and every table after it lost the
    day entirely, while format_report(), which exists to report exactly that,
    never ran.
    """
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: pl.DataFrame({"season": [2026], "t": [t]}),
    )

    real_write = capture.snapshot.write_snapshot

    def fail_on_injuries(table, df, stamp):
        if table == "injuries":
            raise OSError("simulated: disk full")
        return real_write(table, df, stamp)

    monkeypatch.setattr(capture.snapshot, "write_snapshot", fail_on_injuries)

    result = capture.run_capture(
        tables=["injuries", "snap_counts", "depth_charts"], now=_ts()
    )
    assert result["injuries"]["written"] is False
    assert "error" in result["injuries"]
    assert result["snap_counts"]["written"] is True, "later tables must still run"
    assert result["depth_charts"]["written"] is True


def test_the_report_distinguishes_a_failed_write_from_an_out_of_season_empty():
    """A silent zero and a disk-full are not the same event.

    Calling a write failure "Normal out of season" is how a broken job goes
    unnoticed for a week.
    """
    report = {
        "injuries": {"rows": 5, "written": False, "error": "disk full"},
        "snap_counts": {"rows": 0, "written": False},
    }
    out = capture.format_report(report, _ts())
    assert "FAILED" in out
    assert "that day's data for them is lost" in out
    assert "Normal out of season" in out
