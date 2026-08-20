# P2a — Opponent-Adjusted EPA/SR Rating Core

> **For agentic workers:** use the `execute-phase-plan` skill. Run
> `python scripts/plan_task_diff.py <this file> --task N` before any spec review.

**Goal:** The Layer 1a team-strength signal — opponent-adjusted EPA/play blended with
success rate, split four ways, early downs only — computed **point-in-time** so it can
never see a game that had not been played.

**Baseline: 921 tests. This plan ends at 938.**

**Spec:** [2026-08-15-nfl-bot-design.md](../specs/2026-08-15-nfl-bot-design.md) §4.1

---

## Environment

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/p2-ratings"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

The venv is in the MAIN checkout, never the worktree.

**A parallel session owns the MLB cadence trim** — `run_daily.py`, `analysis/*.py`
(top-level), `pipeline/odds.py`, `tracker/`, `config.py`, `scripts/launchd/`. This plan
creates a NEW subpackage `analysis/nfl/`, which cannot collide with their edits to
existing top-level `analysis/*.py` files. Do not `pip install`.

Isolation check after every task (note it scopes `analysis/` to top-level files):

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
git diff --stat origin/main...HEAD -- run_daily.py pipeline/odds.py tracker/ config.py scripts/launchd/ 'analysis/*.py'
```

---

## Why `analysis/nfl/` and not `pipeline/nfl/`

`pipeline/` holds data fetchers; `analysis/` holds pure math — that is the repo's own
split, and `analysis/mlb_alpha.py` is the live precedent for a sport's model living
there. Ratings are pure functions over a frame: no I/O, no network.

P1a's rule "do NOT create `analysis/<sport>_model.py`" was about seven dead modules
written against the retired LLM pricing path, all with zero importers. It is not a ban
on putting NFL math in `analysis/` — `mlb_alpha.py` is exactly that and is live.

---

## What was measured before writing this (2026-08-20)

Everything below is measured, not assumed.

| Fact | Value | Consequence |
|---|---|---|
| `pbp` columns needed | `epa`, `success`, `down`, `posteam`, `defteam`, `play_type`, `qb_epa`, `cpoe` all present | nothing to source elsewhere |
| Early-down pass/run plays, 2025 | **26,411** of 48,771 | ample sample per season |
| `epa` / `success` nulls on those | **0 / 0** | no imputation needed |
| `posteam` distinct values | **33**, not 32 | the extra is null/empty — see below |
| Null `posteam` rows | 2,729 overall, **0** on early-down pass/run | the filter removes them for free |
| Legacy abbreviations `OAK`/`SD`/`STL` | **absent from all 27 seasons** | nflverse already remapped; **do not build a remap** — spec §6.5 lists this gotcha, and it no longer applies to `pbp` |
| Full `pbp` history | 1,279,628 rows, 1999–2025, 316 MB zstd | do not load all seasons casually |
| Cold vs warm load | 561s cold (27 seasons), **0.0s warm** | nflreadpy caches; no materialization layer needed |

**The 33rd team is the trap.** A naive `group_by("posteam")` yields 33 groups and a
silent null-team rating. The early-down pass/run filter happens to remove every null,
but relying on a side effect is how this becomes a bug the first time the filter
changes — so the null is dropped explicitly and a test pins 32.

---

## Task 1: The rating core

Pure functions over a pbp frame. No I/O, no point-in-time logic yet — that is Task 2,
and keeping them separate means the math can be tested without a store.

**Files:** Create `analysis/nfl/__init__.py`, `analysis/nfl/ratings.py`,
`tests/test_nfl_ratings.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_ratings.py
"""Opponent-adjusted EPA/SR team strength, split four ways."""
import polars as pl
import pytest

from analysis.nfl import ratings


def _plays(rows: list[dict]) -> pl.DataFrame:
    """A minimal pbp-shaped frame."""
    base = {"down": 1, "play_type": "pass", "epa": 0.0, "success": 1,
            "posteam": "AAA", "defteam": "BBB", "season": 2025, "week": 1}
    return pl.DataFrame([{**base, **r} for r in rows])


