"""`analysis/nfl/market_scoring.py` — the ATS rule, and the promotion that moved it.

THE REGRESSION PIN AT THE BOTTOM OF THIS FILE IS THE POINT OF THE WHOLE TASK.
P3c moved the ATS push rule out of `scripts/nfl_distribution_fit.py` so that the
driver and P3c's segment analysis share one implementation. A refactor of
shipped code that produces published numbers is only safe if something proves
the numbers did not move — and the obvious form of that test, re-running the
driver and comparing it against the driver, compares code against itself and
CANNOT FAIL. P3b-2 shipped that tautology three separate times.

So the literals below were captured from the driver at commit `4a62711`, BEFORE
the promotion, and the test compares the refactored driver against THEM.
"""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import polars as pl
import pytest

from analysis.nfl import market_scoring, shape_fit

# A fixture built to hit both exclusions at once: index 3 is a TIE (result 0,
# which the moneyline drops) and index 7 is a PUSH (result -4 against a line of
# -4.0, which ATS drops). A fixture missing either would let the corresponding
# branch rot unnoticed.
_FROZEN_FRAME = pl.DataFrame({
    "predicted":   [3.0, -2.5, 7.0, 0.0, -6.0, 10.5, 1.5, -4.0],
    "result":      [7, -3, 3, 0, -10, 3, 1, -4],
    "spread_line": [3.0, -2.5, 7.0, 1.0, -6.0, 10.5, 1.5, -4.0],
})

# Captured from scripts/nfl_distribution_fit.py::_score at commit 4a62711,
# BEFORE market_scoring existed. Never regenerate these by running the code
# they guard — that is what makes them a pin rather than an echo.
_FROZEN_SCORE = {
    "n": 8,
    "crps": 3.3712159651446076,
    "ats_logloss": 0.6575997767603224,
    "ats_pushes": 1,
    "ml_logloss": 0.5389294286658923,
    "ml_ties": 1,
}
_FROZEN_PIT = [0.0, 0.0, 0.850119594268, 1.054940454802, 6.21993995093,
               0.625, 1.17917010427, 0.07082989573, 0.0, 0.0]


def _hand_frame() -> pl.DataFrame:
    """Four games, one of them a push, every value derived by hand below."""
    return pl.DataFrame({
        "result":      [7, -3, 0, -4],
        "spread_line": [3.0, -2.5, 1.0, -4.0],
    })


_HAND_PROBS = (0.8, 0.3, 0.6, 0.9)


def test_ats_record_excludes_the_push_rather_than_scoring_it():
    """Game 3 has result -4 against a line of -4.0. It is dropped, not lost."""
    record = market_scoring.ats_record(_hand_frame(), _HAND_PROBS)
    assert record["n"] == 4
    assert record["pushes"] == 1
    assert record["graded"] == 3


def test_ats_record_rate_is_the_models_own_side():
    """Hand-derived. Predicting `prob > 0.5` against the realised outcome:

    game 0: 7 > 3.0    -> covered;  p=0.8 predicts cover  -> WIN
    game 1: -3 < -2.5  -> failed;   p=0.3 predicts fail   -> WIN
    game 2: 0 < 1.0    -> failed;   p=0.6 predicts cover  -> LOSS
    game 3: push, excluded

    so 2 of 3, and the rate is the MODEL's hit rate rather than the home side's.
    """
    record = market_scoring.ats_record(_hand_frame(), _HAND_PROBS)
    assert record["wins"] == 2
    assert record["rate"] == pytest.approx(2.0 / 3.0, rel=1e-12)


def test_ats_record_log_loss_is_the_hand_computed_value():
    """-(ln 0.8 + ln 0.7 + ln 0.4) / 3, the push contributing nothing."""
    want = -(math.log(0.8) + math.log(0.7) + math.log(0.4)) / 3.0
    record = market_scoring.ats_record(_hand_frame(), _HAND_PROBS)
    assert record["log_loss"] == pytest.approx(want, rel=1e-12)


