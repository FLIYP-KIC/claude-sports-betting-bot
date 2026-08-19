"""Tier A is backtestable; Tier B is live-only.

nflverse serves the CURRENT state of its tables, not a version history —
measured: 6,211 of 6,213 player-weeks in load_injuries([2024]) have exactly
one row, carrying the final designation. A backtest reading those tables for
a 2019 game sees Friday's injury report on a Tuesday-priced bet. That is not
a leak we can patch; it is absence of the data. Tier B exists to make the
absence enforceable instead of hopeful.
"""
import pytest

from pipeline.nfl import tiers


def test_schedules_is_tier_a():
    assert tiers.tier_of("schedules") == tiers.TIER_A


def test_injuries_is_tier_b():
    assert tiers.tier_of("injuries") == tiers.TIER_B


def test_snap_counts_and_depth_charts_are_tier_b():
    assert tiers.tier_of("snap_counts") == tiers.TIER_B
    assert tiers.tier_of("depth_charts") == tiers.TIER_B


def test_unknown_table_raises_rather_than_guessing():
    """An unregistered table must not default to backtestable.

    Defaulting to Tier A would silently admit a leaky feature the first time
    someone adds a loader and forgets the registry.
    """
    with pytest.raises(KeyError):
        tiers.tier_of("some_table_nobody_registered")


def test_assert_backtestable_allows_tier_a_in_any_season():
    tiers.assert_backtestable("schedules", 2019)  # must not raise


def test_assert_backtestable_rejects_tier_b_before_capture_began():
    with pytest.raises(ValueError, match="Tier B"):
        tiers.assert_backtestable("injuries", 2019)


def test_assert_backtestable_allows_tier_b_from_the_capture_era():
    """From 2026 we hold our own snapshots, so Tier B becomes usable."""
    tiers.assert_backtestable("injuries", tiers.CAPTURE_ERA_START)


def test_every_registered_table_has_a_loader_name():
    """The registry and the loader module must not drift apart."""
    assert tiers.ALL_TABLES == set(tiers.TIER_MAP)
    assert len(tiers.ALL_TABLES) >= 6
