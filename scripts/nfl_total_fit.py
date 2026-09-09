"""Fit the TOTAL mean, answer the pace question, and score once on the holdout.

    python scripts/nfl_total_fit.py

Report-only: it prints and writes nothing. Promoting a result means editing
`total.FITTED` and the shipped defaults by hand — the same contract as
scripts/fit_nfl_state.py, nfl_margin_fit.py and nfl_distribution_fit.py.

WHAT IT ANSWERS. Three things, in order of how much they matter.

  1. Does the total-direction contraction of the state carry signal at all?
     If corr(total_edge, total) is nothing on the TUNING window, the phase
     stops here and says so rather than dressing up a null.
  2. Does a PACE term earn its place? The filter tracks four per-play
     EFFICIENCY slots and uses `plays` only as its Kalman update weight, so
     an efficiency-only contraction is blind to pace. Margin is roughly
     pace-invariant — both teams get about the same drives, so it cancels in
     a difference — but a total is efficiency TIMES pace. Measured
     2026-09-08: corr(plays, total) = 0.3282, R^2 = 0.108. Both variants are
     fitted and both are reported; neither is chosen silently.
  3. Does the total model beat the market? Held out on 2021-2025 against
     `total_line`, which was settled as a CLOSING total on 2026-09-08.

NO QB LAYER, AND THAT IS ENFORCED RATHER THAN REMEMBERED. `qb.apply_to` adds
`qb_adjustment` to the collapsed `rating` column and never touches the four
splits, so the total contraction cannot see it — measured over 961 games,
`total_edge` is bit-identical with and without it. `backtest.total_edges`
RAISES on a table carrying a non-zero adjustment, so this driver cannot
accidentally report a state-only total against P2d's state+QB baseline and
call the comparison honest. The margin side of this repo is state+QB; the
total side is state-only, and that asymmetry is stated, not hidden.

THE PACE TERM IS POINT-IN-TIME OR IT IS A LEAK. Plays per game are averaged
over a team's games STRICTLY BEFORE the week being priced, which is the same
discipline `state.run_filter` applies to the ratings themselves. A season
average computed over the whole season would know the future of every game it
prices.

HISTORY_FROM IS 1999 AND IT MATTERS, for the reason nfl_margin_fit.py records:
naming it here is how that stops being an unrecorded input. The state filter
is insensitive to it; nothing here uses the QB layer, which is the part that
was not.
"""
from __future__ import annotations

import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import backtest, fit, state, total  # noqa: E402
from pipeline.nfl import nflverse  # noqa: E402

HISTORY_FROM = 1999

# Mirrors fit.TUNE_SEASONS / fit.HOLDOUT_SEASONS. Stated rather than implied so
# the disjointness assertion below is legible at the call site.
TUNE_SEASONS = fit.TUNE_SEASONS
HOLDOUT_SEASONS = fit.HOLDOUT_SEASONS


def team_pace(pbp: pl.DataFrame) -> pl.DataFrame:
    """Plays per game per team, using only games STRICTLY BEFORE each week.

    A season average would know the future of every game it prices. This is a
    cumulative mean over prior weeks within the season, which is the same
    point-in-time discipline `run_filter` applies to the ratings.

    Returns one row per (season, week, team) carrying `pace`, the team's mean
    offensive plays per game to date. Week 1 has no prior games and is absent;
    the benchmark starts at week 2 for the same reason.
    """
    per_game = (
        pbp.filter(pl.col("play_type").is_in(["pass", "run"]))
        .group_by(["season", "week", "posteam"])
        .agg(pl.len().alias("plays"))
        .rename({"posteam": "team"})
        .drop_nulls("team")
        .sort(["season", "team", "week"])
    )
    return (
        per_game.with_columns(
            pl.col("plays")
            .cum_sum()
            .over(["season", "team"])
            .sub(pl.col("plays"))
            .alias("_prior_plays"),
            pl.col("plays").cum_count().over(["season", "team"]).sub(1).alias("_prior_games"),
        )
        .filter(pl.col("_prior_games") > 0)
        .with_columns((pl.col("_prior_plays") / pl.col("_prior_games")).alias("pace"))
        .select("season", "week", "team", "pace")
    )


def priced(rated: pl.DataFrame, schedules: pl.DataFrame,
           seasons: tuple[int, int]) -> pl.DataFrame:
    """Games in ``seasons`` with the total contraction attached."""
    games = backtest.total_games(schedules, seasons=seasons)
    return backtest.total_edges(games, lambda s, w: rated.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))


def with_pace(frame: pl.DataFrame, pace: pl.DataFrame) -> pl.DataFrame:
    """``frame`` plus `game_pace`, the two teams' prior plays-per-game summed.

    Summed rather than averaged because a total is produced by both offenses,
    and dropped rather than defaulted when either team has no prior week: a
    zero would read as 'this team runs no plays' and drag the fit toward it.
    """
    home = pace.rename({"team": "home_team", "pace": "home_pace"})
    away = pace.rename({"team": "away_team", "pace": "away_pace"})
    return (
        frame.join(home, on=["season", "week", "home_team"], how="inner")
        .join(away, on=["season", "week", "away_team"], how="inner")
        .with_columns((pl.col("home_pace") + pl.col("away_pace")).alias("game_pace"))
    )


