"""Fitting the filter's four parameters without fitting them on the answer.

THE FAILURE THIS PREVENTS has already happened once here: P2a's headline 0.903
was measured on the same games it described, and the unadjusted rating scored
0.9002 on that identical metric — so the number could not distinguish the model
from doing nothing. A parameter chosen on the games it is later reported on is
the same mistake wearing different clothes.

So the windows are disjoint and the API enforces the direction of information:
``select`` is handed tuning scores and nothing else, and the held-out score is
computed exactly once, for parameters already chosen. There is no code path in
which a holdout score can influence a selection.

WEEKS 2-18 IS THE OBJECTIVE, week 1 is reported and never optimised.
Correlation is scale-invariant and a week-1 rating is precisely the previous
end-state times the carryover, so the carryover barely moves week 1 at all —
measured spread across carryover 0.3 to 1.0 on the tuning window: 0.0008, on
n=79. Fitting a parameter against a metric that cannot see it selects noise.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

import polars as pl

from . import backtest, state

# The grid actually searched. Recorded as module constants so a default that
# drifts outside what was searched is a test failure rather than a footnote.
PROCESS_VAR = (0.0001, 0.0003, 0.0005, 0.001)
OBSERVATION_VAR = (0.3, 0.6, 1.2, 2.5, 5.0)
SEASON_CARRYOVER = (0.4, 0.55, 0.7, 0.85, 1.0)
SEASON_OPEN_VAR = (0.005, 0.02, 0.08)

TUNE_SEASONS = (2016, 2020)
HOLDOUT_SEASONS = (2021, 2025)

# What the search actually chose on 2026-08-21, recorded so that the shipped
# default cannot drift away from the fit without a test failing. Membership in
# the grid is not enough: 0.0005 is IN the grid, and 0.0005 is precisely the
# hand-picked value the model's docstring disavows as holdout-peeked.
FITTED = {
    "process_var": 0.0003,
    "observation_var": 1.2,
    "season_carryover": 0.70,
    "season_open_var": 0.005,
    "tune": 0.3581,
    "holdout": 0.3642,
}

# Seasons of play the filter needs before the tuning window so its state is
# warm rather than still opening from zero. Measured on the TUNING window,
# which is the one the choice is made on: starting at 1999, 2010 or 2014 gives
# 0.358147 / 0.358146 / 0.358144, but starting at 2015 — one season of burn-in
# — gives 0.356911. Two seasons is enough; one is not.
MIN_BURN_IN_SEASONS = 2


@dataclass(frozen=True)
class FitResult:
    """What was chosen, on what, and what it then scored on unseen games."""

    params: state.FilterParams
    tune: float
    holdout: float
    searched: int


def parameter_grid(
    process_var=PROCESS_VAR,
    observation_var=OBSERVATION_VAR,
    season_carryover=SEASON_CARRYOVER,
    season_open_var=SEASON_OPEN_VAR,
) -> tuple[state.FilterParams, ...]:
    """Every combination that will be searched."""
    return tuple(
        state.FilterParams(q, r, carry, p0)
        for q, r, carry, p0 in itertools.product(
            process_var, observation_var, season_carryover, season_open_var
        )
    )


def assert_disjoint(tune: tuple[int, int], holdout: tuple[int, int]) -> None:
    """Raise unless the two windows share no season.

    An overlap of even one season leaks the answer into the choice, and it
    does so invisibly — the reported number simply comes out flatteringly high.

    A BACKWARDS window is rejected first, because `range(2025, 2022)` is empty
    and an empty set overlaps nothing: written the wrong way round, the two
    identical windows (2025, 2021) and (2021, 2025) passed this check. A guard
    that a typo can turn into a no-op is worse than no guard, because it still
    reads like one.
    """
    for label, window in (("tune", tune), ("holdout", holdout)):
        if window[0] > window[1]:
            raise ValueError(
                f"{label} window {window} runs backwards. Its season range is "
                "empty, so every disjointness test against it passes vacuously."
            )
    shared = set(range(tune[0], tune[1] + 1)) & set(range(holdout[0], holdout[1] + 1))
    if shared:
        raise ValueError(
            f"tuning window {tune} and holdout window {holdout} share seasons "
            f"{sorted(shared)}. Parameters chosen on a season may not be "
            "reported on it."
        )


def select(tuning_scores: dict[state.FilterParams, float]) -> state.FilterParams:
    """The best parameters by TUNING score.

    Takes a mapping rather than a frame of everything so it is structurally
    incapable of seeing a holdout column. Ties break on the first candidate in
    grid order, which keeps the choice deterministic.
    """
    if not tuning_scores:
        raise ValueError("no candidates were scored")
    nan_scored = [p for p, score in tuning_scores.items() if score != score]
    if nan_scored:
        # max() keeps the FIRST element when every comparison is False, which
        # is what NaN makes them. Measured: a NaN enumerated first wins the
        # whole search outright; the same NaN enumerated last loses. Whether a
        # parameter set wins must not depend on where it sits in the grid.
        raise ValueError(
            f"{len(nan_scored)} candidate(s) scored NaN, e.g. {nan_scored[0]}. "
            "NaN compares False against everything, so max() would select or "
            "skip it purely by position in the grid."
        )
    return max(tuning_scores, key=lambda p: (tuning_scores[p], ))


def score(
    observations: pl.DataFrame,
    schedules: pl.DataFrame,
    params: state.FilterParams,
    seasons: tuple[int, int],
) -> float:
    """Walk-forward correlation on ``seasons``, weeks 2-18."""
    states = state.run_filter(observations, params)
    games = backtest.evaluation_games(schedules, seasons=seasons)
    priced = backtest.rating_edges(games, lambda s, w: states.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    return backtest.correlation(priced)


def assert_warm(observations: pl.DataFrame, tune: tuple[int, int],
                min_burn_in: int = MIN_BURN_IN_SEASONS) -> None:
    """Raise unless the filter has enough history before ``tune`` opens.

    Lives here, beside the constant that names it, rather than in the script.
    It used to be arithmetic on two constants inside
    ``scripts/fit_nfl_state.py`` — a file with no behavioural test — and it is
    the ONLY thing separating the honest fit from the flattering one:
    measured, at zero or one season of burn-in the search selects
    ``process_var=0.0005`` and reports a holdout of 0.364932, which is exactly
    the hand-picked number this phase disavows. At two or more it selects
    0.0003 and reports 0.3642.

    A guard that important belongs against the DATA, not against a constant a
    caller may not use.
    """
    if observations is None or observations.is_empty():
        return  # nothing to measure; the caller supplied no history
    if "season" not in observations.columns:
        return
    earliest = observations["season"].min()
    burn_in = tune[0] - earliest
    if burn_in < min_burn_in:
        raise ValueError(
            f"observations start in {earliest} and the tuning window opens in "
            f"{tune[0]}, leaving {burn_in} season(s) of burn-in; "
            f"{min_burn_in} are needed. The fit would be made on a filter that "
            "is still opening from zero, which measurably changes which "
            "parameters win."
        )


def fit(
    observations: pl.DataFrame,
    schedules: pl.DataFrame,
    grid: tuple[state.FilterParams, ...] | None = None,
    tune: tuple[int, int] = TUNE_SEASONS,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    min_burn_in: int = MIN_BURN_IN_SEASONS,
    progress=None,
) -> FitResult:
    """Search ``grid`` on ``tune``, then score the winner once on ``holdout``."""
    assert_disjoint(tune, holdout)
    assert_warm(observations, tune, min_burn_in)
    candidates = grid if grid is not None else parameter_grid()

    tuning_scores: dict[state.FilterParams, float] = {}
    unscoreable: list[state.FilterParams] = []
    for index, params in enumerate(candidates, start=1):
        try:
            tuning_scores[params] = score(observations, schedules, params, tune)
        except ValueError as e:
            # A candidate that cannot be scored LOSES; it does not kill a
            # four-minute search after 299 others have been priced. Degenerate
            # corners are reachable precisely because parameter_grid() takes
            # arguments so the grid can be widened. Reported, never silent.
            unscoreable.append(params)
            print(f"  [fit] unscoreable, dropped: {params} — {e}")
            continue
        if progress is not None:
            progress(index, len(candidates), params, tuning_scores[params])

    chosen = select(tuning_scores)
    return FitResult(
        params=chosen,
        tune=tuning_scores[chosen],
        # Computed AFTER the choice, from the chosen params alone. The holdout
        # never enters the ranking, which is the whole point of the module.
        holdout=score(observations, schedules, chosen, holdout),
        # What was actually RANKED, not what was handed in. FilterParams is a
        # frozen dataclass and therefore value-keyed, so duplicates in a grid
        # collapse into one dict entry; reporting len(candidates) would claim
        # work that never happened.
        searched=len(tuning_scores),
    )
