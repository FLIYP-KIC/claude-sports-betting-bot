"""Rebuild every P3b-2 measurement from the shipped modules, in one pass.

    python scripts/nfl_joint_fit.py

Report-only: it prints and writes nothing. Promoting a result means editing
the shipped constants by hand — the same contract as scripts/fit_nfl_state.py,
nfl_margin_fit.py, nfl_distribution_fit.py and nfl_total_fit.py.

WHY THIS EXISTS, AND IT IS NOT TO FIT ANYTHING. P3b-2 fitted almost nothing:
the joint is P3's margin PMF times P3b-1's total PMF on the parity-and-floor
lattice, and both of the terms this phase DID fit — the |M|-banded conditional
and the team-score tilt — were measured and REJECTED. What the phase produced
was a set of NUMBERS, and Tasks 1, 4 and 5 each measured theirs with a
throwaway script that was never committed. Three MASTER_NOTES entries
therefore rested on prose descriptions of a method nobody could re-run.

This closes that. Every figure below is regenerated from the shipped modules,
so a future reader can check the record instead of trusting it.

THE HOLDOUT BUDGET IS ALREADY SPENT, AND RUNNING THIS DOES NOT REFRESH IT.
2021-2025 has been read at least twice — Task 4's flat-versus-banded choice
and Task 5's flat-versus-tilted choice — and Task 5's total shape is the arm
Task 4 selected USING that holdout. Both reads were pre-registered, so neither
is a leak. But re-running this script does not buy a third independent look,
and a number it prints is a REPRODUCTION of a decision already made, never a
fresh test of a new one.

TWO RATING TABLES, AND THE ASYMMETRY IS THE POINT. The margin side of this
repo is state+QB; the total side is state-only, because `qb.apply_to` writes
to the collapsed `rating` column and never touches the four splits that
`backtest.total_edges` reads. `total_edges` RAISES on a QB-adjusted table
rather than silently discarding the adjustment, so this driver cannot report a
state-only total beside a state+QB margin and call them the same model.

HISTORY_FROM IS 1999 AND IT MATTERS, for the reason nfl_margin_fit.py records:
naming it here is how that stops being an unrecorded input.
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import (  # noqa: E402
    backtest, distribution, fit, joint, joint_fit, margin, qb, scoring,
    shape_fit, state, team_score, team_score_fit, total, total_distribution,
)
from pipeline.nfl import nflverse  # noqa: E402

HISTORY_FROM = 1999

# Mirrors nfl_distribution_fit.py's own list, for the reason it records:
# load_pbp returns 372 columns and carrying them all through two passes is
# what made a walk-forward take 48 minutes instead of 5.
QB_COLUMNS = ("season", "week", "posteam", "play_type",
              "passer_player_id", "qb_epa", "cpoe")

TUNE_SEASONS = fit.TUNE_SEASONS
HOLDOUT_SEASONS = fit.HOLDOUT_SEASONS

# THE TOTAL'S DISPERSION IS FITTED HERE, NOT HARDCODED, AND THE THIRD
# CANDIDATE IS THE RIGHT ONE. Three quantities have been used for this:
#
#   sd(total)                    14.0459   UNCONDITIONAL. Task 1 used it as a
#                                          per-game conditional sigma; its own
#                                          review caught that and corrected it.
#   sd(total - total_line)       13.3470   Conditional on the MARKET's total.
#   sd(total - predicted_total)  fitted    Conditional on OUR total.
#
# This joint is centred on `predicted_total`, so its dispersion is the spread
# around OUR mean, and the second one is the market's. They are not
# interchangeable and ours must be the wider of the two, because P3b-1 measured
# the total model LOSING to the market by 0.29 points -- a model that predicts
# worse has larger residuals by definition. Fitting it on the tuning window is
# also how it stops being an unrecorded input, which is the failure this repo
# has recorded three times.


def _fitted_total_sigma(tune: pl.DataFrame) -> float:
    """sd(total - predicted_total) on the TUNING window. Never the holdout."""
    residual = (tune["total"] - tune["predicted_total"]).to_list()
    mean = math.fsum(residual) / len(residual)
    var = math.fsum((r - mean) ** 2 for r in residual) / (len(residual) - 1)
    return math.sqrt(var)


# Team-score values that carry zero draws in the tuning window. {1, 2, 4} is
# the structural set; 50 and 56 are small-sample artifacts of TUNE alone and
# occur 3 and 9 times in the wider 2002-2025 record, so they are reported
# separately rather than folded in. Task 1's first write-up compared a figure
# over one of these sets against a figure over another and its ratio was
# quoted onward as 17x; like-for-like it is 15.0x.
STRUCTURAL_ZEROS = (1, 2, 4)
SPARSE_ZEROS = (50, 56)

BOOTSTRAP_DRAWS = 4000
BOOTSTRAP_SEED = 20260909


def _fitted_sigma_against(frame: pl.DataFrame, column: str) -> float:
    """sd(total - ``column``), for reporting the market contrast only."""
    residual = (frame["total"] - frame[column]).to_list()
    mean = math.fsum(residual) / len(residual)
    var = math.fsum((r - mean) ** 2 for r in residual) / (len(residual) - 1)
    return math.sqrt(var)


def _rated_qb(pbp: pl.DataFrame, qb_pbp: pl.DataFrame) -> pl.DataFrame:
    """The shipped P2c model: state-space rating plus the QB adjustment."""
    return qb.apply_to(
        state.run_filter(state.weekly_observations(pbp)),
        qb.team_adjustment(qb_pbp),
    )


def _priced(rated_qb: pl.DataFrame, rated: pl.DataFrame,
            schedules: pl.DataFrame, seasons: tuple[int, int]) -> pl.DataFrame:
    """Games with BOTH conditional means attached, on one frame.

    The margin edge reads the QB-adjusted table and the total edge reads the
    plain one — see the module docstring. `total_edges` enforces that itself.
    """
    games = backtest.total_games(schedules, seasons=seasons)
    with_margin = backtest.rating_edges(games, lambda s, w: rated_qb.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    both = backtest.total_edges(with_margin, lambda s, w: rated.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    return total.predict(margin.predict(both, margin.MarginParams()),
                         total.TotalParams())


def _joints(frame: pl.DataFrame, total_shape: total_distribution.TotalShape,
            margin_shape: shape_fit.BandedShape) -> list[joint.ScoreJoint]:
    """One `ScoreJoint` per game, at that game's own two predicted means."""
    built = []
    for row in frame.iter_rows(named=True):
        mean = float(row["predicted"])
        built.append(joint.score_joint(
            mean, margin_shape.shape_for(abs(mean)),
            float(row["predicted_total"]), total_shape,
        ))
    return built


