"""Walk-forward evaluation: does a rating's edge track the realised margin?

WHY THIS EXISTS. P2a reported r=0.2596 for the opponent-adjusted rating and
the measurement was never committed, so the number could not be reproduced —
not because it was wrong, but because the input that dominates it was never
written down. `ratings_as_of(df, ...)` rates whatever plays it is handed, and
the answer on the same 1,279 held-out games ranges from 0.1643 (full 1999-2025
history) to 0.3047 (one prior season). P2a had loaded exactly the seasons under
test, a fixed 2021-2025 window, which is 0.2596. Reproduced here to four
decimals by pinning that window; see tests and MASTER_NOTES.

So the harness takes the history window as an EXPLICIT argument. A measurement
whose dominant input is implicit is not a measurement.

CORRELATION, NOT ACCURACY, is the metric, because it is invariant to the two
things this layer deliberately does not model: home-field advantage is an
additive constant, and the points-per-rating-unit scale is a multiplier. Both
arrive in P3. What Layer 1a owes is ORDERING and RELATIVE MAGNITUDE, which is
exactly what correlation measures.
"""
from __future__ import annotations

from collections.abc import Sequence

import polars as pl

from . import ratings
from .state import SPLITS
from .teams import CURRENT_FRANCHISES, LEGACY_ABBREVIATIONS

# The benchmark set: five seasons of the 17-game era, weeks 2-18. Week 1 is
# excluded because a rating built from strictly-earlier plays does not exist
# yet — evaluating it needs the preseason prior, which is a separate question
# and a separate function.
DEFAULT_SEASONS = (2021, 2025)
DEFAULT_MIN_WEEK = 2

# The only pbp columns any rater here reads. `load_pbp()` returns 372, and the
# batch solve's cost scales with the width of the frame it re-filters 85 times:
# measured, going from 14 columns to 54 doubled it, and at full width a
# full-history walk-forward takes roughly 48 minutes against about 5 projected.
# A verification step nobody will wait for is a verification step nobody runs.
PBP_COLUMNS = (
    "season", "week", "posteam", "defteam", "play_type", "down", "epa", "success",
)

# Phase boundaries, chosen to match how the sample actually grows: three weeks
# of near-nothing, a middle where the schedule is still unbalanced, and a
# second half where every team has a real body of work.
PHASES = (("wk 2-4", 2, 4), ("wk 5-9", 5, 9), ("wk 10-18", 10, 18))


def narrow(pbp: pl.DataFrame) -> pl.DataFrame:
    """``pbp`` reduced to the columns the raters read.

    Raises on a missing column rather than carrying on with a narrower frame:
    a rating silently computed without `success` is still a number, and it
    reaches every price downstream looking exactly like a good one.
    """
    missing = [c for c in PBP_COLUMNS if c not in pbp.columns]
    if missing:
        raise ValueError(
            f"pbp is missing {missing}, which every rater in this harness "
            "reads. Upstream changed, and a rating computed without them "
            "would still look like a number."
        )
    return pbp.select(PBP_COLUMNS)


def evaluation_games(
    schedules: pl.DataFrame,
    seasons: tuple[int, int] = DEFAULT_SEASONS,
    min_week: int = DEFAULT_MIN_WEEK,
) -> pl.DataFrame:
    """Played regular-season games in the window, with tags canonicalised.

    THE TAG TRAP, measured 2026-08-21: `load_schedules()` uses ERA-CORRECT
    abbreviations — OAK through 2019, SD through 2016, STL through 2015, 924
    games in all — while `load_pbp()` normalises every season to the CURRENT
    franchise tag. Joining one to the other therefore drops games silently, and
    it drops NONE in 2021-2025, which is why P2a never saw it. Any fold before
    2020 would have lost a team without a word.
    """
    lo, hi = seasons
    games = (
        schedules.filter(
            pl.col("season").is_between(lo, hi)
            & (pl.col("game_type") == "REG")
            & (pl.col("week") >= min_week)
            & pl.col("result").is_not_null()
        )
        .select("game_id", "season", "week", "home_team", "away_team",
                "result", "spread_line")
        .with_columns(
            pl.col("home_team").replace(LEGACY_ABBREVIATIONS),
            pl.col("away_team").replace(LEGACY_ABBREVIATIONS),
        )
        .sort("season", "week", "game_id")
    )
    tags = set(games["home_team"].to_list()) | set(games["away_team"].to_list())
    unknown = sorted(tags - CURRENT_FRANCHISES)
    if unknown:
        raise ValueError(
            f"schedules carries team tags {unknown} that are neither current "
            "franchises nor known legacy tags. Add them to "
            "teams.LEGACY_ABBREVIATIONS rather than dropping the games — a "
            "dropped game is a silently smaller sample."
        )
    return games


