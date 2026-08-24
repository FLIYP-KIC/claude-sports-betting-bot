"""Layer 1b — QB value, and the seam a starter change comes through."""
import polars as pl
import pytest

from analysis.nfl import qb, state


def _plays(rows: list[dict]) -> pl.DataFrame:
    base = {"season": 2025, "week": 1, "posteam": "KC", "defteam": "BUF",
            "play_type": "pass", "qb_epa": 0.0, "cpoe": 0.0,
            "passer_player_id": "QB1", "epa": 0.0, "success": 1, "down": 1}
    return pl.DataFrame([{**base, **r} for r in rows])


def _value(frame, qb_id, season, week):
    row = frame.filter(
        (pl.col("passer_player_id") == qb_id)
        & (pl.col("season") == season) & (pl.col("week") == week)
    )
    return row["value"][0]


def _league(weeks, qb_epa=0.3):
    """Filler dropbacks from other teams, so the league mean is not one player.

    Load-bearing in every fixture below. With a single quarterback he IS the
    league, every value collapses to 0.0, every adjustment collapses with it,
    and assertions about the adjustment pass no matter what the code does —
    which is exactly how four mutations survived the first version of this file.

    The DEFAULT EPA IS NON-ZERO for the same reason, one level down. With
    filler at exactly 0.0 the denominator was fixed but the numerator stayed
    inert, so dropping `.over("passer_player_id")` from the career sum — which
    makes every quarterback's "career" a running total across all passers, a
    96x corruption on real data — still left every test green.
    """
    return [
        _plays([{"week": w, "qb_epa": qb_epa, "passer_player_id": f"LG{i}",
                 "posteam": f"T{i}", "defteam": "ZZ"}] * 60)
        for w in weeks for i in range(3)
    ]


# ── dropbacks ─────────────────────────────────────────────────────────────

def test_only_dropbacks_count():
    frame = qb.dropbacks(_plays([
        {"play_type": "pass"}, {"play_type": "run"}, {"play_type": "punt"},
    ]))
    assert frame["plays"].sum() == 1


def test_a_play_with_no_passer_is_dropped():
    """A null passer would become its own quarterback."""
    frame = qb.dropbacks(_plays([{"passer_player_id": None}, {}]))
    assert frame["passer_player_id"].to_list() == ["QB1"]


def test_a_non_finite_epa_is_dropped_rather_than_averaged():
    """A NaN propagates into a career average and then into every price,
    looking exactly like a number."""
    frame = qb.dropbacks(_plays([{"qb_epa": float("nan")}, {"qb_epa": 0.5}]))
    assert frame["plays"].sum() == 1
    assert frame["epa_sum"][0] == pytest.approx(0.5)


def test_cpoe_is_counted_separately_because_it_is_often_null():
    """Measured: cpoe is null on 31.5% of dropbacks, qb_epa on 0.0%.

    Counting them together would silently divide a partial sum by a full
    count and understate every quarterback.
    """
    frame = qb.dropbacks(_plays([{"cpoe": None}, {"cpoe": 4.0}]))
    assert frame["plays"][0] == 2
    assert frame["cpoe_plays"][0] == 1
    assert frame["cpoe_sum"][0] == pytest.approx(4.0)


# ── point-in-time value ───────────────────────────────────────────────────

def test_a_value_never_contains_the_week_it_is_attached_to():
    """The whole point-in-time guarantee, stated as an assertion.

    A second quarterback is load-bearing, not decoration: values are relative
    to the league mean, so a fixture with ONE passer makes him exactly average
    by definition and the assertion below can never fail.
    """
    other = [
        _plays([{"week": w, "qb_epa": 0.0, "passer_player_id": "QB2",
                 "posteam": "BUF", "defteam": "KC"}] * 50)
        for w in (1, 2)
    ]
    frame = qb.dropbacks(pl.concat([
        _plays([{"week": 1, "qb_epa": 5.0}] * 50),
        _plays([{"week": 2, "qb_epa": 0.0}] * 50),
    ] + other))
    values = qb.qb_values(frame)
    # Week 1 is the QB's first appearance, so his week-1 value knows nothing.
    assert _value(values, "QB1", 2025, 1) == pytest.approx(0.0)
    assert _value(values, "QB1", 2025, 2) > 0.0


