"""The points scale, and the measurement that says home advantage is constant."""
import polars as pl
import pytest

from analysis.nfl import fit, margin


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


_RING = ("KC", "BUF", "DEN", "LV", "SEA", "LAC")

# The map `_round_robin` builds its margins from. Handed to hfa_components
# directly rather than refitted, so the residual is EXACTLY the dictated home
# edge and each test isolates the decomposition from the fit. One test below
# deliberately goes through fit_scale instead, to keep the two connected.
_MAP = margin.MarginParams(hfa=2.0, points_per_rating=50.0)


def _round_robin(strength: dict[str, float], home_edge: dict[str, float],
                 noise: dict[tuple[str, str], float] | None = None,
                 hidden: dict[str, float] | None = None,
                 season: int = 2018) -> pl.DataFrame:
    """Every team home and away against every other, margins DICTATED exactly.

        margin = _MAP.hfa + _MAP.points_per_rating * edge
                 + hidden[home] - hidden[away] + home_edge[home] + noise

    with ``edge = (strength[home] - strength[away]) / _MAP.points_per_rating``,
    so the residual against `_MAP` is exactly the hidden strength difference
    plus the home edge plus the noise. Nothing is left to emerge.

    ``hidden`` is STRENGTH THE RATING CANNOT SEE — it enters the margin but not
    the edge, so the fitted map cannot remove it and it survives into the
    residual as a per-team term. That is the realistic case, and it is the only
    one in which the home-minus-away step does any work: when the edge captures
    strength perfectly the residual is already clean, and a raw home mean would
    pass a test that this fixture must fail.
    """
    noise, hidden = noise or {}, hidden or {}
    rows = []
    for home in _RING:
        for away in _RING:
            if home == away:
                continue
            edge = (strength[home] - strength[away]) / _MAP.points_per_rating
            rows.append({
                "game_id": f"{season}_{home}_{away}", "season": season, "week": 5,
                "home_team": home, "away_team": away, "edge": edge,
                "spread_line": 0.0,
                "result": (_MAP.hfa + _MAP.points_per_rating * edge
                           + hidden.get(home, 0.0) - hidden.get(away, 0.0)
                           + home_edge[home] + noise.get((home, away), 0.0)),
            })
    return pl.DataFrame(rows)


def test_a_dictated_per_team_advantage_is_recovered_exactly():
    """No noise, so `sampling` must be 0 and `implied_true` the dictated variance.

    EXACTLY, not approximately, because this one test pins BOTH corrections the
    naive decomposition is missing. Without the finite-league factor the six
    teams return 0.8 * 6.0 = 4.8 for KC and 9.6 for the variance; without the
    home-only noise estimate `sampling` comes back 5.625 instead of 0 and the
    answer 9.375 instead of 15.0. At the real N=32 those errors are quieter —
    6.3% and a fraction of the away-side spread — and would simply have made
    every number this phase reports a little too small.
    """
    edges = {"KC": 6.0, "BUF": -6.0, "DEN": 3.0,
             "LV": -3.0, "SEA": 0.0, "LAC": 0.0}
    out = margin.hfa_components(
        _round_robin({t: 0.0 for t in _RING}, edges), _MAP)
    assert out["sampling"] == pytest.approx(0.0, abs=1e-9)
    assert out["observed"] == pytest.approx(15.0)
    assert out["implied_true"] == pytest.approx(15.0)
    recovered = dict(zip(out["per_team"]["team"], out["per_team"]["hfa"]))
    assert recovered["KC"] == pytest.approx(6.0)
    assert recovered["BUF"] == pytest.approx(-6.0)


