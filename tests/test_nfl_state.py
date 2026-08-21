# tests/test_nfl_state.py
"""A weekly random walk on latent team strength, observed through plays."""
import polars as pl
import pytest

from analysis.nfl import ratings, state


def _obs(rows: list[dict]) -> pl.DataFrame:
    """Observation rows, as weekly_observations() would emit them."""
    base = {
        "season": 2025, "week": 1, "team": "KC", "opponent": "BUF",
        "side": "off", "play_type": "pass", "epa": 0.0,
        "success_rate": 0.4361, "plays": 25,
    }
    return pl.DataFrame([{**base, **r} for r in rows]).cast(state._OBS_SCHEMA)


def _plays(rows: list[dict]) -> pl.DataFrame:
    base = {"down": 1, "play_type": "pass", "epa": 0.0, "success": 1,
            "posteam": "KC", "defteam": "BUF", "season": 2025, "week": 1}
    return pl.DataFrame([{**base, **r} for r in rows])


def _at(states, season, week, team, column="pass_off"):
    row = states.filter(
        (pl.col("season") == season) & (pl.col("week") == week)
        & (pl.col("team") == team)
    )
    return row[column][0]


# ── observations ──────────────────────────────────────────────────────────

def test_both_sides_of_a_game_are_observed():
    """One game is evidence about four things: two offenses, two defenses."""
    obs = state.weekly_observations(_plays([{}]))
    assert set(obs["side"].to_list()) == {"off", "def"}
    assert set(obs["team"].to_list()) == {"KC", "BUF"}


def test_an_observation_names_the_opponent_that_produced_it():
    """Schedule strength is handled from this column and nothing else."""
    obs = state.weekly_observations(_plays([{}]))
    off = obs.filter((pl.col("team") == "KC") & (pl.col("side") == "off"))
    assert off["opponent"].to_list() == ["BUF"]


def test_observations_carry_the_play_count_that_backs_them():
    """Without n there is no shrinkage — this is why ratings.py kept counts."""
    obs = state.weekly_observations(_plays([{}] * 7))
    assert obs.filter(pl.col("side") == "off")["plays"].to_list() == [7]


def test_late_downs_never_reach_an_observation():
    obs = state.weekly_observations(_plays([{"down": 3}, {"down": 4}]))
    assert obs.is_empty()


# ── shrinkage ─────────────────────────────────────────────────────────────

def test_a_bigger_sample_moves_the_state_further():
    """The whole point of the phase: two plays must not rate like two hundred."""
    def after(plays):
        return _at(state.run_filter(_obs([
            {"week": 1, "plays": plays, "epa": 1.0},
            {"week": 2, "team": "DEN", "opponent": "LV"},
        ])), 2025, 2, "KC")
    assert after(200) > 10 * after(2)


def test_the_gain_never_exceeds_one():
    """A single week cannot overwrite the state, however many plays it had."""
    moved = _at(state.run_filter(_obs([
        {"week": 1, "plays": 10_000, "epa": 1.0},
        {"week": 2, "team": "DEN", "opponent": "LV"},
    ])), 2025, 2, "KC")
    assert moved < state.ratings.composite(1.0, 0.4361)


# ── byes ──────────────────────────────────────────────────────────────────

def test_a_bye_week_leaves_the_estimate_unchanged():
    """No game is not evidence of decline."""
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.5},
        {"week": 2, "team": "DEN", "opponent": "LV"},
        {"week": 3, "team": "DEN", "opponent": "LV"},
    ]))
    assert _at(states, 2025, 3, "KC") == pytest.approx(_at(states, 2025, 2, "KC"))


def test_a_bye_week_widens_the_uncertainty():
    """The team drifted for a week and we watched none of it."""
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.5},
        {"week": 2, "team": "DEN", "opponent": "LV"},
        {"week": 3, "team": "DEN", "opponent": "LV"},
    ]))
    played = _at(states, 2025, 2, "KC", "pass_off_var")
    bye = _at(states, 2025, 3, "KC", "pass_off_var")
    assert bye > played


def test_watching_a_team_play_narrows_the_uncertainty():
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.5}, {"week": 2, "epa": 0.5},
        {"week": 3, "team": "DEN", "opponent": "LV"},
    ]))
    assert _at(states, 2025, 3, "KC", "pass_off_var") < \
           _at(states, 2025, 1, "KC", "pass_off_var")


# ── point-in-time ─────────────────────────────────────────────────────────

def test_the_state_for_a_week_excludes_that_week():
    """Week 1's row is priced before week 1 was played, so it is still zero."""
    assert _at(state.run_filter(_obs([{"week": 1, "epa": 5.0}])), 2025, 1, "KC") == 0.0