def test_ats_record_reports_edge_against_breakeven_not_against_a_coin_flip():
    """2/3 - 11/21 = 1/7 EXACTLY, and the exactness is the point.

    Against 50% the same record would read as a +16.7% edge instead of +14.3%.
    A phase that quoted the first number would be reporting a 51% model as a
    winner; this is the assertion that stops the constant drifting to 0.5.
    """
    record = market_scoring.ats_record(_hand_frame(), _HAND_PROBS)
    assert record["breakeven"] == pytest.approx(11.0 / 21.0, rel=1e-15)
    assert record["edge"] == pytest.approx(1.0 / 7.0, rel=1e-12)


def test_breakeven_is_not_fifty_percent():
    """Pinned as a literal. 52.3810%, and a bet at 51% loses money."""
    assert market_scoring.BREAKEVEN_AT_MINUS_110 == pytest.approx(0.5238095238,
                                                                 abs=1e-10)
    assert market_scoring.BREAKEVEN_AT_MINUS_110 > 0.5


def test_ats_record_refuses_a_length_mismatch():
    """Positional alignment: a short list would price game i with game i+1's number."""
    with pytest.raises(ValueError, match="positional"):
        market_scoring.ats_record(_hand_frame(), (0.5, 0.5))


def test_ats_record_refuses_a_missing_line_column():
    with pytest.raises(ValueError, match="pick'em"):
        market_scoring.ats_record(_hand_frame(), _HAND_PROBS,
                                  line_column="closing_line")


def test_ats_record_refuses_an_all_push_frame():
    """Returning 0.0 would read as 'the model lost every bet'."""
    allpush = pl.DataFrame({"result": [3, -7], "spread_line": [3.0, -7.0]})
    with pytest.raises(ValueError, match="no rate to report"):
        market_scoring.ats_record(allpush, (0.5, 0.5))


@pytest.mark.parametrize("rate, expected", [
    (0.55, 2861),
    (0.56, 1499),
    (0.57, 920),
    (0.60, 339),
])
def test_games_needed_matches_the_power_table_the_plan_pre_registered(rate, expected):
    """The numbers P3c's plan states before it runs, so a result cannot be
    reinterpreted afterwards. The holdout is 1,279 games and tuning is 961, so
    everything at 56% or below is out of reach of this sample entirely.
    """
    assert market_scoring.games_needed(rate) == expected


def test_games_needed_refuses_a_rate_at_or_below_breakeven():
    """There is no sample size that demonstrates an edge that does not exist."""
    with pytest.raises(ValueError, match="no sample size"):
        market_scoring.games_needed(0.52)


def test_the_promotion_did_not_move_the_drivers_numbers():
    """THE REGRESSION PIN. Frozen at 4a62711, before market_scoring existed.

    If this fails, the promotion changed a published result and the phase stops
    — every number in P3's MASTER_NOTES entry came through this function.
    """
    spec = importlib.util.spec_from_file_location(
        "_nfd", Path(__file__).resolve().parent.parent
        / "scripts" / "nfl_distribution_fit.py")
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)

    scored = driver._score(_FROZEN_FRAME, shape_fit.shipped_shape(), "none")

    # COUNTS ARE EXACT; FLOATS GET A TOLERANCE, AND THE REASON IS MEASURED.
    # The first version of this pin compared floats with `==` and passed on
    # arm64 while failing in CI on x86_64 with
    # `crps moved: 3.3712159651446076 -> 3.3712159651446068` — a difference in
    # the last two bits, 2.4e-16 relative, from summation order in libm rather
    # than from any change in behaviour. An exact float pin does not test the
    # promotion, it tests the hardware.
    #
    # 1e-12 is four thousand times looser than that platform noise and still
    # catches everything real: folding pushes into losses, the defect this pin
    # exists for, moves `ats_logloss` by ~1e-1.
    for key in ("n", "ats_pushes", "ml_ties"):
        assert scored[key] == _FROZEN_SCORE[key], (
            f"{key} moved: {_FROZEN_SCORE[key]} -> {scored[key]}")
    for key in ("crps", "ats_logloss", "ml_logloss"):
        assert scored[key] == pytest.approx(_FROZEN_SCORE[key], rel=1e-12), (
            f"{key} moved: {_FROZEN_SCORE[key]} -> {scored[key]}")
    for got, frozen in zip(scored["pit"], _FROZEN_PIT):
        assert got == pytest.approx(frozen, abs=1e-11)