def fit_with_pace(frame: pl.DataFrame) -> tuple[float, float, float]:
    """Least squares of total on (total_edge, game_pace). Returns (b0, b1, b2).

    Two predictors, solved by the normal equations on centred columns rather
    than by pulling in a regression dependency for six numbers.
    """
    y = frame["total"].to_numpy()
    x1 = frame["total_edge"].to_numpy()
    x2 = frame["game_pace"].to_numpy()
    import numpy as np

    design = np.column_stack([np.ones_like(x1), x1, x2])
    coefficients, *_ = np.linalg.lstsq(design, y, rcond=None)
    return tuple(float(c) for c in coefficients)


def mae(predicted, actual) -> float:
    return float(sum(abs(p - a) for p, a in zip(predicted, actual)) / len(actual))


def main() -> None:
    nflverse.use_shared_cache()   # disk cache: see its docstring
    fit.assert_disjoint(TUNE_SEASONS, HOLDOUT_SEASONS)

    schedules = nfl.load_schedules()
    # The HOLDOUT end, not the schedules max. `load_schedules()` already
    # carries the 2026 fixtures while `load_pbp()` refuses any season past the
    # one that has been played, so taking the max raises. The shipped drivers
    # (nfl_margin_fit, nfl_distribution_fit) both key off the holdout for this
    # reason, and it is also far cheaper: nothing here scores past 2025.
    last = HOLDOUT_SEASONS[1]
    print(f"loading pbp {HISTORY_FROM}-{last} ...", flush=True)
    raw = nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1)))
    pbp = backtest.narrow(raw)

    print("running the state filter (no QB layer -- see the module docstring) ...",
          flush=True)
    rated = state.run_filter(state.weekly_observations(pbp))

    tune = priced(rated, schedules, TUNE_SEASONS)
    hold = priced(rated, schedules, HOLDOUT_SEASONS)
    print(f"\ntuning   {TUNE_SEASONS}: n={tune.height}")
    print(f"holdout  {HOLDOUT_SEASONS}: n={hold.height}")

    print("\n--- 1. does the contraction carry signal, on TUNING only? ---")
    r_tune = backtest.correlation(tune, "total_edge", "total")
    print(f"  corr(total_edge, total)      = {r_tune:+.4f}")
    print(f"  corr(total_edge, total_line) = "
          f"{backtest.correlation(tune, 'total_edge', 'total_line'):+.4f}")

    params = total.fit_scale(tune)
    print(f"\n  fitted on tuning: base={params.base:.4f} "
          f"points_per_rating={params.points_per_rating:+.4f}")

    print("\n--- 2. does a PACE term earn its place? (tuning fit, holdout score) ---")
    pace = team_pace(pbp)
    tune_pace = with_pace(tune, pace)
    hold_pace = with_pace(hold, pace)
    b0, b1, b2 = fit_with_pace(
        tune_pace.filter(~pl.col("season").is_in(total.EMPTY_STADIUM_SEASONS))
    )
    print(f"  tuning rows with pace: {tune_pace.height} of {tune.height}")
    print(f"  total = {b0:.4f} + {b1:+.4f}*total_edge + {b2:+.4f}*game_pace")

    print("\n--- 3. HELD OUT on 2021-2025, scored once ---")
    predicted = total.predict(hold, params)
    model_mae = mae(predicted["predicted_total"].to_list(), hold["total"].to_list())
    market_mae = mae(hold["total_line"].to_list(), hold["total"].to_list())
    base_mae = mae([tune["total"].mean()] * hold.height, hold["total"].to_list())

    pace_pred = [b0 + b1 * e + b2 * p for e, p in
                 zip(hold_pace["total_edge"].to_list(), hold_pace["game_pace"].to_list())]
    pace_mae = mae(pace_pred, hold_pace["total"].to_list())
    market_mae_pace = mae(hold_pace["total_line"].to_list(), hold_pace["total"].to_list())

    print(f"  efficiency only   MAE {model_mae:8.4f}   n={hold.height}")
    print(f"  efficiency + pace MAE {pace_mae:8.4f}   n={hold_pace.height}")
    print(f"  MARKET total_line MAE {market_mae:8.4f}   n={hold.height}")
    print(f"  market, pace rows MAE {market_mae_pace:8.4f}   n={hold_pace.height}")
    print(f"  constant (tuning mean) MAE {base_mae:8.4f}")
    print(f"\n  corr(total_edge, total) held out = "
          f"{backtest.correlation(hold, 'total_edge', 'total'):+.4f}")
    print(f"  model - market = {model_mae - market_mae:+.4f} points per game")
    print(f"  pace  - market = {pace_mae - market_mae_pace:+.4f} points per game")


if __name__ == "__main__":
    main()