def test_a_later_week_cannot_change_an_earlier_state():
    """The property that makes a walk-forward read reproducible."""
    early = _obs([{"week": w, "epa": 0.2} for w in (1, 2, 3)])
    before = state.run_filter(early).filter(pl.col("week") <= 3)
    later = pl.concat([early, _obs([{"week": w, "epa": -9.0} for w in (4, 5)])])
    after = state.run_filter(later).filter(pl.col("week") <= 3)
    assert before.equals(after)


# ── seasons ───────────────────────────────────────────────────────────────

def test_a_new_season_regresses_the_previous_one_toward_the_mean():
    """September's team is last season's team, regressed — not last season's team.

    Compared against a filter that keeps the state whole, so this measures the
    regression itself rather than how far the previous season had converged.
    """
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2, 3)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    regressed = state.run_filter(obs, state.FilterParams(season_carryover=0.7))
    kept = state.run_filter(obs, state.FilterParams(season_carryover=1.0))
    assert 0.0 < _at(regressed, 2025, 1, "KC") < _at(kept, 2025, 1, "KC")


def test_full_carryover_preserves_the_end_of_season_state():
    # A trailing week KC sits out makes the last recorded 2024 state equal to
    # its final post-update state — otherwise the comparison is against a row
    # taken BEFORE that week's update, and the two legitimately differ.
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2024, "week": 3, "team": "DEN", "opponent": "LV"}]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs, state.FilterParams(season_carryover=1.0))
    assert _at(states, 2025, 1, "KC") == pytest.approx(_at(states, 2024, 3, "KC"))


def test_zero_carryover_discards_it_entirely():
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs, state.FilterParams(season_carryover=0.0))
    assert _at(states, 2025, 1, "KC") == 0.0


def test_prior_seasons_never_enter_as_raw_plays():
    """The deliberate answer to 'history is included whole and unweighted'.

    A 2024 blowout may only reach 2025 through the carryover, scaled by it.
    If old plays were still being pooled, halving the carryover would not
    halve the September estimate.
    """
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    full = state.run_filter(obs, state.FilterParams(season_carryover=0.8))
    half = state.run_filter(obs, state.FilterParams(season_carryover=0.4))
    assert _at(half, 2025, 1, "KC") == pytest.approx(_at(full, 2025, 1, "KC") / 2)


# ── opponent adjustment ───────────────────────────────────────────────────

def test_the_same_output_against_a_tougher_defense_rates_higher():
    """Schedule strength, handled by the state instead of a fixed-point solve."""
    rows = []
    for week in (1, 2, 3):
        # BUF's defense crushes everyone; DEN's is lit up by everyone.
        for team in ("LV", "LAC", "SEA"):
            rows.append({"week": week, "team": team, "opponent": "BUF", "epa": -0.40})
            rows.append({"week": week, "team": team, "opponent": "DEN", "epa": 0.40})
            rows.append({"week": week, "team": "BUF", "opponent": team,
                         "side": "def", "epa": -0.40})
            rows.append({"week": week, "team": "DEN", "opponent": team,
                         "side": "def", "epa": 0.40})
        rows.append({"week": week, "team": "KC", "opponent": "BUF", "epa": 0.20})
        rows.append({"week": week, "team": "MIA", "opponent": "DEN", "epa": 0.20})
    states = state.run_filter(_obs(rows))
    assert _at(states, 2025, 3, "KC") > _at(states, 2025, 3, "MIA")


def test_defense_is_signed_so_higher_is_always_better():
    """Unsigned defense makes the worst defense look strongest downstream."""
    states = state.run_filter(_obs([
        {"week": 1, "team": "KC", "opponent": "BUF", "side": "def", "epa": -0.5},
        {"week": 1, "team": "DEN", "opponent": "LV", "side": "def", "epa": 0.5},
        {"week": 2, "team": "SEA", "opponent": "LAC"},
    ]))
    assert _at(states, 2025, 2, "KC", "pass_def") > _at(states, 2025, 2, "DEN", "pass_def")


# ── contract ──────────────────────────────────────────────────────────────

def test_the_filter_is_deterministic():
    obs = _obs([{"week": w, "epa": 0.1 * w} for w in (1, 2, 3)])
    assert state.run_filter(obs).equals(state.run_filter(obs))