def test_a_later_week_cannot_change_an_earlier_value():
    early = qb.dropbacks(pl.concat([_plays([{"week": w, "qb_epa": 0.3}] * 30)
                                    for w in (1, 2, 3)]))
    later = qb.dropbacks(pl.concat([_plays([{"week": w, "qb_epa": 0.3}] * 30)
                                    for w in (1, 2, 3)]
                                   + [_plays([{"week": 4, "qb_epa": -9.0}] * 30)]))
    a = qb.qb_values(early).filter(pl.col("week") <= 3)
    b = qb.qb_values(later).filter(pl.col("week") <= 3)
    assert a.equals(b)


def test_a_small_sample_is_shrunk_toward_the_league():
    """Two dropbacks must not rate like two hundred."""
    def value_after(n):
        frame = qb.dropbacks(pl.concat([
            _plays([{"week": 1, "qb_epa": 1.0}] * n),
            _plays([{"week": 2}]),
            # a second QB so the league mean is not just this player
            _plays([{"week": 1, "qb_epa": 0.0, "passer_player_id": "QB2",
                     "posteam": "BUF", "defteam": "KC"}] * 400),
        ]))
        return _value(qb.qb_values(frame), "QB1", 2025, 2)
    assert value_after(200) > 5 * value_after(2)


def test_shrinkage_must_be_positive():
    with pytest.raises(ValueError, match="shrinkage"):
        qb.QbParams(shrinkage=0.0)


def test_the_scale_must_be_a_real_positive_number():
    with pytest.raises(ValueError, match="scale"):
        qb.QbParams(scale=0.0)
    with pytest.raises(ValueError, match="scale"):
        qb.QbParams(scale=99.0)


def test_the_shipped_defaults_are_what_the_fit_selected():
    """Membership in a grid is not enough, and neither is a docstring.

    `analysis/nfl/fit.py` records what its search chose so a default cannot
    drift unwitnessed; this class claimed that discipline without it, and
    mix_window 8 -> 40 and scale 0.5 -> 2.0 each left the whole suite green
    while changing the real answer.
    """
    shipped = qb.QbParams()
    assert shipped.shrinkage == qb.FITTED["shrinkage"]
    assert shipped.mix_window == qb.FITTED["mix_window"]
    assert shipped.scale == qb.FITTED["scale"]


def test_every_shipped_default_lies_inside_the_grid_that_was_searched():
    shipped = qb.QbParams()
    assert shipped.shrinkage in qb.SHRINKAGE_GRID
    assert shipped.mix_window in qb.MIX_WINDOW_GRID
    assert shipped.scale in qb.SCALE_GRID


def test_a_career_average_belongs_to_ITS_OWN_quarterback():
    """Pinned to a hand-computed number, because every other value assertion
    here is directional and a 96x corruption slipped through them all.

    ZZZ throws 100 dropbacks at +1.0 EPA; AAA throws 100 at +0.5. Through
    week 1 the league has thrown 200 for 150.0, so the week-2 league mean is
    0.75. ZZZ's week-2 value is (100 + 800*0.75)/(100 + 800) - 0.75.

    ZZZ deliberately does not sort first: a cumulative sum that forgot to
    partition by passer would hand him AAA's dropbacks too.
    """
    plays = pl.concat([
        _plays([{"week": w, "passer_player_id": "ZZZ", "qb_epa": 1.0}] * 100)
        for w in (1, 2)
    ] + [
        _plays([{"week": w, "passer_player_id": "AAA", "qb_epa": 0.5,
                 "posteam": "BUF", "defteam": "KC"}] * 100)
        for w in (1, 2)
    ])
    values = qb.qb_values(qb.dropbacks(plays), qb.QbParams(shrinkage=800.0))
    expected = (100.0 + 800 * 0.75) / (100 + 800) - 0.75
    assert _value(values, "ZZZ", 2025, 2) == pytest.approx(expected, abs=1e-12)


def test_the_league_mean_for_a_week_excludes_that_week():
    """The guarantee league_epa's docstring spends nine lines defending, and
    which nothing could see: at a quarterback's debut ps and pn are both 0, so
    (0 + k*mean)/(0+k) - mean is 0.0 for ANY mean, and the debut assertion is
    blind to it by construction.
    """
    plays = pl.concat([
        _plays([{"week": 1, "qb_epa": 0.2}] * 100),
        _plays([{"week": 2, "qb_epa": 9.0}] * 100),
    ])
    league = qb.league_epa(qb.dropbacks(plays))
    week1 = league.filter(pl.col("week") == 1)["league"][0]
    week2 = league.filter(pl.col("week") == 2)["league"][0]
    assert week1 == pytest.approx(0.0), "week 1 has no earlier dropbacks"
    assert week2 == pytest.approx(0.2), "week 2 must not contain week 2"


