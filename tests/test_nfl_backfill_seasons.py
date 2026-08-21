"""Each per-season table is asked for its OWN earliest season, not a shared one.

The one-global-constant version was set to 2002 and justified by a comment
listing the floors of snap_counts (2013), injuries (2009) and rosters_weekly
(2002) — none of which take that code path, because they load their whole
history in a single seasons=True call. The only table that walks season by
season is depth_charts, whose floor is 2001. So the constant was one year too
high for the single table it governed, and documented in terms of three tables
it did not: 36,736 rows upstream serves and we never asked for.
"""
import pytest

from scripts import nfl_backfill as backfill


def test_depth_charts_reaches_its_real_floor():
    """2001, measured against nflreadpy 0.1.5 — not the shared default."""
    assert backfill.earliest_season("depth_charts") == 2001


def test_a_table_without_a_measured_floor_uses_the_default():
    assert backfill.earliest_season("rosters_weekly") == backfill.DEFAULT_EARLIEST_SEASON


def test_the_default_is_not_silently_below_a_measured_floor():
    """A default lower than a table's real floor would spend a failing request
    per season per run; one higher would silently skip real data, which is the
    bug this module just fixed."""
    for table, floor in backfill.SEASON_FLOORS.items():
        assert floor <= backfill.DEFAULT_EARLIEST_SEASON, table


def test_every_per_season_table_has_a_measured_floor():
    """The per-season path is the only one a floor applies to, so any table on
    it without a measured floor is relying on the default by accident."""
    missing = backfill.PER_SEASON_TABLES - set(backfill.SEASON_FLOORS)
    assert not missing, (
        f"{sorted(missing)} load season-by-season but have no measured floor. "
        "Measure it rather than inheriting the default — that is exactly how "
        "depth_charts 2001 went missing."
    )


@pytest.mark.network
def test_upstream_still_starts_depth_charts_where_we_think():
    """Schema-drift guard: if nflverse extends its history, we want to know.

    Excluded from the PR gate — this is a daily question about upstream, not a
    per-commit one.
    """
    import nflreadpy as nfl

    floor = backfill.earliest_season("depth_charts")
    assert nfl.load_depth_charts(seasons=[floor]).height > 0, (
        f"depth_charts {floor} returned nothing; the measured floor moved."
    )
    with pytest.raises(Exception):
        nfl.load_depth_charts(seasons=[floor - 1])


# ── re-running a "one-time" baseline ──────────────────────────────────────

def _baseline(tmp_path, table="depth_charts", dates=("2026-08-19",)):
    """A baseline store shaped the way write_snapshot leaves one."""
    for date in dates:
        part = tmp_path / table / "season=2024" / f"snapshot_date={date}"
        part.mkdir(parents=True)
        (part / "x.parquet").write_bytes(b"")
    return tmp_path


def test_an_untouched_table_reports_no_baseline(tmp_path, monkeypatch):
    monkeypatch.setattr(backfill, "BACKFILL_ROOT", tmp_path)
    assert backfill.existing_snapshots("depth_charts") == []


def test_an_existing_baseline_is_detected(tmp_path, monkeypatch):
    monkeypatch.setattr(backfill, "BACKFILL_ROOT", _baseline(tmp_path))
    assert backfill.existing_snapshots("depth_charts") == ["2026-08-19"]


def test_two_baselines_are_both_reported(tmp_path, monkeypatch):
    """The state a silent re-run leaves behind — 2,810,064 rows where
    1,423,400 was the truth, with nothing failing and nothing said."""
    monkeypatch.setattr(
        backfill, "BACKFILL_ROOT",
        _baseline(tmp_path, dates=("2026-08-19", "2026-08-21")),
    )
    assert backfill.existing_snapshots("depth_charts") == ["2026-08-19", "2026-08-21"]


def test_dropping_superseded_keeps_exactly_the_named_snapshot(tmp_path, monkeypatch):
    root = _baseline(tmp_path, dates=("2026-08-19", "2026-08-20", "2026-08-21"))
    monkeypatch.setattr(backfill, "BACKFILL_ROOT", root)
    removed = backfill.drop_superseded("depth_charts", keep="2026-08-21")
    assert removed == 2
    assert backfill.existing_snapshots("depth_charts") == ["2026-08-21"]


def test_dropping_superseded_is_a_no_op_when_only_the_keeper_exists(tmp_path, monkeypatch):
    monkeypatch.setattr(backfill, "BACKFILL_ROOT", _baseline(tmp_path, dates=("2026-08-21",)))
    assert backfill.drop_superseded("depth_charts", keep="2026-08-21") == 0
    assert backfill.existing_snapshots("depth_charts") == ["2026-08-21"]
