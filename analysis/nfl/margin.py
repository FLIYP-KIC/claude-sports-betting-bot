"""Rating edge -> expected margin, in POINTS: the scale, and the constant on top.

WHY THIS EXISTS. Every number P2a through P2c reported is a CORRELATION, and
correlation is invariant under ``x -> a*x + b`` for a > 0. That was deliberate
— those phases modelled ordering, not points. But it means the instrument
could not see either of the two quantities this module supplies:

    margin = hfa + points_per_rating * edge

because ``points_per_rating`` is exactly that ``a`` and ``hfa`` is exactly that
``b``. Measured on the shipped model over the held-out 2021-2025,
corr(edge + c, result) is +0.3654997776 for c = 0, 2.3, 100 and -50 —
identical to ten decimal places. So P2d's first job was not to model home
advantage but to build the eye that can see it.

WHAT THIS IS NOT. A conditional MEAN, not a distribution. P3 owes the margin
PMF with its spikes at |3| and |7|, sigma ~= 14.2, totals, and the derivation
of every market from them. Nothing here prices a bet.

THE CONSTANT IS FITTED, NEVER IMPORTED. MASTER_NOTES records a league home
advantage of ~2.3 points and that number is deliberately not used here: it was
measured over 2002-2019 AND 2021-2025, and 2021-2025 is the holdout. Importing
it would be a leak that reads like prudence. What ships is fitted on the
tuning window alone, and `fit_scale` raises rather than accept a holdout row.

HOME ADVANTAGE IS A CONSTANT, MEASURED AND NOT ASSUMED. See `hfa_components`.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from . import backtest

# 2020 was played in empty or near-empty stadiums, and it is the only season
# in the modern record that was. Measured 2026-08-15: HFA was +0.17 that year
# against +2.41 in 2011-2019 and +2.25 in 2021-2025. It sits inside the tuning
# window, so leaving it in drags the fitted constant from 1.87 to 1.45 — a
# 0.43-point error in the one coefficient this module exists to get right.
#
# This is an exclusion on a KNOWN exogenous fact about the tuning window, not
# a choice made by looking at the holdout. That distinction is the whole
# difference between a covariate and a peek.
EMPTY_STADIUM_SEASONS = (2020,)

# Mirrors fit.HOLDOUT_SEASONS. Duplicated as a default rather than imported so
# that `fit_scale` has no reason to import the parameter search, and stated
# rather than implied so the guard below is legible at the call site.
HOLDOUT_SEASONS = (2021, 2025)

# What scripts/nfl_margin_fit.py chose on 2026-08-21, recorded so a shipped
# default cannot drift away from the fit without a test failing. Fitted on
# 2016-2020 excluding 2020, then scored ONCE on 2021-2025.
#
# The holdout numbers are the project's first statement of where the model
# stands on an absolute scale, and they are not flattering: the market is
# 0.57 points better per game. Correlation put the same gap at 0.3655 against
# 0.4647, which is true and much harder to feel.
FITTED = {
    "hfa": 1.8736,
    "points_per_rating": 49.4637,
    "tune_mae": 10.2733,       # 2016-2019, the games actually fitted on
    "tune_rmse": 13.1897,
    "holdout_mae": 10.3339,    # market 9.7658
    "holdout_rmse": 13.2453,   # market 12.6160
    # Between-team variance of home advantage, strength cancelled. NEGATIVE on
    # both windows: teams differ by LESS than chance alone would make them.
    # This is why no dynamic term ships. The selection was made on the tuning
    # window; the holdout agreed afterwards and was never consulted first.
    #
    # If a number is wanted for how empty that table is: on the tuning window
    # it ranks NYJ top at +5.34 points and NYG bottom at -7.02. They play in
    # the same building.
    "tune_hfa_implied_true": -1.381,      # observed 10.040, sampling 11.421
    "holdout_hfa_implied_true": -0.698,   # observed  8.066, sampling  8.764
}


@dataclass(frozen=True)
class MarginParams:
    """The two coefficients correlation is blind to."""

    hfa: float = FITTED["hfa"]                              # points, level teams
    points_per_rating: float = FITTED["points_per_rating"]  # points per edge unit

    def __post_init__(self) -> None:
        for name in ("hfa", "points_per_rating"):
            value = getattr(self, name)
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError(f"{name} must be finite, got {value!r}")
        if self.points_per_rating == 0.0:
            raise ValueError(
                "points_per_rating of 0 predicts the same margin for every "
                "game, which is a rating switched off rather than a scale. A "
                "NEGATIVE value is allowed: it means the rating is "
                "anti-predictive, which is a result worth reporting honestly "
                "rather than a state worth forbidding."
            )


def fit_scale(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
) -> MarginParams:
    """Least squares of realised margin on rating edge, over TUNING games only.

    The holdout guard is structural, not advisory: a frame carrying even one
    season inside ``holdout`` raises. `fit.py` enforces the same direction for
    the filter's parameters by handing `select` a mapping it cannot widen;
    this is the same idea for a frame, which can be.
    """
    for column in ("season", "edge", "result"):
        if column not in priced.columns:
            raise ValueError(
                f"fit_scale needs a {column!r} column; the frame carries "
                f"{sorted(priced.columns)}. Pass the output of "
                "backtest.rating_edges()."
            )
    if priced["season"].null_count():
        raise ValueError(
            f"`season` is null in {priced['season'].null_count()} of "
            f"{priced.height} games. Both filters below compare against it and "
            "a null comparison is null, so those rows would be dropped from the "
            "fit by the season exclusion AND skipped by the leak check — "
            "neither counted nor checked, and silent either way."
        )
    lo, hi = holdout
    if lo > hi:
        raise ValueError(
            f"the holdout window {holdout} runs backwards, so is_between({lo}, "
            f"{hi}) matches nothing and the leak check below passes vacuously. "
            "Measured: fitting 2023-2025 games under holdout=(2025, 2021) "
            "returned coefficients from pure holdout data without complaint. "
            "fit.assert_disjoint rejects a backwards window first, for exactly "
            "this reason."
        )
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_scale was handed games from held-out season(s) {leaked}. The "
            "scale and the home-field constant would then be fitted on the "
            "games they are later reported on, which is the P2a mistake in "
            "different clothes."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a line needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    edge = backtest.require_finite(frame, "edge")
    result = backtest.require_finite(frame, "result")
    # DEGENERACY IS TESTED ON THE STORED VALUES, not on a derived sum, which
    # is the same test `correlation()` makes and for the same reason. Measured
    # 2026-08-21: polars sums Float64 pairwise, so the mean of three stored
    # 0.1s is 0.10000000000000002, every deviation is -1.39e-17 instead of
    # 0.0, and the sum of their squares is 5.78e-34. A `spread == 0.0` guard
    # therefore does not fire on a perfectly degenerate rating, and the slope
    # becomes a real division by a denormal — 0.0 when the margins happen to
    # be constant too, and astronomically large when they are not. Either one
    # then multiplies every edge into a price.
    if edge.n_unique() < 2:
        raise ValueError(
            f"`edge` takes one value across all {frame.height} games, so the "
            "slope is undefined rather than flat. Dividing by the spread here "
            "would produce a number that propagates into every price."
        )
    mean_edge, mean_result = edge.mean(), result.mean()
    spread = float(((edge - mean_edge) ** 2).sum())
    slope = float(((edge - mean_edge) * (result - mean_result)).sum()) / spread
    return MarginParams(
        hfa=float(mean_result) - slope * float(mean_edge),
        points_per_rating=slope,
    )


def predict(
    priced: pl.DataFrame,
    params: MarginParams,
    column: str = "predicted",
) -> pl.DataFrame:
    """``priced`` with a points prediction added, leaving ``edge`` untouched.

    A new column rather than a rewrite, for the reason `qb.apply_to` keeps
    `qb_adjustment`: a price that cannot be decomposed cannot be explained,
    and P4 will ask how much of an edge came from where.
    """
    if column in priced.columns:
        raise ValueError(
            f"{column!r} is already a column of the priced frame. Overwriting "
            "it would silently discard whichever prediction got there first, "
            "and both would keep reading like the current one."
        )
    backtest.require_finite(priced, "edge")
    return priced.with_columns(
        (params.hfa + params.points_per_rating * pl.col("edge")).alias(column)
    )


def hfa_components(
    priced: pl.DataFrame,
    params: MarginParams,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
) -> dict:
    """Is home advantage a per-team quantity, or one league constant?

    HOME MINUS AWAY, because a team's home margin is not its home advantage:
    good teams win at home because they are good. Writing the margin as
    ``s_home - s_away + h_home``, a team's mean home margin is
    ``s_T - mean(s_opp) + h_T`` and its mean away margin (from its own side) is
    ``s_T - mean(s_opp) - mean(h_opp)``, so the difference cancels the strength
    term EXACTLY. Skipping this step is not a subtlety: on real data it puts
    NE, GB, BAL and SEA at the top of a "home advantage" table that is
    measuring how good they were.

    ON THE RESIDUAL, not the raw margin, so opponent strength is already
    removed by the fitted map. Otherwise the sampling term absorbs schedule
    variation as well as game noise and over-subtracts, biasing the answer
    toward "no signal" for nothing. The conclusion has to be earned.

    Strength the map MISSES still lands in the residual, and shows up as
    within-team scatter across a team's home games — so it is counted as game
    noise and inflates the term that gets subtracted. The residual bias
    therefore still runs toward "no signal", just far less of it. Read a
    negative answer as conservative, never as overstated.

    THE FINITE-LEAGUE CORRECTION, which is easy to miss and is worth 6.3% of
    the answer at N=32. A team's opponents average ``(sum(h) - h_T)/(N - 1)``,
    NOT ``mean(h)`` — a team never plays itself. Carrying that through,

        diff_T = k * h_T + mean(h) * N/(N - 1),   k = (N - 2)/(N - 1)

    so the raw difference is an ATTENUATED copy of the thing being measured,
    and every variance built from it is attenuated by ``k**2``. Dividing back
    out is what makes ``implied_true`` an estimate of the between-team variance
    itself rather than of 0.937 of it. ``mean(diff)`` is still exactly
    ``2 * mean(h)``, so the league constant needs no correction.

    THE NOISE ESTIMATE COMES FROM THE HOME SIDE ONLY, pooled across teams. A
    team's home residuals vary only by game noise, because its own home edge
    is the same in every one of them. Its AWAY residuals also carry the spread
    of its OPPONENTS' home edges — which is the very quantity being measured,
    so using them would subtract the signal from itself. Measured on the
    six-team fixture with a dictated between-team variance of 15.0 and no noise
    at all, the away side reports a sampling variance of 5.625 where the truth
    is 0, and the answer comes back 9.375 instead of 15.0.

    Returns ``observed``, ``sampling`` and ``implied_true`` between-team
    variances. ``implied_true = observed - sampling``, and a NEGATIVE value is
    the honest signature of no signal at all: the teams differ by less than
    chance alone would make them differ. Reported rather than clamped to zero,
    because "negative" and "small" are different findings.
    """
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    backtest.require_finite(frame, "edge")
    backtest.require_finite(frame, "result")
    residual = frame.with_columns(
        (pl.col("result") - (params.hfa + params.points_per_rating * pl.col("edge")))
        .alias("_residual")
    )
    home = residual.select(pl.col("home_team").alias("team"),
                           pl.col("_residual").alias("m"))
    away = residual.select(pl.col("away_team").alias("team"),
                           (-pl.col("_residual")).alias("m"))
    at_home = home.group_by("team").agg(
        pl.len().alias("nh"), pl.col("m").mean().alias("mh"),
        pl.col("m").std().alias("sh"))
    at_away = away.group_by("team").agg(
        pl.len().alias("na"), pl.col("m").mean().alias("ma"))
    per_team = at_home.join(at_away, on="team", how="inner").sort("team")
    seen = set(home["team"].to_list()) | set(away["team"].to_list())
    missing = sorted(seen - set(per_team["team"].to_list()))
    if missing:
        raise ValueError(
            f"{missing} appear on only one side of the ledger, so strength "
            "cannot be cancelled for them. Dropping them would shrink the "
            "sample without saying so, and would drop exactly the teams whose "
            "schedule is unusual."
        )
    thin = per_team.filter((pl.col("nh") < 2) | (pl.col("na") < 2))
    if thin.height:
        raise ValueError(
            f"{sorted(thin['team'].to_list())} have fewer than 2 games on one "
            "side. Two home games are the minimum for the game-noise variance "
            "this decomposition subtracts, and two away games the minimum for "
            "an away mean that is not a single game."
        )
    teams = per_team.height
    if teams < 3:
        raise ValueError(
            f"the finite-league correction (N - 2)/(N - 1) is 0 at N=2, so a "
            f"{teams}-team league cannot be decomposed: with one opponent, "
            "home-minus-away measures the pair and not either team."
        )
    attenuation = (teams - 2) / (teams - 1)
    per_team = per_team.with_columns((pl.col("mh") - pl.col("ma")).alias("diff"))
    league = float(per_team["diff"].mean()) / 2.0
    per_team = per_team.with_columns(
        ((pl.col("diff") - league * teams / (teams - 1)) / attenuation).alias("hfa")
    )
    observed = float(per_team.select(((pl.col("hfa") - league) ** 2).mean()).item())
    noise = float(per_team.select(
        (pl.col("sh") ** 2 * (pl.col("nh") - 1)).sum() / (pl.col("nh") - 1).sum()
    ).item())
    # `observed` is the spread of the per-team values around THEIR OWN mean, so
    # what it carries is `mean(var(u_T)) - var(mean(u_T))`, not `mean(var(u_T))`.
    # Subtracting only the first term leaves a systematic NEGATIVE bias — the
    # estimator reports agreement between teams that is really just the shared
    # noise cancelling in the average. One game's noise enters two teams'
    # differences, which is why the second term does not vanish.
    #
    # Measured before this correction, 600 replications on a balanced league
    # with a dictated true variance and sd(noise)=14: the bias is
    # `-(2/N) * sampling` at every N and every true variance — −39.4 at N=6,
    # −6.6 at N=12, −0.94 at N=32 against a truth of exactly 0. With it, N=32
    # comes back −0.093 under the null and +0.034 with signal.
    #
    # It was measured BEFORE and misread. A probe recorded "mean −0.708 at
    # N=32" and a docstring here called it noise around zero. It was not noise;
    # it was this.
    counts = per_team.select("team", "nh", "na")
    weight = float(
        residual
        .join(counts.select(pl.col("team").alias("home_team"), "nh"), on="home_team")
        .join(counts.select(pl.col("team").alias("away_team"), "na"), on="away_team")
        .select((1.0 / pl.col("nh") + 1.0 / pl.col("na")).pow(2).sum())
        .item()
    )
    var_league = noise * weight / teams ** 2
    sampling = (float(per_team.select(
        (noise / pl.col("nh") + noise / pl.col("na")).mean()
    ).item()) - var_league) / attenuation ** 2
    return {
        "teams": teams,
        "league": league,
        "observed": observed,
        "sampling": sampling,
        "implied_true": observed - sampling,
        "per_team": per_team.select("team", "nh", "na", "hfa").sort(
            "hfa", descending=True),
    }