def test_team_strength_does_not_masquerade_as_home_advantage():
    """The defect this decomposition exists to avoid, asserted where it bites.

    DEN is 14 points better than LV in a way the RATING CANNOT SEE, and neither
    has any home advantage. The strength therefore survives the fitted map and
    lands in the residual, where a per-team mean reports it as a 33.6-point
    spread of "home advantage" and home-minus-away must report zero.

    Putting the strength somewhere the edge captures it would make this test
    decorative: the fit would remove it, the residual would be zero, and a raw
    home mean would pass too. Measured — that is exactly what the first version
    of this test did.

    It is also the one test that goes through `fit_scale`, so a sign or scale
    disagreement between the fit and the decomposition cannot hide behind
    dictated parameters everywhere. `strength` and `hidden` are put on
    different teams with zero covariance so the fit still recovers `_MAP`
    exactly.
    """
    strength = {"KC": 10.0, "BUF": -10.0, "DEN": 0.0,
                "LV": 0.0, "SEA": 0.0, "LAC": 0.0}
    hidden = {"KC": 0.0, "BUF": 0.0, "DEN": 14.0,
              "LV": -14.0, "SEA": 0.0, "LAC": 0.0}
    frame = _round_robin(strength, {t: 0.0 for t in _RING}, hidden=hidden)
    fitted = margin.fit_scale(frame)
    assert fitted.points_per_rating == pytest.approx(_MAP.points_per_rating)
    assert fitted.hfa == pytest.approx(_MAP.hfa)

    residual = frame.with_columns(
        (pl.col("result")
         - (fitted.hfa + fitted.points_per_rating * pl.col("edge"))).alias("r"))
    naive = (residual.filter(pl.col("home_team") == "DEN")["r"].mean()
             - residual.filter(pl.col("home_team") == "LV")["r"].mean())
    assert naive > 30.0, "the naive statistic must be badly wrong, or the test is vacuous"

    out = margin.hfa_components(frame, fitted)
    assert out["observed"] == pytest.approx(0.0, abs=1e-9)
    # `sampling` is POSITIVE here and that is correct, not a leak: DEN's home
    # residuals differ across opponents because the rating cannot see their
    # strength either, and from this model's point of view that variation is
    # unpredictable — which is what game noise means. It inflates the term
    # that gets SUBTRACTED, so the bias runs toward "no signal". That is the
    # safe direction, and it is why the negative answer on real data is a
    # conservative reading rather than an overstated one.
    assert out["sampling"] > 0.0
    assert out["implied_true"] < 0.0


def test_identical_teams_return_a_negative_implied_variance():
    """Noise that no team gets more of than another — dictated, not sampled.

    The residual depends only on how far the visitor sits around the ring, so
    every team hosts the same multiset of shocks and visits the same one. Their
    means are therefore identical, `observed` is exactly 0, and `implied_true`
    is exactly minus the sampling variance. That is what the real data's
    negative answer means: the teams differ by LESS than chance alone would
    make them differ.

    Asserting this on random noise instead would be asserting that a single
    draw happened to land below zero — measured at N=32, single-seed
    `implied_true` ranges over +/-8 points of variance, so that test would pass
    or fail on the seed.

    A NOTE ON A NUMBER THIS DOCSTRING USED TO CARRY. It said that range sat
    "around a mean of -0.7" and called it noise. It was not noise. It was a
    systematic bias in `sampling`, worth exactly -(2/N) of it, and correcting
    that is what moved the expected value below from 625.0 to 1250/3. A
    measurement taken with a broken instrument reads like a measurement.
    """
    ladder = (-40.0, -20.0, 0.0, 20.0, 40.0)
    circulant = {
        (home, away): ladder[(j - i) % len(_RING) - 1]
        for i, home in enumerate(_RING)
        for j, away in enumerate(_RING) if home != away
    }
    out = margin.hfa_components(
        _round_robin({t: 0.0 for t in _RING}, {t: 0.0 for t in _RING},
                     noise=circulant), _MAP)
    assert out["observed"] == pytest.approx(0.0, abs=1e-9)
    # var(ladder, ddof=1) = 1000. mean per-team sampling is 1000*(1/5+1/5) =
    # 400; var of their mean is 1000*30*(2/5)**2/36 = 133.33; the difference
    # over 0.8**2 is 1250/3.
    assert out["sampling"] == pytest.approx(1250 / 3)
    assert out["implied_true"] == pytest.approx(-1250 / 3)


def test_a_team_seen_on_only_one_side_raises():
    frame = _round_robin({t: 0.0 for t in _RING}, {t: 0.0 for t in _RING})
    only_home = frame.filter(
        (pl.col("home_team") != "LAC") | (pl.col("away_team") == "SEA")
    ).filter(pl.col("away_team") != "LAC")
    with pytest.raises(ValueError, match="only one side"):
        margin.hfa_components(only_home, _MAP)


def test_the_empty_stadium_season_is_excluded_from_the_components():
    """2020 is given a huge dictated per-team advantage that must not appear."""
    frame = pl.concat([
        _round_robin({t: 0.0 for t in _RING}, {t: 0.0 for t in _RING},
                     season=2018),
        _round_robin({t: 0.0 for t in _RING},
                     {t: 30.0 if t == "KC" else -6.0 for t in _RING},
                     season=2020),
    ])
    assert margin.hfa_components(frame, _MAP)["observed"] == pytest.approx(
        0.0, abs=1e-9)
    assert margin.hfa_components(frame, _MAP, exclude_seasons=())[
        "observed"] > 1.0


def test_the_shipped_scale_is_what_the_fit_chose():
    """A default that drifts from the recorded fit is a silent model change."""
    shipped = margin.MarginParams()
    assert shipped.hfa == margin.FITTED["hfa"]
    assert shipped.points_per_rating == margin.FITTED["points_per_rating"]


