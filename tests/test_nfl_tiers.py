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


def test_the_tier_b_set_is_exactly_these_seven():
    """Pin Tier B membership by literal, never by deriving it from TIER_MAP.

    A table quietly moved to Tier A is doubly silent: it becomes admissible in
    a pre-2026 backtest fold AND it drops out of the default capture set, since
    capture.tier_b_tables() derives that set from TIER_MAP. The second half
    loses history that cannot be recovered. Deriving the expectation from the
    same dict would make this test incapable of noticing.
    """
    assert {t for t, v in tiers.TIER_MAP.items() if v == tiers.TIER_B} == {
        "injuries",
        "snap_counts",
        "depth_charts",
        "rosters_weekly",
        "ff_rankings",
        "players",
        "contracts",
    }


def test_game_anchored_tables_are_tier_a():
    """A row identifying a specific game or play is reconstructable."""
    for table in (
        "participation",
        "ff_opportunity",
        "ftn_charting",
        "nextgen_stats",
        "pfr_advstats",
        "team_stats",
        "officials",
    ):
        assert tiers.tier_of(table) == tiers.TIER_A, table


def test_current_state_tables_are_tier_b():
    """No game anchor means no historical version exists upstream."""
    for table in ("ff_rankings", "players", "contracts"):
        assert tiers.tier_of(table) == tiers.TIER_B, table


def test_participation_is_tier_a_despite_having_no_season_column():
    """The discriminator is a GAME ANCHOR, not the presence of `season`.

    Measured 2026-08-18: load_participation() carries nflverse_game_id and
    play_id but no season column. It is per-play data from completed games, so
    it is reconstructable point-in-time. Tiering it B on the strength of the
    missing column would needlessly bar 45,184 rows of personnel data from
    every backtest.
    """
    assert tiers.tier_of("participation") == tiers.TIER_A


def test_ff_rankings_is_tier_b_because_nobody_archives_it():
    """Weekly expert consensus, overwritten in place, never versioned.

    This is the props-relevant Tier B table: if it is not captured on the day,
    that week's consensus is gone.
    """
    assert tiers.tier_of("ff_rankings") == tiers.TIER_B


def test_the_registry_covers_every_table_we_intend_to_capture():
    assert len(tiers.ALL_TABLES) == 18


def test_outcome_columns_are_never_feature_safe():
    """Tier A means the TABLE is readable, not that every column is knowable.

    schedules is legitimately Tier A — it is game-dated and reconstructable —
    but it carries the final score and the closing line. A harness told
    "schedules is safe" that pulls spread_line as its market anchor produces a
    model that beats the close by construction.
    """
    for col in ("result", "home_score", "away_score", "total", "overtime"):
        assert not tiers.is_feature_safe("schedules", col), col


def test_closing_line_columns_are_barred_from_features():
    for col in ("spread_line", "total_line", "home_moneyline", "over_odds"):
        assert not tiers.is_feature_safe("schedules", col), col


def test_ordinary_columns_are_feature_safe():
    for col in ("game_id", "season", "week", "gameday", "home_team", "roof"):
        assert tiers.is_feature_safe("schedules", col), col


def test_a_table_with_no_registered_leaks_passes_everything():
    """Absence of a registry entry must not mean absence of columns."""
    assert tiers.is_feature_safe("injuries", "report_status")


def test_closing_lines_are_separated_from_outcomes():
    """They are barred from features for the same reason but needed differently.

    Outcomes are never legitimate. Closing lines ARE required — that is how CLV
    is graded — so collapsing the two sets would make grading impossible or
    leak the close into features.
    """
    assert "spread_line" in tiers.CLOSING_LINE_COLUMNS["schedules"]
    assert "spread_line" not in tiers.POST_GAME_COLUMNS["schedules"]
    assert "result" in tiers.POST_GAME_COLUMNS["schedules"]
    assert "result" not in tiers.CLOSING_LINE_COLUMNS["schedules"]


def test_feature_safe_columns_filters_a_frame():
    import polars as pl
    df = pl.DataFrame({
        "game_id": ["x"], "week": [1], "result": [7], "spread_line": [-3.0],
    })
    kept = tiers.feature_safe_columns("schedules", df.columns)
    assert kept == ["game_id", "week"]


def test_assert_no_leaky_columns_raises_and_names_the_column():
    with pytest.raises(ValueError, match="spread_line"):
        tiers.assert_no_leaky_columns("schedules", ["game_id", "spread_line"])


def test_assert_no_leaky_columns_passes_a_clean_list():
    tiers.assert_no_leaky_columns("schedules", ["game_id", "week"])  # must not raise


def test_an_unregistered_new_column_is_excluded_by_default():
    """The allowlist's whole purpose: fail CLOSED on a column nobody listed.

    A denylist admits everything upstream adds next. That is not hypothetical —
    the first POST_GAME_COLUMNS listed 5 columns and missed 11 real leaks
    (home_qb_name, temp, wind, referee among them), and nothing caught it
    because the vector was only ever checked against the registry itself.

    This test fails if feature_safe_columns falls back to the denylist for a
    table that has an allowlist, which is what makes the two distinguishable.
    """
    kept = tiers.feature_safe_columns(
        "schedules", ["game_id", "week", "home_epa_allowed_next_season"]
    )
    assert kept == ["game_id", "week"], (
        "an unregistered column reached the vector — feature_safe_columns is "
        "falling back to the denylist instead of using the allowlist"
    )


@pytest.mark.network
def test_every_allowlisted_column_really_exists_upstream():
    """A stale allowlist entry is silent: it simply never matches.

    Without this, a column renamed upstream drops out of every feature vector
    and nothing says so.
    """
    import nflreadpy as nfl
    actual = set(nfl.load_schedules().columns)
    stale = sorted(tiers.FEATURE_SAFE_COLUMNS["schedules"] - actual)
    assert stale == [], f"allowlisted but absent from load_schedules(): {stale}"


def test_no_allowlisted_column_is_also_registered_as_leaky():
    overlap = sorted(
        tiers.FEATURE_SAFE_COLUMNS["schedules"] & tiers.leaky_columns("schedules")
    )
    assert overlap == [], f"a column cannot be both safe and leaky: {overlap}"