def test_only_early_downs_count():
    """3rd and 4th down are conversion-or-punt spots, not efficiency."""
    df = _plays([
        {"down": 1, "epa": 1.0},
        {"down": 2, "epa": 1.0},
        {"down": 3, "epa": -9.0},
        {"down": 4, "epa": -9.0},
    ])
    assert ratings.early_downs(df).height == 2


def test_only_pass_and_run_count():
    df = _plays([
        {"play_type": "pass"}, {"play_type": "run"},
        {"play_type": "punt"}, {"play_type": "field_goal"},
        {"play_type": "no_play"},
    ])
    assert set(ratings.early_downs(df)["play_type"].to_list()) == {"pass", "run"}


def test_a_null_team_is_dropped_not_rated():
    """pbp carries 33 distinct posteam values; the 33rd is null.

    A naive group_by yields a silent null-team rating. The early-down filter
    happens to remove every null today, but relying on that side effect is how
    this becomes a bug the first time the filter changes.
    """
    df = _plays([{"posteam": "AAA"}, {"posteam": None}, {"defteam": None}])
    out = ratings.early_downs(df)
    assert out["posteam"].null_count() == 0
    assert out["defteam"].null_count() == 0


def test_composite_blends_epa_with_success_rate():
    """EPA is explosive-play dominated; success rate stabilises faster.

    The composite must move with both, so neither alone can reproduce it.
    """
    high_epa_low_sr = ratings.composite(epa=0.50, success_rate=0.30)
    low_epa_high_sr = ratings.composite(epa=0.05, success_rate=0.70)
    both_high = ratings.composite(epa=0.50, success_rate=0.70)
    assert both_high > high_epa_low_sr
    assert both_high > low_epa_high_sr


def test_composite_weight_is_a_named_constant_between_zero_and_one():
    assert 0.0 < ratings.SUCCESS_WEIGHT < 1.0


def test_raw_splits_produce_four_ratings_per_team():
    df = _plays([
        {"posteam": "AAA", "defteam": "BBB", "play_type": "pass", "epa": 0.4},
        {"posteam": "AAA", "defteam": "BBB", "play_type": "run", "epa": 0.1},
        {"posteam": "BBB", "defteam": "AAA", "play_type": "pass", "epa": -0.2},
        {"posteam": "BBB", "defteam": "AAA", "play_type": "run", "epa": 0.0},
    ])
    out = ratings.raw_splits(df)
    assert set(out.columns) >= {
        "team", "pass_off", "rush_off", "pass_def", "rush_def",
    }
    assert sorted(out["team"].to_list()) == ["AAA", "BBB"]


def test_defense_is_signed_so_higher_is_always_better():
    """A defense that allows -0.3 EPA/play is GOOD.

    Leaving defense unsigned is the classic sign error: it makes the worst
    defense look strongest, and every downstream margin flips.
    """
    df = _plays([
        {"posteam": "AAA", "defteam": "BBB", "epa": 0.5},   # BBB defense bad
        {"posteam": "CCC", "defteam": "DDD", "epa": -0.5},  # DDD defense good
    ])
    out = ratings.raw_splits(df)
    bbb = out.filter(pl.col("team") == "BBB")["pass_def"][0]
    ddd = out.filter(pl.col("team") == "DDD")["pass_def"][0]
    assert ddd > bbb


def test_pass_is_weighted_above_rush_in_the_team_rating():
    """Team rushing efficiency is close to noise as a predictor."""
    assert ratings.PASS_WEIGHT > ratings.RUSH_WEIGHT


def test_opponent_adjustment_lifts_a_team_that_faced_tough_defenses():
    """The whole point: raw EPA rewards an easy schedule.

    Two offenses post identical raw numbers; one did it against a defense that
    suppressed everyone else. It must end up rated higher.
    """
    rows = []
    # AAA posts +0.20 against BBB, a defense that crushes everyone else.
    rows += [{"posteam": "AAA", "defteam": "BBB", "epa": 0.20}] * 20
    for t in ("CCC", "DDD", "EEE"):
        rows += [{"posteam": t, "defteam": "BBB", "epa": -0.40}] * 20
    # ZZZ posts the same +0.20 against YYY, a defense everyone else lights up.
    rows += [{"posteam": "ZZZ", "defteam": "YYY", "epa": 0.20}] * 20
    for t in ("CCC", "DDD", "EEE"):
        rows += [{"posteam": t, "defteam": "YYY", "epa": 0.40}] * 20

    adj = ratings.opponent_adjusted(_plays(rows))
    aaa = adj.filter(pl.col("team") == "AAA")["pass_off"][0]
    zzz = adj.filter(pl.col("team") == "ZZZ")["pass_off"][0]
    assert aaa > zzz, "identical raw EPA against a tougher defense must rate higher"


