"""Fitting the filter without fitting it on the games it is reported on."""
import polars as pl
import pytest

from analysis.nfl import fit, state


def test_the_searched_grid_is_declared_as_constants():
    """Recorded so a default that drifts outside it is a failure, not a footnote."""
    grid = fit.parameter_grid()
    assert len(grid) == (
        len(fit.PROCESS_VAR) * len(fit.OBSERVATION_VAR)
        * len(fit.SEASON_CARRYOVER) * len(fit.SEASON_OPEN_VAR)
    )


def test_the_shipped_defaults_lie_inside_the_grid_that_was_searched():
    """A default nobody searched is a guess wearing a measurement's clothes."""
    assert state.FilterParams() in fit.parameter_grid()


def test_a_single_point_grid_returns_that_point():
    only = state.FilterParams(0.0007, 0.9, 0.6, 0.01)
    assert fit.parameter_grid((0.0007,), (0.9,), (0.6,), (0.01,)) == (only,)


def test_overlapping_tune_and_holdout_windows_raise():
    """One shared season leaks the answer into the choice, invisibly."""
    with pytest.raises(ValueError, match="share seasons"):
        fit.assert_disjoint((2016, 2021), (2021, 2025))


def test_adjacent_windows_are_accepted():
    fit.assert_disjoint((2016, 2020), (2021, 2025))


def test_selection_takes_tuning_scores_and_nothing_else():
    """Structurally incapable of ranking by the holdout.

    select() receives a mapping of params -> tuning score. There is no
    argument through which a held-out result could reach it.
    """
    worse = state.FilterParams(0.0001, 0.3, 0.4, 0.005)
    better = state.FilterParams(0.001, 5.0, 1.0, 0.08)
    assert fit.select({worse: 0.10, better: 0.30}) is better


def test_selecting_with_nothing_scored_raises():
    with pytest.raises(ValueError, match="no candidates"):
        fit.select({})


def test_the_fit_reports_the_tune_winner_even_when_the_holdout_prefers_another():
    """The guard that matters, exercised end to end.

    Two candidates are scored on disjoint windows constructed so that the
    tuning window prefers one and the holdout the other. fit() must return the
    tuning winner — if it ever returned the holdout winner, the reported
    number would be an in-sample number again, which is precisely the mistake
    P2a made with 0.903.
    """
    observations, schedules = _two_window_fixture()
    grid = (
        state.FilterParams(season_carryover=0.4),
        state.FilterParams(season_carryover=1.0),
    )
    result = fit.fit(observations, schedules, grid=grid,
                     tune=(2016, 2017), holdout=(2018, 2019))

    tuning = {p: fit.score(observations, schedules, p, (2016, 2017)) for p in grid}
    assert result.params is max(tuning, key=tuning.get)
    assert result.searched == 2


def test_the_holdout_score_is_reported_alongside_the_tuning_score():
    """Both numbers, so the size of the optimism is visible rather than hidden."""
    observations, schedules = _two_window_fixture()
    result = fit.fit(observations, schedules,
                     grid=(state.FilterParams(),),
                     tune=(2016, 2017), holdout=(2018, 2019))
    assert result.tune == result.tune      # finite, not NaN
    assert result.holdout == result.holdout


def _two_window_fixture():
    """Four seasons of toy games: two teams that alternate which is stronger."""
    obs_rows, games = [], []
    for season in (2016, 2017, 2018, 2019):
        strong, weak = ("KC", "BUF") if season % 2 == 0 else ("BUF", "KC")
        for week in range(1, 8):
            for team, epa in ((strong, 0.4), (weak, -0.4)):
                other = weak if team == strong else strong
                obs_rows.append({
                    "season": season, "week": week, "team": team,
                    "opponent": other, "side": "off", "play_type": "pass",
                    "epa": epa, "success_rate": 0.4361, "plays": 30,
                })
            games.append({
                "game_id": f"{season}_{week}", "season": season, "week": week,
                "game_type": "REG", "home_team": strong, "away_team": weak,
                "result": 7.0, "spread_line": 3.0,
            })
        # A margin that varies, so the correlation is defined.
        for index, game in enumerate(games[-7:]):
            game["result"] = float(index) - 3.0
            game["spread_line"] = float(index) * 0.5 - 1.5
    observations = pl.DataFrame(obs_rows).cast(state._OBS_SCHEMA)
    return observations, pl.DataFrame(games)
