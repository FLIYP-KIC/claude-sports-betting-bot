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


def test_the_fit_returns_the_TUNE_winner_when_the_holdout_prefers_another(monkeypatch):
    """The module's central guarantee, tested so that it can actually fail.

    The previous version of this test built a toy fixture and hoped the two
    windows would disagree. They did not — tune and holdout picked the same
    parameters — so the assertion was vacuous, and a fit() that ranked by the
    HOLDOUT passed it. That is the mistake this whole module exists to
    prevent, so the scores are dictated here rather than wished for.
    """
    a = state.FilterParams(0.0003, 1.2, 0.70, 0.005)
    b = state.FilterParams(0.0010, 1.2, 0.70, 0.005)
    tune, holdout = (2016, 2017), (2018, 2019)
    dictated = {
        (a, tune): 0.40, (b, tune): 0.20,      # the tuning window prefers a
        (a, holdout): 0.10, (b, holdout): 0.90,  # the holdout prefers b, loudly
    }
    calls = []

    def fake_score(observations, schedules, params, seasons):
        calls.append((params, seasons))
        return dictated[(params, seasons)]

    monkeypatch.setattr(fit, "score", fake_score)
    result = fit.fit(None, None, grid=(a, b), tune=tune, holdout=holdout)

    assert result.params is a, "the tuning winner must win"
    assert result.tune == 0.40
    assert result.holdout == 0.10, "the holdout is reported for the CHOSEN params"
    assert result.searched == 2
    # Scored on the holdout exactly once, and only after the choice was made.
    holdout_calls = [c for c in calls if c[1] == holdout]
    assert holdout_calls == [(a, holdout)]
    assert calls.index((a, holdout)) == len(calls) - 1


def test_the_fit_itself_refuses_overlapping_windows():
    """assert_disjoint is tested directly elsewhere; this pins that fit()
    actually calls it. Deleting the call left the whole suite green."""
    observations, schedules = _two_window_fixture()
    with pytest.raises(ValueError, match="share seasons"):
        fit.fit(observations, schedules, grid=(state.FilterParams(),),
                tune=(2016, 2018), holdout=(2018, 2019))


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


def test_a_backwards_window_raises_rather_than_passing_vacuously():
    """`range(2025, 2022)` is empty, and an empty set overlaps nothing.

    Written the wrong way round, two windows covering the SAME five seasons
    passed the disjointness check. A guard a typo can turn into a no-op is
    worse than no guard, because it still reads like one.
    """
    with pytest.raises(ValueError, match="backwards"):
        fit.assert_disjoint((2020, 2016), (2021, 2025))
    with pytest.raises(ValueError, match="backwards"):
        fit.assert_disjoint((2016, 2020), (2025, 2021))
    with pytest.raises(ValueError, match="backwards"):
        fit.assert_disjoint((2025, 2021), (2021, 2025))


def test_a_nan_score_cannot_win_a_search_by_being_enumerated_first():
    """max() keeps the first element when every comparison is False.

    Measured before the guard: a NaN placed first won the whole search; the
    same NaN placed last lost it. Whether a parameter set wins must not depend
    on where it sits in the grid.
    """
    good = state.FilterParams(0.0003, 1.2, 0.7, 0.005)
    broken = state.FilterParams(0.001, 1.2, 0.7, 0.005)
    with pytest.raises(ValueError, match="NaN"):
        fit.select({broken: float("nan"), good: 0.35})
    with pytest.raises(ValueError, match="NaN"):
        fit.select({good: 0.35, broken: float("nan")})


def test_the_burn_in_requirement_is_stated_as_a_number():
    """The tuning score — the one the choice is made on — is NOT insensitive
    to how far back the filter starts. Measured: 1999/2010/2014 give
    0.358147/0.358146/0.358144, but 2015 gives 0.356911. Two seasons of
    burn-in is enough and one is not, so the requirement is a constant the
    script asserts against rather than a comment it hopes someone reads.
    """
    assert fit.MIN_BURN_IN_SEASONS >= 2
