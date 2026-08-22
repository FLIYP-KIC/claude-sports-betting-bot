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
    # Pins that correlation() reads the column it is GIVEN. Without this the
    # test passes against an implementation that always correlates the market,
    # because then both sides are trivially the same number.
    assert reference != pytest.approx(backtest.correlation(base, "spread_line")), (
        "correlation must read the column it is handed"
    )
    # Pins that correlation() reads the column it is GIVEN. Without this the
    # test passes against an implementation that always correlates the market,
    # because then both sides are trivially the same number.
    assert reference != pytest.approx(backtest.correlation(base, "spread_line")), (
        "correlation must read the column it is handed"
    )
    assert backtest.correlation(shifted) == pytest.approx(reference)


def test_correlation_is_invariant_to_positive_scaling():
    """Points-per-rating-unit is a P3 calibration, not a Layer 1a property."""
    base = backtest.rating_edges(_varied(), _ladder())
    scaled = base.with_columns(pl.col("edge") * 14.2)
    reference = backtest.correlation(base)
    assert reference == reference, "a constant edge would make this vacuous"
    assert backtest.correlation(scaled) == pytest.approx(reference)


def test_summarise_reports_n_and_both_correlations():
    priced = backtest.rating_edges(_varied(), _ladder())
    summary = backtest.summarise(priced)
    assert summary["n"] == 8
    # Pinned to the right columns, not merely present and finite. Swapping the
    # two slots is a mutation the previous version could not see, and it would
    # report the market's skill as the model's.
    assert summary["model"] == pytest.approx(backtest.correlation(priced, "edge"))
    assert summary["market"] == pytest.approx(backtest.correlation(priced, "spread_line"))
    assert summary["model"] != pytest.approx(summary["market"])


def test_summarise_splits_the_season_into_phases():
    """The model's deficit is not uniform across a season; an aggregate hides it."""
    games = pl.concat([_varied(week=w) for w in (2, 6, 12)]).sort(
        "season", "week", "game_id"
    )
    priced = backtest.rating_edges(games, _ladder())
    # One call spanning three weeks, so a rating_edges that priced only the
    # first (season, week) group would fail here. Three separate calls — which
    # is what this test used to do — never exercised the loop at all.
    assert priced.height == games.height
    assert set(backtest.summarise(priced)["phases"]) == {"wk 2-4", "wk 5-9", "wk 10-18"}


def test_pricing_no_games_raises_rather_than_reporting_nan():
    """An empty correlation is NaN, which reads as 'no signal', not 'nothing ran'."""
    games = backtest.evaluation_games(_schedules([{}])).clear()
    with pytest.raises(ValueError, match="no games"):
        backtest.rating_edges(games, _rater({"KC": 0.3, "BUF": 0.1}))


def test_a_rater_that_declines_a_whole_week_raises():
    """The disguise that flatters: fewer games, a better-looking score.

    A burn-in, an off-by-one in a week index, or a --history landing inside
    the evaluation window all make a rater return nothing for early weeks.
    Measured on the real benchmark, quietly declining weeks 2-4 moves the
    score from 0.3642 to 0.3900 while n falls from 1279 to 893 — and it used
    to exit 0.
    """
    games = pl.concat([_varied(week=w) for w in (2, 6)]).sort(
        "season", "week", "game_id"
    )
    table = _ladder()

    def burn_in(season, week):
        return table(season, week) if week >= 6 else pl.DataFrame(
            {"team": [], "rating": []}
        )

    with pytest.raises(KeyError):
        backtest.rating_edges(games, burn_in)


def test_a_team_listed_twice_in_a_rating_table_raises():
    """dict(zip(...)) keeps the LAST row, so a duplicate prices off whichever
    one happened to sort last — a silent, arbitrary rating."""
    def doubled(season, week):
        return pl.DataFrame({
            "team": ["KC", "BUF", "KC"], "rating": [0.30, 0.10, -0.99],
        })

    with pytest.raises(ValueError, match="KC"):
        backtest.rating_edges(backtest.evaluation_games(_schedules([{}])), doubled)


def test_a_rating_that_separates_nothing_raises_rather_than_returning_nan():
    """NaN compares False against everything, so it wins or loses a grid
    search by enumeration order rather than by being good or bad."""
    priced = backtest.rating_edges(_varied(), _rater({t: 0.5 for t in _TEAMS}))
    with pytest.raises(ValueError, match="undefined"):
        backtest.correlation(priced)


def test_a_constant_margin_raises_rather_than_returning_nan():
    """The other NaN source: `result` with no variance.

    Guarding only the rating column left this open, and a NaN reaching a grid
    search wins or loses by enumeration order rather than by being any good.
    """
    games = backtest.evaluation_games(_schedules([
        {"game_id": f"g{i}", "home_team": _TEAMS[i],
         "away_team": _TEAMS[(i + 1) % len(_TEAMS)],
         "result": 3.0, "spread_line": float(i)} for i in range(6)
    ]))
    priced = backtest.rating_edges(games, _ladder())
    with pytest.raises(ValueError, match="undefined"):
        backtest.correlation(priced)


def _points(rows: list[dict]) -> pl.DataFrame:
    """A priced frame with predictions already in points."""
    base = {"season": 2021, "week": 5, "result": 0.0,
            "predicted": 0.0, "spread_line": 0.0}
    return pl.DataFrame([{**base, **r} for r in rows])


