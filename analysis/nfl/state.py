"""Layer 1a estimator — a weekly state-space filter over team strength.

WHY A FILTER AND NOT THE BATCH SOLVE. `ratings.opponent_adjusted` re-solves a
fixed point over every play it is handed, which means its answer depends
entirely on how much history the caller passes in — and it has NO caller yet,
so that choice was never made. Measured on the same 1,279 held-out games, the
spread between the best and worst window is 0.14 of correlation:

    full 1999-2025 history   0.1643
    fixed 2021-2025 window   0.2596   <- what P2a reported
    current season only      0.3026
    one prior season         0.3047

That spread is more than twenty times what the opponent adjustment itself was
worth (+0.006). A model whose performance is dominated by an undocumented
argument is not a model.

This filter has BOUNDED memory by construction, so there is nothing for a
caller to get wrong: old evidence decays at a rate this module names, rather
than at whatever rate the caller's slice implies. Measured: the held-out score
is 0.3649 whether the filter is started in 1999, 2015 or 2020 — burn-in depth
does not move the fourth decimal.

THE MODEL. Each team carries four latent strengths (pass/rush x offense/
defense) evolving as a weekly random walk:

    x[w] = x[w-1] + N(0, process_var)          the team drifts
    y[w] = x[w]   + N(0, observation_var / n)  we observe it through n plays

which is a scalar Kalman filter per (team, split). Three properties fall out of
that rather than being bolted on:

  SHRINKAGE     the gain is P/(P + r/n), so a team with few plays barely moves.
                This is why ratings.py carries play counts.
  BYES          a week with no game is a predict step with no update: the mean
                holds and the variance widens, which is exactly right.
  UNCERTAINTY   P is carried alongside the mean, which P4 needs for sizing.

OPPONENT ADJUSTMENT HAPPENS INSIDE THE FILTER. A team's weekly observation is
credited with the opponent's CURRENT filtered strength, so schedule strength is
handled by the state that already exists instead of by a separate fixed-point
solve over the whole history. There is no iteration to converge.

The credit is applied to raw EPA, before the composite, so it enters the
observation at (1 - SUCCESS_WEIGHT) of the opponent's rating rather than at
full strength. Measured, applying it in composite units instead scores 0.3647
against 0.3642 — within noise, and not worth a second unit convention to keep
straight.

SEASONS. Prior seasons enter ONLY through the season-boundary carryover, never
as raw plays. That is the deliberate answer to "multi-season history is
included whole and unweighted": a September team is last season's team
regressed toward the mean, not a team whose 2019 plays still count in full.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import polars as pl

from . import prior, ratings
from .teams import CURRENT_FRANCHISES, canonical

# Order is load-bearing: it indexes the state array's second axis.
SPLITS = ("pass_off", "rush_off", "pass_def", "rush_def")
_OFF, _DEF = (0, 1), (2, 3)

_OBS_SCHEMA = {
    "season": pl.Int32, "week": pl.Int32, "team": pl.String,
    "opponent": pl.String, "side": pl.String, "play_type": pl.String,
    "epa": pl.Float64, "success_rate": pl.Float64, "plays": pl.UInt32,
}


@dataclass(frozen=True)
class FilterParams:
    """The four numbers that define the filter's memory.

    FITTED, not chosen: a 300-point grid searched on 2016-2020 by
    scripts/fit_nfl_state.py, scored once afterwards on 2021-2025. Tuning
    r=0.3581, held-out r=0.3642. See analysis/nfl/fit.py for why the windows
    are disjoint and why week 1 is excluded from the objective.

    A hand-picked process_var of 0.0005 scored 0.3649 on the held-out window —
    marginally better, and NOT what ships. It was found by looking at the
    holdout, which makes it an in-sample number by another route. Reporting the
    honestly-selected 0.3642 over the flattering 0.3649 is the whole discipline.
    """

    process_var: float = 0.0003      # q — how fast a team really drifts
    observation_var: float = 1.2     # r — per-play noise; r/n is one week's
    season_carryover: float = 0.70   # how much of a team survives an offseason
    season_open_var: float = 0.005   # how sure we are of a team in September

    def __post_init__(self) -> None:
        """Validated here because prior.regress's own check only fires at a
        season BOUNDARY — a single-season run never reached it, and a negative
        process_var quietly produced negative variances."""
        if self.process_var < 0:
            raise ValueError(f"process_var must be >= 0, got {self.process_var}")
        if self.observation_var <= 0:
            raise ValueError(
                f"observation_var must be > 0, got {self.observation_var}. At 0 "
                "the gain is 1 and every week overwrites the state entirely."
            )
        if not 0.0 <= self.season_carryover <= 1.0:
            raise ValueError(
                f"season_carryover must be in [0, 1], got {self.season_carryover}"
            )
        if self.season_open_var <= 0:
            raise ValueError(
                f"season_open_var must be > 0, got {self.season_open_var}. At 0 "
                "the gain is 0 and no observation can ever move the state."
            )


def weekly_observations(pbp: pl.DataFrame) -> pl.DataFrame:
    """One efficiency observation per (team, week, side, play_type).

    Both sides of every game are emitted, each tagged with the opponent that
    produced it — the filter needs to know who it was played against, which is
    the whole schedule adjustment.
    """
    plays = ratings.early_downs(pbp)
    if plays.is_empty():
        return pl.DataFrame(schema=_OBS_SCHEMA)

    def side(team_col: str, opp_col: str, label: str) -> pl.DataFrame:
        return (
            plays.group_by(["season", "week", team_col, opp_col, "play_type"])
            .agg(
                pl.col("epa").mean().alias("epa"),
                pl.col("success").mean().alias("success_rate"),
                pl.len().alias("plays"),
            )
            .rename({team_col: "team", opp_col: "opponent"})
            .with_columns(pl.lit(label).alias("side"))
        )

    return (
        pl.concat([side("posteam", "defteam", "off"),
                   side("defteam", "posteam", "def")])
        .select(list(_OBS_SCHEMA))
        .cast(_OBS_SCHEMA)
        .sort(["season", "week", "team", "side", "play_type"])
    )


def _state_frame(season, week, teams, x, P) -> pl.DataFrame:
    """The filter's state as one row per team, plus the rating it implies.

    The rating comes from `ratings.team_rating`, which is its definition —
    repeating the formula here would be two implementations of one rule, and
    that is exactly the drift `_open_season` warns about four functions down:
    P2a shipped `composite()` beside an inline copy, and every test of the copy
    stayed green while the live path went its own way.
    """
    splits = pl.DataFrame({
        "team": list(teams),
        **{name: x[:, i] for i, name in enumerate(SPLITS)},
    })
    # team_rating sorts by rating; sorting back by team restores the order the
    # numpy arrays are in, so the variance columns below stay aligned.
    rating = ratings.team_rating(splits).sort("team")["rating"].to_numpy()

    # Splits are filtered independently, so their variances add under the same
    # weights, SQUARED. Independence is an approximation — the splits share a
    # schedule — so this is a floor on the true uncertainty, not the truth.
    rating_var = (
        ratings.PASS_WEIGHT ** 2 * (P[:, 0] + P[:, 2])
        + ratings.RUSH_WEIGHT ** 2 * (P[:, 1] + P[:, 3])
    )
    return pl.DataFrame({
        "season": np.full(len(teams), season, dtype=np.int32),
        "week": np.full(len(teams), week, dtype=np.int32),
        "team": list(teams),
        **{name: x[:, i] for i, name in enumerate(SPLITS)},
        **{f"{name}_var": P[:, i] for i, name in enumerate(SPLITS)},
        "rating": rating,
        "rating_var": rating_var,
    })


def run_filter(
    observations: pl.DataFrame,
    params: FilterParams | None = None,
    season_open=None,
) -> pl.DataFrame:
    """Filtered team strength as it stood BEFORE each week kicked off.

    Returns one row per (season, week, team). The row for week W is what was
    knowable when week W was priced — nothing from week W is in it, which is
    what makes a walk-forward read of this frame honest by construction.

    ``season_open`` is the seam for the preseason prior: a callable
    ``(season, previous_state) -> pl.DataFrame`` returning the season-opening
    mean per team. Default is ``prior.regress`` — see analysis/nfl/prior.py for
    what that is and for the three candidates measured and rejected.
    """
    params = params or FilterParams()
    teams = sorted(CURRENT_FRANCHISES)
    index = {t: i for i, t in enumerate(teams)}

    if observations.is_empty():
        return _state_frame(0, 0, teams, np.zeros((len(teams), 4)),
                            np.zeros((len(teams), 4))).clear()

    x = np.zeros((len(teams), 4))
    P = np.full((len(teams), 4), params.season_open_var)

    buckets: dict[tuple[int, int], list[dict]] = {}
    for row in observations.iter_rows(named=True):
        buckets.setdefault((row["season"], row["week"]), []).append(row)

    out: list[pl.DataFrame] = []
    previous_season = None
    for season, week in sorted(buckets):
        if previous_season is not None and season != previous_season:
            x = _open_season(season, teams, index, x, params, season_open)
            P = np.full((len(teams), 4), params.season_open_var)
        previous_season = season

        P = P + params.process_var                    # predict: the team drifts
        out.append(_state_frame(season, week, teams, x, P))

        # Every update in a week reads the SAME prior state, so the order rows
        # arrive in cannot change the answer. Applying them as they are read
        # would let an alphabetically-earlier team adjust against an opponent
        # that had already moved this week.
        updates = []
        for row in buckets[(season, week)]:
            # canonical() maps a legacy tag forward. Anything still unknown
            # RAISES: skipping it deleted the evidence for both teams while
            # still rating them, so the frame kept its 32 rows and its shape
            # and nothing downstream could tell. teams.py exists for this.
            team, opponent = canonical(row["team"]), canonical(row["opponent"])
            i, j = index.get(team), index.get(opponent)
            if i is None or j is None:
                unknown = sorted({t for t, k in ((team, i), (opponent, j)) if k is None})
                raise ValueError(
                    f"observation for {season} week {week} names {unknown}, "
                    "which is neither a current franchise nor a known legacy "
                    "tag. Dropping it would leave both teams rated with the "
                    "evidence quietly removed."
                )
            is_pass = row["play_type"] == "pass"
            if row["side"] == "off":
                k = 0 if is_pass else 1
                epa = row["epa"] + x[j, _DEF].mean()   # credit the defense faced
                y = ratings.composite(epa, row["success_rate"])
            else:
                k = 2 if is_pass else 3
                epa = row["epa"] - x[j, _OFF].mean()   # debit the offense faced
                y = -ratings.composite(epa, row["success_rate"])
            updates.append((i, k, y, row["plays"]))

        for i, k, y, plays in updates:
            gain = P[i, k] / (P[i, k] + params.observation_var / plays)
            x[i, k] += gain * (y - x[i, k])
            P[i, k] *= 1.0 - gain

    return pl.concat(out)


def _open_season(season, teams, index, x, params, season_open) -> np.ndarray:
    """The state a new season opens on.

    Both the default and a caller-supplied hook go through the SAME frame
    round-trip. An earlier draft kept a fast numpy path for the default, which
    is two implementations of one rule — exactly how P2a's composite() and its
    inline copy drifted apart with every test still green.
    """
    previous = pl.DataFrame({
        "team": list(teams),
        **{name: x[:, i] for i, name in enumerate(SPLITS)},
    })
    if season_open is None:
        opened = prior.regress(previous, SPLITS, params.season_carryover)
    else:
        opened = season_open(season, previous)
    missing = set(teams) - set(opened["team"].to_list())
    if missing:
        raise ValueError(
            f"season_open returned no state for {sorted(missing)} entering "
            f"{season}. A team silently missing its prior opens at the league "
            "mean, which reads as 'average' and is indistinguishable from real "
            "information."
        )
    # A row can be present and still carry nothing. A prior built with a LEFT
    # JOIN — the natural shape for the P3/P4 hook this seam exists for —
    # returns all 32 teams with nulls in them, and a null propagates to NaN
    # through the whole league within a season via the opponent adjustment.
    holes = [
        name for name in SPLITS
        if opened[name].null_count() or not opened[name].is_finite().all()
    ]
    if holes:
        raise ValueError(
            f"season_open returned null or non-finite {holes} entering "
            f"{season}. A NaN spreads to every team through the opponent "
            "adjustment and still looks like a rating."
        )
    ordered = opened.sort(pl.col("team").replace_strict(index, return_dtype=pl.Int32))
    return np.column_stack([ordered[name].to_numpy() for name in SPLITS])


def ratings_as_of(
    pbp: pl.DataFrame,
    season: int,
    week: int,
    params: FilterParams | None = None,
    season_open=None,
) -> pl.DataFrame:
    """Filtered ratings as they stood before ``week`` of ``season``.

    Mirrors asof.ratings_as_of's signature so the two can be swapped in the
    backtest harness and compared on identical games.
    """
    states = run_filter(weekly_observations(pbp), params, season_open)
    if states.is_empty():
        return states
    return (
        states.filter((pl.col("season") == season) & (pl.col("week") == week))
        .sort("rating", descending=True)
    )