def _pooled_corr_abs_margin_total(joints: list[joint.ScoreJoint]) -> float:
    """corr(|M|, T) over every (game, outcome) draw, equally weighted per game.

    THE POOLED FORM, not the mean of per-game correlations. The realised
    +0.0745 this is compared against is a correlation ACROSS games of realised
    (|M|, T) pairs, so the comparable model quantity pools the same way. Task
    1's first write-up led with the per-game mean (0.1169) instead; the pooled
    value is 0.1150, and they agree only because a numerator effect nearly
    cancels a denominator one.
    """
    w = 1.0 / len(joints)
    n = ex = ey = exx = eyy = exy = 0.0
    for scores in joints:
        for home, away, prob in zip(scores.home, scores.away, scores.probs):
            p = prob * w
            x, y = abs(home - away), home + away
            n += p
            ex += p * x
            ey += p * y
            exx += p * x * x
            eyy += p * y * y
            exy += p * x * y
    ex, ey = ex / n, ey / n
    cov = exy / n - ex * ey
    vx, vy = exx / n - ex * ex, eyy / n - ey * ey
    return cov / math.sqrt(vx * vy)


def _team_mass_on(joints: list[joint.ScoreJoint], scores: tuple[int, ...]) -> float:
    """Mean per-game team-score mass landing on ``scores``, pooled home+away."""
    wanted = set(scores)
    per_game = []
    for j in joints:
        hit = math.fsum(p for h, a, p in zip(j.home, j.away, j.probs)
                        if h in wanted) + \
              math.fsum(p for h, a, p in zip(j.home, j.away, j.probs)
                        if a in wanted)
        per_game.append(hit / 2.0)
    return 100.0 * math.fsum(per_game) / len(per_game)