def test_changing_a_week_does_not_change_its_own_league_mean():
    def mean_at(week2_epa):
        plays = pl.concat([
            _plays([{"week": 1, "qb_epa": 0.2}] * 100),
            _plays([{"week": 2, "qb_epa": week2_epa}] * 100),
        ])
        league = qb.league_epa(qb.dropbacks(plays))
        return league.filter(pl.col("week") == 2)["league"][0]
    assert mean_at(9.0) == pytest.approx(mean_at(-9.0))


# ── who is projected to start ─────────────────────────────────────────────

def test_the_lead_passer_is_the_one_with_the_most_dropbacks():
    frame = qb.lead_passers(pl.concat([
        _plays([{"passer_player_id": "QB1"}] * 30),
        _plays([{"passer_player_id": "QB2"}] * 5),
    ]))
    assert frame["passer_player_id"].to_list() == ["QB1"]


def test_a_tie_is_broken_deterministically_not_by_row_order():
    """Otherwise the whole downstream rating depends on frame ordering.

    Pinned to WHICH passer wins, not merely that both orderings agree — two
    orderings can agree by luck of the grouping implementation, and did.
    """
    rows = pl.concat([_plays([{"passer_player_id": "QB2"}] * 10),
                      _plays([{"passer_player_id": "QB1"}] * 10)])
    assert qb.lead_passers(rows)["passer_player_id"].to_list() == ["QB1"]
    assert qb.lead_passers(rows.reverse())["passer_player_id"].to_list() == ["QB1"]


def test_the_projection_is_the_PREVIOUS_game_not_this_one():
    """Using the QB who actually started is the schedules.home_qb_name leak.

    Measured: 'whoever led the last game' is right 89.2% of the time, and the
    10.8% it misses is exactly the population Tier B depth charts exist for.

    The fixture DISCRIMINATES rather than merely exercising the code: a good
    quarterback plays through week 6, a bad one takes week 7, and the good one
    returns in week 8. Pricing week 8 correctly projects BAD — last game's
    starter — which is worse than the trailing mix and must come out negative.
    A leaking projection would see GOOD, who actually took week 8's snaps, and
    land at or above zero.
    """
    plays = pl.concat(
        [_plays([{"week": w, "passer_player_id": "GOOD", "qb_epa": 0.6}] * 60)
         for w in (1, 2, 3, 4, 5, 6)]
        + [_plays([{"week": 7, "passer_player_id": "BAD", "qb_epa": -0.6}] * 60)]
        + [_plays([{"week": 8, "passer_player_id": "GOOD", "qb_epa": 0.6}] * 60)]
        + _league(range(1, 9))
    )
    week8 = qb.team_adjustment(plays).filter(
        (pl.col("week") == 8) & (pl.col("team") == "KC"))
    assert week8["qb_adjustment"][0] < -0.01, (
        "week 8 was priced off the quarterback who actually played it, not "
        "off last game's starter"
    )


# ── the adjustment ────────────────────────────────────────────────────────

def test_an_unchanged_starter_barely_moves_the_rating():
    """The adjustment is a DIFFERENCE. Adding a QB's value outright would
    double-count the passing already inside the team rating.

    The quarterback here is deliberately FAR from league average, so a
    level-instead-of-difference bug has something large to expose. With a
    league-average passer the level is ~0 and this cannot fail.
    """
    plays = pl.concat([_plays([{"week": w, "qb_epa": 0.6}] * 60)
                       for w in range(1, 9)] + _league(range(1, 9)))
    values = qb.qb_values(qb.dropbacks(plays))
    kc = values.filter(pl.col("passer_player_id") == "QB1").sort("week")
    assert kc["value"].max() > 0.05, (
        "fixture is degenerate — the quarterback is league-average, so a "
        "level-instead-of-difference bug would have nothing to expose"
    )
    adjustment = qb.team_adjustment(plays).filter(pl.col("team") == "KC")
    assert adjustment["qb_adjustment"].abs().max() < 0.05