# ── Task 2: location, dispersion, and the disagreement buckets ────────────────

def test_wilson_interval_is_symmetric_at_one_half():
    """20 of 40 must bracket 0.5 symmetrically. Hand-checkable anchor."""
    lo, hi = market_scoring.wilson_interval(20, 40)
    assert lo == pytest.approx(0.351995, abs=1e-6)
    assert hi == pytest.approx(0.648005, abs=1e-6)
    assert (lo + hi) / 2 == pytest.approx(0.5, abs=1e-12)


def test_wilson_interval_stays_inside_zero_one_where_the_normal_approximation_does_not():
    """At 39 of 40 the normal approximation returns an upper bound ABOVE 1.

    That is the regime P3c works in — small segments near an edge — and it is
    why this is Wilson rather than `p +/- z*sqrt(p(1-p)/n)`.
    """
    p, n, z = 39 / 40, 40, 1.959964
    naive_hi = p + z * math.sqrt(p * (1 - p) / n)
    assert naive_hi > 1.0                      # the approximation is broken here
    lo, hi = market_scoring.wilson_interval(39, 40)
    assert 0.0 < lo < hi < 1.0                 # Wilson is not


def test_wilson_interval_refuses_zero_games():
    with pytest.raises(ValueError, match="undefined"):
        market_scoring.wilson_interval(0, 0)


def test_wilson_interval_refuses_more_wins_than_games():
    with pytest.raises(ValueError, match="outside"):
        market_scoring.wilson_interval(5, 4)


def test_mean_with_interval_is_hand_derived():
    """[1, 2, 3, 4]: mean 2.5, sample sd sqrt(5/3), se sd/2."""
    got = market_scoring.mean_with_interval([1.0, 2.0, 3.0, 4.0])
    assert got["mean"] == pytest.approx(2.5, rel=1e-12)
    assert got["sd"] == pytest.approx(math.sqrt(5.0 / 3.0), rel=1e-12)
    assert got["se"] == pytest.approx(math.sqrt(5.0 / 3.0) / 2.0, rel=1e-12)
    assert got["lo"] < got["mean"] < got["hi"]


def test_mean_with_interval_refuses_a_single_value():
    with pytest.raises(ValueError, match="no interval"):
        market_scoring.mean_with_interval([1.0])


def test_error_decomposition_identity_is_exact_not_approximate():
    """mse == bias^2 + variance to the last bit, on deliberately ragged input.

    Returned as `identity_residual` rather than trusted, because this is the
    one claim in the module that arithmetic alone could silently break.
    """
    got = market_scoring.error_decomposition([1.0, 2.0, 3.0, 4.0],
                                             [1.5, 1.0, 4.0, 3.0])
    assert got["identity_residual"] == 0.0
    assert got["mse"] == pytest.approx(got["bias_squared"] + got["variance"],
                                       rel=1e-15)
    assert got["bias"] == pytest.approx(0.125, rel=1e-12)


def test_error_decomposition_separates_a_pure_bias_from_a_pure_spread():
    """A constant offset is ALL bias and no variance; a symmetric spread is the
    reverse. This is the distinction the whole task exists to draw: a bias is
    correctable arithmetic, dispersion is a modelling limit.
    """
    pure_bias = market_scoring.error_decomposition([3.0, 3.0, 3.0], [0.0, 0.0, 0.0])
    assert pure_bias["bias"] == pytest.approx(3.0, rel=1e-12)
    assert pure_bias["variance"] == pytest.approx(0.0, abs=1e-15)

    pure_spread = market_scoring.error_decomposition([2.0, -2.0], [0.0, 0.0])
    assert pure_spread["bias"] == pytest.approx(0.0, abs=1e-15)
    assert pure_spread["variance"] == pytest.approx(4.0, rel=1e-12)


def test_error_decomposition_reports_mae_but_does_not_decompose_it():
    """MAE is present because every prior phase quoted it, and is NOT part of
    the identity. The plan's Task 2 asked for "MAE decomposed into bias^2 and
    variance"; no such identity exists for an absolute loss, and this pins that
    the module did not invent one.
    """
    got = market_scoring.error_decomposition([1.0, 2.0, 3.0, 4.0],
                                             [1.5, 1.0, 4.0, 3.0])
    assert got["mae"] == pytest.approx(0.875, rel=1e-12)
    assert got["mae"] != pytest.approx(got["bias_squared"] + got["variance"])