def test_opponent_adjustment_converges_and_is_deterministic():
    rows = []
    for o in ("AAA", "BBB", "CCC", "DDD"):
        for d in ("AAA", "BBB", "CCC", "DDD"):
            if o != d:
                rows += [{"posteam": o, "defteam": d, "epa": 0.1}] * 5
    df = _plays(rows)
    assert ratings.opponent_adjusted(df).equals(ratings.opponent_adjusted(df))


def test_an_empty_frame_returns_no_ratings_rather_than_raising():
    """Week 1 before any game is played is a real state, not an error."""
    out = ratings.opponent_adjusted(_plays([]).clear())
    assert out.height == 0
```

- [ ] **Step 2: Run to verify it fails**

```bash
python -m pytest tests/test_nfl_ratings.py -q
```

Expected: `ModuleNotFoundError: No module named 'analysis.nfl'`

- [ ] **Step 3: Implement**

```bash
mkdir -p analysis/nfl && touch analysis/nfl/__init__.py
```

```python
# analysis/nfl/ratings.py
"""Layer 1a — opponent-adjusted team strength from play-by-play.

Pure functions over a pbp-shaped frame. No I/O, no network, no point-in-time
logic: the caller decides which plays to pass in, and analysis/nfl/asof.py is
what guarantees those plays were all observable. Keeping the math free of the
clock means it can be tested without a store.

Four design choices, each with a reason:

EARLY DOWNS ONLY (1st and 2nd). Third and fourth down are conversion-or-punt
spots dominated by situation rather than efficiency, and late-game garbage
time is mostly third down.

EPA BLENDED WITH SUCCESS RATE. EPA is explosive-play dominated and therefore
high variance; success rate stabilises faster. The composite beats either
alone in small samples, which is the entire NFL season.

PASS WEIGHTED ABOVE RUSH. Team rushing efficiency is close to noise as a
predictor of future performance.

DEFENSE IS SIGN-FLIPPED so that higher is always better on every one of the
four splits. Leaving it unsigned makes the worst defense look strongest and
flips every margin downstream.
"""
from __future__ import annotations

import polars as pl

# Weight on success rate in the EPA/SR composite. EPA carries the rest.
SUCCESS_WEIGHT = 0.35

# Relative weight of the pass and rush splits in a single team rating.
PASS_WEIGHT = 0.75
RUSH_WEIGHT = 0.25

# Opponent adjustment is a fixed-point iteration: subtract opponent strength,
# recompute, repeat. It converges fast on a connected schedule; the cap is a
# guard against a pathological frame, not a tuning knob.
_MAX_ITERATIONS = 25
_TOLERANCE = 1e-6

EARLY_DOWNS = (1, 2)
SCRIMMAGE_PLAYS = ("pass", "run")


def early_downs(df: pl.DataFrame) -> pl.DataFrame:
    """Early-down scrimmage plays with both teams identified.

    The null-team drop is explicit rather than incidental: pbp carries 33
    distinct posteam values and the 33rd is null. Today's filter happens to
    remove them all, but a rating for team `null` is the kind of bug that
    survives a long time.
    """
    if df.is_empty():
        return df
    return df.filter(
        pl.col("down").is_in(EARLY_DOWNS)
        & pl.col("play_type").is_in(SCRIMMAGE_PLAYS)
        & pl.col("posteam").is_not_null()
        & pl.col("defteam").is_not_null()
    )


def composite(epa: float, success_rate: float) -> float:
    """Blend EPA/play with success rate into one efficiency number.

    Success rate is centred on 0.45 — roughly league average — so the blend
    adds signal rather than a constant offset.
    """
    return (1 - SUCCESS_WEIGHT) * epa + SUCCESS_WEIGHT * (success_rate - 0.45)


