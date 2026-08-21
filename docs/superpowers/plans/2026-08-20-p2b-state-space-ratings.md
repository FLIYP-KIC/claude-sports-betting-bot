# P2b — State-Space Rating Estimator and Preseason Prior

> **For agentic workers:** use the `execute-phase-plan` skill. Run
> `python scripts/plan_task_diff.py <this file> --task N` before any spec review.

**Goal:** Replace the batch fixed-point rating with a weekly state-space filter that
shrinks small samples, decays old evidence at a rate chosen deliberately, carries its own
uncertainty, and opens each season on a **backtestable** preseason prior — with the
measurement itself committed as code rather than remembered.

**Baseline: 1009 tests. This plan ends at 1083.**

**Spec:** [2026-08-15-nfl-bot-design.md](../specs/2026-08-15-nfl-bot-design.md) §4.1

---

## Result, measured before this plan was written

Everything below is verified on real nflverse data, walk-forward, on the identical
1,279-game benchmark set. Parameters were fitted on **2016-2020** and scored **once** on
the held-out **2021-2025**.

| rating | overall | wk 2-4 | wk 5-9 | wk 10-18 |
|---|---|---|---|---|
| P2a batch, full 1999-2025 history | 0.1643 | 0.0996 | 0.1541 | 0.1935 |
| P2a batch, **2021-2025 window — what P2a reported** | 0.2596 | 0.1845 | 0.2111 | 0.3212 |
| P2a batch, best possible window (+1 prior season) | 0.3047 | — | — | — |
| **P2b state-space, fitted** | **0.3642** | **0.3125** | **0.2970** | **0.4145** |
| closing spread — the market | 0.4647 | 0.4003 | 0.4276 | 0.5040 |

Against P2a's own reported baseline that closes **51%** of the gap to the market; against
the best possible tuning of the batch approach, **37%**; against the shipped default of
handing it everything, **67%**. It improves every phase of the season, and the largest
gain is in weeks 2-4 — where the sample is thinnest and shrinkage matters most.

---

## Environment

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/nfl-p2b-rating-estimator-be05c8"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

The venv is in the MAIN checkout, never the worktree. Do not `pip install`.

**Touch no MLB code:** `run_daily.py`, top-level `analysis/*.py`, `pipeline/odds.py`,
`tracker/`, `config.py`, `scripts/launchd/`. This plan adds to `analysis/nfl/` and two new
`scripts/`, none of which MLB imports.

Isolation check after every task (note it scopes `analysis/` to top-level files):

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
git diff --stat origin/main...HEAD -- run_daily.py pipeline/odds.py tracker/ config.py scripts/launchd/ ':(glob)analysis/*.py'
```

**Note the `:(glob)` magic — it is load-bearing.** Earlier plans wrote this pathspec as
`'analysis/*.py'` and described it as scoping to top-level files. It does not: a git
pathspec matches `*` across `/` by default, so that form matches
`analysis/nfl/state.py` too and reports every new NFL file as an MLB violation. A check
that always fires is not a check — it is training to ignore output, which is the same
lesson P2a learned from an iteration cap that always fired.

**Install no launchd plist.** P2b ships no scheduled job, and
`scripts/install_launchd.sh` refuses to run from a worktree by design.

**NFL code may not read a naive clock.** `tests/test_nfl_utc_discipline.py` fails the
build on `date.today()` / `datetime.now()` without a timezone. Both new scripts are added
to that test's `NFL_PATHS` in Task 1 and Task 3, or the rule silently stops governing
them.

---

## The starting line: why 0.2596 would not reproduce, and what that revealed

The brief quoted `raw 0.2534 | opponent-adjusted 0.2596 | closing spread 0.4647` and
warned against repeating an in-sample number. Reproducing it first was worth the detour.

It **did not reproduce** — `n=1,279` and the market's `0.4647` came back exactly, but the
model number did not, at any history depth tried. The cause turned out to be the most
important thing this phase learned:

`asof.ratings_as_of(df, season, week)` rates **whatever plays it is handed**, and it has
**no production caller** — so nobody had ever decided how much history to hand it. That
undocumented choice dominates the result:

| pbp handed to the batch solve | raw | opponent-adjusted |
|---|---|---|
| full 1999-2025 | — | 0.1643 |
| rolling, current season only | — | 0.3026 |
| rolling, one prior season | — | 0.3047 |
| **fixed 2021-2025 window** | **0.2534** | **0.2596** |

The last row reproduces P2a to four decimals, phase table included. **P2a's number was
never wrong; its window was simply never written down** — the natural thing had happened,
`load_pbp(seasons=range(2021, 2026))`, loading exactly the seasons under test.

Two consequences:

- The spread between the best and worst caller choice is **0.14 of correlation**, more
  than twenty times what the opponent adjustment itself bought (+0.006). The dominant
  input to the headline number was an argument nobody had chosen.
- Nothing recorded or enforced it, so the first real caller in P3 could hand it full
  history and score 0.1643 while believing it had 0.2596.

Task 1 closes that: the harness takes the window as an explicit argument and is
committed, so the number is reproduced by running a command.

---

## What else was measured before writing this (2026-08-20)

| Fact | Value | Consequence |
|---|---|---|
| `load_schedules()` team tags | **era-correct** — OAK≤2019, SD≤2016, STL≤2015, **924 games** | `load_pbp()` normalises to current tags, so joining them drops games **silently**. Zero affected in 2021-2025, which is why P2a never saw it |
| `teams.canonical()` | **zero production callers** | same shape as P2a's dead `composite()`; Task 1 is its first real consumer |
| `load_pbp()` zero-arg | current season only (48,771 rows) | multi-season needs explicit seasons; the "never pass a season" rule governs the CAPTURE path, not backtests |
| Batch solve cost | **43 s** per full walk-forward over all history | the filter does the same sweep in **0.3 s** |
| Filter sensitivity to burn-in | 0.3642 whether started 1999, 2015 **or** 2020 | bounded memory by construction — the property the batch solve lacks |
| Filter `rating_var` | steady state within ~3 weeks; spread across teams only ~20% (0.0063-0.0075) | real, but **weak**. Do not sell P4 a strong per-team uncertainty signal |
| Draft capital in the prior | **hurts monotonically** — holdout wk1 0.3203 → 0.2968 → 0.2394 → 0.1083 at weights 0 / 0.02 / 0.05 / 0.10 | bad teams pick early, so it restates "you were bad", which the carryover already encodes AND corrects for |
| `draft_picks.team` dialect | **PFR tags** — GNB, KAN, LVR, NOR, NWE, SDG, SFO, TAM | a **third** dialect; joining raw loses 8 franchises |
| `draft_picks` career columns | `games`, `car_av`, `w_av`, `to` 100% null on the 2026 class — but `probowls`, `seasons_started`, `allpro`, `hof` are **zero-filled, not null** | P1b's null-rate leak test would MISS four of them |
| Coach continuity in the prior | neutral to slightly negative — holdout wk1 0.3203 → 0.3090 / 0.2953 / 0.2727 at penalties 0.15 / 0.30 / 0.50 | genuinely Tier A and genuinely pre-kickoff, and still carries nothing new |
| `rosters_weekly` | Tier B **and** weeks start at 1 | roster continuity is unavailable when a preseason prior is used, on two independent grounds |
| Carryover's effect on week 1 | tuning-window spread across 0.3-1.0 is **0.0008**, n=79 | correlation is scale-invariant and week 1 is a pure scaling — the magnitude is **unidentifiable there** |
| `season_carryover=0.0` | week-1 correlation is **NaN** | with no prior every team opens identical: not a weak week-1 price, *no* week-1 price |

### Why the prior is only the carryover

Spec §4.1 names four prior inputs beyond prior-season EPA. Each was resolved on evidence,
not left unbuilt:

- **Draft capital** — built and measured; hurts at every weight. `load_draft_picks` is
  therefore deliberately **not registered**: registering it would add a Tier-A-labelled
  table carrying four zero-filled career-outcome columns that the null-rate leak test
  cannot catch, in exchange for a feature that measurably makes the model worse.
- **Coach continuity** — built and measured; neutral. Not shipped.
- **Roster continuity** — structurally unavailable (Tier B; no pre-week-1 rows). Joins the
  existing Tier B live-path deferral.
- **Vegas win totals** — not in The Odds API at all; the futures board is Tier B and is
  for forward CLV attribution only.

What remains is the carryover of the filtered end-of-season state — and because that state
was itself opened from the season before, the weight on season S-k is `carryover**k`. At
the fitted 0.70 that is 0.70 / 0.49 / 0.34, which **is** spec §4.1's "regressed
prior-2-season adjusted EPA", in recursive form and with no cutoff to choose arbitrarily.

This is also the deliberate answer to *"multi-season history is currently included whole
and unweighted."* It is not included whole: it decays.

---

## Architecture

```
weekly_observations(pbp)     per team-week efficiency + play counts + opponent
        |
        v