def test_mae_is_the_mean_absolute_error():
    """Dictated errors of 1, 3 and 8 average to 4.0."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 10.0, "predicted": 7.0},
        {"result": -4.0, "predicted": 4.0},
    ])
    assert backtest.mae(frame) == pytest.approx(4.0)


def test_rmse_is_the_root_mean_squared_error():
    """The same errors 1, 3 and 8 -> sqrt((1 + 9 + 64) / 3)."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 10.0, "predicted": 7.0},
        {"result": -4.0, "predicted": 4.0},
    ])
    assert backtest.rmse(frame) == pytest.approx((74.0 / 3.0) ** 0.5)


def test_rmse_sees_the_constant_bias_that_correlation_cannot():
    """The whole reason this phase exists, asserted rather than asserted about.

    Adding a constant to every prediction leaves correlation bit-identical and
    moves RMSE by exactly the square of the constant. A metric that cannot
    move is a metric that cannot fit.
    """
    frame = _points([
        {"result": float(i), "predicted": float(i)} for i in range(-5, 6)
    ])
    shifted = frame.with_columns((pl.col("predicted") + 3.0).alias("predicted"))
    assert backtest.correlation(frame, "predicted") == pytest.approx(
        backtest.correlation(shifted, "predicted"), abs=1e-12)
    assert backtest.rmse(frame) == pytest.approx(0.0)
    assert backtest.rmse(shifted) == pytest.approx(3.0)


def test_a_null_prediction_raises_rather_than_shrinking_the_sample():
    """polars averages over 2 rows and calls it 3 unless something objects."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 0.0, "predicted": 1.0},
        {"result": 0.0, "predicted": None},
    ])
    with pytest.raises(ValueError, match="smaller sample"):
        backtest.mae(frame)


def test_a_non_finite_prediction_raises():
    """A NaN propagates through a mean and still reads as a number."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 0.0, "predicted": float("nan")},
    ])
    with pytest.raises(ValueError, match="smaller sample"):
        backtest.rmse(frame)


def test_a_null_realised_margin_raises_too():
    """The guard has to cover both sides; an ungraded game is not an error of 0."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": None, "predicted": 1.0},
    ])
    with pytest.raises(ValueError, match="smaller sample"):
        backtest.mae(frame)


def test_a_missing_prediction_column_raises_and_says_what_to_do():
    """Scoring `edge` in points is a units error, not a small one."""
    frame = _points([{"result": 0.0, "predicted": 1.0}]).drop("predicted")
    with pytest.raises(ValueError, match="margin.predict"):
        backtest.mae(frame)


def test_summarise_points_reports_model_market_and_phases():
    frame = _points(
        [{"week": 3, "result": 7.0, "predicted": 4.0, "spread_line": 6.0}] * 2
        + [{"week": 12, "result": -3.0, "predicted": 0.0, "spread_line": -1.0}] * 2
    )
    summary = backtest.summarise_points(frame)
    assert summary["n"] == 4
    assert summary["model"]["mae"] == pytest.approx(3.0)
    assert summary["market"]["mae"] == pytest.approx(1.5)
    assert set(summary["phases"]) == {"wk 2-4", "wk 10-18"}
    assert summary["phases"]["wk 2-4"]["model"]["rmse"] == pytest.approx(3.0)


def test_a_non_numeric_prediction_column_raises():
    """Measured: a Boolean column scored mae=1.333 from its 0/1 cast.

    A Datetime scores against its epoch, and a String of digits passes the
    finiteness check and then dies inside the subtraction with a raw polars
    error. Each turns a units mistake into something that reads like a result.
    """
    for values in ([True, False, True], ["1.0", "2.0", "3.0"]):
        frame = pl.DataFrame({"predicted": values, "result": [1.0, 2.0, 3.0]})
        with pytest.raises(ValueError, match="not a\\s+number"):
            backtest.mae(frame)


def test_an_unsigned_prediction_column_does_not_wrap():
    """Measured before the cast: UInt8 [1,2,3] vs [3,2,1] reported mae=85.33.

    Unsigned subtraction wraps, and an error is a signed quantity. Margins are
    whole numbers, so an unsigned column reaching a points metric is not exotic
    — and the wrapped answer is still a number, in points, off by 64x.
    """
    frame = pl.DataFrame({
        "predicted": pl.Series([1, 2, 3], dtype=pl.UInt8),
        "result": pl.Series([3, 2, 1], dtype=pl.UInt8),
    })
    assert backtest.mae(frame) == pytest.approx(4.0 / 3.0)
    assert backtest.rmse(frame) == pytest.approx((8.0 / 3.0) ** 0.5)


def test_format_points_summary_puts_the_market_under_the_market_label():
    """The whole formatter had no test: swapping the two labels stayed green."""
    frame = _points([
        {"week": 5, "result": 0.0, "predicted": 8.0, "spread_line": 1.0},
        {"week": 5, "result": 0.0, "predicted": 8.0, "spread_line": 1.0},
    ])
    line = backtest.format_points_summary(
        backtest.summarise_points(frame), "label").splitlines()[1]
    assert "model MAE  8.000" in line
    assert "market MAE  1.000" in line