def total_games(
    schedules: pl.DataFrame,
    seasons: tuple[int, int] = DEFAULT_SEASONS,
    min_week: int = DEFAULT_MIN_WEEK,
) -> pl.DataFrame:
    """`evaluation_games` plus the realised total and the market's total line.

    A SIBLING rather than a widening, because `evaluation_games` is the entry
    point P3 and P2d already price through, and every one of its callers and
    fixtures would have to grow two columns they never read. The window filter,
    the era-correct tag canonicalisation and the unknown-tag guard are
    INHERITED by calling it, not restated — two copies of that guard is how one
    of them quietly loses a check.

    `total_line` is a CLOSING total, settled 2026-09-08 against nfldata's
    published closing series; see tests/test_nfl_total_line.py. That is what
    makes it a legitimate benchmark and a legitimate conditioner for a SHAPE.
    """
    required = ("game_id", "home_score", "away_score", "total_line")
    missing = [c for c in required if c not in schedules.columns]
    if missing:
        raise ValueError(
            f"schedules is missing {missing}, which the total benchmark reads. "
            "Carrying on without them would price a total against a column "
            "that is not there, or silently score it on a shorter sample."
        )
    base = evaluation_games(schedules, seasons, min_week)
    joined = base.join(
        schedules.select("game_id", "home_score", "away_score", "total_line"),
        on="game_id",
        how="inner",
    )
    if joined.height != base.height:
        raise ValueError(
            f"joining the score columns turned {base.height} games into "
            f"{joined.height}. A duplicated or missing game_id shrinks the "
            "benchmark without saying so, which is the failure `rating_edges` "
            "raises on for ratings and this raises on for scores."
        )
    for column in ("home_score", "away_score", "total_line"):
        if joined[column].null_count():
            raise ValueError(
                f"{column} is null in {joined[column].null_count()} of "
                f"{joined.height} played games. The realised total would be "
                "null there, and a null propagates through the fit as a "
                "dropped row rather than an error."
            )
    return joined.with_columns(
        (pl.col("home_score") + pl.col("away_score")).alias("total")
    )


def priced_edges(
    games: pl.DataFrame,
    ratings_for,
    columns: Sequence[str],
    combine,
    name: str = "edge",
) -> pl.DataFrame:
    """``games`` with one derived column, priced before each week.

    The guards live HERE rather than in each caller: an unknown team raises, a
    team listed twice raises, a rating table missing a column raises, and a run
    that priced nothing raises. Both `rating_edges` and `total_edges` are thin
    wrappers over this, because two copies of these guards is how one of them
    quietly loses a check — the same argument `_state_frame` makes for not
    restating `team_rating`.

    ``combine(home, away)`` receives two dicts of the requested columns and
    returns one float. It is a callable rather than a column expression so the
    TOTAL contraction, which mixes both teams' offense against both teams'
    defense, can be written the way it reads.
    """
    out = []
    for (season, week), group in games.group_by(["season", "week"], maintain_order=True):
        table = ratings_for(season, week)
        teams = table["team"].to_list()
        if len(teams) != len(set(teams)):
            duplicated = sorted({t for t in teams if teams.count(t) > 1})
            raise ValueError(
                f"the rating table for {season} week {week} lists {duplicated} "
                "more than once. Building a lookup from it would silently keep "
                "the last row, so a team would be priced off an arbitrary one "
                "of its ratings."
            )
        absent = [c for c in columns if c not in table.columns]
        if absent:
            raise ValueError(
                f"the rating table for {season} week {week} has no {absent}. "
                f"It carries {sorted(table.columns)}. A contraction cannot be "
                "formed from columns that are not there, and defaulting them "
                "to zero would price every game off a rating of nothing."
            )
        values = {c: table[c].to_list() for c in columns}
        lookup = {
            team: {c: values[c][i] for c in columns} for i, team in enumerate(teams)
        }
        for game in group.iter_rows(named=True):
            home, away = game["home_team"], game["away_team"]
            if home not in lookup or away not in lookup:
                raise KeyError(
                    f"no rating for {home if home not in lookup else away!r} in "
                    f"{season} week {week}. Dropping the game would shrink the "
                    "sample without saying so."
                )
            out.append({**game, name: combine(lookup[home], lookup[away])})
    if not out:
        raise ValueError(
            "no games were priced. An empty result correlates to NaN, which "
            "reads as 'no signal' rather than 'nothing ran'."
        )
    return pl.DataFrame(out)