run_filter(obs, params)      scalar Kalman per (team, split), weekly random walk
        |                    season boundary -> prior.regress
        v
(season, week, team) -> rating, rating_var      point-in-time by construction
        |
        v
backtest.rating_edges + summarise                the committed measurement
```

`asof.py` and `ratings.opponent_adjusted` are **kept, not deleted**: they become the
baseline the harness measures against, which is a real production caller and stops them
rotting into the dead code P2a found twice.

---

## Task 1: The measurement harness

The instrument comes first: everything after it is judged with it, and it is what makes
the P2a number reproducible rather than remembered.

**Files:** Create `analysis/nfl/backtest.py`, `scripts/nfl_walkforward.py`,
`tests/test_nfl_backtest.py`. Edit `tests/test_nfl_utc_discipline.py`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_backtest.py
# tests/test_nfl_backtest.py
"""The instrument: walk-forward evaluation of a rating against realised margin."""
import polars as pl
import pytest

from analysis.nfl import backtest


def _schedules(rows: list[dict]) -> pl.DataFrame:
    base = {
        "game_id": "2021_02_BUF_KC", "season": 2021, "week": 2,
        "game_type": "REG", "home_team": "KC", "away_team": "BUF",
        "result": 3.0, "spread_line": 1.5,
    }
    return pl.DataFrame([{**base, **r} for r in rows])


_TEAMS = ("KC", "BUF", "DEN", "LV", "SEA", "LAC", "MIA", "NE")


def _varied(count: int = 8, week: int = 2) -> pl.DataFrame:
    """Games between distinct teams, so the edge actually varies.

    A rater returning one table for every game produces a CONSTANT edge, whose
    correlation is NaN — and NaN == NaN compares false, so such a test passes
    or fails for reasons unrelated to what it claims to check.
    """
    return backtest.evaluation_games(_schedules([
        {"game_id": f"g{i}", "week": week, "home_team": _TEAMS[i],
         "away_team": _TEAMS[(i + 1) % len(_TEAMS)],
         "result": float(i) - 3.0, "spread_line": float(i) * 0.5 - 1.5}
        for i in range(count)
    ]))


def _ladder():
    """A rating table that separates every team."""
    return _rater({team: 0.05 * i for i, team in enumerate(_TEAMS)})


def _rater(table: dict[str, float]):
    """A ratings_for callable returning a fixed table for every week."""
    def rate(season, week):
        return pl.DataFrame({"team": list(table), "rating": list(table.values())})
    return rate


def test_only_regular_season_games_are_evaluated():
    """Playoff seeding makes postseason margins a different population."""
    games = backtest.evaluation_games(_schedules([
        {"game_id": "a", "game_type": "REG"},
        {"game_id": "b", "game_type": "POST"},
    ]))
    assert games["game_id"].to_list() == ["a"]


def test_week_one_is_excluded_by_default():
    """No strictly-earlier play exists yet; week 1 is the prior's job."""
    games = backtest.evaluation_games(_schedules([
        {"game_id": "a", "week": 1}, {"game_id": "b", "week": 2},
    ]))
    assert games["game_id"].to_list() == ["b"]


def test_an_unplayed_game_cannot_be_scored():
    games = backtest.evaluation_games(_schedules([
        {"game_id": "a", "result": None}, {"game_id": "b", "result": 7.0},
    ]))
    assert games["game_id"].to_list() == ["b"]


def test_the_season_window_is_respected():
    games = backtest.evaluation_games(
        _schedules([
            {"game_id": "a", "season": 2019}, {"game_id": "b", "season": 2021},
            {"game_id": "c", "season": 2026},
        ]),
        seasons=(2021, 2025),
    )
    assert games["game_id"].to_list() == ["b"]


def test_legacy_team_tags_are_mapped_forward_not_dropped():
    """load_schedules() is era-correct (OAK/SD/STL); load_pbp() is not.

    Measured 2026-08-21: 924 games carry a legacy tag. Joining the two frames
    without mapping drops those games with no error, and drops NONE in
    2021-2025 — which is exactly why P2a never saw it.
    """
    games = backtest.evaluation_games(
        _schedules([{"home_team": "OAK", "away_team": "SD", "season": 2016}]),
        seasons=(2016, 2016),
    )
    assert games["home_team"].to_list() == ["LV"]
    assert games["away_team"].to_list() == ["LAC"]


def test_an_unrecognised_team_tag_raises_rather_than_dropping_the_game():
    with pytest.raises(ValueError, match="XXX"):
        backtest.evaluation_games(_schedules([{"home_team": "XXX"}]))


def test_edge_is_home_rating_minus_away_rating():
    games = backtest.evaluation_games(_schedules([{}]))
    priced = backtest.rating_edges(games, _rater({"KC": 0.30, "BUF": 0.10}))
    assert priced["edge"][0] == pytest.approx(0.20)


def test_a_team_the_rater_does_not_know_raises():
    """Silently skipping is how a systematic join failure hides as a small n."""
    games = backtest.evaluation_games(_schedules([{}]))
    with pytest.raises(KeyError, match="BUF"):
        backtest.rating_edges(games, _rater({"KC": 0.3}))


def test_correlation_is_invariant_to_an_additive_constant():
    """HFA is additive and arrives in P3, so it must not move this metric."""
    base = backtest.rating_edges(_varied(), _ladder())
    shifted = base.with_columns(pl.col("edge") + 2.3)
    reference = backtest.correlation(base)
    assert reference == reference, "a constant edge would make this vacuous"
    # Pins that correlation() reads the column it is GIVEN. Without this the
    # test passes against an implementation that always correlates the market,
    # because then both sides are trivially the same number.
    assert reference != pytest.approx(backtest.correlation(base, "spread_line")), (
        "correlation must read the column it is handed"
    )
    # Pins that correlation() reads the column it is GIVEN. Without this the
    # test passes against an implementation that always correlates the market,
    # because then both sides are trivially the same number.
    assert reference != pytest.approx(backtest.correlation(base, "spread_line")), (
        "correlation must read the column it is handed"
    )
    assert backtest.correlation(shifted) == pytest.approx(reference)


def test_correlation_is_invariant_to_positive_scaling():
    """Points-per-rating-unit is a P3 calibration, not a Layer 1a property."""
    base = backtest.rating_edges(_varied(), _ladder())
    scaled = base.with_columns(pl.col("edge") * 14.2)
    reference = backtest.correlation(base)
    assert reference == reference, "a constant edge would make this vacuous"
    assert backtest.correlation(scaled) == pytest.approx(reference)


def test_summarise_reports_n_and_both_correlations():
    priced = backtest.rating_edges(_varied(), _ladder())
    summary = backtest.summarise(priced)
    assert summary["n"] == 8
    # Pinned to the right columns, not merely present and finite. Swapping the
    # two slots is a mutation the previous version could not see, and it would
    # report the market's skill as the model's.
    assert summary["model"] == pytest.approx(backtest.correlation(priced, "edge"))
    assert summary["market"] == pytest.approx(backtest.correlation(priced, "spread_line"))
    assert summary["model"] != pytest.approx(summary["market"])


def test_summarise_splits_the_season_into_phases():
    """The model's deficit is not uniform across a season; an aggregate hides it."""
    games = pl.concat([_varied(week=w) for w in (2, 6, 12)]).sort(
        "season", "week", "game_id"
    )
    priced = backtest.rating_edges(games, _ladder())
    # One call spanning three weeks, so a rating_edges that priced only the
    # first (season, week) group would fail here. Three separate calls — which
    # is what this test used to do — never exercised the loop at all.
    assert priced.height == games.height
    assert set(backtest.summarise(priced)["phases"]) == {"wk 2-4", "wk 5-9", "wk 10-18"}


def test_pricing_no_games_raises_rather_than_reporting_nan():
    """An empty correlation is NaN, which reads as 'no signal', not 'nothing ran'."""
    games = backtest.evaluation_games(_schedules([{}])).clear()
    with pytest.raises(ValueError, match="no games"):
        backtest.rating_edges(games, _rater({"KC": 0.3, "BUF": 0.1}))


def test_a_rater_that_declines_a_whole_week_raises():
    """The disguise that flatters: fewer games, a better-looking score.

    A burn-in, an off-by-one in a week index, or a --history landing inside
    the evaluation window all make a rater return nothing for early weeks.
    Measured on the real benchmark, quietly declining weeks 2-4 moves the
    score from 0.3642 to 0.3900 while n falls from 1279 to 893 — and it used
    to exit 0.
    """
    games = pl.concat([_varied(week=w) for w in (2, 6)]).sort(
        "season", "week", "game_id"
    )
    table = _ladder()

    def burn_in(season, week):
        return table(season, week) if week >= 6 else pl.DataFrame(
            {"team": [], "rating": []}
        )

    with pytest.raises(KeyError):
        backtest.rating_edges(games, burn_in)


def test_a_team_listed_twice_in_a_rating_table_raises():
    """dict(zip(...)) keeps the LAST row, so a duplicate prices off whichever
    one happened to sort last — a silent, arbitrary rating."""
    def doubled(season, week):
        return pl.DataFrame({
            "team": ["KC", "BUF", "KC"], "rating": [0.30, 0.10, -0.99],
        })

    with pytest.raises(ValueError, match="KC"):
        backtest.rating_edges(backtest.evaluation_games(_schedules([{}])), doubled)


def test_a_rating_that_separates_nothing_raises_rather_than_returning_nan():
    """NaN compares False against everything, so it wins or loses a grid
    search by enumeration order rather than by being good or bad."""
    priced = backtest.rating_edges(_varied(), _rater({t: 0.5 for t in _TEAMS}))
    with pytest.raises(ValueError, match="undefined"):
        backtest.correlation(priced)


def test_a_constant_margin_raises_rather_than_returning_nan():
    """The other NaN source: `result` with no variance.

    Guarding only the rating column left this open, and a NaN reaching a grid
    search wins or loses by enumeration order rather than by being any good.
    """
    games = backtest.evaluation_games(_schedules([
        {"game_id": f"g{i}", "home_team": _TEAMS[i],
         "away_team": _TEAMS[(i + 1) % len(_TEAMS)],
         "result": 3.0, "spread_line": float(i)} for i in range(6)
    ]))
    priced = backtest.rating_edges(games, _ladder())
    with pytest.raises(ValueError, match="undefined"):
        backtest.correlation(priced)
```
- [ ] **Step 2: Run to verify it fails**

