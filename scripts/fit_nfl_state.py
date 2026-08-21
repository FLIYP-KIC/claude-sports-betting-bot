"""Fit the NFL state-space filter on 2016-2020, score it once on 2021-2025.

    python scripts/fit_nfl_state.py            # the full 300-point grid
    python scripts/fit_nfl_state.py --quick    # a coarse grid, for a smoke test

Report-only: it prints the chosen parameters and both scores, and writes
nothing. Promoting a result means editing state.FilterParams by hand, which is
deliberate — a fit that silently rewrites the model's defaults is a fit nobody
reviews.

The held-out score is computed once, for parameters already chosen on the
tuning window. See analysis/nfl/fit.py for why that direction is enforced by
the API rather than by care.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import nflreadpy as nfl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import backtest, fit, state  # noqa: E402

# pbp is loaded from here so the filter has a burn-in before the tuning window.
# Its score is insensitive to this: 0.3642 whether started in 1999, 2015 or
# 2020 — bounded memory is the property that makes the choice uninteresting.
HISTORY_FROM = 2014


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true",
                        help="a 4-point grid, to check the wiring cheaply")
    args = parser.parse_args()

    grid = (
        fit.parameter_grid((0.0003, 0.001), (1.2,), (0.7, 1.0), (0.005,))
        if args.quick else fit.parameter_grid()
    )
    last = fit.HOLDOUT_SEASONS[1]
    pbp = backtest.narrow(nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1))))
    observations = state.weekly_observations(pbp)
    schedules = nfl.load_schedules()

    def progress(index: int, total: int, params, score: float) -> None:
        if index % 25 == 0 or index == total:
            print(f"  {index:>4}/{total}  best so far this pass {score:+.4f}", flush=True)

    print(f"searching {len(grid)} candidates on {fit.TUNE_SEASONS}, "
          f"holding out {fit.HOLDOUT_SEASONS}\n")
    result = fit.fit(observations, schedules, grid=grid, progress=progress)

    print(f"\nsearched          {result.searched}")
    print(f"process_var       {result.params.process_var}")
    print(f"observation_var   {result.params.observation_var}")
    print(f"season_carryover  {result.params.season_carryover}")
    print(f"season_open_var   {result.params.season_open_var}")
    print(f"\ntune    r = {result.tune:+.4f}   {fit.TUNE_SEASONS}")
    print(f"HOLDOUT r = {result.holdout:+.4f}   {fit.HOLDOUT_SEASONS}")

    shipped = state.FilterParams()
    if result.params != shipped:
        print(f"\nNOTE: the fit differs from the shipped defaults ({shipped}).")
        print("Promote it by editing analysis/nfl/state.py, not from here.")


if __name__ == "__main__":
    main()
