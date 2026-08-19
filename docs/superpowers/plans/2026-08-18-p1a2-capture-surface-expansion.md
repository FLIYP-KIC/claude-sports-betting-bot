# P1a-2 — Capture Surface Expansion

> **For agentic workers:** use the `execute-phase-plan` skill. Run
> `python scripts/plan_task_diff.py <this file> --task N` before each spec review.

**Goal:** Register the remaining nflverse tables so the props-relevant data starts
accruing before Week 1. nflverse exposes 25 loaders; P1a registered 8. Three of the
unregistered ones are current-state only, which makes them unrecoverable — the same
argument that forced P1a, applied to the surface props will need.

**Tech Stack:** Python 3.14, `nflreadpy` 0.1.5, `polars` 1.40.1. **No new dependencies.**

**Baseline: 852 tests. This plan ends at 858.**

---

## Read this first

### Environment

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/capture-expansion"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

The venv is in the MAIN checkout, never in the worktree.

### Constraint

MLB is live via five launchd jobs. **Touch no MLB code** — nothing under
`run_daily.py`, `analysis/`, `pipeline/odds.py`, `tracker/`. This plan edits exactly
two production files (`pipeline/nfl/tiers.py`, `pipeline/nfl/nflverse.py`) plus tests.

After every task:

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

---

## Why now, and why these tables

P1a established that nflverse serves **current state**, not version history, and that
Tier B data therefore only exists if we write it down as it happens. That argument was
applied to four tables. It applies identically to three more that were never
registered — and those three are the ones props modelling will need.

**The tiering discriminator is a GAME ANCHOR, not a `season` column.** This was
measured 2026-08-18 and it corrects an assumption made earlier the same day. A table
whose rows identify a specific game or play (`game_id`, `nflverse_game_id`, `play_id`,
or `season`+`week`) is reconstructable point-in-time by filtering on game date →
**Tier A**. A table whose rows describe the world *right now*, with no game anchor, has
no historical version → **Tier B**.

`participation` is the case that proves the distinction matters: it has **no `season`
column** yet carries `nflverse_game_id` and `play_id`, so it is per-play data from
completed games — Tier A. Tiering it B on the strength of the missing column would have
needlessly barred 45,184 rows of personnel data from every backtest.

Measured 2026-08-18 (no-arg call form):

| Table | Rows | Cols | Anchor | Tier |
|---|---|---|---|---|
| `participation` | 45,184 | 26 | `nflverse_game_id`, `play_id` | **A** |
| `ff_opportunity` | 6,054 | 159 | `season`,`week`,`game_id` | **A** |
| `ftn_charting` | 47,316 | 29 | `season`,`week` + game ids | **A** |
| `nextgen_stats` | 605 | 29 | `season`,`week` | **A** |
| `pfr_advstats` | 684 | 24 | `season`,`week`,`game_id` | **A** |
| `team_stats` | 570 | 138 | `season`,`week`,`game_id` | **A** |
| `officials` | 21,900 | 9 | `season`,`week`,`game_id` | **A** |
| `ff_rankings` | 5,849 | 25 | **none** | **B** |
| `players` | 25,046 | 39 | **none** | **B** |
| `contracts` | 51,975 | 26 | **none** | **B** |

`ff_rankings` is the most time-critical of the three: weekly expert consensus that
changes constantly and is archived nowhere. `players` carries current bio and status;
`contracts` carries current deal state.

**Only Tier B is captured daily** — `capture.run_capture()` already defaults to the
Tier B set, so registering the seven Tier A tables costs zero recurring storage while
making them available and correctly tiered. That is the existing architecture, unchanged.

### Why not the remaining seven loaders

`load_pbp`, `load_player_stats`, `load_schedules`, `load_teams`, `load_rosters` and
friends are either already registered or are aggregates of registered tables.
`load_combine`, `load_draft_picks`, `load_trades`, `load_ff_playerids`, `load_ffverse`,
`load_stats`, `load_officials` — of these only `officials` earns registration now; the
rest are either static reference data with no betting signal at this phase, or
duplicates. **Do not register them speculatively.** YAGNI applies: an unregistered
loader costs nothing, and a wrongly-tiered one costs a poisoned backtest.

---

## Task 1: Register the ten tables

Both files must change together — `tests/test_nfl_loaders.py` already asserts
`set(nflverse.LOADERS) == tiers.ALL_TABLES`, so splitting this across two tasks would
leave the suite red in between.

**Files:**
- Modify: `pipeline/nfl/tiers.py`
- Modify: `pipeline/nfl/nflverse.py`
- Modify: `tests/test_nfl_tiers.py`

- [ ] **Step 1: Add the failing tests**

Append these to `tests/test_nfl_tiers.py`. Do not modify the existing eight tests.