```bash
python -m pytest tests/test_nfl_backtest.py -q
```

Expected: `ImportError: cannot import name 'backtest' from 'analysis.nfl'`

- [ ] **Step 3: Implement**

```python
# analysis/nfl/backtest.py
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

import polars as pl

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
        lookup = dict(zip(teams, table["rating"].to_list()))
        for game in group.iter_rows(named=True):
            home, away = game["home_team"], game["away_team"]
            if home not in lookup or away not in lookup:
                raise KeyError(
                    f"no rating for {home if home not in lookup else away!r} in "
                    f"{season} week {week}. Dropping the game would shrink the "
                    "sample without saying so."
                )
            out.append({**game, "edge": lookup[home] - lookup[away]})
    if not out:
        raise ValueError(
            "no games were priced. An empty result correlates to NaN, which "
            "reads as 'no signal' rather than 'nothing ran'."
        )
    return pl.DataFrame(out)


def correlation(priced: pl.DataFrame, column: str = "edge") -> float:
    """Pearson r between ``column`` and the realised margin.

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
    for name in (column, "result"):
        if priced[name].n_unique() < 2:
            raise ValueError(
                f"{name!r} takes one value across all {priced.height} games, so "
                "the correlation is undefined rather than poor. Returning NaN "
                "here would read as 'no signal' and would win or lose a grid "
                "search by enumeration order."
            )
    return priced.select(pl.corr(column, "result")).item()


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
```
The CLI. Its `--history` flag is the whole point: the window is named on the command
line, never inferred from what the caller happened to load.

```python
# scripts/nfl_walkforward.py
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
```
The new script must be governed by the UTC rule, which reads a hand-maintained path list.

```python
# tests/test_nfl_utc_discipline.py (fragment)
    "scripts/nfl_walkforward.py",
```

- [ ] **Step 4: Verify green**

```bash
python -m pytest tests/test_nfl_backtest.py tests/test_nfl_utc_discipline.py -q
```

Expected: **1026 tests** in the full suite (1009 + 17).

- [ ] **Step 5: Reproduce P2a on real data — this is the step that matters**

```bash
python scripts/nfl_walkforward.py --rater batch --history 2021
```

**Must print `n=1279`, `model +0.2596`, `market +0.4647`**, with phases
`+0.1845 / +0.2111 / +0.3212`. That is P2a reproduced exactly, and it is the evidence
that this harness measures the same thing the brief quoted.

Then show that the window really is what moved it:

```bash
python scripts/nfl_walkforward.py --rater batch --history 1999
```

Expect `model +0.1643` — same code, same games, 0.095 of correlation lost to an argument
nobody had ever chosen. If either number disagrees, **stop and report**. Do not adjust
anything to fit.

- [ ] **Step 6: Commit**

```bash
git add analysis/nfl/backtest.py scripts/nfl_walkforward.py tests/test_nfl_backtest.py tests/test_nfl_utc_discipline.py
git commit -F - <<'EOF'
feat: commit the walk-forward measurement, and pin its history window

P2a reported r=0.2596 and the measurement was never committed, so it could
not be reproduced. It reproduces now to four decimals, phase table included
— the number was never wrong, but the input that dominates it had never
been written down.

ratings_as_of() rates whatever plays it is handed, and it has no production
caller, so nobody had ever decided how much history to hand it. On the same
1,279 games that choice is worth 0.14 of correlation:

    full 1999-2025 history   0.1643
    fixed 2021-2025 window   0.2596   <- what P2a measured
    current season only      0.3026
    one prior season         0.3047

More than twenty times what the opponent adjustment itself bought (+0.006).
So --history is explicit here, and the default is stated rather than being
whatever the caller happened to load.

Also closes a trap that 2021-2025 dodges entirely: load_schedules() uses
ERA-CORRECT team tags (OAK through 2019, SD through 2016, STL through 2015
— 924 games) while load_pbp() normalises every season to the current tag.
Joining them drops games with no error. teams.canonical() existed for
exactly this and had zero production callers; this is its first. An
unrecognised tag now raises rather than quietly shrinking the sample.

Correlation is the metric because it is invariant to the two things Layer
1a deliberately does not model — HFA is additive, points-per-rating-unit is
a multiplier, and both arrive in P3.
EOF
```

---

## Task 2: The state-space estimator and its preseason prior

The filter, and the prior it opens each season on. They ship together because
`run_filter` calls `prior.regress` for its season boundary — one implementation with one
caller, rather than the inline copy that let P2a's `composite()` drift into dead code.