def test_a_week_is_applied_from_one_shared_prior_state():
    """Order-independence: reversing the rows cannot change the answer.

    Applying updates as they are read would let an alphabetically-earlier
    team adjust against an opponent that had already moved this week.
    """
    # The defensive rows are load-bearing. With offense only, no defensive
    # state is written during the week and the opponent credit reads a value
    # nothing touched — so reversing the rows was a tautology that an
    # order-dependent implementation passed with a difference of exactly 0.
    obs = _obs([{"week": 1, "team": t, "opponent": o, "side": s, "epa": e}
                for t, o, s, e in (("KC", "BUF", "off", 0.3), ("BUF", "KC", "off", -0.1),
                                   ("BUF", "KC", "def", -0.4), ("KC", "BUF", "def", 0.2),
                                   ("DEN", "LV", "off", 0.2), ("LV", "DEN", "off", 0.4),
                                   ("LV", "DEN", "def", -0.3))]
               + [{"week": 2, "team": "SEA", "opponent": "LAC"}])
    assert state.run_filter(obs).equals(state.run_filter(obs.reverse()))


def test_exactly_the_thirty_two_current_franchises_are_rated():
    states = state.run_filter(_obs([{"week": 1}, {"week": 2, "team": "DEN", "opponent": "LV"}]))
    assert states["team"].n_unique() == 32


def test_an_empty_frame_returns_no_states_rather_than_raising():
    """Before any game has ever been played is a real state, not an error."""
    assert state.run_filter(state.weekly_observations(_plays([]).clear())).height == 0


def test_the_rating_variance_is_positive_and_finite():
    """P4 sizes bets from this; a NaN would size them silently wrong."""
    states = state.run_filter(_obs([{"week": 1}, {"week": 2, "team": "DEN", "opponent": "LV"}]))
    variances = states["rating_var"].to_list()
    assert all(v > 0 and v == v and v != float("inf") for v in variances)


def test_a_season_open_hook_overrides_the_carryover():
    """The seam the preseason prior plugs into (Task 3)."""
    def zero_everything(season, previous):
        return previous.with_columns(
            [pl.lit(0.0).alias(name) for name in state.SPLITS]
        )
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs, season_open=zero_everything)
    assert _at(states, 2025, 1, "KC") == 0.0


def test_a_season_open_hook_that_forgets_a_team_raises():
    """A team silently missing its prior opens at the league mean, which
    reads as 'average' and is indistinguishable from real information."""
    def drop_kc(season, previous):
        return previous.filter(pl.col("team") != "KC")
    obs = pl.concat([
        _obs([{"season": 2024, "week": 1}]), _obs([{"season": 2025, "week": 1}]),
    ])
    with pytest.raises(ValueError, match="KC"):
        state.run_filter(obs, season_open=drop_kc)


def test_the_opponent_adjustment_works_on_DEFENSE_too():
    """The exact defect P2a shipped, guarded on the other side of the ball.

    P2a's adjustment moved only offense, and two defenses with identical raw
    allowed EPA — one having faced elite offenses, one terrible ones — came
    out bit-identical. tests/test_nfl_ratings.py has this test for the batch
    solve; the filter needs its own, because deleting the `- x[j, _OFF]` term
    here left the whole suite green.
    """
    rows = []
    for week in (1, 2, 3):
        # KC's offense lights everyone up; SEA's is inept.
        for victim in ("LV", "LAC", "MIA"):
            rows += [{"week": week, "team": "KC", "opponent": victim, "epa": 0.45},
                     {"week": week, "team": victim, "opponent": "KC",
                      "side": "def", "epa": 0.45},
                     {"week": week, "team": "SEA", "opponent": victim, "epa": -0.45},
                     {"week": week, "team": victim, "opponent": "SEA",
                      "side": "def", "epa": -0.45}]
        # BUF and DEN allow identical raw EPA; BUF did it against KC.
        rows += [{"week": week, "team": "BUF", "opponent": "KC",
                  "side": "def", "epa": 0.0},
                 {"week": week, "team": "DEN", "opponent": "SEA",
                  "side": "def", "epa": 0.0}]
    states = state.run_filter(_obs(rows))
    buf = _at(states, 2025, 3, "BUF", "pass_def")
    den = _at(states, 2025, 3, "DEN", "pass_def")
    assert buf > den, (
        "a defense that held a strong offense to the same raw EPA as a weak "
        "one must rate higher"
    )


