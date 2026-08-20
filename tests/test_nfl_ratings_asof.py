"""Ratings must never see a game that had not been played."""
import polars as pl
import pytest

from analysis.nfl import asof


def _plays(week: int, epa: float, posteam="AAA", defteam="BBB") -> pl.DataFrame:
    return pl.DataFrame([{
        "down": 1, "play_type": "pass", "epa": epa, "success": 1,
        "posteam": posteam, "defteam": defteam, "season": 2025, "week": week,
    }])


def test_ratings_through_week_excludes_that_week_and_later():
    """Rating a Week 5 game uses Weeks 1-4. Week 5 has not happened."""
    df = pl.concat([_plays(w, 0.1) for w in range(1, 9)])
    used = asof.plays_through(df, season=2025, week=5)
    assert sorted(used["week"].unique().to_list()) == [1, 2, 3, 4]


def test_earlier_seasons_are_included():
    a = pl.concat([_plays(w, 0.1) for w in (1, 2)]).with_columns(pl.lit(2024, dtype=pl.Int64).alias("season"))
    b = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    used = asof.plays_through(pl.concat([a, b]), season=2025, week=2)
    assert sorted(used["season"].unique().to_list()) == [2024, 2025]


def test_later_seasons_are_excluded():
    a = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    b = pl.concat([_plays(w, 0.1) for w in (1, 2)]).with_columns(pl.lit(2026, dtype=pl.Int64).alias("season"))
    used = asof.plays_through(pl.concat([a, b]), season=2025, week=3)
    assert used["season"].unique().to_list() == [2025]


def test_week_one_of_the_earliest_season_has_no_history():
    df = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    assert asof.plays_through(df, season=2025, week=1).height == 0


def test_ratings_as_of_returns_no_teams_when_nothing_has_been_played():
    """A real Week 1 state, not an error."""
    df = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    assert asof.ratings_as_of(df, season=2025, week=1).height == 0


def test_adding_a_later_week_does_not_change_an_earlier_rating():
    """The property that makes a walk-forward backtest reproducible."""
    early = pl.concat([_plays(w, 0.2) for w in (1, 2, 3)])
    before = asof.ratings_as_of(early, season=2025, week=4)

    later = pl.concat([early, _plays(4, -5.0), _plays(5, -5.0)])
    after = asof.ratings_as_of(later, season=2025, week=4)

    assert before.equals(after)