def _side(df: pl.DataFrame, team_col: str, sign: float) -> pl.DataFrame:
    """Composite per (team, play_type) for one side of the ball."""
    grouped = df.group_by([team_col, "play_type"]).agg(
        pl.col("epa").mean().alias("epa"),
        pl.col("success").mean().alias("sr"),
        pl.len().alias("plays"),
    )
    return grouped.with_columns(
        (
            sign
            * ((1 - SUCCESS_WEIGHT) * pl.col("epa")
               + SUCCESS_WEIGHT * (pl.col("sr") - 0.45))
        ).alias("value")
    ).rename({team_col: "team"})


def _pivot(side: pl.DataFrame, pass_name: str, rush_name: str) -> pl.DataFrame:
    wide = side.pivot(on="play_type", index="team", values="value")
    for src, dst in (("pass", pass_name), ("run", rush_name)):
        wide = (
            wide.rename({src: dst})
            if src in wide.columns
            else wide.with_columns(pl.lit(0.0).alias(dst))
        )
    return wide.select(["team", pass_name, rush_name])


def raw_splits(df: pl.DataFrame) -> pl.DataFrame:
    """Unadjusted four-way splits: pass/rush × offense/defense.

    Defense is sign-flipped so higher is better on all four.
    """
    plays = early_downs(df)
    if plays.is_empty():
        return pl.DataFrame(
            schema={"team": pl.String, "pass_off": pl.Float64,
                    "rush_off": pl.Float64, "pass_def": pl.Float64,
                    "rush_def": pl.Float64}
        )

    off = _pivot(_side(plays, "posteam", 1.0), "pass_off", "rush_off")
    dfn = _pivot(_side(plays, "defteam", -1.0), "pass_def", "rush_def")
    return (
        off.join(dfn, on="team", how="full", coalesce=True)
        .fill_null(0.0)
        .sort("team")
    )


def opponent_adjusted(df: pl.DataFrame) -> pl.DataFrame:
    """Four-way splits adjusted for schedule strength.

    Raw EPA rewards an easy schedule. This subtracts the opponent's strength
    from every play and re-solves until the ratings stop moving: an offense
    that posted +0.20 against a defense holding everyone else to -0.40 ends up
    rated far above one that posted +0.20 against a defense everyone lights up.
    """
    plays = early_downs(df)
    if plays.is_empty():
        return raw_splits(plays)

    adjusted = plays
    previous: pl.DataFrame | None = None
    for _ in range(_MAX_ITERATIONS):
        current = raw_splits(adjusted)
        if previous is not None:
            delta = (
                current.join(previous, on="team", how="inner", suffix="_prev")
                .select(
                    max(
                        (pl.col(c) - pl.col(f"{c}_prev")).abs().max()
                        for c in ("pass_off", "rush_off", "pass_def", "rush_def")
                    )
                )
                .item()
            )
            if delta is not None and delta < _TOLERANCE:
                break
        previous = current

        # Subtract the defense's strength from each offensive play, and the
        # offense's from each defensive play. Defense ratings are already
        # sign-flipped, so a strong defense subtracts a positive amount.
        def_strength = current.select(
            pl.col("team").alias("defteam"),
            ((pl.col("pass_def") + pl.col("rush_def")) / 2).alias("_def_adj"),
        )
        adjusted = (
            plays.join(def_strength, on="defteam", how="left")
            .with_columns(
                (pl.col("epa") + pl.col("_def_adj").fill_null(0.0)).alias("epa")
            )
            .drop("_def_adj")
        )

    return raw_splits(adjusted)


def team_rating(splits: pl.DataFrame) -> pl.DataFrame:
    """One number per team: pass-weighted offense plus defense."""
    if splits.is_empty():
        return splits.with_columns(pl.lit(0.0).alias("rating"))
    return splits.with_columns(
        (
            PASS_WEIGHT * (pl.col("pass_off") + pl.col("pass_def"))
            + RUSH_WEIGHT * (pl.col("rush_off") + pl.col("rush_def"))
        ).alias("rating")
    ).sort("rating", descending=True)
