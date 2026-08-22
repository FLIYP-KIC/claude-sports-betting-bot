"""Fit the rating edge to POINTS on 2016-2020, score it once on 2021-2025.

    python scripts/nfl_margin_fit.py

Report-only: it prints and writes nothing. Promoting a result means editing
margin.FITTED and MarginParams by hand, which is deliberate — the same
contract as scripts/fit_nfl_state.py.

WHAT IT ANSWERS, which correlation could not. corr(edge + c, result) is
identical for every c, so P2a-P2c could not see the home-field constant at all.
This prints the model's error in POINTS beside the market's, and then asks
whether home advantage varies by team once team strength is cancelled.

HISTORY_FROM IS 1999 AND IT MATTERS. The state filter is insensitive to it by
design, but the QB layer is not: a quarterback's career average depends on how
much of his career was loaded. Measured 2026-08-21, holding everything else
fixed — 2014: tune 0.3608 / holdout 0.3651. 1999: tune 0.3613 / holdout 0.3655,
which is what P2c recorded. Naming it here is how that stops being an
unrecorded input.
"""
from __future__ import annotations

import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import backtest, fit, margin, qb, state  # noqa: E402
from pipeline.nfl import nflverse  # noqa: E402

HISTORY_FROM = 1999

# The columns the QB layer reads. Selected explicitly because load_pbp returns
# 372 and carrying them all through two passes is what made a walk-forward
# take 48 minutes instead of 5.
QB_COLUMNS = ("season", "week", "posteam", "play_type",
              "passer_player_id", "qb_epa", "cpoe")

# Rejected candidates, priced so the rejection is reproducible rather than a
# claim in a notes file. The SELECTION was made on the tuning window by
# hfa_components; this table is a REPORT of what the holdout would have said,
# printed after the fact and never fed back into a choice.
PER_TEAM_SHRINKAGE = (0.25, 0.50, 1.00)


def _rated(pbp: pl.DataFrame, qb_pbp: pl.DataFrame) -> pl.DataFrame:
    """The shipped P2c model: state-space rating plus the QB adjustment."""
    return qb.apply_to(
        state.run_filter(state.weekly_observations(pbp)),
        qb.team_adjustment(qb_pbp),
    )


def _price(rated: pl.DataFrame, schedules: pl.DataFrame,
           seasons: tuple[int, int]) -> pl.DataFrame:
    games = backtest.evaluation_games(schedules, seasons=seasons)
    priced = backtest.rating_edges(games, lambda s, w: rated.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    # `location` is not something evaluation_games carries, and the neutral-site
    # candidate below needs it. Joined here rather than widening the harness,
    # because it is a property of the venue and not of the rating.
    return priced.join(schedules.select("game_id", "location"),
                       on="game_id", how="left", validate="1:1")


def _per_team_table(priced: pl.DataFrame, params: margin.MarginParams,
                    components: dict) -> pl.DataFrame:
    """Each team's fitted home edge, joined onto a frame by home and away."""
    edges = components["per_team"].select("team", "hfa")
    return (
        priced
        .join(edges.rename({"team": "home_team", "hfa": "_home_edge"}),
              on="home_team", how="left")
        .join(edges.rename({"team": "away_team", "hfa": "_away_edge"}),
              on="away_team", how="left")
    )


def main() -> None:
    nflverse.use_shared_cache()   # disk cache: see its docstring
    fit.assert_disjoint(fit.TUNE_SEASONS, fit.HOLDOUT_SEASONS)

    last = fit.HOLDOUT_SEASONS[1]
    print(f"loading pbp {HISTORY_FROM}-{last} ...", flush=True)
    raw = nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1)))
    rated = _rated(backtest.narrow(raw), raw.select(list(QB_COLUMNS)))
    del raw
    schedules = nfl.load_schedules()

    tune = _price(rated, schedules, fit.TUNE_SEASONS)
    holdout = _price(rated, schedules, fit.HOLDOUT_SEASONS)
    print(f"\ncorrelation   tune {backtest.correlation(tune):+.4f}   "
          f"holdout {backtest.correlation(holdout):+.4f}   "
          "(the metric that cannot see any of what follows)")

    params = margin.fit_scale(tune)
    print(f"\nFITTED on {fit.TUNE_SEASONS}, excluding "
          f"{margin.EMPTY_STADIUM_SEASONS}:")
    print(f"  hfa                {params.hfa:.4f}")
    print(f"  points_per_rating  {params.points_per_rating:.4f}\n")
    for label, priced in (("tune   ", tune), ("HOLDOUT", holdout)):
        print(backtest.format_points_summary(
            backtest.summarise_points(margin.predict(priced, params)), label))
        print()

    print("home advantage, with team strength cancelled "
          "(negative implied_true = no signal at all):")
    for label, priced in (("tune   ", tune), ("HOLDOUT", holdout)):
        c = margin.hfa_components(priced, params)
        print(f"  {label}  teams {c['teams']}  league {c['league']:+.3f}  "
              f"observed {c['observed']:6.3f}  sampling {c['sampling']:6.3f}  "
              f"implied_true {c['implied_true']:+7.3f}")

    print("\nrejected candidates on the HOLDOUT — a REPORT, not a selection.")
    print("The choice was made on the tuning window above, before this ran.")
    components = margin.hfa_components(tune, params)
    joined = _per_team_table(margin.predict(holdout, params), params, components)
    base_mae = backtest.mae(joined)
    base_rmse = backtest.rmse(joined)
    candidates = {
        "SHIPPED: constant hfa + scale": pl.col("predicted"),
        "no HFA at all (hfa = 0)": pl.col("predicted") - params.hfa,
    }
    for weight in PER_TEAM_SHRINKAGE:
        candidates[f"per-team HFA, shrink {weight:.2f}"] = (
            pl.col("predicted")
            + weight * (pl.col("_home_edge").fill_null(0.0)
                        - pl.col("_away_edge").fill_null(0.0))
        )
    # The one structurally certain dynamic term: a neutral site is not a home
    # game, so the constant should not apply. It is correct in principle and
    # worth 0.0006 of RMSE on the 23 holdout games that are played at one.
    candidates["neutral site -> hfa 0"] = (
        pl.when(pl.col("location") == "Neutral")
        .then(pl.col("predicted") - params.hfa)
        .otherwise(pl.col("predicted"))
    )
    candidates["MARKET (closing spread)"] = pl.col("spread_line")
    for label, expression in candidates.items():
        scored = joined.with_columns(expression.alias("_candidate"))
        m = backtest.mae(scored, "_candidate")
        r = backtest.rmse(scored, "_candidate")
        print(f"  {label:<32} MAE {m:7.4f} ({m - base_mae:+.4f})  "
              f"RMSE {r:7.4f} ({r - base_rmse:+.4f})")

    # Compared at the precision margin.FITTED actually records. The shipped
    # constants are rounded to four decimals — 1e-4 of a point, far below
    # anything a price can mean — while fit_scale returns full precision, so an
    # exact comparison can never be equal and the note would fire on every run.
    # A promotion note that always prints is a promotion note nobody reads.
    places = 4
    shipped = margin.MarginParams()
    if (shipped.hfa, shipped.points_per_rating) != (
            round(params.hfa, places), round(params.points_per_rating, places)):
        print(f"\nNOTE: the fit differs from the shipped defaults ({shipped}).")
        print("Promote it by editing analysis/nfl/margin.py, not from here.")


if __name__ == "__main__":
    main()