```python
# tests/test_nfl_tiers.py  (APPEND — leave existing tests untouched)


def test_the_tier_b_set_is_exactly_these_seven():
    """Pin Tier B membership by literal, never by deriving it from TIER_MAP.

    A table quietly moved to Tier A is doubly silent: it becomes admissible in
    a pre-2026 backtest fold AND it drops out of the default capture set, since
    capture.tier_b_tables() derives that set from TIER_MAP. The second half
    loses history that cannot be recovered. Deriving the expectation from the
    same dict would make this test incapable of noticing.
    """
    assert {t for t, v in tiers.TIER_MAP.items() if v == tiers.TIER_B} == {
        "injuries",
        "snap_counts",
        "depth_charts",
        "rosters_weekly",
        "ff_rankings",
        "players",
        "contracts",
    }


def test_game_anchored_tables_are_tier_a():
    """A row identifying a specific game or play is reconstructable."""
    for table in (
        "participation",
        "ff_opportunity",
        "ftn_charting",
        "nextgen_stats",
        "pfr_advstats",
        "team_stats",
        "officials",
    ):
        assert tiers.tier_of(table) == tiers.TIER_A, table


def test_current_state_tables_are_tier_b():
    """No game anchor means no historical version exists upstream."""
    for table in ("ff_rankings", "players", "contracts"):
        assert tiers.tier_of(table) == tiers.TIER_B, table


def test_participation_is_tier_a_despite_having_no_season_column():
    """The discriminator is a GAME ANCHOR, not the presence of `season`.

    Measured 2026-08-18: load_participation() carries nflverse_game_id and
    play_id but no season column. It is per-play data from completed games, so
    it is reconstructable point-in-time. Tiering it B on the strength of the
    missing column would needlessly bar 45,184 rows of personnel data from
    every backtest.
    """
    assert tiers.tier_of("participation") == tiers.TIER_A


def test_ff_rankings_is_tier_b_because_nobody_archives_it():
    """Weekly expert consensus, overwritten in place, never versioned.

    This is the props-relevant Tier B table: if it is not captured on the day,
    that week's consensus is gone.
    """
    assert tiers.tier_of("ff_rankings") == tiers.TIER_B


def test_the_registry_covers_every_table_we_intend_to_capture():
    assert len(tiers.ALL_TABLES) == 18
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_nfl_tiers.py -q
```

Expected: failures with `KeyError` on the unregistered names.

- [ ] **Step 3: Implement — `pipeline/nfl/tiers.py`**

Replace the `TIER_MAP` literal with the following. Leave every other line of the file
— the module docstring, constants, `tier_of`, `assert_backtestable` — exactly as it is.

```python
# pipeline/nfl/tiers.py (fragment — replace the TIER_MAP literal only)
TIER_MAP: dict[str, str] = {
    # ── Tier A — every row is anchored to a specific game or play, so the
    # state at any earlier timestamp is reconstructable by filtering on game
    # date. The anchor is what matters, NOT the presence of a `season` column:
    # participation has no season column and is still Tier A because it
    # carries nflverse_game_id and play_id (measured 2026-08-18).
    "schedules": TIER_A,
    "pbp": TIER_A,
    "player_stats": TIER_A,
    "teams": TIER_A,
    "participation": TIER_A,
    "ff_opportunity": TIER_A,
    "ftn_charting": TIER_A,
    "nextgen_stats": TIER_A,
    "pfr_advstats": TIER_A,
    "team_stats": TIER_A,
    "officials": TIER_A,
    # ── Tier B — describes the world right now, with no game anchor, so the
    # archive holds only the latest revision. Captured daily; barred from
    # pre-CAPTURE_ERA_START folds.
    "injuries": TIER_B,
    "snap_counts": TIER_B,
    "depth_charts": TIER_B,
    "rosters_weekly": TIER_B,
    # Weekly expert consensus, overwritten in place and archived nowhere. The
    # props-relevant one: an uncaptured week is gone.
    "ff_rankings": TIER_B,
    "players": TIER_B,
    "contracts": TIER_B,
}
```

- [ ] **Step 4: Implement — `pipeline/nfl/nflverse.py`**

Replace the `LOADERS` literal. Leave the module docstring and `load_table` untouched.

```python
# pipeline/nfl/nflverse.py (fragment — replace the LOADERS literal only)
LOADERS = {
    # Tier A — registered so they are tiered and available; not captured daily,
    # because capture.run_capture() defaults to Tier B and these stay
    # reconstructable from game-dated facts forever.
    "schedules": nfl.load_schedules,
    "pbp": nfl.load_pbp,
    "player_stats": nfl.load_player_stats,
    "teams": nfl.load_teams,
    "participation": nfl.load_participation,
    "ff_opportunity": nfl.load_ff_opportunity,
    "ftn_charting": nfl.load_ftn_charting,
    "nextgen_stats": nfl.load_nextgen_stats,
    "pfr_advstats": nfl.load_pfr_advstats,
    "team_stats": nfl.load_team_stats,
    "officials": nfl.load_officials,
    # Tier B — captured daily.
    "injuries": nfl.load_injuries,
    "snap_counts": nfl.load_snap_counts,
    "depth_charts": nfl.load_depth_charts,
    "rosters_weekly": nfl.load_rosters_weekly,
    "ff_rankings": nfl.load_ff_rankings,
    "players": nfl.load_players,
    "contracts": nfl.load_contracts,
}
```