def test_a_downgrade_at_quarterback_lowers_the_rating():
    """A backup taking over must move the team down, not up."""
    plays = pl.concat(
        [_plays([{"week": w, "passer_player_id": "GOOD", "qb_epa": 0.6}] * 60)
         for w in range(1, 7)]
        + [_plays([{"week": w, "passer_player_id": "BAD", "qb_epa": -0.6}] * 60)
           for w in (7, 8)]
        + _league(range(1, 9))
    )
    adjustment = qb.team_adjustment(plays)
    # Week 8 is projected off week 7's lead passer, who is BAD — and KC plays
    # week 8, so the row exists.
    week8 = adjustment.filter((pl.col("week") == 8) & (pl.col("team") == "KC"))
    assert week8["qb_adjustment"][0] < -0.01


def test_the_scale_is_what_reaches_the_rating():
    # KC must PLAY week 8 for a week-8 adjustment to exist at all — the
    # adjustment is keyed off games played, and the week after the change is
    # the first one that has anything to scale.
    plays = pl.concat(
        [_plays([{"week": w, "passer_player_id": "GOOD", "qb_epa": 0.6}] * 60)
         for w in range(1, 7)]
        + [_plays([{"week": w, "passer_player_id": "BAD", "qb_epa": -0.6}] * 60)
           for w in (7, 8)]
        + _league(range(1, 9))
    )
    full = qb.team_adjustment(plays, qb.QbParams(scale=1.0))
    half = qb.team_adjustment(plays, qb.QbParams(scale=0.5))
    joined = full.join(half, on=["team", "season", "week"], suffix="_half")
    assert joined["qb_adjustment"].abs().max() > 0.05, (
        "fixture produced no adjustment to scale — the assertion below would "
        "compare 0.0 against 0.0 and pass however scale were handled"
    )
    assert joined["qb_adjustment_half"].to_list() == pytest.approx(
        [v / 2 for v in joined["qb_adjustment"].to_list()]
    )


def test_applying_the_layer_keeps_the_adjustment_visible():
    """P4 will ask how much of an edge came from the QB. A rating that has
    silently absorbed it cannot answer."""
    states = pl.DataFrame([{"season": 2025, "week": 2, "team": "KC", "rating": 0.10}])
    adjustment = pl.DataFrame([{"team": "KC", "season": 2025, "week": 2,
                                "qb_adjustment": -0.03}])
    out = qb.apply_to(states, adjustment)
    assert out["rating"][0] == pytest.approx(0.07)
    assert out["qb_adjustment"][0] == pytest.approx(-0.03)


def test_a_team_with_no_adjustment_is_left_exactly_alone():
    states = pl.DataFrame([{"season": 2025, "week": 2, "team": "KC", "rating": 0.10}])
    empty = pl.DataFrame(schema={"team": pl.String, "season": pl.Int64,
                                 "week": pl.Int64, "qb_adjustment": pl.Float64})
    out = qb.apply_to(states, empty)
    assert out["rating"][0] == pytest.approx(0.10)
    assert out["qb_adjustment"][0] == 0.0


def test_an_empty_frame_produces_no_adjustment_rather_than_raising():
    """Before any game has been played is a real state, not an error."""
    assert qb.team_adjustment(_plays([]).clear()).height == 0
    assert qb.dropbacks(_plays([]).clear()).height == 0


def test_applying_twice_raises_rather_than_discarding_the_adjustment():
    """A stale column would win the fill_null and the real adjustment would
    vanish with no error — on a public seam P4 is going to call."""
    states = pl.DataFrame([{"season": 2025, "week": 2, "team": "KC",
                            "rating": 0.10, "qb_adjustment": 0.0}])
    adjustment = pl.DataFrame([{"team": "KC", "season": 2025, "week": 2,
                                "qb_adjustment": -0.30}])
    with pytest.raises(ValueError, match="already carries"):
        qb.apply_to(states, adjustment)


def test_a_duplicated_adjustment_row_raises_rather_than_fanning_out():
    """Two rows for one team-week would duplicate the states row and hand the
    backtest two ratings for one game."""
    states = pl.DataFrame([{"season": 2025, "week": 2, "team": "KC", "rating": 0.10}])
    doubled = pl.DataFrame([
        {"team": "KC", "season": 2025, "week": 2, "qb_adjustment": -0.30},
        {"team": "KC", "season": 2025, "week": 2, "qb_adjustment": 0.30},
    ])
    with pytest.raises(Exception):
        qb.apply_to(states, doubled)