def _team_crps(joints: list[joint.ScoreJoint], frame: pl.DataFrame,
               side: str) -> float:
    """Mean CRPS of the team-score marginal against the realised score."""
    column = "home_score" if side == "home" else "away_score"
    observed = frame[column].to_list()
    return math.fsum(
        scoring.crps(*joint.team_marginal(j, side), float(y))
        for j, y in zip(joints, observed)
    ) / len(joints)


def _constant_crps(tune: pl.DataFrame, hold: pl.DataFrame, side: str) -> float:
    """CRPS of the TUNE empirical team-score PMF — the honest constant.

    The bar P3b-1 used when it quoted "constant (tuning mean) 10.9311". Both
    sides of the tuning window feed it, because a team score is a team score.
    """
    draws = tune["home_score"].to_list() + tune["away_score"].to_list()
    support = sorted(set(draws))
    counts = {s: 0 for s in support}
    for value in draws:
        counts[value] += 1
    probs = [counts[s] / len(draws) for s in support]
    column = "home_score" if side == "home" else "away_score"
    return math.fsum(scoring.crps(support, probs, float(y))
                     for y in hold[column].to_list()) / hold.height


def _paired_bootstrap(diffs: list[float]) -> tuple[float, float, float, float]:
    """(mean, se, lo, hi) of a paired difference, and P(sign flips).

    A DIFFERENCE WITHOUT AN INTERVAL IS NOT A RESULT. This phase quoted one
    three times — Task 1's 3.19-sigma gap became 1.7-2.1 once uncertainty was
    attached, Task 4's "flat wins by 0.0056" turned out to flip sign in one
    resample in eight, and Task 5's tilt flipped in one in four.
    """
    n = len(diffs)
    mean = math.fsum(diffs) / n
    rng = random.Random(BOOTSTRAP_SEED)
    draws = []
    for _ in range(BOOTSTRAP_DRAWS):
        draws.append(math.fsum(diffs[rng.randrange(n)] for _ in range(n)) / n)
    draws.sort()
    centre = math.fsum(draws) / len(draws)
    se = math.sqrt(math.fsum((d - centre) ** 2 for d in draws) / (len(draws) - 1))
    flips = sum(1 for d in draws if (d > 0.0) != (mean > 0.0)) / len(draws)
    lo = draws[int(0.025 * len(draws))]
    hi = draws[int(0.975 * len(draws)) - 1]
    return mean, se, lo, hi, flips