**Files:** Create `analysis/nfl/prior.py`, `analysis/nfl/state.py`,
`tests/test_nfl_prior.py`, `tests/test_nfl_state.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_state.py
# tests/test_nfl_state.py
"""A weekly random walk on latent team strength, observed through plays."""
import polars as pl
import pytest

from analysis.nfl import ratings, state


def _obs(rows: list[dict]) -> pl.DataFrame:
    """Observation rows, as weekly_observations() would emit them."""
    base = {
        "season": 2025, "week": 1, "team": "KC", "opponent": "BUF",
        "side": "off", "play_type": "pass", "epa": 0.0,
        "success_rate": 0.4361, "plays": 25,
    }
    return pl.DataFrame([{**base, **r} for r in rows]).cast(state._OBS_SCHEMA)


def _plays(rows: list[dict]) -> pl.DataFrame:
    base = {"down": 1, "play_type": "pass", "epa": 0.0, "success": 1,
            "posteam": "KC", "defteam": "BUF", "season": 2025, "week": 1}
    return pl.DataFrame([{**base, **r} for r in rows])


def _at(states, season, week, team, column="pass_off"):
    row = states.filter(
        (pl.col("season") == season) & (pl.col("week") == week)
        & (pl.col("team") == team)
    )
    return row[column][0]


# ── observations ──────────────────────────────────────────────────────────

def test_both_sides_of_a_game_are_observed():
    """One game is evidence about four things: two offenses, two defenses."""
    obs = state.weekly_observations(_plays([{}]))
    assert set(obs["side"].to_list()) == {"off", "def"}
    assert set(obs["team"].to_list()) == {"KC", "BUF"}


def test_an_observation_names_the_opponent_that_produced_it():
    """Schedule strength is handled from this column and nothing else."""
    obs = state.weekly_observations(_plays([{}]))
    off = obs.filter((pl.col("team") == "KC") & (pl.col("side") == "off"))
    assert off["opponent"].to_list() == ["BUF"]


def test_observations_carry_the_play_count_that_backs_them():
    """Without n there is no shrinkage — this is why ratings.py kept counts."""
    obs = state.weekly_observations(_plays([{}] * 7))
    assert obs.filter(pl.col("side") == "off")["plays"].to_list() == [7]


def test_late_downs_never_reach_an_observation():
    obs = state.weekly_observations(_plays([{"down": 3}, {"down": 4}]))
    assert obs.is_empty()


# ── shrinkage ─────────────────────────────────────────────────────────────

def test_a_bigger_sample_moves_the_state_further():
    """The whole point of the phase: two plays must not rate like two hundred."""
    def after(plays):
        return _at(state.run_filter(_obs([
            {"week": 1, "plays": plays, "epa": 1.0},
            {"week": 2, "team": "DEN", "opponent": "LV"},
        ])), 2025, 2, "KC")
    assert after(200) > 10 * after(2)


def test_the_gain_never_exceeds_one():
    """A single week cannot overwrite the state, however many plays it had."""
    moved = _at(state.run_filter(_obs([
        {"week": 1, "plays": 10_000, "epa": 1.0},
        {"week": 2, "team": "DEN", "opponent": "LV"},
    ])), 2025, 2, "KC")
    assert moved < state.ratings.composite(1.0, 0.4361)


# ── byes ──────────────────────────────────────────────────────────────────

def test_a_bye_week_leaves_the_estimate_unchanged():
    """No game is not evidence of decline."""
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.5},
        {"week": 2, "team": "DEN", "opponent": "LV"},
        {"week": 3, "team": "DEN", "opponent": "LV"},
    ]))
    assert _at(states, 2025, 3, "KC") == pytest.approx(_at(states, 2025, 2, "KC"))


def test_a_bye_week_widens_the_uncertainty():
    """The team drifted for a week and we watched none of it."""
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.5},
        {"week": 2, "team": "DEN", "opponent": "LV"},
        {"week": 3, "team": "DEN", "opponent": "LV"},
    ]))
    played = _at(states, 2025, 2, "KC", "pass_off_var")
    bye = _at(states, 2025, 3, "KC", "pass_off_var")
    assert bye > played


def test_watching_a_team_play_narrows_the_uncertainty():
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.5}, {"week": 2, "epa": 0.5},
        {"week": 3, "team": "DEN", "opponent": "LV"},
    ]))
    assert _at(states, 2025, 3, "KC", "pass_off_var") < \
           _at(states, 2025, 1, "KC", "pass_off_var")


# ── point-in-time ─────────────────────────────────────────────────────────

def test_the_state_for_a_week_excludes_that_week():
    """Week 1's row is priced before week 1 was played, so it is still zero."""
    assert _at(state.run_filter(_obs([{"week": 1, "epa": 5.0}])), 2025, 1, "KC") == 0.0


def test_a_later_week_cannot_change_an_earlier_state():
    """The property that makes a walk-forward read reproducible."""
    early = _obs([{"week": w, "epa": 0.2} for w in (1, 2, 3)])
    before = state.run_filter(early).filter(pl.col("week") <= 3)
    later = pl.concat([early, _obs([{"week": w, "epa": -9.0} for w in (4, 5)])])
    after = state.run_filter(later).filter(pl.col("week") <= 3)
    assert before.equals(after)


# ── seasons ───────────────────────────────────────────────────────────────

def test_a_new_season_regresses_the_previous_one_toward_the_mean():
    """September's team is last season's team, regressed — not last season's team.

    Compared against a filter that keeps the state whole, so this measures the
    regression itself rather than how far the previous season had converged.
    """
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2, 3)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    regressed = state.run_filter(obs, state.FilterParams(season_carryover=0.7))
    kept = state.run_filter(obs, state.FilterParams(season_carryover=1.0))
    assert 0.0 < _at(regressed, 2025, 1, "KC") < _at(kept, 2025, 1, "KC")


def test_full_carryover_preserves_the_end_of_season_state():
    # A trailing week KC sits out makes the last recorded 2024 state equal to
    # its final post-update state — otherwise the comparison is against a row
    # taken BEFORE that week's update, and the two legitimately differ.
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2024, "week": 3, "team": "DEN", "opponent": "LV"}]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs, state.FilterParams(season_carryover=1.0))
    assert _at(states, 2025, 1, "KC") == pytest.approx(_at(states, 2024, 3, "KC"))


def test_zero_carryover_discards_it_entirely():
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs, state.FilterParams(season_carryover=0.0))
    assert _at(states, 2025, 1, "KC") == 0.0


def test_prior_seasons_never_enter_as_raw_plays():
    """The deliberate answer to 'history is included whole and unweighted'.

    A 2024 blowout may only reach 2025 through the carryover, scaled by it.
    If old plays were still being pooled, halving the carryover would not
    halve the September estimate.
    """
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    full = state.run_filter(obs, state.FilterParams(season_carryover=0.8))
    half = state.run_filter(obs, state.FilterParams(season_carryover=0.4))
    assert _at(half, 2025, 1, "KC") == pytest.approx(_at(full, 2025, 1, "KC") / 2)


# ── opponent adjustment ───────────────────────────────────────────────────

def test_the_same_output_against_a_tougher_defense_rates_higher():
    """Schedule strength, handled by the state instead of a fixed-point solve."""
    rows = []
    for week in (1, 2, 3):
        # BUF's defense crushes everyone; DEN's is lit up by everyone.
        for team in ("LV", "LAC", "SEA"):
            rows.append({"week": week, "team": team, "opponent": "BUF", "epa": -0.40})
            rows.append({"week": week, "team": team, "opponent": "DEN", "epa": 0.40})
            rows.append({"week": week, "team": "BUF", "opponent": team,
                         "side": "def", "epa": -0.40})
            rows.append({"week": week, "team": "DEN", "opponent": team,
                         "side": "def", "epa": 0.40})
        rows.append({"week": week, "team": "KC", "opponent": "BUF", "epa": 0.20})
        rows.append({"week": week, "team": "MIA", "opponent": "DEN", "epa": 0.20})
    states = state.run_filter(_obs(rows))
    assert _at(states, 2025, 3, "KC") > _at(states, 2025, 3, "MIA")


def test_defense_is_signed_so_higher_is_always_better():
    """Unsigned defense makes the worst defense look strongest downstream."""
    states = state.run_filter(_obs([
        {"week": 1, "team": "KC", "opponent": "BUF", "side": "def", "epa": -0.5},
        {"week": 1, "team": "DEN", "opponent": "LV", "side": "def", "epa": 0.5},
        {"week": 2, "team": "SEA", "opponent": "LAC"},
    ]))
    assert _at(states, 2025, 2, "KC", "pass_def") > _at(states, 2025, 2, "DEN", "pass_def")


# ── contract ──────────────────────────────────────────────────────────────

def test_the_filter_is_deterministic():
    obs = _obs([{"week": w, "epa": 0.1 * w} for w in (1, 2, 3)])
    assert state.run_filter(obs).equals(state.run_filter(obs))


def test_a_week_is_applied_from_one_shared_prior_state():
    """Order-independence: reversing the rows cannot change the answer.

    Applying updates as they are read would let an alphabetically-earlier
    team adjust against an opponent that had already moved this week.
    """
    # The defensive rows are load-bearing. With offense only, no defensive
    # state is written during the week and the opponent credit reads a value
    # nothing touched — so reversing the rows was a tautology that an
    # order-dependent implementation passed with a difference of exactly 0.
    obs = _obs([{"week": 1, "team": t, "opponent": o, "side": s, "epa": e}
                for t, o, s, e in (("KC", "BUF", "off", 0.3), ("BUF", "KC", "off", -0.1),
                                   ("BUF", "KC", "def", -0.4), ("KC", "BUF", "def", 0.2),
                                   ("DEN", "LV", "off", 0.2), ("LV", "DEN", "off", 0.4),
                                   ("LV", "DEN", "def", -0.3))]
               + [{"week": 2, "team": "SEA", "opponent": "LAC"}])
    assert state.run_filter(obs).equals(state.run_filter(obs.reverse()))


def test_exactly_the_thirty_two_current_franchises_are_rated():
    states = state.run_filter(_obs([{"week": 1}, {"week": 2, "team": "DEN", "opponent": "LV"}]))
    assert states["team"].n_unique() == 32


def test_an_empty_frame_returns_no_states_rather_than_raising():
    """Before any game has ever been played is a real state, not an error."""
    assert state.run_filter(state.weekly_observations(_plays([]).clear())).height == 0


def test_the_rating_variance_is_positive_and_finite():
    """P4 sizes bets from this; a NaN would size them silently wrong."""
    states = state.run_filter(_obs([{"week": 1}, {"week": 2, "team": "DEN", "opponent": "LV"}]))
    variances = states["rating_var"].to_list()
    assert all(v > 0 and v == v and v != float("inf") for v in variances)


def test_a_season_open_hook_overrides_the_carryover():
    """The seam the preseason prior plugs into (Task 3)."""
    def zero_everything(season, previous):
        return previous.with_columns(
            [pl.lit(0.0).alias(name) for name in state.SPLITS]
        )
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 1.0} for w in (1, 2)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs, season_open=zero_everything)
    assert _at(states, 2025, 1, "KC") == 0.0


def test_a_season_open_hook_that_forgets_a_team_raises():
    """A team silently missing its prior opens at the league mean, which
    reads as 'average' and is indistinguishable from real information."""
    def drop_kc(season, previous):
        return previous.filter(pl.col("team") != "KC")
    obs = pl.concat([
        _obs([{"season": 2024, "week": 1}]), _obs([{"season": 2025, "week": 1}]),
    ])
    with pytest.raises(ValueError, match="KC"):
        state.run_filter(obs, season_open=drop_kc)


def test_the_opponent_adjustment_works_on_DEFENSE_too():
    """The exact defect P2a shipped, guarded on the other side of the ball.

    P2a's adjustment moved only offense, and two defenses with identical raw
    allowed EPA — one having faced elite offenses, one terrible ones — came
    out bit-identical. tests/test_nfl_ratings.py has this test for the batch
    solve; the filter needs its own, because deleting the `- x[j, _OFF]` term
    here left the whole suite green.
    """
    rows = []
    for week in (1, 2, 3):
        # KC's offense lights everyone up; SEA's is inept.
        for victim in ("LV", "LAC", "MIA"):
            rows += [{"week": week, "team": "KC", "opponent": victim, "epa": 0.45},
                     {"week": week, "team": victim, "opponent": "KC",
                      "side": "def", "epa": 0.45},
                     {"week": week, "team": "SEA", "opponent": victim, "epa": -0.45},
                     {"week": week, "team": victim, "opponent": "SEA",
                      "side": "def", "epa": -0.45}]
        # BUF and DEN allow identical raw EPA; BUF did it against KC.
        rows += [{"week": week, "team": "BUF", "opponent": "KC",
                  "side": "def", "epa": 0.0},
                 {"week": week, "team": "DEN", "opponent": "SEA",
                  "side": "def", "epa": 0.0}]
    states = state.run_filter(_obs(rows))
    buf = _at(states, 2025, 3, "BUF", "pass_def")
    den = _at(states, 2025, 3, "DEN", "pass_def")
    assert buf > den, (
        "a defense that held a strong offense to the same raw EPA as a weak "
        "one must rate higher"
    )


def test_the_rating_is_ratings_team_rating_and_not_a_second_copy():
    """One definition of a rating, pinned to the live path.

    Without this, dropping the rush term, swapping the pass/rush weights, or
    dropping both defensive splits all left the suite green — between 4% and
    7% of the model's signal, silently.
    """
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.4},
        {"week": 1, "team": "BUF", "opponent": "KC", "side": "def", "epa": 0.4},
        {"week": 1, "team": "DEN", "opponent": "LV", "play_type": "run", "epa": -0.3},
        {"week": 2, "team": "SEA", "opponent": "LAC"},
    ])).filter((pl.col("season") == 2025) & (pl.col("week") == 2))

    expected = ratings.team_rating(states.select("team", *state.SPLITS)).sort("team")
    assert states.sort("team")["rating"].to_list() == pytest.approx(
        expected["rating"].to_list()
    )


def test_the_rating_variance_weights_the_splits_squared():
    """Variance adds under the SAME weights, squared — P4 sizes from this."""
    states = state.run_filter(_obs([
        {"week": 1, "epa": 0.4}, {"week": 2, "team": "SEA", "opponent": "LAC"},
    ])).filter((pl.col("season") == 2025) & (pl.col("week") == 2))
    row = states.filter(pl.col("team") == "KC").to_dicts()[0]
    assert row["rating_var"] == pytest.approx(
        ratings.PASS_WEIGHT ** 2 * (row["pass_off_var"] + row["pass_def_var"])
        + ratings.RUSH_WEIGHT ** 2 * (row["rush_off_var"] + row["rush_def_var"])
    )


def test_weekly_observations_average_epa_and_success_rather_than_summing():
    """The two numbers everything else is derived from, pinned to real values.

    Every other test of this function used epa=0.0 and success=1, so mean and
    sum were indistinguishable and success_rate could have been a constant.
    """
    obs = state.weekly_observations(_plays([
        {"epa": 0.6, "success": 1}, {"epa": 0.2, "success": 0},
        {"epa": -0.2, "success": 0}, {"epa": 0.4, "success": 1},
    ]))
    off = obs.filter((pl.col("team") == "KC") & (pl.col("side") == "off"))
    assert off["epa"][0] == pytest.approx(0.25)
    assert off["success_rate"][0] == pytest.approx(0.5)
    assert off["plays"][0] == 4


def test_an_unknown_team_tag_raises_rather_than_deleting_the_evidence():
    """Skipping kept the frame at 32 rows and its shape, with both teams still
    rated off evidence that had quietly been removed."""
    with pytest.raises(ValueError, match="ZZZ"):
        state.run_filter(_obs([{"week": 1, "opponent": "ZZZ"}]))


def test_a_legacy_team_tag_is_mapped_forward_rather_than_dropped():
    legacy = state.run_filter(_obs([
        {"week": 1, "team": "OAK", "opponent": "BUF", "epa": 0.5},
        {"week": 2, "team": "SEA", "opponent": "LAC"},
    ]))
    assert _at(legacy, 2025, 2, "LV") != 0.0


def test_a_season_open_hook_returning_nulls_raises():
    """A prior built with a LEFT JOIN returns all 32 teams with holes in them.

    The row-count guard passes, and the null becomes a NaN that the opponent
    adjustment spreads to every team in the league while still looking like a
    rating.
    """
    def holed(season, previous):
        return previous.with_columns(
            pl.when(pl.col("team") == "KC").then(None).otherwise(pl.col("pass_off"))
            .alias("pass_off")
        )
    obs = pl.concat([
        _obs([{"season": 2024, "week": 1}]), _obs([{"season": 2025, "week": 1}]),
    ])
    with pytest.raises(ValueError, match="pass_off"):
        state.run_filter(obs, season_open=holed)


def test_filter_parameters_are_validated_when_they_are_built():
    """prior.regress's carryover check only fires at a season BOUNDARY, so a
    single-season run never reached it and a negative process_var produced
    negative variances with no warning."""
    with pytest.raises(ValueError, match="season_carryover"):
        state.FilterParams(season_carryover=5.0)
    with pytest.raises(ValueError, match="process_var"):
        state.FilterParams(process_var=-0.01)
    with pytest.raises(ValueError, match="observation_var"):
        state.FilterParams(observation_var=0.0)
    with pytest.raises(ValueError, match="season_open_var"):
        state.FilterParams(season_open_var=0.0)


def test_a_new_season_reopens_the_uncertainty_it_had_narrowed():
    """September is not December with a different date on it.

    A season's worth of observations narrows the variance; the offseason is
    the largest unobserved gap there is — a draft, free agency and a coaching
    carousel — so the filter must widen again rather than carrying December's
    confidence into Week 1. Removing the reset left the suite green.
    """
    obs = pl.concat([
        _obs([{"season": 2024, "week": w, "epa": 0.3} for w in range(1, 8)]),
        _obs([{"season": 2025, "week": 1}]),
    ])
    states = state.run_filter(obs)
    december = _at(states, 2024, 7, "KC", "pass_off_var")
    september = _at(states, 2025, 1, "KC", "pass_off_var")
    assert september > december
```
```python
# tests/test_nfl_prior.py
"""The preseason prior: what a team is in September, before it has played."""
import polars as pl
import pytest

from analysis.nfl import prior, state

COLUMNS = ("pass_off", "rush_off", "pass_def", "rush_def")


def _previous(**overrides) -> pl.DataFrame:
    base = {"pass_off": 0.20, "rush_off": 0.10, "pass_def": -0.05, "rush_def": 0.30}
    base.update(overrides)
    return pl.DataFrame([{"team": "KC", **base}])


def test_the_current_season_carries_full_weight():
    assert prior.season_weight(0.7, 0) == 1.0


def test_older_seasons_decay_geometrically():
    """The recursion made explicit: season S-k weighs carryover**k.

    This is what makes the prior 'regressed prior-2-season EPA' without ever
    choosing a cutoff — there is no window edge for a season to fall off.
    """
    assert prior.season_weight(0.7, 1) == pytest.approx(0.70)
    assert prior.season_weight(0.7, 2) == pytest.approx(0.49)
    assert prior.season_weight(0.7, 3) == pytest.approx(0.343)


def test_a_negative_lookback_raises():
    with pytest.raises(ValueError, match="seasons_back"):
        prior.season_weight(0.7, -1)


def test_regressing_scales_every_split():
    out = prior.regress(_previous(), COLUMNS, 0.5)
    assert out["pass_off"][0] == pytest.approx(0.10)
    assert out["rush_def"][0] == pytest.approx(0.15)
    assert out["pass_def"][0] == pytest.approx(-0.025)


def test_full_carryover_leaves_the_state_untouched():
    assert prior.regress(_previous(), COLUMNS, 1.0).equals(_previous())


def test_zero_carryover_returns_the_league_mean():
    """Centred splits make 'no information' and 'average' the same point."""
    out = prior.regress(_previous(), COLUMNS, 0.0)
    assert all(out[name][0] == 0.0 for name in COLUMNS)


def test_a_carryover_above_one_raises():
    """Above 1 amplifies last season rather than regressing it."""
    with pytest.raises(ValueError, match="carryover"):
        prior.regress(_previous(), COLUMNS, 1.5)


def test_a_negative_carryover_raises():
    """Below 0 flips last season's sign — a good team opens bad."""
    with pytest.raises(ValueError, match="carryover"):
        prior.regress(_previous(), COLUMNS, -0.2)


def test_columns_that_were_not_named_are_left_alone():
    out = prior.regress(_previous(), ("pass_off",), 0.5)
    assert out["pass_off"][0] == pytest.approx(0.10)
    assert out["rush_off"][0] == pytest.approx(0.10)


def test_without_a_prior_there_is_no_week_one_price_at_all():
    """The reason the prior exists, stated as an assertion.

    With no carryover every team opens identical, so every week-1 edge is
    exactly zero — not a weak signal, no signal. Correlation against a
    constant is undefined, which is why week 1 cannot be scored without this.
    """
    observations = pl.concat([
        _obs(season=2024, week=1, team="KC", opponent="BUF", epa=1.0),
        _obs(season=2024, week=2, team="KC", opponent="DEN", epa=1.0),
        _obs(season=2025, week=1, team="KC", opponent="BUF"),
    ])
    without = state.run_filter(observations, state.FilterParams(season_carryover=0.0))
    opening = without.filter((pl.col("season") == 2025) & (pl.col("week") == 1))
    assert opening["rating"].n_unique() == 1

    with_prior = state.run_filter(observations, state.FilterParams(season_carryover=0.7))
    opening = with_prior.filter((pl.col("season") == 2025) & (pl.col("week") == 1))
    assert opening["rating"].n_unique() > 1


def test_run_filter_opens_a_season_through_this_module():
    """One implementation, not two.

    P2a shipped composite() with no production caller while _side carried a
    copy, so every test of it tested dead code. Pinning the default here means
    a change to prior.regress cannot silently miss the live path.
    """
    observations = pl.concat([
        _obs(season=2024, week=1, team="KC", opponent="BUF", epa=1.0),
        _obs(season=2025, week=1, team="KC", opponent="BUF"),
    ])
    params = state.FilterParams(season_carryover=0.5)
    default = state.run_filter(observations, params)

    def explicit(season, previous):
        return prior.regress(previous, state.SPLITS, 0.5)

    assert default.equals(state.run_filter(observations, params, season_open=explicit))


def _obs(**overrides) -> pl.DataFrame:
    base = {
        "season": 2025, "week": 1, "team": "KC", "opponent": "BUF",
        "side": "off", "play_type": "pass", "epa": 0.0,
        "success_rate": 0.4361, "plays": 25,
    }
    return pl.DataFrame([{**base, **overrides}]).cast(state._OBS_SCHEMA)
```
- [ ] **Step 2: Run to verify it fails**

