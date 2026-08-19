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