def test_error_decomposition_refuses_a_length_mismatch():
    with pytest.raises(ValueError, match="against"):
        market_scoring.error_decomposition([1.0, 2.0], [1.0])


def test_disagreement_buckets_assign_each_game_to_its_own_gap():
    """Gaps of 0.5, 2.0, 5.0 and 9.0 land one per bucket at edges (1, 3, 7)."""
    frame = pl.DataFrame({
        "result":      [7, -3, 10, -20],
        "spread_line": [3.0, -2.0, 5.0, -10.0],
        "predicted":   [3.5, -4.0, 10.0, -19.0],
    })
    got = market_scoring.disagreement_buckets(frame, (0.9, 0.2, 0.8, 0.1))
    assert [b["bucket"] for b in got] == ["[0.0, 1.0)", "[1.0, 3.0)",
                                          "[3.0, 7.0)", "[7.0, inf)"]
    assert [b["n"] for b in got] == [1, 1, 1, 1]


def test_disagreement_buckets_report_an_empty_bucket_rather_than_omitting_it():
    """A missing bucket would silently renumber the others in a report."""
    frame = pl.DataFrame({
        "result": [7, 8], "spread_line": [3.0, 3.0], "predicted": [3.2, 3.4],
    })
    got = market_scoring.disagreement_buckets(frame, (0.6, 0.6))
    assert len(got) == 4
    assert got[0]["n"] == 2
    assert all(b.get("empty") for b in got[1:])


def test_disagreement_buckets_carry_an_interval_and_a_resolvability_verdict():
    """Every rate this phase reports is accompanied by what it would take to
    believe it. A bucket that does not clear breakeven gets `None` rather than
    a sample size for an edge that is not there.
    """
    frame = pl.DataFrame({
        "result":      [7, 8, 9, 1],
        "spread_line": [3.0, 3.0, 3.0, 3.0],
        "predicted":   [3.2, 3.4, 3.1, 3.3],
    })
    got = market_scoring.disagreement_buckets(frame, (0.9, 0.9, 0.9, 0.9))[0]
    assert got["ci"][0] < got["rate"] < got["ci"][1]
    assert got["resolvable_at"] is not None      # 3 of 4 clears breakeven

    losing = market_scoring.disagreement_buckets(frame, (0.1, 0.1, 0.1, 0.1))[0]
    assert losing["rate"] < market_scoring.BREAKEVEN_AT_MINUS_110
    assert losing["resolvable_at"] is None


# ── Task 4: the permutation null ─────────────────────────────────────────────

def _noise_outcomes(n: int, seed: int) -> list[int]:
    rng = __import__("random").Random(seed)
    return [rng.randint(0, 1) for _ in range(n)]


_GROUPS = [list(range(0, 189)), list(range(189, 685)), list(range(685, 900))]


def test_best_segment_null_does_not_flag_pure_noise():
    """900 coin flips split three ways. The best of three must look ordinary.

    If this ever goes significant the null is broken, because there is by
    construction nothing to find.
    """
    got = market_scoring.best_segment_null(_noise_outcomes(900, 1), _GROUPS,
                                           draws=400)
    assert got["p_value"] > 0.05


def test_best_segment_null_detects_a_PLANTED_effect():
    """The test that matters: a null that never fires is not a test.

    Group 0 is forced to 70% while the rest stay coin flips, which is far above
    anything P3c's real segments showed, so the permutation must find it
    extreme.
    """
    outcomes = _noise_outcomes(900, 2)
    rng = __import__("random").Random(3)
    for i in _GROUPS[0]:
        outcomes[i] = 1 if rng.random() < 0.70 else 0
    got = market_scoring.best_segment_null(outcomes, _GROUPS, draws=400)
    assert got["p_value"] < 0.01
    assert got["observed"] > got["null_p95"]


