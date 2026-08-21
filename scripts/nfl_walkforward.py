# scripts/nfl_walkforward.py
"""Walk-forward evaluation of an NFL rating against realised margin.

    python scripts/nfl_walkforward.py                       # both raters
    python scripts/nfl_walkforward.py --rater batch --history 2021
    python scripts/nfl_walkforward.py --seasons 2016 2020   # the tuning window

WHY --history IS REQUIRED FOR THE BATCH RATER. `ratings_as_of` rates whatever
plays it is handed, and that choice moves the answer by 0.14 of correlation —
more than twenty times what the opponent adjustment itself is worth. P2a's
0.2596 came from a fixed 2021-2025 window that was never recorded anywhere.
Naming it on the command line is how that stops being possible.

The state-space rater ignores --history by design: its memory is bounded by
its own parameters, and the score is identical whether it starts in 1999 or
2020 (measured, to four decimals).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import asof, backtest, ratings, state  # noqa: E402
from pipeline.nfl import nflverse  # noqa: E402


def _batch_rater(pbp: pl.DataFrame):
    """The P2a baseline: re-solve the fixed point over everything handed in."""
    def rate(season: int, week: int) -> pl.DataFrame:
        return ratings.team_rating(
            ratings.opponent_adjusted(asof.plays_through(pbp, season, week))
        )
    return rate


def _state_rater(pbp: pl.DataFrame):
    """The P2b filter: one forward pass, then look up each week."""
    states = state.run_filter(state.weekly_observations(pbp))
    def rate(season: int, week: int) -> pl.DataFrame:
        return states.filter(
            (pl.col("season") == season) & (pl.col("week") == week)
        )
    return rate


def main() -> None:
    nflverse.use_shared_cache()   # disk cache: see its docstring
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rater", choices=("batch", "state", "both"), default="both")
    parser.add_argument("--seasons", nargs=2, type=int, default=list(backtest.DEFAULT_SEASONS),
                        metavar=("FROM", "TO"), help="games to evaluate")
    parser.add_argument("--history", type=int, default=None, metavar="SEASON",
                        help="earliest pbp season the rater may see; "
                             "defaults to the first evaluated season")
    args = parser.parse_args()

    first, last = args.seasons
    history = args.history if args.history is not None else first
    pbp = backtest.narrow(nfl.load_pbp(seasons=list(range(history, last + 1))))
    games = backtest.evaluation_games(nfl.load_schedules(), seasons=(first, last))

    raters = {"batch": _batch_rater, "state": _state_rater}
    chosen = raters if args.rater == "both" else {args.rater: raters[args.rater]}
    print(f"evaluating {first}-{last} on pbp from {history}\n")
    for name, build in chosen.items():
        summary = backtest.summarise(backtest.rating_edges(games, build(pbp)))
        print(backtest.format_summary(summary, name))
        print()


if __name__ == "__main__":
    main()