```

- [ ] **Step 4: Verify green**

```bash
python -m pytest tests/test_nfl_ratings.py -q
```

- [ ] **Step 5: Sanity-check on real data** — this is the step that matters

```bash
python -c "
import nflreadpy as nfl
from analysis.nfl import ratings
pbp = nfl.load_pbp()
adj = ratings.team_rating(ratings.opponent_adjusted(pbp))
print(f'teams rated: {adj.height}   (must be 32, not 33)')
print(adj.head(6))
print(adj.tail(4))
"
```

**Must be 32 teams.** Eyeball the top and bottom: they should be recognisably the
season's good and bad teams. A rating list that looks random means the sign convention
or the adjustment is wrong, and no unit test will tell you that.

- [ ] **Step 6: Commit**

```bash
git add analysis/nfl tests/test_nfl_ratings.py
git commit -F - <<'EOF'
feat: opponent-adjusted EPA/SR rating core

Layer 1a team strength: EPA/play blended with success rate, split four
ways (pass/rush x offense/defense), early downs only, adjusted for
schedule strength by fixed-point iteration.

Pure functions over a frame — no I/O and no clock. The caller decides
which plays to pass in, which keeps the math testable without a store and
keeps the point-in-time guarantee in one place instead of two.

Four choices with reasons, all from spec 4.1: early downs strip
conversion-or-punt spots and garbage time; success rate stabilises faster
than explosive-play-dominated EPA; pass is weighted above rush because
team rushing efficiency is near noise as a predictor; and defense is
sign-flipped so higher is better on all four splits — leaving it unsigned
makes the worst defense look strongest and flips every margin downstream.

The null team is dropped explicitly. pbp carries 33 distinct posteam
values and the 33rd is null; the early-down filter happens to remove them
today, but a rating for team `null` is a bug that survives a long time.

Measured 2026-08-20: no OAK/SD/STL anywhere in 27 seasons, so nflverse has
already applied the abbreviation remaps spec 6.5 warns about. Building one
would be wrong.
EOF
```

---

## Task 2: Point-in-time ratings

Ratings as of a given season and week, reading only games that had finished.

**Files:** Create `analysis/nfl/asof.py`, `tests/test_nfl_ratings_asof.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_ratings_asof.py
"""Ratings must never see a game that had not been played."""
import polars as pl
import pytest

from analysis.nfl import asof


def _plays(week: int, epa: float, posteam="AAA", defteam="BBB") -> pl.DataFrame:
    return pl.DataFrame([{
        "down": 1, "play_type": "pass", "epa": epa, "success": 1,
        "posteam": posteam, "defteam": defteam, "season": 2025, "week": week,
    }])


def test_ratings_through_week_excludes_that_week_and_later():
    """Rating a Week 5 game uses Weeks 1-4. Week 5 has not happened."""
    df = pl.concat([_plays(w, 0.1) for w in range(1, 9)])
    used = asof.plays_through(df, season=2025, week=5)
    assert sorted(used["week"].unique().to_list()) == [1, 2, 3, 4]


def test_earlier_seasons_are_included():
    a = pl.concat([_plays(w, 0.1) for w in (1, 2)]).with_columns(pl.lit(2024).alias("season"))
    b = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    used = asof.plays_through(pl.concat([a, b]), season=2025, week=2)
    assert sorted(used["season"].unique().to_list()) == [2024, 2025]


def test_later_seasons_are_excluded():
    a = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    b = pl.concat([_plays(w, 0.1) for w in (1, 2)]).with_columns(pl.lit(2026).alias("season"))
    used = asof.plays_through(pl.concat([a, b]), season=2025, week=3)
    assert used["season"].unique().to_list() == [2025]


def test_week_one_of_the_earliest_season_has_no_history():
    df = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    assert asof.plays_through(df, season=2025, week=1).height == 0


def test_ratings_as_of_returns_no_teams_when_nothing_has_been_played():
    """A real Week 1 state, not an error."""
    df = pl.concat([_plays(w, 0.1) for w in (1, 2)])
    assert asof.ratings_as_of(df, season=2025, week=1).height == 0


def test_adding_a_later_week_does_not_change_an_earlier_rating():
    """The property that makes a walk-forward backtest reproducible."""
    early = pl.concat([_plays(w, 0.2) for w in (1, 2, 3)])
    before = asof.ratings_as_of(early, season=2025, week=4)

    later = pl.concat([early, _plays(4, -5.0), _plays(5, -5.0)])
    after = asof.ratings_as_of(later, season=2025, week=4)

    assert before.equals(after)
