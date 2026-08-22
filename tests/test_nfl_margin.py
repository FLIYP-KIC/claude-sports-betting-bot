"""The points scale, and the measurement that says home advantage is constant."""
import polars as pl
import pytest

from analysis.nfl import margin


def _priced(rows: list[dict]) -> pl.DataFrame:
    base = {"game_id": "g", "season": 2018, "week": 5,
            "home_team": "KC", "away_team": "BUF",
            "result": 0.0, "spread_line": 0.0, "edge": 0.0}
    return pl.DataFrame([{**base, **r} for r in rows])


def _dictated(hfa: float, slope: float, edges, season: int = 2018,
              per_team_hfa: dict[str, float] | None = None) -> pl.DataFrame:
    """Games whose margin is EXACTLY ``hfa + slope * edge``, by construction.

    Nothing here is left to happen: the answer is dictated and the test asks
    whether the code recovers it.
    """
    per_team_hfa = per_team_hfa or {}
    return _priced([
        {"game_id": f"g{i}", "season": season, "edge": e,
         "result": hfa + slope * e + per_team_hfa.get("KC", 0.0)}
        for i, e in enumerate(edges)
    ])


def test_fit_recovers_a_dictated_slope_and_intercept():
    params = margin.fit_scale(_dictated(3.0, 40.0, [-0.2, -0.05, 0.0, 0.1, 0.3]))
    assert params.hfa == pytest.approx(3.0)
    assert params.points_per_rating == pytest.approx(40.0)


def test_the_intercept_is_the_margin_between_equally_rated_teams():
    """That is what makes the intercept a home-field advantage and not a fudge."""
    params = margin.fit_scale(_dictated(2.5, 50.0, [-0.3, -0.1, 0.1, 0.3]))
    predicted = margin.predict(_priced([{"edge": 0.0}]), params)
    assert predicted["predicted"].to_list() == [pytest.approx(2.5)]


def test_fitting_on_a_holdout_season_raises():
    """The scale may not be fitted on the games it is later reported on."""
    frame = pl.concat([
        _dictated(3.0, 40.0, [-0.2, 0.0, 0.2], season=2018),
        _dictated(3.0, 40.0, [-0.1, 0.1], season=2023),
    ])
    with pytest.raises(ValueError, match="held-out season"):
        margin.fit_scale(frame)


def test_the_empty_stadium_season_is_excluded_from_the_fit():
    """DICTATED, not hoped for: 2020 is given a different intercept on purpose.

    Both seasons carry the same slope, so only the constant can move. If 2020
    were pooled in, the fitted hfa would land between 2.0 and 12.0; excluded,
    it must be exactly 2.0.
    """
    frame = pl.concat([
        _dictated(2.0, 40.0, [-0.2, -0.1, 0.1, 0.2], season=2018),
        _dictated(12.0, 40.0, [-0.2, -0.1, 0.1, 0.2], season=2020),
    ])
    assert margin.fit_scale(frame).hfa == pytest.approx(2.0)
    assert margin.fit_scale(frame, exclude_seasons=()).hfa == pytest.approx(7.0)


def test_a_constant_edge_raises_rather_than_dividing_by_zero():
    """A degenerate rating must lose the fit, not silently win a price.

    THE EXACT-ZERO TEST DOES NOT FIRE HERE, which is why the guard reads
    `n_unique` instead. Measured 2026-08-21: polars sums Float64 pairwise, so
    the mean of three stored 0.1s is 0.10000000000000002, every deviation is
    -1.39e-17 rather than 0.0, and the sum of their squares is 5.78e-34. The
    assertion below pins that artifact so the guard cannot be "simplified"
    back into one that passes on the very input it names.
    """
    frame = _dictated(3.0, 40.0, [0.1, 0.1, 0.1])
    deviations = frame["edge"] - frame["edge"].mean()
    assert float((deviations ** 2).sum()) != 0.0, (
        "polars now sums this exactly; the test no longer pins the artifact "
        "it describes, so re-derive the guard rather than trusting it"
    )
    with pytest.raises(ValueError, match="one value"):
        margin.fit_scale(frame)


def test_predict_adds_points_without_touching_the_edge():
    frame = _priced([{"edge": 0.1}, {"edge": -0.2}])
    out = margin.predict(frame, margin.MarginParams(hfa=2.0, points_per_rating=50.0))
    assert out["predicted"].to_list() == [pytest.approx(7.0), pytest.approx(-8.0)]
    assert out["edge"].to_list() == frame["edge"].to_list()


def test_predict_refuses_to_overwrite_an_existing_prediction_column():
    """Two predictions in one frame both read like the current one."""
    frame = _priced([{"edge": 0.1}]).with_columns(pl.lit(99.0).alias("predicted"))
    with pytest.raises(ValueError, match="already a column"):
        margin.predict(frame, margin.MarginParams(hfa=2.0, points_per_rating=50.0))