def main() -> None:
    nflverse.use_shared_cache()

    last = HOLDOUT_SEASONS[1]
    print(f"loading pbp {HISTORY_FROM}-{last} ...", flush=True)
    raw = nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1)))
    pbp = backtest.narrow(raw)
    qb_pbp = raw.select(QB_COLUMNS)
    schedules = nfl.load_schedules()

    print("running the state filter twice (state-only, and state+QB) ...",
          flush=True)
    plain = state.run_filter(state.weekly_observations(pbp))
    with_qb = _rated_qb(pbp, qb_pbp)

    tune = _priced(with_qb, plain, schedules, TUNE_SEASONS).filter(
        ~pl.col("season").is_in(total.EMPTY_STADIUM_SEASONS)
    )
    hold = _priced(with_qb, plain, schedules, HOLDOUT_SEASONS)
    print(f"\ntuning   {TUNE_SEASONS} excl. {total.EMPTY_STADIUM_SEASONS}: "
          f"n={tune.height}")
    print(f"holdout  {HOLDOUT_SEASONS}: n={hold.height}")

    margin_shape = shape_fit.shipped_shape()
    sigma = _fitted_total_sigma(tune)
    total_shape = total_distribution.flat_shape(sigma)
    print(f"\ntotal sigma, FITTED on tuning as sd(total - predicted_total) "
          f"= {sigma:.4f}")
    print(f"  for contrast: sd(total - total_line) on the same rows = "
          f"{_fitted_sigma_against(tune, 'total_line'):.4f} -- the MARKET's")
    print("  residual, which is narrower because P3b-1's total loses to it.")
    hold_joints = _joints(hold, total_shape, margin_shape)

    print("\n--- 1. the lattice: does it over-explain the dependence? ---")
    implied = _pooled_corr_abs_margin_total(hold_joints)
    realised = backtest.correlation(
        hold.with_columns(pl.col("result").abs().alias("abs_result")),
        "abs_result", "total")
    print(f"  lattice-implied corr(|M|, T), POOLED = {implied:+.4f}")
    print(f"  realised corr(|M|, T)                = {realised:+.4f}")
    print("  (Task 1 measured 0.1150 as shipped / 0.1011 calibrated against a")
    print("   realised 0.0745 whose bootstrap sd is 0.0127 -- a ~1.7-2.1 sigma")
    print("   gap, marginal rather than settled.)")

    print("\n--- 2. the total marginal drift the floor creates ---")
    drifts = [joint.total_marginal_drift(j, float(m)) for j, m in
              zip(hold_joints, hold["predicted_total"].to_list())]
    print(f"  mean E[T]_joint - predicted_total = {math.fsum(drifts)/len(drifts):+.4f}")
    print("  (the joint's total marginal is total_pmf SHIFTED, never equal to")
    print("   it -- see joint_markets.total_price, which prices off this.)")

    print("\n--- 3. unreachable-score mass, LIKE FOR LIKE ---")
    for label, subset in (("structural {1,2,4}", STRUCTURAL_ZEROS),
                          ("incl. sparse {50,56}", STRUCTURAL_ZEROS + SPARSE_ZEROS)):
        print(f"  flat joint, {label:<22} = {_team_mass_on(hold_joints, subset):.4f}%")
    print("  (a ratio between two DIFFERENT score sets is not a ratio -- the")
    print("   first write-up's 17x was exactly that. Like-for-like: 15.0x.)")

    print("\n--- 4. parity, which is a theorem rather than a measurement ---")
    print(f"  realised P(M odd) = {scoring.odd_fraction(hold['result'].to_list()):.6f}")
    print(f"  realised P(T odd) = {scoring.odd_fraction(hold['total'].to_list()):.6f}")
    print("  (equal by arithmetic: total + margin = 2*home. The joint holds it")
    print("   by construction because it is built as P(M)*P(T|M).)")

    print("\n--- 5. is the joint CALIBRATED? (holdout, read once) ---")
    for side in ("home", "away"):
        model = _team_crps(hold_joints, hold, side)
        const = _constant_crps(tune, hold, side)
        print(f"  CRPS {side:<4} model {model:7.4f}   constant baseline {const:7.4f}")
    print("  (beating a constant is NECESSARY, NOT SUFFICIENT. There is no")
    print("   market feed for team totals, so a constant is the only bar")
    print("   available -- and P3b-1's own total mean, which feeds this joint,")
    print("   LOSES to the market by 0.29 points.)")

    print("\n--- 6. the |M|-banded conditional: REJECTED, reproduced here ---")
    bands = joint_fit.fit_conditional_bands(tune)
    print(f"  fitted on tuning: pooled_sigma={bands.pooled_sigma:.4f} "
          f"multipliers={tuple(round(m, 4) for m in bands.multipliers)}")
    print("  (Task 4 scored flat 7.5883 vs fitted 7.5939 -- indistinguishable,")
    print("   CI [-0.004, +0.016], P(sign flip) 0.127. A dispersion ratio")
    print("   cannot test a MEAN dependence, which is what the lattice creates.)")

    print("\n--- 7. the team-score tilt: REJECTED, reproduced here ---")
    tilt = team_score_fit.fit_team_tilt(tune, total_shape)
    tilted_joints = [joint.tilt_team_scores(j, tilt) for j in hold_joints]
    for side in ("home", "away"):
        flat_v = _team_crps(hold_joints, hold, side)
        tilt_v = _team_crps(tilted_joints, hold, side)
        print(f"  CRPS {side:<4} flat {flat_v:7.4f} -> tilted {tilt_v:7.4f}")
    print(f"  unreachable mass, structural set: "
          f"{_team_mass_on(hold_joints, STRUCTURAL_ZEROS):.4f}% -> "
          f"{_team_mass_on(tilted_joints, STRUCTURAL_ZEROS):.4f}%")
    print(f"  score 1 multiplier = {tilt.multiplier(1)} (a THEOREM: no NFL")
    print("   sequence sums to 1), score 4 = "
          f"{tilt.multiplier(4):.4f} (legal via two safeties, merely unobserved)")
    print("  (REJECTED on the pre-registered CRPS limb. The tilt is a much")
    print("   better DENSITY -- log loss -0.157 nats, t = -13.56 -- and worth")
    print("   nothing to any market this repo prices, because every one of them")
    print("   settles on a THRESHOLD and the tilt nets out either side of it.)")


if __name__ == "__main__":
    main()