def test_the_empty_and_populated_paths_share_a_schema():
    """They did not, so concatenating an empty result with a real one raised
    ShapeError — a public function contradicting itself.

    The empty case here is the realistic one: a frame with a schema and rows,
    none of which are dropbacks. A frame with no columns at all is a separate
    branch, covered below.
    """
    empty = qb.qb_values(qb.dropbacks(_plays([{"play_type": "run"}] * 3)))
    full = qb.qb_values(qb.dropbacks(_plays([{"qb_epa": 0.4}] * 20)))
    assert empty.height == 0
    assert empty.columns == full.columns
    assert pl.concat([empty, full]).height == full.height


def test_the_lags_are_taken_in_chronological_order_whatever_order_rows_arrive():
    """The QB mix is built from these lags, and they come off a JOIN — whose
    output order polars documents as unspecified and free to change between
    versions or even between runs.

    Measured on the streaming engine before the sort was added: 42.6% of
    team-weeks got a different adjustment, the largest by 0.1777 — bigger than
    the largest legitimate adjustment in 27 seasons. KC 2023 week 9 went from
    exactly 0.0, Mahomes starting as usual, to a fabricated +0.1777 upgrade.
    """
    rows = pl.DataFrame([
        {"team": "KC", "season": 2025, "week": w,
         "passer_player_id": qbid, "projected_value": 0.0}
        for w, qbid in ((1, "A"), (2, "A"), (3, "B"), (4, "B"))
    ])
    ordered = qb._lagged(rows, window=2)
    # reverse(), not sample() — a random shuffle of four rows can return them
    # in the original order, which is how the first version of this test
    # passed against an unsorted implementation.
    scrambled = qb._lagged(rows.reverse(), window=2)
    assert ordered.equals(scrambled)
    # week 3's most recent predecessor is week 2, whoever shuffled the input.
    week3 = ordered.filter(pl.col("week") == 3)
    assert week3["lag1"][0] == "A"
    assert week3["lag2"][0] == "A"


def test_no_quarterback_has_a_value_before_his_first_dropback():
    """Carrying values forward must not become inventing them backward.

    P6 reads qb_values directly to price a starter change, and a league-average
    value for somebody with no NFL history at all is exactly the flattery the
    abstention contract exists to prevent.
    """
    plays = pl.concat([
        _plays([{"week": w, "passer_player_id": "EARLY", "qb_epa": 0.4}] * 40)
        for w in (1, 2, 3, 4)
    ] + [
        _plays([{"week": 4, "passer_player_id": "LATE", "qb_epa": 0.4,
                 "posteam": "BUF", "defteam": "KC"}] * 40)
    ])
    values = qb.qb_values(qb.dropbacks(plays))
    late = values.filter(pl.col("passer_player_id") == "LATE")
    assert late["week"].min() == 4, (
        "LATE debuted in week 4 and must have no value dated before it"
    )


def test_the_mix_is_the_AVERAGE_of_the_trailing_starters_not_the_best_of_them():
    """A max would let one good game in the window cancel a downgrade.

    Two of the last four starts were a replacement level backup, so the mean
    sits well below the best of them, and the adjustment for projecting that
    backup again must reflect the mean.
    """
    rows = pl.DataFrame([
        {"team": "KC", "season": 2025, "week": 5, "passer_player_id": "X",
         "projected_value": 0.0},
    ])
    lagged = qb._lagged(rows, window=2)
    assert "lag1" in lagged.columns and "lag2" in lagged.columns

    plays = pl.concat(
        [_plays([{"week": w, "passer_player_id": "GOOD", "qb_epa": 0.9}] * 60)
         for w in (1, 2, 3, 4)]
        + [_plays([{"week": w, "passer_player_id": "BAD", "qb_epa": -0.9}] * 60)
           for w in (5, 6, 7)]
        + _league(range(1, 9))
    )
    params = qb.QbParams(mix_window=4)
    week7 = qb.team_adjustment(plays, params).filter(
        (pl.col("week") == 7) & (pl.col("team") == "KC"))

    # Pinned against the arithmetic, not a band. At week 7 the window holds
    # weeks 3,4 (GOOD) and 5,6 (BAD); projecting BAD gives
    #     mean: value(BAD) - (2*value(GOOD) + 2*value(BAD)) / 4
    #     max:  value(BAD) -  value(GOOD)
    # and the max version is twice as negative. A band wide enough to hold one
    # holds the other, which is how this passed against a max.
    values = qb.qb_values(qb.dropbacks(plays), params)
    good = _value(values, "GOOD", 2025, 7)
    bad = _value(values, "BAD", 2025, 7)
    expected_mean = (bad - (2 * good + 2 * bad) / 4) * params.scale
    expected_max = (bad - good) * params.scale
    assert week7["qb_adjustment"][0] == pytest.approx(expected_mean, abs=1e-9)
    assert expected_max < expected_mean - 0.01, "fixture cannot tell mean from max"


