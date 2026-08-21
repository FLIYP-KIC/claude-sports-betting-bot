"""The preseason prior: what a team is in September, before it has played."""
import polars as pl
import pytest

from analysis.nfl import prior, state

COLUMNS = ("pass_off", "rush_off", "pass_def", "rush_def")


def _previous(**overrides) -> pl.DataFrame:
    base = {"pass_off": 0.20, "rush_off": 0.10, "pass_def": -0.05, "rush_def": 0.30}
    base.update(overrides)
    return pl.DataFrame([{"team": "KC", **base}])


def test_the_current_season_carries_full_weight():
    assert prior.season_weight(0.7, 0) == 1.0


def test_older_seasons_decay_geometrically():
    """The recursion made explicit: season S-k weighs carryover**k.

    This is what makes the prior 'regressed prior-2-season EPA' without ever
    choosing a cutoff — there is no window edge for a season to fall off.
    """
    assert prior.season_weight(0.7, 1) == pytest.approx(0.70)
    assert prior.season_weight(0.7, 2) == pytest.approx(0.49)
    assert prior.season_weight(0.7, 3) == pytest.approx(0.343)


def test_a_negative_lookback_raises():
    with pytest.raises(ValueError, match="seasons_back"):
        prior.season_weight(0.7, -1)


def test_regressing_scales_every_split():
    out = prior.regress(_previous(), COLUMNS, 0.5)
    assert out["pass_off"][0] == pytest.approx(0.10)
    assert out["rush_def"][0] == pytest.approx(0.15)
    assert out["pass_def"][0] == pytest.approx(-0.025)


def test_full_carryover_leaves_the_state_untouched():
    assert prior.regress(_previous(), COLUMNS, 1.0).equals(_previous())


def test_zero_carryover_returns_the_league_mean():
    """Centred splits make 'no information' and 'average' the same point."""
    out = prior.regress(_previous(), COLUMNS, 0.0)
    assert all(out[name][0] == 0.0 for name in COLUMNS)


def test_a_carryover_above_one_raises():
    """Above 1 amplifies last season rather than regressing it."""
    with pytest.raises(ValueError, match="carryover"):
        prior.regress(_previous(), COLUMNS, 1.5)


def test_a_negative_carryover_raises():
    """Below 0 flips last season's sign — a good team opens bad."""
    with pytest.raises(ValueError, match="carryover"):
        prior.regress(_previous(), COLUMNS, -0.2)


def test_columns_that_were_not_named_are_left_alone():
    out = prior.regress(_previous(), ("pass_off",), 0.5)
    assert out["pass_off"][0] == pytest.approx(0.10)
    assert out["rush_off"][0] == pytest.approx(0.10)


def test_without_a_prior_there_is_no_week_one_price_at_all():
    """The reason the prior exists, stated as an assertion.

    With no carryover every team opens identical, so every week-1 edge is
    exactly zero — not a weak signal, no signal. Correlation against a
    constant is undefined, which is why week 1 cannot be scored without this.
    """
    observations = pl.concat([
        _obs(season=2024, week=1, team="KC", opponent="BUF", epa=1.0),
        _obs(season=2024, week=2, team="KC", opponent="DEN", epa=1.0),
        _obs(season=2025, week=1, team="KC", opponent="BUF"),
    ])
    without = state.run_filter(observations, state.FilterParams(season_carryover=0.0))
    opening = without.filter((pl.col("season") == 2025) & (pl.col("week") == 1))
    assert opening["rating"].n_unique() == 1

    with_prior = state.run_filter(observations, state.FilterParams(season_carryover=0.7))
    opening = with_prior.filter((pl.col("season") == 2025) & (pl.col("week") == 1))
    assert opening["rating"].n_unique() > 1


def test_run_filter_opens_a_season_through_this_module():
    """One implementation, not two.

    P2a shipped composite() with no production caller while _side carried a
    copy, so every test of it tested dead code. Pinning the default here means
    a change to prior.regress cannot silently miss the live path.
    """
    observations = pl.concat([
        _obs(season=2024, week=1, team="KC", opponent="BUF", epa=1.0),
        _obs(season=2025, week=1, team="KC", opponent="BUF"),
    ])
    params = state.FilterParams(season_carryover=0.5)
    default = state.run_filter(observations, params)

    def explicit(season, previous):
        return prior.regress(previous, state.SPLITS, 0.5)

    assert default.equals(state.run_filter(observations, params, season_open=explicit))


def _obs(**overrides) -> pl.DataFrame:
    base = {
        "season": 2025, "week": 1, "team": "KC", "opponent": "BUF",
        "side": "off", "play_type": "pass", "epa": 0.0,
        "success_rate": 0.4361, "plays": 25,
    }
    return pl.DataFrame([{**base, **overrides}]).cast(state._OBS_SCHEMA)
