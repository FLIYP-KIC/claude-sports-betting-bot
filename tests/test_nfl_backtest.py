# tests/test_nfl_backtest.py
"""The instrument: walk-forward evaluation of a rating against realised margin."""
import polars as pl
import pytest

from analysis.nfl import backtest


def _schedules(rows: list[dict]) -> pl.DataFrame:
    base = {
        "game_id": "2021_02_BUF_KC", "season": 2021, "week": 2,
        "game_type": "REG", "home_team": "KC", "away_team": "BUF",
        "result": 3.0, "spread_line": 1.5,
    }
    return pl.DataFrame([{**base, **r} for r in rows])


_TEAMS = ("KC", "BUF", "DEN", "LV", "SEA", "LAC", "MIA", "NE")


def _varied(count: int = 8, week: int = 2) -> pl.DataFrame:
    """Games between distinct teams, so the edge actually varies.

    A rater returning one table for every game produces a CONSTANT edge, whose
    correlation is NaN — and NaN == NaN compares false, so such a test passes
    or fails for reasons unrelated to what it claims to check.
    """
    return backtest.evaluation_games(_schedules([
        {"game_id": f"g{i}", "week": week, "home_team": _TEAMS[i],
         "away_team": _TEAMS[(i + 1) % len(_TEAMS)],
         "result": float(i) - 3.0, "spread_line": float(i) * 0.5 - 1.5}
        for i in range(count)
    ]))


def _ladder():
    """A rating table that separates every team."""
    return _rater({team: 0.05 * i for i, team in enumerate(_TEAMS)})


def _rater(table: dict[str, float]):
    """A ratings_for callable returning a fixed table for every week."""
    def rate(season, week):
        return pl.DataFrame({"team": list(table), "rating": list(table.values())})
    return rate


def test_only_regular_season_games_are_evaluated():
    """Playoff seeding makes postseason margins a different population."""
    games = backtest.evaluation_games(_schedules([
        {"game_id": "a", "game_type": "REG"},
        {"game_id": "b", "game_type": "POST"},
    ]))
    assert games["game_id"].to_list() == ["a"]


def test_week_one_is_excluded_by_default():
    """No strictly-earlier play exists yet; week 1 is the prior's job."""
    games = backtest.evaluation_games(_schedules([
        {"game_id": "a", "week": 1}, {"game_id": "b", "week": 2},
    ]))
    assert games["game_id"].to_list() == ["b"]


def test_an_unplayed_game_cannot_be_scored():
    games = backtest.evaluation_games(_schedules([
        {"game_id": "a", "result": None}, {"game_id": "b", "result": 7.0},
    ]))
    assert games["game_id"].to_list() == ["b"]


def test_the_season_window_is_respected():
    games = backtest.evaluation_games(
        _schedules([
            {"game_id": "a", "season": 2019}, {"game_id": "b", "season": 2021},
            {"game_id": "c", "season": 2026},
        ]),
        seasons=(2021, 2025),
    )
    assert games["game_id"].to_list() == ["b"]


def test_legacy_team_tags_are_mapped_forward_not_dropped():
    """load_schedules() is era-correct (OAK/SD/STL); load_pbp() is not.

    Measured 2026-08-21: 924 games carry a legacy tag. Joining the two frames
    without mapping drops those games with no error, and drops NONE in
    2021-2025 — which is exactly why P2a never saw it.
    """
    games = backtest.evaluation_games(
        _schedules([{"home_team": "OAK", "away_team": "SD", "season": 2016}]),
        seasons=(2016, 2016),
    )
    assert games["home_team"].to_list() == ["LV"]
    assert games["away_team"].to_list() == ["LAC"]


def test_an_unrecognised_team_tag_raises_rather_than_dropping_the_game():
    with pytest.raises(ValueError, match="XXX"):
        backtest.evaluation_games(_schedules([{"home_team": "XXX"}]))


def test_edge_is_home_rating_minus_away_rating():
    games = backtest.evaluation_games(_schedules([{}]))
    priced = backtest.rating_edges(games, _rater({"KC": 0.30, "BUF": 0.10}))
    assert priced["edge"][0] == pytest.approx(0.20)


def test_a_team_the_rater_does_not_know_raises():
    """Silently skipping is how a systematic join failure hides as a small n."""
    games = backtest.evaluation_games(_schedules([{}]))
    with pytest.raises(KeyError, match="BUF"):
        backtest.rating_edges(games, _rater({"KC": 0.3}))


def test_correlation_is_invariant_to_an_additive_constant():
    """HFA is additive and arrives in P3, so it must not move this metric."""
    base = backtest.rating_edges(_varied(), _ladder())
    shifted = base.with_columns(pl.col("edge") + 2.3)
    reference = backtest.correlation(base)
    assert reference == reference, "a constant edge would make this vacuous"
    assert backtest.correlation(shifted) == pytest.approx(reference)


def test_correlation_is_invariant_to_positive_scaling():
    """Points-per-rating-unit is a P3 calibration, not a Layer 1a property."""
    base = backtest.rating_edges(_varied(), _ladder())
    scaled = base.with_columns(pl.col("edge") * 14.2)
    reference = backtest.correlation(base)
    assert reference == reference, "a constant edge would make this vacuous"
    assert backtest.correlation(scaled) == pytest.approx(reference)


def test_summarise_reports_n_and_both_correlations():
    summary = backtest.summarise(backtest.rating_edges(_varied(), _ladder()))
    assert summary["n"] == 8
    # Finite, not merely present: a NaN correlation reads as "no signal".
    assert summary["model"] == summary["model"]
    assert summary["market"] == summary["market"]


def test_summarise_splits_the_season_into_phases():
    """The model's deficit is not uniform across a season; an aggregate hides it."""
    priced = pl.concat([
        backtest.rating_edges(_varied(week=w), _ladder()) for w in (2, 6, 12)
    ])
    assert set(backtest.summarise(priced)["phases"]) == {"wk 2-4", "wk 5-9", "wk 10-18"}


def test_pricing_no_games_raises_rather_than_reporting_nan():
    """An empty correlation is NaN, which reads as 'no signal', not 'nothing ran'."""
    games = backtest.evaluation_games(_schedules([{}])).clear()
    with pytest.raises(ValueError, match="no games"):
        backtest.rating_edges(games, _rater({"KC": 0.3, "BUF": 0.1}))