# ── the CPOE term ─────────────────────────────────────────────────────────

def test_cpoe_is_shrunk_toward_the_LEAGUE_rate_not_toward_zero():
    """League mean CPOE is +0.1218, so shrinking to 0 pulled every
    quarterback below average rather than toward it."""
    plays = pl.concat([
        _plays([{"week": w, "qb_epa": 0.0, "cpoe": 5.0}] * 60) for w in (1, 2, 3)
    ] + [
        _plays([{"week": w, "qb_epa": 0.0, "cpoe": 5.0, "passer_player_id": "LG",
                 "posteam": "BUF", "defteam": "KC"}] * 60) for w in (1, 2, 3)
    ])
    values = qb.qb_values(qb.dropbacks(plays), qb.QbParams(cpoe_weight=1.0))
    # Everyone completes at exactly the league rate, so nobody is above or
    # below it. Shrinking toward 0 would make them all look above average.
    assert _value(values, "QB1", 2025, 3) == pytest.approx(0.0, abs=1e-9)


def test_a_quarterback_with_no_cpoe_data_falls_back_to_pure_epa():
    """CPOE does not exist in pbp before 2006 — measured coverage 0.000 for
    1999-2005 — and 35 of the 232 QBs with 300+ career dropbacks have none.

    Blending a 0.0 in for them would read as 'exactly league average' and
    dilute the EPA signal we do have.
    """
    no_cpoe = [
        _plays([{"week": w, "qb_epa": 0.6, "cpoe": None}] * 60)
        .with_columns(pl.col("cpoe").cast(pl.Float64))
        for w in (1, 2, 3)
    ]
    plays = pl.concat(no_cpoe + _league(range(1, 4)))
    without_cpoe = qb.qb_values(qb.dropbacks(plays), qb.QbParams(cpoe_weight=0.0))
    with_cpoe = qb.qb_values(qb.dropbacks(plays), qb.QbParams(cpoe_weight=0.9))
    a = _value(without_cpoe, "QB1", 2025, 3)
    b = _value(with_cpoe, "QB1", 2025, 3)
    assert a == pytest.approx(b), (
        "a quarterback with no CPOE evidence must be valued on EPA alone, not "
        "dragged toward league average by a fabricated zero"
    )
    assert abs(a) > 0.01, "fixture is degenerate — QB1 is league-average on EPA"


def test_the_two_signals_are_on_comparable_footing():
    """Otherwise cpoe_weight is a scale knob, not a blend — which is exactly
    what made the first measurement of it meaningless.

    Measured across real QBs: sd(career qb_epa) 0.1176, sd(career CPOE)
    3.8725, so the conversion is 0.03037 and not the bare 1/100 that shipped.
    """
    assert qb.CPOE_TO_EPA == pytest.approx(0.03037)
    assert qb.CPOE_TO_EPA > 3 * 0.01, "a bare /100 leaves CPOE ~3x too small"


def test_the_cpoe_weight_is_bounded():
    with pytest.raises(ValueError, match="cpoe_weight"):
        qb.QbParams(cpoe_weight=1.5)
    with pytest.raises(ValueError, match="cpoe_weight"):
        qb.QbParams(cpoe_weight=-0.1)


def test_the_fitted_cpoe_weight_is_zero_and_the_axis_was_searched():
    """0.0 is the TUNING window's answer, not an omission. The held-out window
    would prefer 0.5 — taking that would be the in-sample mistake this repo
    has already corrected twice."""
    assert qb.QbParams().cpoe_weight == qb.FITTED["cpoe_weight"] == 0.0
    assert 0.5 in qb.CPOE_WEIGHT_GRID, "the axis must actually have been searched"
    assert len(qb.CPOE_WEIGHT_GRID) >= 3


def test_the_pbp_history_the_fit_used_is_recorded():
    """This layer's score depends on it, and P2c did not write it down.

    2014 gives 0.3651 where 1999 gives 0.3655, a span comparable to the
    layer's whole reported gain. scripts/nfl_margin_fit.py must load from the
    season named here or its numbers describe a different model.
    """
    assert qb.FITTED["pbp_history_from"] == 1999