- [ ] **Step 3: Implement the prior**

```python
# analysis/nfl/prior.py
"""The preseason prior — what a team is in September, before it has played.

WITHOUT ONE THERE IS NO WEEK 1. Set the carryover to zero and every team opens
identical: the edge is 0.000 for every game and the correlation is *undefined*,
not merely poor. Measured — `carryover=0.0` returns NaN on week 1 while every
positive value returns a real number. The prior is not a refinement of the
estimator, it is the only reason a week-1 price exists at all.

WHAT IT IS. Last season's filtered end-state, regressed toward the league mean.
Because that end-state was itself opened from the season before it, the weight
on season S-k is carryover**k — an exponential decay over seasons rather than a
window with an edge. At carryover 0.70 that is 0.70 / 0.49 / 0.34 on the three
prior seasons, which is spec 4.1's "regressed prior-2-season adjusted EPA" in
recursive form, with no cutoff to choose arbitrarily.

This is the deliberate answer to "multi-season history is currently included
whole and unweighted." Measured on the batch solve it replaces, pooling raw
plays across seasons costs 0.14 of correlation between its best and worst
window; this decays instead of pooling, and the held-out score does not move
whether the filter is started in 1999, 2015 or 2020.

WHAT IT IS NOT — four candidates from spec 4.1, each rejected on evidence
rather than left unbuilt. Recorded here because the next person to reach for
them deserves to start where this finished.

  DRAFT CAPITAL — built and measured 2026-08-20, HURTS monotonically at every
  weight tried, on both the tuning and held-out windows, at week 1 and weeks
  2-4 alike (holdout week 1: 0.3203 with no draft term, 0.2968 at weight 0.02,
  0.2394 at 0.05, 0.1083 at 0.10). The reason is structural, not a bad curve:
  bad teams pick early, so draft capital is largely a restatement of "you were
  bad last year" — which the carryover already encodes, and already corrects
  for by regressing toward the mean. Adding it positively double-counts in the
  wrong direction. `load_draft_picks` is therefore deliberately NOT registered;
  see MASTER_NOTES for the two traps it carries.

  COACH CONTINUITY — built and measured, neutral to slightly negative (holdout
  week 1: 0.3203 unpenalised, 0.3090 / 0.2953 / 0.2727 at penalties of
  0.15 / 0.30 / 0.50). It is genuinely Tier A and genuinely knowable before
  kickoff, which is why it was worth testing; it simply carries no signal this
  layer does not already have.

  ROSTER CONTINUITY — not usable, on two independent grounds. `rosters_weekly`
  is Tier B, so it is barred from every pre-2026 fold; and its weeks start at
  1, so a strictly point-in-time read returns nothing for season S at the
  moment a preseason prior is needed. Deferred to the live path.

  VEGAS WIN TOTALS — The Odds API has no NFL season win-totals market (every
  candidate key 422s). The Super Bowl futures board is Tier B and cannot enter
  a pre-2026 fold; it is for forward CLV attribution only.

A NOTE ON FITTING THE MAGNITUDE. Correlation is scale-invariant, and a week-1
rating is exactly the previous end-state times the carryover — so at week 1 the
coefficient barely moves the metric at all (measured spread across carryover
0.3 to 1.0 on the tuning window: 0.0008). Its magnitude is therefore fitted on
weeks 2-18, where it genuinely bites, and week 1 is reported rather than
optimised. Fitting a parameter on a metric that cannot see it is how a number
gets chosen by noise.
"""
from __future__ import annotations

import polars as pl


def season_weight(carryover: float, seasons_back: int) -> float:
    """Effective weight on a season ``seasons_back`` before the current one.

    The recursion made explicit: opening season S at ``carryover`` times the
    end of S-1, which itself opened at ``carryover`` times the end of S-2,
    puts weight carryover**k on season S-k.
    """
    if seasons_back < 0:
        raise ValueError(f"seasons_back must be >= 0, got {seasons_back}")
    return carryover ** seasons_back


def regress(previous: pl.DataFrame, columns, carryover: float) -> pl.DataFrame:
    """Regress a filtered end-of-season state toward the league mean.

    The league mean is 0.0 by construction: every split is centred, offense
    and defense against each other, so "no information" and "average" are the
    same point. A team with no prior state therefore opens at average, which
    is the honest position for an expansion or relocated franchise.
    """
    if not 0.0 <= carryover <= 1.0:
        raise ValueError(
            f"carryover must be in [0, 1], got {carryover}. Above 1 amplifies "
            "last season instead of regressing it; below 0 flips its sign."
        )
    return previous.with_columns(
        [(pl.col(name) * carryover).alias(name) for name in columns]
    )
```
- [ ] **Step 4: Implement the filter**

