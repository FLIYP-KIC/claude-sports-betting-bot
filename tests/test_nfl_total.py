"""The total contraction and the scale that turns it into points.

THE FIXTURE IS LOPSIDED ON BOTH AXES ON PURPOSE. Two traps live here and a
careless fixture hides both:

  1. A team-symmetric fixture — every team with the same offense and defense —
     makes the MARGIN contraction and the TOTAL contraction produce the same
     number, so a test passes with the two wired backwards.
  2. A fixture where offense and defense are equal WITHIN a team hides the
     defensive SIGN, which is the difference between the two contractions and
     the likeliest real bug in this phase.

So every rating table below gives one team a high offense and a weak defense,
and its opponent the reverse. Expected values are derived by hand in each
docstring rather than read off a run.
"""
import polars as pl
import pytest

from analysis.nfl import backtest, ratings, total


def _schedules(rows: list[dict]) -> pl.DataFrame:
    base = {
        "game_id": "2016_02_BUF_KC", "season": 2016, "week": 2,
        "game_type": "REG", "home_team": "KC", "away_team": "BUF",
        "result": 3.0, "spread_line": 1.5,
        "home_score": 24.0, "away_score": 21.0, "total_line": 44.5,
    }
    return pl.DataFrame([{**base, **r} for r in rows])


def _splits(rows: list[dict]) -> pl.DataFrame:
    """A rating table carrying the four splits plus the collapsed rating."""
    frame = pl.DataFrame(rows)
    return frame.with_columns(
        (ratings.PASS_WEIGHT * (pl.col("pass_off") + pl.col("pass_def"))
         + ratings.RUSH_WEIGHT * (pl.col("rush_off") + pl.col("rush_def")))
        .alias("rating")
    )


# KC: strong passing offense, weak pass defense. BUF: the mirror image.
# Lopsided on both axes, so margin and total cannot coincide by accident.
_LOPSIDED = _splits([
    {"team": "KC", "pass_off": 0.40, "rush_off": 0.20,
     "pass_def": -0.30, "rush_def": -0.10},
    {"team": "BUF", "pass_off": -0.20, "rush_off": 0.00,
     "pass_def": 0.10, "rush_def": 0.30},
])


def _rater(table: pl.DataFrame):
    return lambda season, week: table


def test_total_edge_subtracts_defense_where_the_rating_adds_it():
    """THE SIGN TEST, hand-derived from _LOPSIDED.

    total_edge = W_pass * ((KC_pass_off + BUF_pass_off)
                           - (KC_pass_def + BUF_pass_def))
               + W_rush * ((KC_rush_off + BUF_rush_off)
                           - (KC_rush_def + BUF_rush_def))
              = 0.75 * ((0.40 + -0.20) - (-0.30 + 0.10))
              + 0.25 * ((0.20 +  0.00) - (-0.10 + 0.30))
              = 0.75 * (0.20 - (-0.20)) + 0.25 * (0.20 - 0.20)
              = 0.75 * 0.40 + 0.25 * 0.00
              = 0.30

    The MARGIN edge on the same table is KC_rating - BUF_rating
      KC_rating  = 0.75*(0.40 + -0.30) + 0.25*(0.20 + -0.10) =  0.10
      BUF_rating = 0.75*(-0.20 + 0.10) + 0.25*(0.00 +  0.30) =  0.00
      edge       =  0.10

    0.30 != 0.10, which is the whole point: on this fixture the two
    contractions disagree, so a swapped wiring fails loudly. Flip the sign on
    defense in `total_edges` and the answer becomes 0.75*(0.20 + -0.20) +
    0.25*(0.20 + 0.20) = 0.10 — indistinguishable from the margin edge, which
    is exactly the confusion a team-symmetric fixture would have permitted.
    """
    games = backtest.evaluation_games(_schedules([{}]), seasons=(2016, 2016))
    priced = backtest.total_edges(games, _rater(_LOPSIDED))
    assert priced["total_edge"][0] == pytest.approx(0.30)

    margin_priced = backtest.rating_edges(games, _rater(_LOPSIDED))
    assert margin_priced["edge"][0] == pytest.approx(0.10)
    assert priced["total_edge"][0] != pytest.approx(margin_priced["edge"][0])


def test_total_edge_is_symmetric_in_the_two_teams():
    """Swapping home and away must not move a TOTAL, though it flips a margin.

    Both teams' offenses are added and both defenses subtracted, so the
    contraction is symmetric by construction. The margin edge on the same swap
    negates. Asserting both together is what distinguishes "symmetric" from
    "constant" — a contraction returning the same number for every input would
    also pass the first assertion alone.
    """
    home_first = backtest.total_edges(
        backtest.evaluation_games(_schedules([{}]), seasons=(2016, 2016)),
        _rater(_LOPSIDED),
    )
    swapped = backtest.total_edges(
        backtest.evaluation_games(
            _schedules([{"home_team": "BUF", "away_team": "KC"}]),
            seasons=(2016, 2016),
        ),
        _rater(_LOPSIDED),
    )
    assert swapped["total_edge"][0] == pytest.approx(home_first["total_edge"][0])

    margin_swapped = backtest.rating_edges(
        backtest.evaluation_games(
            _schedules([{"home_team": "BUF", "away_team": "KC"}]),
            seasons=(2016, 2016),
        ),
        _rater(_LOPSIDED),
    )
    assert margin_swapped["edge"][0] == pytest.approx(-0.10)