def test_best_segment_null_is_deterministic_for_a_seed():
    """A p-value that moves between runs is not reportable."""
    a = market_scoring.best_segment_null(_noise_outcomes(900, 4), _GROUPS,
                                         draws=200, seed=7)
    b = market_scoring.best_segment_null(_noise_outcomes(900, 4), _GROUPS,
                                         draws=200, seed=7)
    assert a == b


def test_two_sided_null_ranks_a_LOSING_extreme_far_higher_than_one_sided_does():
    """P3c Task 3's primetime case, in miniature. Group 0 planted at 25%.

    WRITTEN ONE WAY, MEASURED, AND CORRECTED. The first version asserted the
    one-sided null would MISS this entirely (p > 0.05). It does not: it returns
    p = 0.0399, because planting a losing group drags the OVERALL rate down, and
    under permutation every group inherits that lower rate — so the untouched
    groups look strong by comparison and the one-sided maximum is mildly
    extreme. The one-sided statistic detects a losing extreme INDIRECTLY, via a
    side effect, rather than being blind to it.

    That is worth knowing and it does not rescue the one-sided form: the
    detection is incidental, an order of magnitude weaker, and it attributes the
    signal to the WRONG GROUPS — it flags the coin-flip segments, not the
    planted one. The claim this pins is the true one: two-sided ranks a losing
    extreme far further out.
    """
    outcomes = _noise_outcomes(900, 5)
    rng = __import__("random").Random(6)
    for i in _GROUPS[0]:
        outcomes[i] = 1 if rng.random() < 0.25 else 0

    two = market_scoring.best_segment_null(outcomes, _GROUPS, draws=400,
                                           two_sided=True)
    one = market_scoring.best_segment_null(outcomes, _GROUPS, draws=400,
                                           two_sided=False)
    assert two["p_value"] < 0.01
    assert two["p_value"] < one["p_value"] / 10.0


def test_permutation_p_value_is_never_zero():
    """It includes the observed draw, so the floor is 1/(draws+1).

    Reporting p = 0 would claim a probability nobody measured -- the statistic
    was merely more extreme than every shuffle that happened to be drawn.
    """
    outcomes = [1] * 189 + [0] * 711
    got = market_scoring.best_segment_null(outcomes, _GROUPS, draws=50)
    assert got["p_value"] == pytest.approx(1.0 / 51.0, rel=1e-12)
    assert got["p_value"] > 0.0


def test_best_segment_null_refuses_an_out_of_range_group():
    """A level indexing a game outside the outcome list would permute a
    different sample than the observed statistic was computed on."""
    with pytest.raises(ValueError, match="outside the outcome list"):
        market_scoring.best_segment_null([1, 0, 1], [[0, 5]], draws=10)


def test_best_segment_null_refuses_no_groups_and_no_draws():
    with pytest.raises(ValueError, match="best of nothing"):
        market_scoring.best_segment_null([1, 0], [], draws=10)
    with pytest.raises(ValueError, match="no null distribution"):
        market_scoring.best_segment_null([1, 0], [[0, 1]], draws=0)


def test_binomial_tail_is_tested_against_BREAKEVEN_not_a_coin_flip():
    """A 51% segment beats a coin flip and loses money. 120 of 235 is 51.06%.

    Against p0=0.5 that is mildly favourable; against breakeven it is not, and
    the default must be breakeven or the phase reports losers as winners.
    """
    against_coin = market_scoring.binomial_tail_p(120, 235, p0=0.5)
    against_vig = market_scoring.binomial_tail_p(120, 235)
    assert against_coin < 0.5
    assert against_vig > 0.5


def test_binomial_tail_is_exact_at_the_extremes():
    """P(X >= 0) is exactly 1, and P(X >= n) is exactly p0^n."""
    assert market_scoring.binomial_tail_p(0, 8, p0=0.5) == pytest.approx(1.0, rel=1e-12)
    assert market_scoring.binomial_tail_p(8, 8, p0=0.5) == pytest.approx(0.5 ** 8, rel=1e-12)


def test_binomial_tail_refuses_impossible_inputs():
    with pytest.raises(ValueError, match="no trials"):
        market_scoring.binomial_tail_p(0, 0)
    with pytest.raises(ValueError, match="outside"):
        market_scoring.binomial_tail_p(9, 8)