- [ ] **Step 5: Run to verify green**

```bash
python -m pytest tests/test_nfl_tiers.py tests/test_nfl_loaders.py -q
```

Expected: PASS, 19 tests (8 original tiers + 6 new tiers + 5 loaders).

The loader drift test (`set(nflverse.LOADERS) == tiers.ALL_TABLES`) passing is the
proof that the two maps did not drift.

- [ ] **Step 6: Commit**

```bash
git add pipeline/nfl/tiers.py pipeline/nfl/nflverse.py tests/test_nfl_tiers.py
git commit -F - <<'EOF'
feat: register ten more nflverse tables, correctly tiered

nflverse exposes 25 loaders; P1a registered 8. Three of the unregistered
ones are current-state only, which makes them unrecoverable by the same
argument that forced P1a — and they are the surface props modelling needs.
ff_rankings is weekly expert consensus, overwritten in place and archived
nowhere: an uncaptured week is gone.

The tiering discriminator is a GAME ANCHOR, not a season column. Measured
2026-08-18, this corrects an assumption made earlier the same day.
participation has NO season column but carries nflverse_game_id and
play_id, so it is per-play data from completed games and therefore
Tier A. Tiering it B on the missing column would have needlessly barred
45,184 rows of personnel data from every backtest.

Tier A gains participation, ff_opportunity, ftn_charting, nextgen_stats,
pfr_advstats, team_stats, officials — registered and tiered but not
captured daily, since run_capture() defaults to Tier B and these stay
reconstructable forever. Tier B gains ff_rankings, players, contracts.

Tier B membership is now pinned by literal rather than derived from
TIER_MAP. A table quietly moved to Tier A is doubly silent: admissible in
a pre-2026 fold, and dropped from the default capture set. A test that
derived its expectation from the same dict could never notice.
EOF
```

---

## Task 2: Verify the expanded capture end to end

**Files:** none — this task runs the real thing and records what it found.

- [ ] **Step 1: Full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: **858 passed** (852 baseline + 6 new).

- [ ] **Step 2: MLB untouched**

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
git diff --stat origin/main...HEAD -- run_daily.py analysis/ pipeline/odds.py tracker/
```

The diff must print nothing.

- [ ] **Step 3: Capture the expanded Tier B set for real**

```bash
python scripts/nfl_capture.py
```

Expected: seven tables reported, all with row counts. Note the wall time and confirm
the three new ones appear.

**The three new tables have no `season` column**, so `write_snapshot()` takes its
missing-column fallback and files them under the capture year. That is correct
behavior for current-state data — the capture year *is* the meaningful partition for
a table with no game anchor. Confirm the partition directories look sane:

```bash
find data/nfl/raw -type d -name 'season=*' | sed 's#.*/raw/##' | sort -u
```

- [ ] **Step 4: Measure the new daily storage cost**

```bash
du -sh data/nfl/raw && du -sh data/nfl/raw/*
```

Record the per-capture total. P1a measured 1.4 MB/day for four tables. **If the seven-
table total exceeds ~10 MB/day, stop and report it** rather than proceeding — that
would be ~1.8 GB/season and worth a human decision, not a silent commitment.

- [ ] **Step 5: Prove append-only still holds on the expanded set**

```bash
python scripts/nfl_capture.py
python -c "
from pipeline.nfl import snapshot
for t in ('ff_rankings','players','contracts'):
    print(t, snapshot.read_snapshots(t).collect().height, 'rows',
          snapshot.read_snapshots(t).collect()['snapshot_ts'].n_unique(), 'snapshot_ts')
"
```

Each new table must show **2 distinct `snapshot_ts`**. One would mean the second write
clobbered the first.

- [ ] **Step 6: Update MASTER_NOTES.md**

Add a Decisions entry recording the game-anchor tiering rule and that it corrects the
season-column assumption; a Measured facts entry with the ten tables' row counts and
the new daily storage cost; and update the P1a row in Phase status to note the
expansion.

- [ ] **Step 7: Commit and open the PR**

```bash
git add MASTER_NOTES.md
git commit -m "docs: record P1a-2 capture surface expansion"
git push -u origin claude/capture-expansion
```

PR body must state: the ten tables and their tiers, the game-anchor rule and what it
corrects, the measured daily storage delta, and that **no prop picks exist yet** —
this plan captures the data props will need, and P7 remains gated behind P4 plus 100+
positive-CLV paper recommendations per market family.

---

## What is deliberately NOT in this plan

- **Any props model, pick, or price.** That is P7, and it is gated behind P4.
- **The P1a hardening items** (atomic writes, `latest_snapshot_date()` honesty, the
  schema-less empty LazyFrame) — next piece of work, deliberately separate.
- **The feature store `as_of(game_id, ts)`** — P1b.
- **Backfilling the new Tier A tables.** They are reconstructable; there is nothing to
  preserve by snapshotting them.
- **The remaining seven nflverse loaders.** Unregistered costs nothing; wrongly-tiered
  costs a poisoned backtest.
