# tests/test_nfl_state.py
"""A weekly random walk on latent team strength, observed through plays."""
import polars as pl
import pytest

from analysis.nfl import state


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
    obs = _obs([{"week": 1, "team": t, "opponent": o, "epa": e}
                for t, o, e in (("KC", "BUF", 0.3), ("BUF", "KC", -0.1),
                                ("DEN", "LV", 0.2), ("LV", "DEN", 0.4))]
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