```python
# analysis/nfl/state.py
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
```
- [ ] **Step 5: Verify green**

Expected: **1070 tests** in the full suite (1026 + 33 + 11).

- [ ] **Step 6: Measure it on real data**

```bash
python scripts/nfl_walkforward.py --history 1999
```

The `state` rater must beat the `batch` rater in **every** phase. Record both. At this
point the filter still carries hand-picked parameters — Task 3 replaces them with fitted
ones, and the number will move slightly.

- [ ] **Step 7: Commit**

```bash
git add analysis/nfl/prior.py analysis/nfl/state.py tests/test_nfl_prior.py tests/test_nfl_state.py
git commit -F - <<'EOF'
feat: a weekly state-space filter over team strength, with a preseason prior

Each team carries four latent strengths evolving as a weekly random walk,
observed through that week's plays — a scalar Kalman filter per (team,
split). Three things fall out of the model rather than being bolted on:

  SHRINKAGE   gain is P/(P + r/n), so two plays cannot rate like two
              hundred. This is what ratings.py started carrying counts for.
  BYES        a week with no game is a predict step with no update: the
              mean holds and the variance widens.
  UNCERTAINTY P travels with the mean, which P4 needs for sizing.

Opponent adjustment happens INSIDE the filter — a team's weekly observation
is credited with the opponent's current filtered strength — so schedule
strength uses the state that already exists instead of a separate
fixed-point solve over all history. There is no iteration to converge, and
the same sweep takes 0.3s where the batch solve took 43s.

The preseason prior is last season's end-state regressed toward the mean.
Because that state was itself opened from the season before, the weight on
season S-k is carryover**k — spec 4.1's "regressed prior-2-season adjusted
EPA" in recursive form, with no cutoff to pick arbitrarily. It is also the
deliberate answer to "multi-season history is included whole and
unweighted": it is not included whole, it decays. Measured, the held-out
score no longer depends on how far back the filter starts at all.

Three further prior inputs from spec 4.1 were BUILT and MEASURED, and none
earned a place. Draft capital hurt monotonically at every weight (holdout
week 1: 0.3203 / 0.2968 / 0.2394 / 0.1083 at 0 / 0.02 / 0.05 / 0.10),
because bad teams pick early and the carryover already encodes and corrects
for that. Coach continuity was neutral. Roster continuity is unavailable on
two independent grounds: rosters_weekly is Tier B, and its weeks start at
1, so a point-in-time read returns nothing for the season being opened.
load_draft_picks is therefore deliberately NOT registered — it would add a
Tier-A-labelled table whose zero-filled career columns the null-rate leak
test cannot catch, to buy a feature that makes the model worse.

Without a prior there is no week-1 price at all: at carryover 0 every team
opens identical and the correlation is undefined, not merely poor.
EOF
```