def rating_edges(games: pl.DataFrame, ratings_for) -> pl.DataFrame:
    """Add ``edge`` = home rating - away rating, priced before each week.

    ``ratings_for(season, week)`` must return a frame with `team` and `rating`
    reflecting only what was knowable before that week kicked off.

    A team the rater does not know RAISES, and so does a rater that returns
    nothing for a whole week. Skipping either is how a systematic failure
    disguises itself as a slightly smaller n — and the disguise flatters:
    measured, a rater that quietly declines weeks 2-4 scores 0.3900 instead of
    0.3642 on this benchmark, because early-season games are the hardest ones.
    A burn-in, an off-by-one in a week index, or a --history that lands inside
    the evaluation window all produce exactly that, and all used to exit 0.
    """
    return priced_edges(
        games,
        ratings_for,
        ("rating",),
        lambda home, away: home["rating"] - away["rating"],
        name="edge",
    )


def total_edges(games: pl.DataFrame, ratings_for) -> pl.DataFrame:
    """Add ``total_edge`` = both offenses, minus both defenses.

    NOTE THE SIGN, because it is the likeliest real bug in this phase.
    `ratings.team_rating` ADDS a team's own defense — a good defense helps that
    team WIN, and margin is what that rating feeds. For a TOTAL a good defense
    LOWERS the points, so defense enters NEGATED here. `state.run_filter`
    already stores the defensive slots negated so that positive means good, so
    what changes between the two contractions is only whether the two teams'
    defensive strength is added to the number or taken off it.

    The two contractions are NUMERICALLY IDENTICAL on a fixture whose teams
    have equal offense and defense, so any fixture for this must be lopsided on
    both axes at once — see tests.

    ``ratings_for(season, week)`` must return the four split columns, which
    `state._state_frame` already exposes point-in-time alongside `rating`.

    IT REFUSES A QB-ADJUSTED TABLE, and the refusal is the point. `qb.apply_to`
    adds `qb_adjustment` to the collapsed `rating` column ONLY — it never
    touches the four splits. So this contraction cannot see the QB layer at
    all: measured 2026-09-08 over 961 real games, `total_edge` is bit-identical
    with and without it (max |delta| = 0.0) while the margin edge moves by up
    to 0.1099. One sd of `qb_adjustment` across both teams is about 0.37 points
    at the fitted total scale, and about 2.5 at the extremes.

    That silence is the danger, not the size. The margin side of this repo is
    state+QB; a total built from the splits is state-only, and comparing the
    two as though they were the same model would misreport the phase's headline.
    So a table carrying a non-zero adjustment raises rather than quietly
    discarding it. Distributing QB value into the splits is a modelling
    decision that belongs to a task, not to this guard.
    """
    def combine(home, away):
        return (
            ratings.PASS_WEIGHT
            * ((home["pass_off"] + away["pass_off"])
               - (home["pass_def"] + away["pass_def"]))
            + ratings.RUSH_WEIGHT
            * ((home["rush_off"] + away["rush_off"])
               - (home["rush_def"] + away["rush_def"]))
        )

    def checked(season, week):
        table = ratings_for(season, week)
        if "qb_adjustment" in table.columns:
            adjusted = table.filter(pl.col("qb_adjustment") != 0.0)
            if adjusted.height:
                raise ValueError(
                    f"the rating table for {season} week {week} carries a "
                    f"non-zero qb_adjustment for {adjusted.height} team(s), and "
                    "the total contraction is formed from the four splits, "
                    "which qb.apply_to never touches. The adjustment would be "
                    "silently discarded and the total would be a state-only "
                    "model wearing a state+QB one's label."
                )
        return table

    return priced_edges(games, checked, SPLITS, combine, name="total_edge")