def test_the_measured_home_advantage_is_not_dynamic():
    """The phase's finding, pinned so a future session does not re-litigate it.

    Negative on BOTH windows, and the tuning one is what the decision was made
    on — the holdout merely agreed afterwards.
    """
    assert margin.FITTED["tune_hfa_implied_true"] < 0.0
    assert margin.FITTED["holdout_hfa_implied_true"] < 0.0


def test_a_backwards_holdout_window_raises_rather_than_matching_nothing():
    """The guard must not be switchable off by transposing two arguments.

    Measured before the fix: 2023-2025 games under holdout=(2025, 2021) fitted
    on pure holdout data and returned coefficients. `is_between(2025, 2021)`
    matches nothing, so the leak check passed vacuously while still reading
    like a leak check. `fit.assert_disjoint` rejects backwards windows first
    for the same reason.
    """
    frame = _dictated(3.0, 40.0, [-0.2, 0.0, 0.2], season=2023)
    with pytest.raises(ValueError, match="runs backwards"):
        margin.fit_scale(frame, holdout=(2025, 2021))


def test_a_null_season_raises_rather_than_being_silently_dropped():
    """`is_between` and `is_in` are both null on a null, and filter drops those.

    So the row is checked for a leak by neither guard and counted by neither
    fit. Measured before the fix: three games in, one with season=None carrying
    a wild result, and the fit came back exactly as if it were not there.
    """
    frame = pl.concat([
        _dictated(3.0, 40.0, [-0.2, 0.2], season=2018),
        _dictated(3.0, 40.0, [5.0], season=2018).with_columns(
            pl.lit(None, dtype=pl.Int64).alias("season")),
    ])
    with pytest.raises(ValueError, match="`season` is null"):
        margin.fit_scale(frame)


def test_the_holdout_window_matches_the_parameter_search():
    """`margin.HOLDOUT_SEASONS` is a hand-copy of `fit.HOLDOUT_SEASONS`.

    Nothing pinned them together, so drifting margin's copy to (2022, 2025)
    left all 1174 tests green — and `fit_scale` would then have stopped
    guarding 2021 while still reading like it guarded everything. The phase
    applied exactly this discipline to MarginParams against FITTED and not to
    the higher-stakes constant.
    """
    assert margin.HOLDOUT_SEASONS == fit.HOLDOUT_SEASONS


def test_a_dictated_league_constant_is_recovered_alongside_the_spread():
    """Every other fixture here has a league constant of zero.

    So both league-dependent terms were unprotected: dropping the `/2` from
    `league`, or the `teams/(teams - 1)` factor from the per-team expression,
    left the suite green. `league` is a REPORTED output — the driver prints it
    — and on real data the residual's mean is near zero by construction, so a
    factor-of-two error would have been invisible in the report as well.
    """
    edges = {"KC": 10.0, "BUF": -2.0, "DEN": 7.0,
             "LV": 1.0, "SEA": 4.0, "LAC": 4.0}          # mean exactly 4.0
    out = margin.hfa_components(
        _round_robin({t: 0.0 for t in _RING}, edges), _MAP)
    assert out["league"] == pytest.approx(4.0)
    assert out["observed"] == pytest.approx(15.0)
    assert out["implied_true"] == pytest.approx(15.0)
    recovered = dict(zip(out["per_team"]["team"], out["per_team"]["hfa"]))
    assert recovered["KC"] == pytest.approx(10.0)
    assert recovered["BUF"] == pytest.approx(-2.0)


def test_degenerate_margin_params_are_refused():
    """Both validation branches carried a rationale and no coverage."""
    with pytest.raises(ValueError, match="switched off"):
        margin.MarginParams(hfa=2.0, points_per_rating=0.0)
    with pytest.raises(ValueError, match="must be finite"):
        margin.MarginParams(hfa=float("nan"), points_per_rating=50.0)
    with pytest.raises(ValueError, match="must be finite"):
        margin.MarginParams(hfa=2.0, points_per_rating=float("inf"))
    # negative is DELIBERATELY allowed: an anti-predictive rating is a result
    assert margin.MarginParams(hfa=2.0, points_per_rating=-50.0).points_per_rating < 0


# (home, away, dictated residual). Deliberately LOPSIDED: A hosts four games
# and visits three, B hosts two and visits three, C and D host and visit two.
# Every other fixture in this file is a balanced round robin, which makes
# `nh == na` for every team and hides any term that distinguishes them.
_UNBALANCED = (
    ("A", "B", 10.0), ("A", "C", -10.0), ("A", "D", 4.0), ("A", "B", -4.0),
    ("B", "A", 0.0), ("B", "C", 0.0),
    ("C", "A", 6.0), ("C", "D", -6.0),
    ("D", "A", 2.0), ("D", "B", -2.0),
)