---

## Task 3: Fit the parameters honestly

Four numbers define the filter's memory. They are searched on **2016-2020** and scored
**once** on 2021-2025, and the API is what enforces that direction rather than care.

**Files:** Create `analysis/nfl/fit.py`, `scripts/fit_nfl_state.py`,
`tests/test_nfl_state_fit.py`. Edit `analysis/nfl/state.py` (defaults) and
`tests/test_nfl_utc_discipline.py`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_state_fit.py
"""Fitting the filter without fitting it on the games it is reported on."""
import polars as pl
import pytest

from analysis.nfl import fit, state


def test_the_searched_grid_is_declared_as_constants():
    """Recorded so a default that drifts outside it is a failure, not a footnote."""
    grid = fit.parameter_grid()
    assert len(grid) == (
        len(fit.PROCESS_VAR) * len(fit.OBSERVATION_VAR)
        * len(fit.SEASON_CARRYOVER) * len(fit.SEASON_OPEN_VAR)
    )


def test_the_shipped_defaults_lie_inside_the_grid_that_was_searched():
    """A default nobody searched is a guess wearing a measurement's clothes."""
    assert state.FilterParams() in fit.parameter_grid()


def test_a_single_point_grid_returns_that_point():
    only = state.FilterParams(0.0007, 0.9, 0.6, 0.01)
    assert fit.parameter_grid((0.0007,), (0.9,), (0.6,), (0.01,)) == (only,)


def test_overlapping_tune_and_holdout_windows_raise():
    """One shared season leaks the answer into the choice, invisibly."""
    with pytest.raises(ValueError, match="share seasons"):
        fit.assert_disjoint((2016, 2021), (2021, 2025))


def test_adjacent_windows_are_accepted():
    fit.assert_disjoint((2016, 2020), (2021, 2025))


def test_selection_takes_tuning_scores_and_nothing_else():
    """Structurally incapable of ranking by the holdout.

    select() receives a mapping of params -> tuning score. There is no
    argument through which a held-out result could reach it.
    """
    worse = state.FilterParams(0.0001, 0.3, 0.4, 0.005)
    better = state.FilterParams(0.001, 5.0, 1.0, 0.08)
    assert fit.select({worse: 0.10, better: 0.30}) is better


def test_selecting_with_nothing_scored_raises():
    with pytest.raises(ValueError, match="no candidates"):
        fit.select({})


def test_the_fit_returns_the_TUNE_winner_when_the_holdout_prefers_another(monkeypatch):
    """The module's central guarantee, tested so that it can actually fail.

    The previous version of this test built a toy fixture and hoped the two
    windows would disagree. They did not — tune and holdout picked the same
    parameters — so the assertion was vacuous, and a fit() that ranked by the
    HOLDOUT passed it. That is the mistake this whole module exists to
    prevent, so the scores are dictated here rather than wished for.
    """
    a = state.FilterParams(0.0003, 1.2, 0.70, 0.005)
    b = state.FilterParams(0.0010, 1.2, 0.70, 0.005)
    tune, holdout = (2016, 2017), (2018, 2019)
    dictated = {
        (a, tune): 0.40, (b, tune): 0.20,      # the tuning window prefers a
        (a, holdout): 0.10, (b, holdout): 0.90,  # the holdout prefers b, loudly
    }
    calls = []

    def fake_score(observations, schedules, params, seasons):
        calls.append((params, seasons))
        return dictated[(params, seasons)]

    monkeypatch.setattr(fit, "score", fake_score)
    result = fit.fit(None, None, grid=(a, b), tune=tune, holdout=holdout)

    assert result.params is a, "the tuning winner must win"
    assert result.tune == 0.40
    assert result.holdout == 0.10, "the holdout is reported for the CHOSEN params"
    assert result.searched == 2
    # Scored on the holdout exactly once, and only after the choice was made.
    holdout_calls = [c for c in calls if c[1] == holdout]
    assert holdout_calls == [(a, holdout)]
    assert calls.index((a, holdout)) == len(calls) - 1


def test_the_fit_itself_refuses_overlapping_windows():
    """assert_disjoint is tested directly elsewhere; this pins that fit()
    actually calls it. Deleting the call left the whole suite green."""
    observations, schedules = _two_window_fixture()
    with pytest.raises(ValueError, match="share seasons"):
        fit.fit(observations, schedules, grid=(state.FilterParams(),),
                tune=(2016, 2018), holdout=(2018, 2019))


def test_the_holdout_score_is_reported_alongside_the_tuning_score():
    """Both numbers, so the size of the optimism is visible rather than hidden."""
    observations, schedules = _two_window_fixture()
    result = fit.fit(observations, schedules,
                     grid=(state.FilterParams(),),
                     tune=(2016, 2017), holdout=(2018, 2019))
    assert result.tune == result.tune      # finite, not NaN
    assert result.holdout == result.holdout


def _two_window_fixture():
    """Four seasons of toy games: two teams that alternate which is stronger."""
    obs_rows, games = [], []
    for season in (2016, 2017, 2018, 2019):
        strong, weak = ("KC", "BUF") if season % 2 == 0 else ("BUF", "KC")
        for week in range(1, 8):
            for team, epa in ((strong, 0.4), (weak, -0.4)):
                other = weak if team == strong else strong
                obs_rows.append({
                    "season": season, "week": week, "team": team,
                    "opponent": other, "side": "off", "play_type": "pass",
                    "epa": epa, "success_rate": 0.4361, "plays": 30,
                })
            games.append({
                "game_id": f"{season}_{week}", "season": season, "week": week,
                "game_type": "REG", "home_team": strong, "away_team": weak,
                "result": 7.0, "spread_line": 3.0,
            })
        # A margin that varies, so the correlation is defined.
        for index, game in enumerate(games[-7:]):
            game["result"] = float(index) - 3.0
            game["spread_line"] = float(index) * 0.5 - 1.5
    observations = pl.DataFrame(obs_rows).cast(state._OBS_SCHEMA)
    return observations, pl.DataFrame(games)