def correlation(
    priced: pl.DataFrame,
    column: str = "edge",
    response: str = "result",
) -> float:
    """Pearson r between ``column`` and ``response``.

    THE RESPONSE IS A PARAMETER because a second one now exists. `total_games`
    carries both `result` and `total`, so correlating `total_edge` against the
    default would run happily and report -0.0292 where the truth is +0.1646 —
    "no signal, the contraction is dead" instead of "you asked the wrong
    question". That is precisely the misreading the raise below exists for.

    Raises rather than returning NaN when ``column`` cannot separate anything.
    A degenerate rating — every team identical — correlates to NaN, and NaN
    compares False against everything, so `max()` over a grid of scores picks
    it or skips it purely by enumeration order. A parameter set that rates all
    32 teams the same must lose a fit, not win it by accident.
    """
    if priced.height < 2:
        raise ValueError(
            f"correlation needs at least 2 games, got {priced.height}."
        )
    for name in (column, response):
        if priced[name].n_unique() < 2:
            raise ValueError(
                f"{name!r} takes one value across all {priced.height} games, so "
                "the correlation is undefined rather than poor. Returning NaN "
                "here would read as 'no signal' and would win or lose a grid "
                "search by enumeration order."
            )
    return priced.select(pl.corr(column, response)).item()


def require_finite(priced: pl.DataFrame, column: str) -> pl.Series:
    """``column`` as a Series, raising unless every row carries a real number.

    polars' ``.mean()`` SKIPS nulls, so a single null prediction shrinks the
    denominator without shrinking the claim: nine games priced out of ten
    reports a mean over nine and calls it the sample. That is the same
    silently-smaller-sample failure `rating_edges` raises on, arriving one step
    later, and a null prediction is exactly what a left join against an
    incomplete rating table produces.

    NaN and infinity are refused for the same reason wearing a different face.
    A NaN propagates through the mean and reads as a number in a report; an
    infinity swamps every other game in an RMSE.
    """
    if column not in priced.columns:
        raise ValueError(
            f"{column!r} is not a column of the priced frame, which carries "
            f"{sorted(priced.columns)}. A points metric scores a prediction in "
            "POINTS — a rating edge is not one until margin.predict() has "
            "converted it."
        )
    if priced.height < 1:
        raise ValueError(
            "a points metric over 0 games averages to NaN, which reads as 'no "
            "error' rather than 'nothing ran'."
        )
    if not priced[column].dtype.is_numeric():
        raise ValueError(
            f"{column!r} has dtype {priced[column].dtype}, which is not a "
            "number. A points metric needs points, and every non-numeric dtype "
            "fails in a way that looks like an answer: a Boolean casts to 0/1 "
            "and scores, a Datetime scores against its epoch, and a String of "
            "digits passes the finiteness check below and then dies inside the "
            "subtraction with a polars error instead of this one."
        )
    usable = (
        priced[column].cast(pl.Float64, strict=False).is_finite().fill_null(False)
    )
    unusable = priced.height - int(usable.sum())
    if unusable:
        raise ValueError(
            f"{column!r} is null, NaN or infinite in {unusable} of "
            f"{priced.height} games. polars skips nulls when averaging, so the "
            "error would be reported over a smaller sample than the one it "
            "names."
        )
    return priced[column]