def test_the_rating_is_ratings_team_rating_and_not_a_second_copy():
    """One definition of a rating, pinned to the live path.

    Without this, dropping the rush term, swapping the pass/rush weights, or
    dropping both defensive splits all left the suite green — between 4% and
    7% of the model's signal, silently.
    """
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.4},
        {"week": 1, "team": "BUF", "opponent": "KC", "side": "def", "epa": 0.4},
        {"week": 1, "team": "DEN", "opponent": "LV", "play_type": "run", "epa": -0.3},
        {"week": 2, "team": "SEA", "opponent": "LAC"},
    ])).filter((pl.col("season") == 2025) & (pl.col("week") == 2))

    expected = ratings.team_rating(states.select("team", *state.SPLITS)).sort("team")
    assert states.sort("team")["rating"].to_list() == pytest.approx(
        expected["rating"].to_list()
    )


def test_the_rating_variance_weights_the_splits_squared():
    """Variance adds under the SAME weights, squared — P4 sizes from this."""
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.4}, {"week": 2, "team": "SEA", "opponent": "LAC"},
    ])).filter((pl.col("season") == 2025) & (pl.col("week") == 2))
    row = states.filter(pl.col("team") == "KC").to_dicts()[0]
    assert row["rating_var"] == pytest.approx(
        ratings.PASS_WEIGHT ** 2 * (row["pass_off_var"] + row["pass_def_var"])
        + ratings.RUSH_WEIGHT ** 2 * (row["rush_off_var"] + row["rush_def_var"])
    )


def test_weekly_observations_average_epa_and_success_rather_than_summing():
    """The two numbers everything else is derived from, pinned to real values.

    Every other test of this function used epa=0.0 and success=1, so mean and
    sum were indistinguishable and success_rate could have been a constant.
    """
    obs = state.weekly_observations(_plays([
        {"epa": 0.6, "success": 1}, {"epa": 0.2, "success": 0},
        {"epa": -0.2, "success": 0}, {"epa": 0.4, "success": 1},
    ]))
    off = obs.filter((pl.col("team") == "KC") & (pl.col("side") == "off"))
    assert off["epa"][0] == pytest.approx(0.25)
    assert off["success_rate"][0] == pytest.approx(0.5)
    assert off["plays"][0] == 4


def test_an_unknown_team_tag_raises_rather_than_deleting_the_evidence():
    """Skipping kept the frame at 32 rows and its shape, with both teams still
    rated off evidence that had quietly been removed."""
    with pytest.raises(ValueError, match="ZZZ"):
        state.run_filter(_obs([{"week": 1, "opponent": "ZZZ"}]))


def test_a_legacy_team_tag_is_mapped_forward_rather_than_dropped():
    legacy = state.run_filter(_obs([
        {"week": 1, "team": "OAK", "opponent": "BUF", "epa": 0.5},
        {"week": 2, "team": "SEA", "opponent": "LAC"},
    ]))
    assert _at(legacy, 2025, 2, "LV") != 0.0


def test_a_season_open_hook_returning_nulls_raises():
    """A prior built with a LEFT JOIN returns all 32 teams with holes in them.

    The row-count guard passes, and the null becomes a NaN that the opponent
    adjustment spreads to every team in the league while still looking like a
    rating.
    """
    def holed(season, previous):
        return previous.with_columns(
            pl.when(pl.col("team") == "KC").then(None).otherwise(pl.col("pass_off"))
            .alias("pass_off")
        )
    obs = pl.concat([
        _obs([{"season": 2024, "week": 1}]), _obs([{"season": 2025, "week": 1}]),
    ])
    with pytest.raises(ValueError, match="pass_off"):
        state.run_filter(obs, season_open=holed)


def test_filter_parameters_are_validated_when_they_are_built():
    """prior.regress's carryover check only fires at a season BOUNDARY, so a
    single-season run never reached it and a negative process_var produced
    negative variances with no warning."""
    with pytest.raises(ValueError, match="season_carryover"):
        state.FilterParams(season_carryover=5.0)
    with pytest.raises(ValueError, match="process_var"):
        state.FilterParams(process_var=-0.01)
    with pytest.raises(ValueError, match="observation_var"):
        state.FilterParams(observation_var=0.0)
    with pytest.raises(ValueError, match="season_open_var"):
        state.FilterParams(season_open_var=0.0)


def test_a_new_season_reopens_the_uncertainty_it_had_narrowed():
    """September is not December with a different date on it.

    A season's worth of observations narrows the variance; the offseason is
    the largest unobserved gap there is — a draft, free agency and a coaching
    carousel — so the filter must widen again rather than carrying December's
    confidence into Week 1. Removing the reset left the suite green.
    """
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 0.3} for w in range(1, 8)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs)
    december = _at(states, 2024, 7, "KC", "pass_off_var")
    september = _at(states, 2025, 1, "KC", "pass_off_var")
    assert september > december