def test_a_backwards_window_raises_rather_than_passing_vacuously():
    """`range(2025, 2022)` is empty, and an empty set overlaps nothing.

    Written the wrong way round, two windows covering the SAME five seasons
    passed the disjointness check. A guard a typo can turn into a no-op is
    worse than no guard, because it still reads like one.
    """
    with pytest.raises(ValueError, match="backwards"):
        fit.assert_disjoint((2020, 2016), (2021, 2025))
    with pytest.raises(ValueError, match="backwards"):
        fit.assert_disjoint((2016, 2020), (2025, 2021))
    with pytest.raises(ValueError, match="backwards"):
        fit.assert_disjoint((2025, 2021), (2021, 2025))


def test_a_nan_score_cannot_win_a_search_by_being_enumerated_first():
    """max() keeps the first element when every comparison is False.

    Measured before the guard: a NaN placed first won the whole search; the
    same NaN placed last lost it. Whether a parameter set wins must not depend
    on where it sits in the grid.
    """
    good = state.FilterParams(0.0003, 1.2, 0.7, 0.005)
    broken = state.FilterParams(0.001, 1.2, 0.7, 0.005)
    with pytest.raises(ValueError, match="NaN"):
        fit.select({broken: float("nan"), good: 0.35})
    with pytest.raises(ValueError, match="NaN"):
        fit.select({good: 0.35, broken: float("nan")})


def test_the_burn_in_requirement_is_stated_as_a_number():
    """The tuning score — the one the choice is made on — is NOT insensitive
    to how far back the filter starts. Measured: 1999/2010/2014 give
    0.358147/0.358146/0.358144, but 2015 gives 0.356911. Two seasons of
    burn-in is enough and one is not, so the requirement is a constant the
    script asserts against rather than a comment it hopes someone reads.
    """
    assert fit.MIN_BURN_IN_SEASONS >= 2
```
- [ ] **Step 2: Run to verify it fails**

- [ ] **Step 3: Implement**

```python
# analysis/nfl/fit.py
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
```
```python
# scripts/fit_nfl_state.py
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

# pbp is loaded from here so the filter's state is warm before the tuning
# window opens. The HOLDOUT score is insensitive to it — 0.3642 whether the
# filter starts in 1999, 2015 or 2020 — but the TUNING score, which is the one
# the choice is actually made on, is not quite: 1999/2010/2014 give
# 0.358147/0.358146/0.358144 while 2015 gives 0.356911. One season of burn-in
# is too few; two is enough. Asserted below rather than trusted to a comment.
HISTORY_FROM = 2014


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true",
                        help="a 4-point grid, to check the wiring cheaply")
    args = parser.parse_args()

    burn_in = fit.TUNE_SEASONS[0] - HISTORY_FROM
    if burn_in < fit.MIN_BURN_IN_SEASONS:
        raise SystemExit(
            f"HISTORY_FROM={HISTORY_FROM} leaves {burn_in} season(s) of burn-in "
            f"before the tuning window opens at {fit.TUNE_SEASONS[0]}; "
            f"{fit.MIN_BURN_IN_SEASONS} are needed. The fit would be made on a "
            "filter that is still opening from zero."
        )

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
```
```python
# tests/test_nfl_utc_discipline.py (fragment)
    "scripts/fit_nfl_state.py",
```

- [ ] **Step 4: Verify green**

Expected: **1083 tests** (1070 + 13). Then check the wiring cheaply:

```bash
python scripts/fit_nfl_state.py --quick
```

- [ ] **Step 5: Run the real fit** — roughly 4 minutes over 300 candidates

```bash
python scripts/fit_nfl_state.py
```

Measured 2026-08-20, and what the shipped defaults must match:

```
process_var       0.0003
observation_var   1.2
season_carryover  0.7
season_open_var   0.005

tune    r = +0.3581   (2016, 2020)
HOLDOUT r = +0.3642   (2021, 2025)
```

If the fit selects different parameters, **stop and report it** — do not edit the
defaults to match a different answer and do not re-run until it agrees.

**Note what is deliberately NOT shipped.** A hand-picked `process_var` of 0.0005 scores
**0.3649** on the holdout — marginally better than the fitted 0.3642. It was found by
looking at the held-out window, which makes it an in-sample number by another route.
0.3642 ships. This is the same discipline that retired 0.903.

- [ ] **Step 6: Confirm the shipped defaults are the fitted ones.**

      This plan was written AFTER the fit was run, so the Task 2 block for
      `analysis/nfl/state.py` already carries the fitted values and the fitted
      docstring — `plan_task_diff` compares against the end state, not against an
      intermediate one. Task 3's job is therefore to VERIFY that a fresh fit reproduces
      them, not to discover them. If it does not, the defaults are wrong and this is a
      **stop and report**, not an edit.

- [ ] **Step 7: Commit**

```bash
git add analysis/nfl/fit.py scripts/fit_nfl_state.py tests/test_nfl_state_fit.py analysis/nfl/state.py tests/test_nfl_utc_discipline.py
git commit -F - <<'EOF'
feat: fit the filter on 2016-2020, score it once on 2021-2025

Four parameters define the filter's memory, and they were placeholders.
A 300-point grid searched on the tuning window picks q=0.0003, r=1.2,
carryover=0.70, p0=0.005 — tuning r=0.3581, held-out r=0.3642.

The direction of information is enforced by the API, not by care. select()
is handed a mapping of params to TUNING score and has no argument through
which a held-out result could reach it; the holdout is scored exactly once,
afterwards, for parameters already chosen. Overlapping windows raise.

This repo has already made the other mistake once: P2a's headline 0.903 was
measured on the games it described, and the unadjusted rating scored 0.9002
on the identical metric, so the number could not distinguish the model from
doing nothing.

Week 1 is reported and never optimised. Correlation is scale-invariant and
a week-1 rating is exactly the previous end-state times the carryover, so
the coefficient barely moves the metric — measured spread across 0.3 to 1.0
on the tuning window is 0.0008, on n=79. Fitting a parameter against a
metric that cannot see it selects noise.

Not shipped: a hand-picked process_var of 0.0005 scores 0.3649 held out,
marginally better than the fitted 0.3642. It was found by looking at the
holdout, which makes it in-sample by another route.
EOF
```

---

## Task 4: Verification, notes, and the PR

- [ ] **Step 1: Full suite** — expect **1083** exactly. If it disagrees, report rather
      than adjust.
- [ ] **Step 2: MLB isolation** — the command at the top of this plan must print nothing,
      and the entrypoint import must succeed.
- [ ] **Step 3: The headline measurement, run for real**

```bash
python scripts/nfl_walkforward.py --history 1999
```

Both raters, all four phases. The `state` rater must reproduce the result table at the
top of this plan. Paste the real output into the PR body — not a retyped version of it.

- [ ] **Step 4: Update `MASTER_NOTES.md`**

  - **Decisions** — the estimator and why a filter replaces the batch solve; prior seasons
    decay rather than pooling; the prior is the carryover alone, with draft capital and
    coach continuity measured and rejected; `load_draft_picks` deliberately not registered.
  - **Measured facts** — correcting the record: 0.2596 IS reproducible, with the 2021-2025
    window that was never written down, and the window is worth 0.14 of correlation.
    The `load_schedules()` era-correct tag trap (924 games). The `draft_picks` PFR dialect
    and its zero-filled career columns that a null-rate test cannot catch. `rating_var`
    reaching steady state and being a weak signal. The test baseline being 1009, not the
    1006 the brief stated.
  - **Deferred / Owed** — roster continuity to the live path, under the existing Tier B
    entry; a scale/HFA calibration to P3, since correlation deliberately cannot see them.
  - **Phase status** — the P2b row, 1009 → 1083.

- [ ] **Step 5: Open the PR.** State what shipped, where reality disagreed with the plan,
      which review findings were fixed and which deferred, and that a human need take **no**
      action — this phase installs nothing and changes no scheduled job.

---

## What is deliberately NOT here

- **The QB layer.** P2c. `qb_epa` and `cpoe` are present in pbp and verified available;
  the layer is separable by construction (`team_rating = non_qb_rating + qb_value`), and
  it is the single biggest remaining gap to the market — a starter→backup swap is worth
  3-7 points of spread and this model cannot see one.
- **Dynamic HFA.** P2d. Correlation is invariant to an additive constant, so HFA cannot
  even be measured on this phase's metric.
- **The points-per-rating-unit scale.** P3, for the same reason. This phase delivers
  ordering and relative magnitude; converting a rating edge into a margin is the game
  engine's job.
- **Registering `load_draft_picks`.** Measured, rejected, and the reasons recorded. Not
  an oversight and not deferred work — a decision.
- **Any calibration against nfelo.** That is P2's promotion gate and wants the full
  Layer 1 estimate including the QB layer, not this.
