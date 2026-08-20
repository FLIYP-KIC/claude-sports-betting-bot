"""Opponent-adjusted EPA/SR team strength, split four ways."""
import polars as pl
import pytest

from analysis.nfl import ratings


def _plays(rows: list[dict]) -> pl.DataFrame:
    """A minimal pbp-shaped frame."""
    base = {"down": 1, "play_type": "pass", "epa": 0.0, "success": 1,
            "posteam": "AAA", "defteam": "BBB", "season": 2025, "week": 1}
    return pl.DataFrame([{**base, **r} for r in rows])


def test_only_early_downs_count():
    """3rd and 4th down are conversion-or-punt spots, not efficiency."""
    df = _plays([
        {"down": 1, "epa": 1.0},
        {"down": 2, "epa": 1.0},
        {"down": 3, "epa": -9.0},
        {"down": 4, "epa": -9.0},
    ])
    assert ratings.early_downs(df).height == 2


def test_only_pass_and_run_count():
    df = _plays([
        {"play_type": "pass"}, {"play_type": "run"},
        {"play_type": "punt"}, {"play_type": "field_goal"},
        {"play_type": "no_play"},
    ])
    assert set(ratings.early_downs(df)["play_type"].to_list()) == {"pass", "run"}


def test_a_null_team_is_dropped_not_rated():
    """pbp carries 33 distinct posteam values; the 33rd is null.

    A naive group_by yields a silent null-team rating. The early-down filter
    happens to remove every null today, but relying on that side effect is how
    this becomes a bug the first time the filter changes.
    """
    df = _plays([{"posteam": "AAA"}, {"posteam": None}, {"defteam": None}])
    out = ratings.early_downs(df)
    assert out["posteam"].null_count() == 0
    assert out["defteam"].null_count() == 0


def test_composite_blends_epa_with_success_rate():
    """EPA is explosive-play dominated; success rate stabilises faster.

    The composite must move with both, so neither alone can reproduce it.
    """
    high_epa_low_sr = ratings.composite(epa=0.50, success_rate=0.30)
    low_epa_high_sr = ratings.composite(epa=0.05, success_rate=0.70)
    both_high = ratings.composite(epa=0.50, success_rate=0.70)
    assert both_high > high_epa_low_sr
    assert both_high > low_epa_high_sr


def test_composite_weight_is_a_named_constant_between_zero_and_one():
    assert 0.0 < ratings.SUCCESS_WEIGHT < 1.0


def test_raw_splits_produce_four_ratings_per_team():
    df = _plays([
        {"posteam": "AAA", "defteam": "BBB", "play_type": "pass", "epa": 0.4},
        {"posteam": "AAA", "defteam": "BBB", "play_type": "run", "epa": 0.1},
        {"posteam": "BBB", "defteam": "AAA", "play_type": "pass", "epa": -0.2},
        {"posteam": "BBB", "defteam": "AAA", "play_type": "run", "epa": 0.0},
    ])
    out = ratings.raw_splits(df)
    assert set(out.columns) >= {
        "team", "pass_off", "rush_off", "pass_def", "rush_def",
    }
    assert sorted(out["team"].to_list()) == ["AAA", "BBB"]


def test_defense_is_signed_so_higher_is_always_better():
    """A defense that allows -0.3 EPA/play is GOOD.

    Leaving defense unsigned is the classic sign error: it makes the worst
    defense look strongest, and every downstream margin flips.
    """
    df = _plays([
        {"posteam": "AAA", "defteam": "BBB", "epa": 0.5},   # BBB defense bad
        {"posteam": "CCC", "defteam": "DDD", "epa": -0.5},  # DDD defense good
    ])
    out = ratings.raw_splits(df)
    bbb = out.filter(pl.col("team") == "BBB")["pass_def"][0]
    ddd = out.filter(pl.col("team") == "DDD")["pass_def"][0]
    assert ddd > bbb


def test_pass_is_weighted_above_rush_in_the_team_rating():
    """Team rushing efficiency is close to noise as a predictor."""
    assert ratings.PASS_WEIGHT > ratings.RUSH_WEIGHT


def test_opponent_adjustment_lifts_a_team_that_faced_tough_defenses():
    """The whole point: raw EPA rewards an easy schedule.

    Two offenses post identical raw numbers; one did it against a defense that
    suppressed everyone else. It must end up rated higher.
    """
    rows = []
    # AAA posts +0.20 against BBB, a defense that crushes everyone else.
    rows += [{"posteam": "AAA", "defteam": "BBB", "epa": 0.20}] * 20
    for t in ("CCC", "DDD", "EEE"):
        rows += [{"posteam": t, "defteam": "BBB", "epa": -0.40}] * 20
    # ZZZ posts the same +0.20 against YYY, a defense everyone else lights up.
    rows += [{"posteam": "ZZZ", "defteam": "YYY", "epa": 0.20}] * 20
    for t in ("CCC", "DDD", "EEE"):
        rows += [{"posteam": t, "defteam": "YYY", "epa": 0.40}] * 20

    adj = ratings.opponent_adjusted(_plays(rows))
    aaa = adj.filter(pl.col("team") == "AAA")["pass_off"][0]
    zzz = adj.filter(pl.col("team") == "ZZZ")["pass_off"][0]
    assert aaa > zzz, "identical raw EPA against a tougher defense must rate higher"


def test_opponent_adjustment_converges_and_is_deterministic():
    rows = []
    for o in ("AAA", "BBB", "CCC", "DDD"):
        for d in ("AAA", "BBB", "CCC", "DDD"):
            if o != d:
                rows += [{"posteam": o, "defteam": d, "epa": 0.1}] * 5
    df = _plays(rows)
    assert ratings.opponent_adjusted(df).equals(ratings.opponent_adjusted(df))


def test_an_empty_frame_returns_no_ratings_rather_than_raising():
    """Week 1 before any game is played is a real state, not an error."""
    out = ratings.opponent_adjusted(_plays([]).clear())
    assert out.height == 0