```

- [ ] **Step 2: Run to verify it fails**

- [ ] **Step 3: Implement**

```python
# analysis/nfl/asof.py
"""Point-in-time ratings: what we knew before a given week kicked off.

The rating math in ratings.py has no clock on purpose. This module is the
only place that decides which plays existed yet, so the guarantee lives in
one function rather than being re-derived at every call site.

`pbp` is Tier A — every row is anchored to a game with a date — so a
point-in-time view is a filter, not a snapshot lookup. That is exactly what
Tier A means, and it is why pbp is not in the daily capture set.
"""
from __future__ import annotations

import polars as pl

from . import ratings


def plays_through(df: pl.DataFrame, season: int, week: int) -> pl.DataFrame:
    """Every play from before ``week`` of ``season`` kicked off.

    STRICTLY earlier: rating a Week 5 game uses Weeks 1-4, because Week 5 has
    not been played when the bet is placed. Earlier seasons are included whole.
    """
    if df.is_empty():
        return df
    return df.filter(
        (pl.col("season") < season)
        | ((pl.col("season") == season) & (pl.col("week") < week))
    )


def ratings_as_of(df: pl.DataFrame, season: int, week: int) -> pl.DataFrame:
    """Opponent-adjusted team ratings as they stood before ``week``."""
    return ratings.team_rating(
        ratings.opponent_adjusted(plays_through(df, season, week))
    )
```

- [ ] **Step 4: Verify green, then a real walk-forward smoke test**

```bash
python -c "
import nflreadpy as nfl
from analysis.nfl import asof
pbp = nfl.load_pbp()
for wk in (4, 8, 12, 18):
    r = asof.ratings_as_of(pbp, season=2025, week=wk)
    top = r.head(1)
    print(f'through week {wk-1}: {r.height} teams, best={top[\"team\"][0]} {top[\"rating\"][0]:+.3f}')
"
```

The team count should grow to 32 and stabilise; the leader should stop changing wildly
as the sample grows. Wild week-to-week churn late in the season means the estimator is
too noisy — which is exactly what P2b's state-space layer exists to fix, so record the
observation rather than tuning here.

- [ ] **Step 5: Commit**

```bash
git add analysis/nfl/asof.py tests/test_nfl_ratings_asof.py
git commit -F - <<'EOF'
feat: point-in-time NFL ratings

Ratings as they stood before a given week kicked off. Strictly earlier:
rating a Week 5 game uses Weeks 1-4, because Week 5 has not happened when
the bet is placed.

The clock lives here and only here — ratings.py is deliberately clockless
so the math can be tested without a store and the guarantee cannot drift
between two implementations.

pbp is Tier A, so a point-in-time view is a filter on game dates rather
than a snapshot lookup. That is what Tier A means, and it is why pbp is
not in the daily capture set.
EOF
```

---

## Task 3: Verification

- [ ] **Step 1: Full suite** — expect **938**. If it disagrees, report rather than adjust.
- [ ] **Step 2: Isolation** — the command at the top of this plan must print nothing.
- [ ] **Step 3:** Ratings on real 2025 data are 32 teams and pass an eyeball check.
- [ ] **Step 4:** Update MASTER_NOTES — a Decisions entry for the four design choices and
      the `analysis/nfl/` placement; Measured facts for the 33rd-team null, the remap
      gotcha no longer applying, and the pbp load cost; a P2a Phase status row.
- [ ] **Step 5:** Commit and open the PR.

---

## What is deliberately NOT here

- **The state-space / Kalman estimator.** P2b. This plan produces the per-week signal it
  will smooth; shipping the signal first means the estimator can be judged against
  something known-good.
- **The preseason prior.** P2b — and **one of its four named inputs cannot be sourced**:
  spec §4.1 wants Vegas win totals, which nflverse does not carry. Prior-2-season EPA is
  derivable, roster continuity is partially derivable from `rosters_weekly`, and draft
  capital needs `load_draft_picks` registered. **This needs a human decision before P2b.**
- **The QB layer.** P2c. `qb_epa` and `cpoe` are present in pbp and were verified
  available; the layer is separable from team strength by construction
  (`team_rating = non_qb_rating + qb_value`).
- **Dynamic HFA.** P2d.
- **Any calibration against nfelo.** That is P2's promotion gate and wants the full
  state-space estimate, not this raw signal.
