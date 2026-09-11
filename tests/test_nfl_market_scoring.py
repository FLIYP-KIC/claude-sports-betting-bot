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

    for key, frozen in _FROZEN_SCORE.items():
        assert scored[key] == frozen, f"{key} moved: {frozen} -> {scored[key]}"
    for got, frozen in zip(scored["pit"], _FROZEN_PIT):
        assert got == pytest.approx(frozen, abs=1e-11)
