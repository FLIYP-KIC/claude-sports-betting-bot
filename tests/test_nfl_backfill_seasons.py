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
