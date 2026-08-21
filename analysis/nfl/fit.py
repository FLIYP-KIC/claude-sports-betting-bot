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
    """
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


def fit(
    observations: pl.DataFrame,
    schedules: pl.DataFrame,
    grid: tuple[state.FilterParams, ...] | None = None,
    tune: tuple[int, int] = TUNE_SEASONS,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    progress=None,
) -> FitResult:
    """Search ``grid`` on ``tune``, then score the winner once on ``holdout``."""
    assert_disjoint(tune, holdout)
    candidates = grid if grid is not None else parameter_grid()

    tuning_scores: dict[state.FilterParams, float] = {}
    for index, params in enumerate(candidates, start=1):
        tuning_scores[params] = score(observations, schedules, params, tune)
        if progress is not None:
            progress(index, len(candidates), params, tuning_scores[params])

    chosen = select(tuning_scores)
    return FitResult(
        params=chosen,
        tune=tuning_scores[chosen],
        # Computed AFTER the choice, from the chosen params alone. The holdout
        # never enters the ranking, which is the whole point of the module.
        holdout=score(observations, schedules, chosen, holdout),
        searched=len(candidates),
    )