def test_an_unbalanced_schedule_is_decomposed_correctly():
    """The real schedule gives teams 8 or 9 home games. Fixtures gave them all 5.

    Three terms are invisible under a balanced schedule and were each mutated
    away with the whole suite still green: the `(nh - 1)` weights in the pooled
    noise, the `noise/na` half of the per-team sampling variance, and the
    `nh < 2` half of the thin-team guard.

    EVERY EXPECTED VALUE BELOW IS DERIVED BY HAND, so this is a check rather
    than a snapshot of whatever the function currently returns:

        nh = A 4, B 2, C 2, D 2      na = A 3, B 3, C 2, D 2
        mh = 0 for all four          ma = A -8/3, B -4/3, C 5, D 1
        diff = A 8/3, B 4/3, C -5, D -1   ->  mean -1/2, league -1/4
        k = (4-2)/(4-1) = 2/3
        hfa = 1.5 * (diff + 1/3)     ->  A 4.5, B 2.5, C -7, D -1
        observed = mean((hfa - league)^2)
                 = (4.75^2 + 2.75^2 + 6.75^2 + 0.75^2)/4 = 76.25/4 = 19.0625

        sh^2 = A 232/3, B 0, C 72, D 8
        noise = sum(sh^2 (nh-1)) / sum(nh-1) = 312/6 = 52
                (unweighted it would be 39.33 — this is the weighting)
        weight = sum over games of (1/nh_home + 1/na_away)^2 = 79/12
        var_league = 52 * (79/12) / 16 = 21.395833...
        mean(noise/nh + noise/na) = (91/3 + 130/3 + 52 + 52)/4 = 44.416666...
        sampling = (44.416666... - 21.395833...) / (2/3)^2 = 51.796875
        implied_true = 19.0625 - 51.796875 = -32.734375
    """
    frame = pl.DataFrame([
        {"game_id": f"g{i}", "season": 2018, "week": 5, "home_team": home,
         "away_team": away, "edge": 0.0, "spread_line": 0.0,
         "result": _MAP.hfa + residual}
        for i, (home, away, residual) in enumerate(_UNBALANCED)
    ])
    out = margin.hfa_components(frame, _MAP)
    assert out["teams"] == 4
    assert out["league"] == pytest.approx(-0.25)
    assert out["observed"] == pytest.approx(19.0625)
    assert out["sampling"] == pytest.approx(51.796875)
    assert out["implied_true"] == pytest.approx(-32.734375)
    recovered = dict(zip(out["per_team"]["team"], out["per_team"]["hfa"]))
    assert recovered == {"A": pytest.approx(4.5), "B": pytest.approx(2.5),
                         "C": pytest.approx(-7.0), "D": pytest.approx(-1.0)}
    counts = dict(zip(out["per_team"]["team"],
                      zip(out["per_team"]["nh"], out["per_team"]["na"])))
    assert counts["A"] == (4, 3), "the fixture must stay lopsided or it tests nothing"


def test_a_team_with_a_single_game_on_one_side_raises():
    """One home game gives a `std` of null and a mean that is just that game.

    The guard says so and had no coverage: relaxing it from `< 2` to `< 1` left
    all 1181 tests green, because even the lopsided fixture above gives every
    team two games a side. D hosts once here and visits three times.
    """
    games = (("A", "B"), ("A", "C"), ("A", "D"), ("B", "A"), ("B", "C"),
             ("B", "D"), ("C", "A"), ("C", "B"), ("C", "D"), ("D", "A"))
    frame = pl.DataFrame([
        {"game_id": f"g{i}", "season": 2018, "week": 5, "home_team": home,
         "away_team": away, "edge": 0.0, "spread_line": 0.0,
         "result": _MAP.hfa + float(i)}
        for i, (home, away) in enumerate(games)
    ])
    with pytest.raises(ValueError, match="fewer than 2 games"):
        margin.hfa_components(frame, _MAP)


def test_a_two_team_league_raises():
    """`k = (N-2)/(N-1)` is 0 at N=2, so the de-attenuation divides by zero.

    Unreachable with 32 NFL teams, and the guard still had no coverage: turning
    it off left all 1179 tests green.
    """
    frame = pl.DataFrame([
        {"game_id": f"g{i}", "season": 2018, "week": 5, "home_team": home,
         "away_team": away, "edge": 0.0, "spread_line": 0.0, "result": 2.0 + i}
        for i, (home, away) in enumerate(
            [("A", "B"), ("B", "A"), ("A", "B"), ("B", "A")])
    ])
    with pytest.raises(ValueError, match="cannot be decomposed"):
        margin.hfa_components(frame, _MAP)