def _errors(priced: pl.DataFrame, column: str) -> pl.Series:
    """``column`` minus the realised margin, once both are known to be real.

    BOTH SIDES ARE CAST TO Float64 FIRST, because an error is a signed
    quantity and some numeric dtypes cannot hold one. Measured: with UInt8
    predictions [1, 2, 3] against results [3, 2, 1], the subtraction wraps and
    `mae` reports 85.33 where the truth is 1.333 — a number, in points, off by
    a factor of 64. Margins are whole numbers, so an unsigned column reaching
    here is not exotic.
    """
    values = require_finite(priced, column).cast(pl.Float64)
    return values - require_finite(priced, "result").cast(pl.Float64)


def mae(priced: pl.DataFrame, column: str = "predicted") -> float:
    """Mean absolute error in POINTS against the realised margin.

    The legible number: "the model's margin is off by this much on an average
    game." Robust to the fat tails NFL margins actually have.
    """
    return _errors(priced, column).abs().mean()


def rmse(priced: pl.DataFrame, column: str = "predicted") -> float:
    """Root mean squared error in POINTS against the realised margin.

    THE DECISION METRIC, because it is the sharper detector of the thing this
    phase is about. An additive bias `b` on an unbiased predictor raises the
    mean squared error by exactly `b**2`, so RMSE prices a wrong home-field
    constant directly. MAE's response to the same bias is `f(0) * b**2`, which
    for a margin distribution this wide is several times smaller.
    """
    return float((_errors(priced, column) ** 2).mean() ** 0.5)


def summarise_points(
    priced: pl.DataFrame,
    prediction: str = "predicted",
    market: str = "spread_line",
) -> dict:
    """n, the model's error and the market's, and the same split by phase.

    The points twin of `summarise()`. Both are reported, never one instead of
    the other: correlation is what P2a-P2c were measured on and comparability
    across phases is worth keeping, while points are what a price is made of.
    """
    summary = {
        "n": priced.height,
        "model": {"mae": mae(priced, prediction), "rmse": rmse(priced, prediction)},
        "market": {"mae": mae(priced, market), "rmse": rmse(priced, market)},
        "phases": {},
    }
    for name, lo, hi in PHASES:
        window = priced.filter(pl.col("week").is_between(lo, hi))
        if window.height >= 1:
            summary["phases"][name] = {
                "n": window.height,
                "model": {"mae": mae(window, prediction),
                          "rmse": rmse(window, prediction)},
                "market": {"mae": mae(window, market),
                           "rmse": rmse(window, market)},
            }
    return summary


def format_points_summary(summary: dict, label: str) -> str:
    """One human-readable block, in points, for a script and for a PR body."""
    def row(name: str, n: int, block: dict) -> str:
        return (
            f"  {name:<10}  model MAE {block['model']['mae']:6.3f} "
            f"RMSE {block['model']['rmse']:6.3f}   "
            f"market MAE {block['market']['mae']:6.3f} "
            f"RMSE {block['market']['rmse']:6.3f}   (n={n})"
        )
    lines = [f"{label}  n={summary['n']}  [POINTS]",
             row("overall", summary["n"], summary)]
    for name, phase in summary["phases"].items():
        lines.append(row(name, phase["n"], phase))
    return "\n".join(lines)


def summarise(priced: pl.DataFrame) -> dict:
    """n, the model's r, the market's r, and the same split by phase."""
    summary = {
        "n": priced.height,
        "model": correlation(priced, "edge"),
        "market": correlation(priced, "spread_line"),
        "phases": {},
    }
    for name, lo, hi in PHASES:
        window = priced.filter(pl.col("week").is_between(lo, hi))
        if window.height >= 2:
            summary["phases"][name] = {
                "n": window.height,
                "model": correlation(window, "edge"),
                "market": correlation(window, "spread_line"),
            }
    return summary


def format_summary(summary: dict, label: str) -> str:
    """One human-readable block, for a script and for a PR body."""
    lines = [
        f"{label}  n={summary['n']}",
        f"  overall     model {summary['model']:+.4f}   market {summary['market']:+.4f}",
    ]
    for name, phase in summary["phases"].items():
        lines.append(
            f"  {name:<10}  model {phase['model']:+.4f}   "
            f"market {phase['market']:+.4f}   (n={phase['n']})"
        )
    return "\n".join(lines)