def test_total_edges_raises_when_the_table_has_no_splits():
    """A rating table carrying only `rating` cannot form the contraction.

    Defaulting the missing splits to zero would price every game off a rating
    of nothing while still returning a frame of plausible numbers.
    """
    rating_only = pl.DataFrame({"team": ["KC", "BUF"], "rating": [0.1, 0.0]})
    with pytest.raises(ValueError, match="has no"):
        backtest.total_edges(
            backtest.evaluation_games(_schedules([{}]), seasons=(2016, 2016)),
            _rater(rating_only),
        )


def test_total_games_carries_the_realised_total_and_the_line():
    """24 + 21 = 45, and the market line rides along for the benchmark."""
    games = backtest.total_games(_schedules([{}]), seasons=(2016, 2016))
    assert games["total"][0] == pytest.approx(45.0)
    assert games["total_line"][0] == pytest.approx(44.5)


def test_total_games_raises_when_the_score_columns_are_absent():
    """Without them the realised total cannot be formed at all."""
    thin = _schedules([{}]).drop("home_score")
    with pytest.raises(ValueError, match="missing"):
        backtest.total_games(thin, seasons=(2016, 2016))


def test_total_games_raises_on_a_duplicated_game_id():
    """A duplicate turns one game into two and inflates the benchmark."""
    duped = _schedules([{"game_id": "dup"}, {"game_id": "dup", "week": 3}])
    with pytest.raises(ValueError, match="games into"):
        backtest.total_games(duped, seasons=(2016, 2016))


def _tuning(edges: list[float], totals: list[float], season: int = 2016):
    return pl.DataFrame({
        "season": [season] * len(edges),
        "total_edge": edges,
        "total": totals,
    })


def test_fit_scale_recovers_a_dictated_line():
    """DICTATED: total = 40 + 20 * total_edge, exactly.

    Edges 0.0, 0.5, 1.0 give totals 40, 50, 60. A least-squares line through
    three collinear points is that line, so both coefficients are pinned and a
    slope/intercept swap fails rather than landing somewhere plausible.
    """
    params = total.fit_scale(_tuning([0.0, 0.5, 1.0], [40.0, 50.0, 60.0]))
    assert params.points_per_rating == pytest.approx(20.0)
    assert params.base == pytest.approx(40.0)


def test_fit_scale_refuses_a_holdout_row():
    """The structural guard, not an advisory one — one holdout season is enough."""
    frame = _tuning([0.0, 1.0], [40.0, 60.0], season=2023)
    with pytest.raises(ValueError, match="held-out season"):
        total.fit_scale(frame)


def test_fit_scale_refuses_a_backwards_holdout_window_before_the_membership_test():
    """A backwards window matches nothing, so the leak check would pass vacuously.

    Handed pure holdout data AND a reversed window, the fit must still raise —
    and it must raise about the window, because that is the failure that hid
    the other one in `margin.fit_scale`'s recorded measurement.
    """
    frame = _tuning([0.0, 1.0], [40.0, 60.0], season=2023)
    with pytest.raises(ValueError, match="runs backwards"):
        total.fit_scale(frame, holdout=(2025, 2021))


def test_fit_scale_excludes_the_empty_stadium_season():
    """2020 is dropped, and dropping it changes the answer here.

    Two 2016 games sit on total = 40 + 20*edge. A 2020 game is placed far off
    that line, at edge 0.5 and total 100. With 2020 excluded the fit is the
    dictated line; including it would drag the slope well away from 20, so this
    fixture cannot pass whether or not the exclusion fires.
    """
    frame = pl.DataFrame({
        "season": [2016, 2016, 2020],
        "total_edge": [0.0, 1.0, 0.5],
        "total": [40.0, 60.0, 100.0],
    })
    params = total.fit_scale(frame)
    assert params.points_per_rating == pytest.approx(20.0)
    assert params.base == pytest.approx(40.0)


def test_fit_scale_raises_on_a_degenerate_edge():
    """One distinct edge makes the slope undefined, not flat."""
    with pytest.raises(ValueError, match="takes one value"):
        total.fit_scale(_tuning([0.3, 0.3, 0.3], [40.0, 50.0, 60.0]))


def test_fit_scale_raises_on_a_null_season():
    """A null season is neither excluded nor leak-checked — silent either way."""
    frame = pl.DataFrame({
        "season": [2016, None],
        "total_edge": [0.0, 1.0],
        "total": [40.0, 60.0],
    })
    with pytest.raises(ValueError, match="is null in"):
        total.fit_scale(frame)


def test_fit_scale_raises_on_a_missing_column():
    """The message names the column and points at the producer."""
    with pytest.raises(ValueError, match="total_edge"):
        total.fit_scale(pl.DataFrame({"season": [2016, 2016], "total": [40.0, 60.0]}))


def test_predict_adds_a_column_without_touching_the_edge():
    """base + slope*edge, hand-derived: 40 + 20*0.25 = 45."""
    frame = _tuning([0.25], [0.0])
    out = total.predict(frame, total.TotalParams(base=40.0, points_per_rating=20.0))
    assert out["predicted_total"][0] == pytest.approx(45.0)
    assert out["total_edge"][0] == pytest.approx(0.25)


def test_predict_refuses_to_overwrite_an_existing_prediction():
    """Two predictions would both keep reading like the current one."""
    frame = _tuning([0.25], [0.0]).with_columns(
        pl.lit(1.0).alias("predicted_total")
    )
    with pytest.raises(ValueError, match="already a column"):
        total.predict(frame, total.TotalParams(base=40.0, points_per_rating=20.0))
