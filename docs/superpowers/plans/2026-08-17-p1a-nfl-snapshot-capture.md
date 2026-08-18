# P1a — NFL Point-in-Time Snapshot Capture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Start capturing immutable, timestamped snapshots of the NFL data sources that nflverse only ever serves in final-state form — before the 2026 season begins, because every week not captured is history that can never be recovered.

**Architecture:** A scheduled job pulls each nflverse table, stamps it with `snapshot_ts`, and appends it to a hive-partitioned parquet store under `data/nfl/raw/`. Nothing is ever overwritten. A tier registry marks each table backtestable (Tier A) or live-only (Tier B), and the backtest harness later refuses Tier B for pre-2026 folds.

**Tech Stack:** Python 3.14, `nflreadpy` 0.1.5, `polars` 1.40.1, `pyarrow` 24.0.0, pytest. **No new dependencies** — DuckDB is deliberately *not* used (§Why no DuckDB).

**Spec:** [docs/superpowers/specs/2026-08-15-nfl-bot-design.md](../specs/2026-08-15-nfl-bot-design.md) §6

---

## Read this first — you have no prior context

This plan is written for a fresh session. Everything needed is here; you should not need to read other documents to execute it.

### Environment (non-obvious, gets people every time)

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
source .venv/bin/activate
```

If you are working in a git worktree under `.claude/worktrees/`, **the virtualenv is not there** — it lives in the main checkout at the path above. Always `source` that one.

Baseline before you start:

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: **825 passed**.

### What this repo is

A live sports-betting bot. MLB runs in production via five launchd jobs that invoke scripts **by absolute path** from the main checkout. A broken entrypoint takes production down silently — this repo has already lost five days to exactly that. After every task:

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

Nothing in this plan should touch the MLB path. If you find yourself editing `run_daily.py`, `analysis/mlb_alpha.py`, or `pipeline/odds.py`, stop — you have gone off-plan.

---

## Why this exists, and why it is time-critical

nflverse serves the **current state** of its tables, not a version history. This was measured, not assumed:

```
load_injuries([2024]) — 6,213 player-weeks
  rows per (player, week):   1 row → 6,211      2 rows → 2
  player-weeks with >1 distinct date_modified: 2
```

So for any historical season there is exactly **one** injury row per player per week, carrying the *final* designation. The Wednesday-DNP → Friday-Questionable **sequence does not exist in the archive**, and the sequence is the actual signal — a veteran rest-day DNP is noise while a rookie's new DNP is not.

The same holds for snap counts, depth charts, and roster status.

**Consequence:** the only way this history will ever exist is if we start writing it down ourselves. A backtest built on the archived final-state tables is measuring the future, which is why those features are Tier B and barred from pre-2026 folds.

### The date that matters

`nflreadpy.utils_date.get_current_season()` returns the current year only **after the Thursday following Labor Day**. Verified by reading the source:

```python
season_start = date(labor_day.year, labor_day.month, labor_day.day + 3)
return current_year if today >= season_start else current_year - 1
```

Labor Day 2026 is Monday **September 7**, so nflreadpy flips to season 2026 on **Thursday September 10**.

**The NFL Week 1 opener is Wednesday September 9.** There is a window in which 2026 data exists but `load_injuries([2026])` raises `ValueError: Season must be between 2009 and 2025`.

That is why Task 3 uses the **no-argument** loader form, which was tested and dodges the validation entirely:

```
load_injuries()     OK  6,068 rows, latest season 2025
load_snap_counts()  OK  26,612 rows, latest season 2025
```

**Never pass an explicit season to a capture loader.** Ask for "current", record what actually arrived.

---

## Why no DuckDB

The spec named DuckDB as a query layer. It is **not installed**, and it is not needed: polars already handles the whole job. Verified end to end:

```
write_parquet(partition_by=["season","snapshot_date"]) produced
  season=2024/snapshot_date=2026-08-17/00000000.parquet
  season=2024/snapshot_date=2026-08-18/00000000.parquet
  season=2025/snapshot_date=2026-08-18/00000000.parquet

scan_parquet(..., hive_partitioning=True) recovered the partition columns,
and filtering snapshot_date <= '2026-08-17' returned exactly the 1 matching row.
```

That is the entire point-in-time read path. Adding DuckDB would be a second query engine earning nothing. **Do not add it.**

---

## Measured storage cost

Per season, written as zstd parquet:

| Table | Rows | Cols | Parquet |
|---|---|---|---|
| `load_pbp` | 49,492 | 372 | **13.41 MB** |
| `load_player_stats` | 18,983 | 150 | 0.66 MB |
| `load_rosters_weekly` | 46,579 | 36 | 0.56 MB |
| `load_depth_charts` | 37,312 | 15 | 0.42 MB |
| `load_snap_counts` | 26,615 | 16 | 0.25 MB |
| `load_nextgen_stats` | 614 | 29 | 0.07 MB |
| `load_schedules` (all seasons) | 7,548 | 46 | 0.35 MB |

Everything except `pbp` is trivial. A **daily** snapshot of the four Tier B tables
costs roughly 1.3 MB/day — about 150 MB across a season. That is affordable; capture
daily and do not try to be clever about deduplication.

`pbp` is the outlier at 13 MB/season, but it is **Tier A and therefore not in the
default capture set** — it is reconstructable point-in-time from game dates forever,
so there is nothing to preserve by snapshotting it. `capture.run_capture()` defaults
to Tier B precisely for this reason. Capturing `pbp` is possible via
`--table pbp` but should not be scheduled.

---

## File Structure

| File | Responsibility |
|---|---|
| `pipeline/nfl/__init__.py` | package marker |
| `pipeline/nfl/tiers.py` | which tables are Tier A vs Tier B, and the backtest guard |
| `pipeline/nfl/snapshot.py` | immutable write + point-in-time read of the parquet store |
| `pipeline/nfl/nflverse.py` | thin loader wrappers — `load_table(table) -> polars.DataFrame` |
| `pipeline/nfl/capture.py` | orchestrates one capture run across all tables |
| `scripts/nfl_capture.py` | CLI entrypoint, invoked by launchd |
| `scripts/launchd/com.amilli.nfl-capture.plist` | daily schedule |
| `tests/test_nfl_tiers.py` | tier registry + backtest guard |
| `tests/test_nfl_snapshot.py` | write/read/immutability/point-in-time |
| `tests/test_nfl_loaders.py` | loaders never pass a season; failures return empty |
| `tests/test_nfl_capture.py` | capture orchestration, failure isolation |

**Why `pipeline/nfl/` and not `src/nfl/`:** the spec's `src/` restructure (P0b-2) has not happened and may not. Following the repo's existing top-level package convention keeps this consistent; if the restructure lands later, this moves with everything else. Do not half-restructure the repo as a side effect of this plan.

Storage layout:

```
data/nfl/raw/<table>/season=<yyyy>/snapshot_date=<yyyy-mm-dd>/part.parquet
```

`data/` is gitignored. Add `data/nfl/` explicitly in Task 2.

---

## Task 1: The tier registry

Encodes which tables can enter a backtest and which cannot. Every later phase depends on this being right.

**Files:**
- Create: `pipeline/nfl/__init__.py` (empty)
- Create: `pipeline/nfl/tiers.py`
- Create: `tests/test_nfl_tiers.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_tiers.py
"""Tier A is backtestable; Tier B is live-only.

nflverse serves the CURRENT state of its tables, not a version history —
measured: 6,211 of 6,213 player-weeks in load_injuries([2024]) have exactly
one row, carrying the final designation. A backtest reading those tables for
a 2019 game sees Friday's injury report on a Tuesday-priced bet. That is not
a leak we can patch; it is absence of the data. Tier B exists to make the
absence enforceable instead of hopeful.
"""
import pytest

from pipeline.nfl import tiers


def test_schedules_is_tier_a():
    assert tiers.tier_of("schedules") == tiers.TIER_A


def test_injuries_is_tier_b():
    assert tiers.tier_of("injuries") == tiers.TIER_B


def test_snap_counts_and_depth_charts_are_tier_b():
    assert tiers.tier_of("snap_counts") == tiers.TIER_B
    assert tiers.tier_of("depth_charts") == tiers.TIER_B


def test_unknown_table_raises_rather_than_guessing():
    """An unregistered table must not default to backtestable.

    Defaulting to Tier A would silently admit a leaky feature the first time
    someone adds a loader and forgets the registry.
    """
    with pytest.raises(KeyError):
        tiers.tier_of("some_table_nobody_registered")


def test_assert_backtestable_allows_tier_a_in_any_season():
    tiers.assert_backtestable("schedules", 2019)  # must not raise


def test_assert_backtestable_rejects_tier_b_before_capture_began():
    with pytest.raises(ValueError, match="Tier B"):
        tiers.assert_backtestable("injuries", 2019)


def test_assert_backtestable_allows_tier_b_from_the_capture_era():
    """From 2026 we hold our own snapshots, so Tier B becomes usable."""
    tiers.assert_backtestable("injuries", tiers.CAPTURE_ERA_START)


def test_every_registered_table_has_a_loader_name():
    """The registry and the loader module must not drift apart."""
    assert tiers.ALL_TABLES == set(tiers.TIER_MAP)
    assert len(tiers.ALL_TABLES) >= 6
```

- [ ] **Step 2: Run to verify it fails**

```bash
python -m pytest tests/test_nfl_tiers.py -q
```

Expected: `ModuleNotFoundError: No module named 'pipeline.nfl'`

- [ ] **Step 3: Implement**

```bash
mkdir -p pipeline/nfl && touch pipeline/nfl/__init__.py
```

```python
# pipeline/nfl/tiers.py
"""Which NFL tables may enter a backtest, and which may not.

MEASURED, not assumed (2026-08-17): nflverse serves the CURRENT state of its
tables rather than a version history. In load_injuries([2024]), 6,211 of 6,213
player-weeks have exactly ONE row, carrying the final designation, and only 2
carry more than one distinct date_modified. The Wednesday-DNP -> Friday-
Questionable sequence — which is the actual signal, since a veteran rest-day
DNP is noise while a rookie's new DNP is not — simply is not in the archive.

So a backtest that reads load_injuries() for a 2019 game sees Friday's
designation on a Tuesday-priced bet. No amount of care in our own snapshot_ts
bookkeeping fixes that: the point-in-time data does not exist upstream.

TIER A  reconstructable point-in-time from game-dated facts -> backtestable
TIER B  only final-state available historically              -> live-only

Tier B is a DEFERRAL, not a deletion. These are among the highest-signal
inputs in NFL betting (a starter->backup QB swap is worth 3-7 points of
spread). They are captured from CAPTURE_ERA_START onward and earn model
weight from forward CLV attribution, never from a backtest.
"""
from __future__ import annotations

TIER_A = "A"
TIER_B = "B"

# The first season for which we hold our OWN point-in-time snapshots. Before
# this, Tier B tables exist only as final state and are unusable for backtest.
CAPTURE_ERA_START = 2026

TIER_MAP: dict[str, str] = {
    # Tier A — every value is dated by the game itself, so the state at any
    # earlier timestamp is reconstructable by filtering on game date.
    "schedules": TIER_A,
    "pbp": TIER_A,
    "player_stats": TIER_A,
    "teams": TIER_A,
    # Tier B — the archive holds only the final revision.
    "injuries": TIER_B,
    "snap_counts": TIER_B,
    "depth_charts": TIER_B,
    "rosters_weekly": TIER_B,
}

ALL_TABLES = set(TIER_MAP)


def tier_of(table: str) -> str:
    """Tier for ``table``.

    Raises KeyError for an unregistered table rather than defaulting. A default
    of Tier A would silently admit a leaky feature the first time someone adds
    a loader and forgets to register it — exactly the failure this module
    exists to prevent.
    """
    return TIER_MAP[table]


def assert_backtestable(table: str, season: int) -> None:
    """Raise if ``table`` may not be used in a backtest fold for ``season``.

    Tier A is always permitted. Tier B is permitted only from
    CAPTURE_ERA_START, the first season for which our own snapshots exist.
    """
    if tier_of(table) == TIER_A:
        return
    if season >= CAPTURE_ERA_START:
        return
    raise ValueError(
        f"{table!r} is Tier B (final-state only upstream) and cannot enter a "
        f"backtest fold for season {season}. Tier B is usable from "
        f"{CAPTURE_ERA_START}, the first season with our own snapshots. "
        f"See pipeline/nfl/tiers.py."
    )
```

- [ ] **Step 4: Run to verify it passes**

```bash
python -m pytest tests/test_nfl_tiers.py -q
```

Expected: PASS, 8 tests.

- [ ] **Step 5: Commit**

```bash
git add pipeline/nfl/ tests/test_nfl_tiers.py
git commit -m "feat: NFL feature tier registry

Encodes which tables may enter a backtest. Measured 2026-08-17: nflverse
serves current state, not version history — 6,211 of 6,213 player-weeks
in load_injuries([2024]) have exactly one row, carrying the FINAL
designation. The Wed-DNP -> Fri-Questionable sequence, which is the real
signal, is not in the archive at all.

Tier B is therefore barred from pre-2026 folds. Not a deletion — those
are among the highest-signal NFL inputs; they earn weight from forward
CLV attribution once our own capture has run.

tier_of() raises on an unregistered table rather than defaulting to
backtestable, so a forgotten registration fails loudly."
```

---

## Task 2: The immutable snapshot store

**Files:**
- Create: `pipeline/nfl/snapshot.py`
- Create: `tests/test_nfl_snapshot.py`
- Modify: `.gitignore`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_snapshot.py
"""The raw store is append-only and point-in-time readable."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")
    return tmp_path / "raw"


def _frame(season: int, status: str) -> pl.DataFrame:
    return pl.DataFrame({"season": [season], "player": ["p1"], "status": [status]})


def _ts(day: int) -> datetime:
    return datetime(2026, 9, day, 12, 0, tzinfo=timezone.utc)


def test_write_then_read_round_trips():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    got = snapshot.read_snapshots("injuries").collect()
    assert got.height == 1
    assert got["status"][0] == "Questionable"


def test_a_second_snapshot_appends_rather_than_overwriting():
    """Immutability is the whole contract — a revision is a NEW row.

    If Friday's report overwrote Wednesday's we would have reproduced exactly
    the upstream limitation this store exists to escape.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))
    got = snapshot.read_snapshots("injuries").collect().sort("snapshot_date")
    assert got.height == 2
    assert got["status"].to_list() == ["Questionable", "Out"]


def test_as_of_excludes_later_snapshots():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))
    got = snapshot.read_snapshots("injuries", as_of=_ts(10)).collect()
    assert got.height == 1
    assert got["status"][0] == "Questionable"


def test_as_of_is_inclusive_of_its_own_timestamp():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    assert snapshot.read_snapshots("injuries", as_of=_ts(9)).collect().height == 1


def test_snapshot_ts_is_recorded_on_every_row():
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    got = snapshot.read_snapshots("injuries").collect()
    assert "snapshot_ts" in got.columns
    assert got["snapshot_ts"][0] is not None


def test_reading_a_table_with_no_snapshots_returns_empty_not_error():
    """A table not yet captured must not crash a caller mid-season."""
    assert snapshot.read_snapshots("injuries").collect().height == 0


def test_two_writes_on_the_same_day_do_not_clobber_each_other():
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Doubtful"), _ts(9))
    got = snapshot.read_snapshots("injuries").collect()
    assert got.height == 2, "same-day revisions must both survive"


def test_writing_an_empty_frame_is_a_no_op():
    """Out-of-season loaders legitimately return nothing."""
    path = snapshot.write_snapshot("injuries", pl.DataFrame(), _ts(9))
    assert path is None
    assert snapshot.read_snapshots("injuries").collect().height == 0


def test_latest_snapshot_date_reports_the_most_recent_capture():
    assert snapshot.latest_snapshot_date("injuries") is None
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(11))
    assert snapshot.latest_snapshot_date("injuries") == _ts(11).date()
```

- [ ] **Step 2: Run to verify it fails**

```bash
python -m pytest tests/test_nfl_snapshot.py -q
```

Expected: `ModuleNotFoundError: No module named 'pipeline.nfl.snapshot'`

- [ ] **Step 3: Implement**

```python
# pipeline/nfl/snapshot.py
"""Append-only, point-in-time raw store for NFL data.

Layout:

    data/nfl/raw/<table>/season=<yyyy>/snapshot_date=<yyyy-mm-dd>/<ts>.parquet

Nothing is ever overwritten. A revised injury designation is a NEW row with a
later snapshot_ts, never an edit — overwriting would reproduce exactly the
upstream limitation this store exists to escape (nflverse serves final state
only; see pipeline/nfl/tiers.py).

polars alone covers both write and point-in-time read, so no DuckDB. Verified
2026-08-17: write_parquet(partition_by=...) produces a hive layout that
scan_parquet(hive_partitioning=True) reads back with the partition columns
recovered, and filtering on snapshot_date gives the as-of semantics.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import polars as pl

RAW_ROOT = Path(__file__).resolve().parents[2] / "data" / "nfl" / "raw"

# Written into every row so a frame keeps its provenance after any join or
# concat, independent of the directory it came from.
SNAPSHOT_TS_COL = "snapshot_ts"
SNAPSHOT_DATE_COL = "snapshot_date"


def _table_root(table: str) -> Path:
    return RAW_ROOT / table


def write_snapshot(
    table: str,
    df: pl.DataFrame,
    snapshot_ts: datetime,
) -> Path | None:
    """Append one capture of ``table`` to the store.

    Returns the directory written, or None for an empty frame — an
    out-of-season loader legitimately returns nothing, and writing a
    zero-row partition would only add noise for readers to filter out.

    The filename carries the full timestamp, so two captures on the same
    calendar day coexist rather than the second clobbering the first. That
    matters on Sundays, when inactives land 90 minutes before kickoff and the
    same day's earlier snapshot must survive.
    """
    if df.is_empty():
        return None

    stamped = df.with_columns(
        pl.lit(snapshot_ts).alias(SNAPSHOT_TS_COL),
        pl.lit(snapshot_ts.date().isoformat()).alias(SNAPSHOT_DATE_COL),
    )
    if "season" not in stamped.columns:
        # Some tables (teams) are season-less; partition them under the
        # capture year so the layout stays uniform.
        stamped = stamped.with_columns(pl.lit(snapshot_ts.year).alias("season"))

    root = _table_root(table)
    root.mkdir(parents=True, exist_ok=True)
    stamped.write_parquet(
        root,
        partition_by=["season", SNAPSHOT_DATE_COL],
        compression="zstd",
    )
    return root


def read_snapshots(table: str, as_of: datetime | None = None) -> pl.LazyFrame:
    """Every captured row for ``table``, optionally as of a timestamp.

    ``as_of`` is INCLUSIVE: a snapshot taken at exactly that instant was
    available then. Returns an empty LazyFrame when the table has never been
    captured, so a caller mid-season is not crashed by a source that has not
    started publishing yet.
    """
    root = _table_root(table)
    if not root.exists() or not any(root.rglob("*.parquet")):
        return pl.LazyFrame()

    scan = pl.scan_parquet(root / "**/*.parquet", hive_partitioning=True)
    if as_of is not None:
        scan = scan.filter(pl.col(SNAPSHOT_TS_COL) <= as_of)
    return scan


def latest_snapshot_date(table: str) -> date | None:
    """Most recent capture date for ``table``, or None if never captured.

    Used by the capture job's staleness report — a table that silently stopped
    updating is the failure mode that costs history nobody can get back.
    """
    root = _table_root(table)
    if not root.exists():
        return None
    dates = [
        p.name.split("=", 1)[1]
        for p in root.rglob(f"{SNAPSHOT_DATE_COL}=*")
        if p.is_dir()
    ]
    if not dates:
        return None
    return date.fromisoformat(max(dates))
```

- [ ] **Step 4: Run to verify it passes**

```bash
python -m pytest tests/test_nfl_snapshot.py -q
```

Expected: PASS, 9 tests.

If `test_two_writes_on_the_same_day_do_not_clobber_each_other` fails, polars is
reusing the partition filename. Fix by writing to
`root / f"season={s}" / f"{SNAPSHOT_DATE_COL}={d}" / f"{snapshot_ts:%H%M%S%f}.parquet"`
manually per season group rather than relying on `partition_by`. Do not "fix"
it by making the test tolerate one row.

- [ ] **Step 5: Gitignore the store**

Append to `.gitignore`:

```
data/nfl/
```

- [ ] **Step 6: Commit**

```bash
git add pipeline/nfl/snapshot.py tests/test_nfl_snapshot.py .gitignore
git commit -m "feat: append-only point-in-time NFL snapshot store

Hive-partitioned parquet under data/nfl/raw/<table>/season=/snapshot_date=.
Nothing is overwritten: a revised injury designation is a new row with a
later snapshot_ts. Overwriting would reproduce the exact upstream
limitation this store exists to escape.

Filenames carry the full timestamp so two captures on one calendar day
coexist — which matters on Sundays, when inactives land 90 minutes
before kickoff and the morning snapshot must survive.

polars covers write and point-in-time read, so no DuckDB: verified that
partition_by round-trips through scan_parquet(hive_partitioning=True)
with the partition columns recovered and as-of filtering intact."
```

---

## Task 3: nflverse loader wrappers

**Files:**
- Create: `pipeline/nfl/nflverse.py`
- Create: `tests/test_nfl_loaders.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_loaders.py
"""Loader wrappers must ask for CURRENT and record what arrived."""
import polars as pl
import pytest

from pipeline.nfl import nflverse


def test_every_tiered_table_has_a_loader():
    """The tier registry and the loader map must not drift apart."""
    from pipeline.nfl import tiers
    assert set(nflverse.LOADERS) == tiers.ALL_TABLES


def test_load_table_calls_the_loader_with_no_season_argument(monkeypatch):
    """Passing an explicit season breaks in the Week 1 window.

    nflreadpy's get_current_season() only flips to the new year on the
    Thursday after Labor Day — 2026-09-10 — but the Week 1 opener is
    2026-09-09. Requesting [2026] in that window raises
    'Season must be between 2009 and 2025'. The no-arg form dodges it.
    """
    seen = {}

    def fake(*args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        return pl.DataFrame({"season": [2025], "x": [1]})

    monkeypatch.setitem(nflverse.LOADERS, "injuries", fake)
    nflverse.load_table("injuries")
    assert seen["args"] == ()
    assert seen["kwargs"] == {}


def test_load_table_returns_the_frame_unchanged(monkeypatch):
    df = pl.DataFrame({"season": [2025], "x": [1]})
    monkeypatch.setitem(nflverse.LOADERS, "injuries", lambda: df)
    assert nflverse.load_table("injuries").equals(df)


def test_a_failing_loader_returns_empty_rather_than_raising(monkeypatch):
    """One dead source must not abort the whole capture run."""
    def boom():
        raise RuntimeError("nflverse is down")

    monkeypatch.setitem(nflverse.LOADERS, "injuries", boom)
    got = nflverse.load_table("injuries")
    assert isinstance(got, pl.DataFrame)
    assert got.is_empty()


def test_unknown_table_raises():
    with pytest.raises(KeyError):
        nflverse.load_table("not_a_table")
```

- [ ] **Step 2: Run to verify it fails**

```bash
python -m pytest tests/test_nfl_loaders.py -q
```

Expected: `ModuleNotFoundError: No module named 'pipeline.nfl.nflverse'`

- [ ] **Step 3: Implement**

```python
# pipeline/nfl/nflverse.py
"""Thin wrappers over nflreadpy loaders.

ONE RULE: never pass an explicit season.

nflreadpy validates the season argument against get_current_season(), which
only flips to the new year on the Thursday following Labor Day — 2026-09-10.
The 2026 Week 1 opener is 2026-09-09. In that window load_injuries([2026])
raises "Season must be between 2009 and 2025" while the data is live.

The no-argument form was verified to dodge the validation entirely and return
whatever nflverse currently considers latest. So: ask for current, and record
what actually arrived (the frame carries its own `season` column). Do not
request a season and do not infer one.

Every loader is wrapped so a single dead source returns an empty frame rather
than aborting a capture run — losing one table for a day is recoverable, but
an exception that kills the job loses every table for that day.
"""
from __future__ import annotations

import polars as pl

import nflreadpy as nfl

# table name -> zero-argument loader. Keys MUST match pipeline/nfl/tiers.TIER_MAP.
LOADERS = {
    "schedules": nfl.load_schedules,
    "pbp": nfl.load_pbp,
    "player_stats": nfl.load_player_stats,
    "teams": nfl.load_teams,
    "injuries": nfl.load_injuries,
    "snap_counts": nfl.load_snap_counts,
    "depth_charts": nfl.load_depth_charts,
    "rosters_weekly": nfl.load_rosters_weekly,
}


def load_table(table: str) -> pl.DataFrame:
    """Load ``table`` at its current state, or an empty frame on any failure.

    Raises KeyError for an unregistered table — that is a programming error,
    not a runtime condition, and should not be swallowed.
    """
    loader = LOADERS[table]
    try:
        df = loader()
    except Exception as e:  # noqa: BLE001 — one dead source must not kill the run
        print(f"  [nfl] {table}: loader failed ({type(e).__name__}: {e}) — skipping")
        return pl.DataFrame()
    if df is None:
        return pl.DataFrame()
    return df
```

- [ ] **Step 4: Run to verify it passes**

```bash
python -m pytest tests/test_nfl_loaders.py -q
```

Expected: PASS, 5 tests.

- [ ] **Step 5: Commit**

```bash
git add pipeline/nfl/nflverse.py tests/test_nfl_loaders.py
git commit -m "feat: nflverse loader wrappers that never request a season

nflreadpy validates the season argument against get_current_season(),
which flips to the new year only on the Thursday following Labor Day —
2026-09-10. The 2026 Week 1 opener is 2026-09-09, so load_injuries([2026])
raises 'Season must be between 2009 and 2025' while the data is live.

The no-arg form dodges the validation (verified) and returns whatever
nflverse considers current. Ask for current; record what arrived.

Each loader is wrapped so one dead source returns empty instead of
aborting the run: losing one table for a day is recoverable, an
exception that kills the job loses every table for that day."
```

---

## Task 4: Capture orchestration

**Files:**
- Create: `pipeline/nfl/capture.py`
- Create: `tests/test_nfl_capture.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_capture.py
"""One capture run: every table, failures isolated, a readable report."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import capture, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _ts():
    return datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


def test_capture_writes_every_requested_table(monkeypatch):
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: pl.DataFrame({"season": [2026], "t": [t]}),
    )
    result = capture.run_capture(tables=["injuries", "snap_counts"], now=_ts())
    assert result["injuries"]["rows"] == 1
    assert result["snap_counts"]["rows"] == 1
    assert snapshot.read_snapshots("injuries").collect().height == 1


def test_one_failing_table_does_not_stop_the_others(monkeypatch):
    """The whole point of isolation: a dead source costs one table, not the day."""
    def loader(t):
        if t == "injuries":
            return pl.DataFrame()
        return pl.DataFrame({"season": [2026], "t": [t]})

    monkeypatch.setattr(capture.nflverse, "load_table", loader)
    result = capture.run_capture(tables=["injuries", "snap_counts"], now=_ts())
    assert result["injuries"]["rows"] == 0
    assert result["snap_counts"]["rows"] == 1


def test_capture_defaults_to_the_tier_b_tables(monkeypatch):
    """Tier B is what actually needs capturing — Tier A is reconstructable."""
    from pipeline.nfl import tiers
    seen = []
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: (seen.append(t), pl.DataFrame({"season": [2026]}))[1],
    )
    capture.run_capture(now=_ts())
    assert set(seen) == {t for t, v in tiers.TIER_MAP.items() if v == tiers.TIER_B}


def test_capture_reports_rows_written_per_table(monkeypatch):
    monkeypatch.setattr(
        capture.nflverse, "load_table",
        lambda t: pl.DataFrame({"season": [2026, 2026]}),
    )
    result = capture.run_capture(tables=["injuries"], now=_ts())
    assert result["injuries"]["rows"] == 2
    assert result["injuries"]["written"] is True


def test_an_empty_table_is_reported_not_silently_dropped(monkeypatch):
    """Out-of-season is normal; a silent zero is how you lose a season."""
    monkeypatch.setattr(capture.nflverse, "load_table", lambda t: pl.DataFrame())
    result = capture.run_capture(tables=["injuries"], now=_ts())
    assert result["injuries"] == {"rows": 0, "written": False}
```

- [ ] **Step 2: Run to verify it fails**

```bash
python -m pytest tests/test_nfl_capture.py -q
```

Expected: `ModuleNotFoundError: No module named 'pipeline.nfl.capture'`

- [ ] **Step 3: Implement**

```python
# pipeline/nfl/capture.py
"""One capture run across the NFL tables.

Defaults to the Tier B tables, because those are the ones that actually need
capturing: Tier A is reconstructable point-in-time from game-dated facts
forever, while Tier B exists upstream only as final state (see tiers.py).

Failures are isolated per table. A dead source should cost one table for one
day, not the whole day — and the report says what happened, because a silent
zero is precisely how a season of history goes missing unnoticed.
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import nflverse, snapshot, tiers


def tier_b_tables() -> list[str]:
    return sorted(t for t, v in tiers.TIER_MAP.items() if v == tiers.TIER_B)


def run_capture(
    tables: list[str] | None = None,
    now: datetime | None = None,
) -> dict[str, dict]:
    """Capture ``tables`` (default: all Tier B) and return a per-table report."""
    stamp = now or datetime.now(timezone.utc)
    targets = tables if tables is not None else tier_b_tables()

    report: dict[str, dict] = {}
    for table in targets:
        df = nflverse.load_table(table)
        path = snapshot.write_snapshot(table, df, stamp)
        report[table] = {"rows": df.height, "written": path is not None}
    return report


def format_report(report: dict[str, dict], stamp: datetime) -> str:
    """Human-readable summary, for the log and any digest."""
    lines = [f"[nfl-capture] {stamp.isoformat(timespec='seconds')}"]
    for table in sorted(report):
        r = report[table]
        last = snapshot.latest_snapshot_date(table)
        mark = "ok  " if r["written"] else "EMPTY"
        lines.append(
            f"  {mark} {table:<16} {r['rows']:>7,} rows   latest={last or 'never'}"
        )
    empty = [t for t, r in report.items() if not r["written"]]
    if empty:
        lines.append(
            f"  NOTE: {len(empty)} table(s) returned nothing: {', '.join(sorted(empty))}. "
            "Normal out of season; investigate if it persists once games start."
        )
    return "\n".join(lines)
```

- [ ] **Step 4: Run to verify it passes**

```bash
python -m pytest tests/test_nfl_capture.py -q
```

Expected: PASS, 5 tests.

- [ ] **Step 5: Commit**

```bash
git add pipeline/nfl/capture.py tests/test_nfl_capture.py
git commit -m "feat: NFL capture orchestration

Defaults to the Tier B tables — the ones that actually need capturing,
since Tier A stays reconstructable from game-dated facts forever.

Failures are isolated per table: a dead source costs one table for one
day rather than the whole day. Empty results are REPORTED rather than
silently dropped, because a silent zero is exactly how a season of
history goes missing without anyone noticing."
```

---

## Task 5: CLI entrypoint and schedule

**Files:**
- Create: `scripts/nfl_capture.py`
- Create: `scripts/launchd/com.amilli.nfl-capture.plist`

- [ ] **Step 1: Write the CLI**

```python
# scripts/nfl_capture.py
"""Capture today's NFL point-in-time snapshots.

Run daily. Every week not captured is history that can never be recovered:
nflverse serves the CURRENT state of injuries, snap counts, depth charts, and
weekly rosters — never a version history — so the Wednesday->Friday practice
sequence exists only if we write it down as it happens.

    python scripts/nfl_capture.py            # Tier B tables (default)
    python scripts/nfl_capture.py --all      # every registered table
    python scripts/nfl_capture.py --table injuries

Costs zero Odds API credits. nflverse is free.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.nfl import capture, tiers  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Capture NFL point-in-time snapshots.")
    ap.add_argument("--all", action="store_true",
                    help="capture every registered table, not just Tier B")
    ap.add_argument("--table", action="append", dest="tables",
                    help="capture only this table (repeatable)")
    args = ap.parse_args()

    if args.tables:
        targets = args.tables
    elif args.all:
        targets = sorted(tiers.ALL_TABLES)
    else:
        targets = None  # capture.run_capture defaults to Tier B

    stamp = datetime.now(timezone.utc)
    report = capture.run_capture(tables=targets, now=stamp)
    print(capture.format_report(report, stamp))

    # Exit non-zero only if EVERY table came back empty — that is a broken run,
    # whereas some-empty is normal out of season.
    return 0 if any(r["written"] for r in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 2: Run it for real**

```bash
python scripts/nfl_capture.py
```

Expected: a report naming each Tier B table with a row count. **Today (pre-season) some tables will legitimately return rows for season 2025** — that is correct behavior, not a bug: the loader asks for "current" and 2025 is current until 2026-09-10.

Confirm the store exists:

```bash
find data/nfl/raw -name "*.parquet" | head
du -sh data/nfl/raw
```

- [ ] **Step 3: Verify the round trip on real data**

```bash
python -c "
from pipeline.nfl import snapshot
lf = snapshot.read_snapshots('injuries')
df = lf.collect()
print('rows:', df.height)
print('has snapshot_ts:', 'snapshot_ts' in df.columns)
print('latest capture:', snapshot.latest_snapshot_date('injuries'))
"
```

- [ ] **Step 4: Write the launchd plist**

Create `scripts/launchd/com.amilli.nfl-capture.plist` with exactly this content:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!--
  com.amilli.nfl-capture (P1a)

  Daily point-in-time capture of the nflverse Tier B tables (injuries,
  snap_counts, depth_charts, rosters_weekly).

  WHY DAILY, AND WHY IT CANNOT BE BACKFILLED: nflverse serves the CURRENT
  state of these tables, never a version history. Measured 2026-08-17 —
  6,211 of 6,213 player-weeks in load_injuries([2024]) carry exactly one
  row, holding the FINAL designation. The Wednesday-DNP -> Friday-
  Questionable sequence, which is the actual signal, exists only if we
  write it down as it happens. A day not captured is gone permanently.

  Costs no Odds API credits — nflverse is free.

  08:00 local, after the overnight nflverse refresh and staggered clear of
  picks-morning (07:00) so the logs stay readable. Nothing is shared
  between them; the stagger is for humans.

  ── Why the logs live in ~/Library/Logs/amilli, not in the project ────────
  launchd's xpcproxy opens StandardOutPath/StandardErrorPath BEFORE exec'ing
  the program. The project tree is under ~/Documents, which macOS protects
  with TCC; once a log file there carries a stale com.apple.macl grant,
  xpcproxy is denied file-read-data, posix_spawn fails with EPERM, and the
  job dies in ~20ms having produced NO output anywhere except the unified
  system log. That silently killed every scheduled run between 2026-07-17
  and 2026-07-22. ~/Library/Logs is not TCC-protected, so it cannot recur.
  ────────────────────────────────────────────────────────────────────────
-->
<plist version="1.0">
<dict>
	<key>Label</key>
	<string>com.amilli.nfl-capture</string>

	<key>ProgramArguments</key>
	<array>
		<string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/python</string>
		<string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/scripts/nfl_capture.py</string>
	</array>

	<key>WorkingDirectory</key>
	<string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot</string>

	<key>StartCalendarInterval</key>
	<dict>
		<key>Hour</key>
		<integer>8</integer>
		<key>Minute</key>
		<integer>0</integer>
	</dict>

	<key>StandardOutPath</key>
	<string>/Users/foleyfamily/Library/Logs/amilli/nfl-capture.out.log</string>

	<key>StandardErrorPath</key>
	<string>/Users/foleyfamily/Library/Logs/amilli/nfl-capture.err.log</string>

	<key>RunAtLoad</key>
	<false/>
</dict>
</plist>
```

Then verify it parses:

```bash
python3 -c "
import plistlib
d = plistlib.load(open('scripts/launchd/com.amilli.nfl-capture.plist','rb'))
print(d['Label'], d['StartCalendarInterval'], d['ProgramArguments'][1].split('/')[-1])
"
```

Expected: `com.amilli.nfl-capture {'Hour': 8, 'Minute': 0} nfl_capture.py`

- [ ] **Step 5: Do NOT install the job yet**

Installing is a production change. Leave it to the human, and say so in your
report. The plist being committed is enough for this task.

- [ ] **Step 6: Commit**

```bash
git add scripts/nfl_capture.py scripts/launchd/com.amilli.nfl-capture.plist
git commit -m "feat: daily NFL snapshot capture CLI and schedule

Every week not captured is history that cannot be recovered — nflverse
serves current state only, so the Wed->Fri practice sequence exists just
if we write it down as it happens.

Exits non-zero only when EVERY table is empty. Some-empty is normal out
of season; all-empty is a broken run.

Costs no Odds API credits; nflverse is free.

The plist is committed but deliberately NOT installed — that is a
production change for a human to make."
```

---

## Task 6: End-to-end verification

- [ ] **Step 1: Full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: **852 passed** — 825 baseline + 8 tiers + 9 snapshot + 5 loaders + 5 capture.

- [ ] **Step 2: Nothing in the MLB path moved**

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
git diff --stat origin/main...HEAD -- run_daily.py analysis/ pipeline/odds.py tracker/
```

The second command must print **nothing**. This plan adds an isolated package;
it does not touch the live MLB pipeline. If it shows changes, you have gone
off-plan — report it rather than proceeding.

- [ ] **Step 3: Capture is idempotent-safe, not idempotent**

```bash
python scripts/nfl_capture.py
python scripts/nfl_capture.py
python -c "
from pipeline.nfl import snapshot
print('injuries rows after two captures:', snapshot.read_snapshots('injuries').collect().height)
"
```

The row count should **double**. That is correct — two captures are two
observations, and the store is append-only by design. If it stays flat, the
second write clobbered the first and the immutability contract is broken.

- [ ] **Step 4: Update MASTER_NOTES.md**

Add a Decisions entry recording: the measured final-state finding (6,211/6,213
single-row player-weeks), the nflreadpy season-rollover date and why loaders
take no season argument, the choice to skip DuckDB, and that the plist is
committed but not installed. Set P1a to complete in the Phase status table.

- [ ] **Step 5: Commit and open the PR**

```bash
git add MASTER_NOTES.md
git commit -m "docs: record P1a completion"
git push -u origin claude/p1a-snapshot-capture
gh pr create --title "P1a: NFL point-in-time snapshot capture" --body "$(cat <<'BODY'
## Summary

Starts capturing immutable, timestamped snapshots of the nflverse tables that
exist upstream only in final-state form. Adds an isolated `pipeline/nfl/`
package; **touches no MLB code**.

## Why this could not wait

Measured 2026-08-17: in `load_injuries([2024])`, **6,211 of 6,213 player-weeks
carry exactly one row**, holding the *final* designation. Only 2 have more than
one distinct `date_modified`. The Wednesday-DNP → Friday-Questionable sequence —
which is the actual signal, since a veteran rest-day DNP is noise while a
rookie's new DNP is not — **is not in the archive**.

So this history exists only if we write it down as it happens. A day not
captured is gone permanently, and that is why Tier B features are barred from
pre-2026 backtest folds.

## What landed

- `pipeline/nfl/tiers.py` — Tier A (backtestable) vs Tier B (live-only), and a
  guard that raises when Tier B enters a pre-2026 fold. `tier_of()` raises on an
  unregistered table rather than defaulting to backtestable.
- `pipeline/nfl/snapshot.py` — append-only hive-partitioned parquet store. A
  revision is a new row, never an edit. Same-day captures coexist, which matters
  on Sundays when inactives land 90 minutes before kickoff.
- `pipeline/nfl/nflverse.py` — loader wrappers that **never pass a season**.
- `pipeline/nfl/capture.py` + `scripts/nfl_capture.py` — one run, failures
  isolated per table, empties reported rather than silently dropped.

## Two findings worth keeping

**The Week 1 trap.** `nflreadpy.get_current_season()` flips to the new year only
on the Thursday after Labor Day — **2026-09-10** — but the Week 1 opener is
**2026-09-09**. In that window `load_injuries([2026])` raises *"Season must be
between 2009 and 2025"* while the data is live. The no-argument loader form
dodges the validation entirely, so we ask for "current" and record what arrived.

**No DuckDB.** The spec named it; polars already does the whole job. Verified
that `partition_by` round-trips through `scan_parquet(hive_partitioning=True)`
with partition columns recovered and as-of filtering intact. A second query
engine would earn nothing.

## Test plan

- [x] Suite green
- [x] All MLB entrypoints import; `git diff` against the MLB path is empty
- [x] Two consecutive captures **double** the row count — append-only verified
- [ ] **Human action: the launchd job is committed but NOT installed.** To enable:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amilli.nfl-capture.plist
```

(First copy the plist there, matching how `scripts/install_launchd.sh` handles
the others.)

🤖 Generated with [Claude Code](https://claude.com/claude-code)
BODY
)"
```

---

## What is deliberately NOT in this plan

- **The feature store** (`as_of(game_id, ts)`), leakage tests, and the import
  boundary test — that is **P1b**. This plan builds the raw store those read
  from. Capture had to come first because it is the only piece with a clock.
- **Weather ingest** — P1b.
- **Any model, rating, or pricing code** — P2 onward.
- **The `src/` restructure** — P0b-2, deferred and possibly skipped.
- **MLB cadence trim** — carried over from P0a and still owed; unrelated to
  capture and better done alongside the odds work.

## Open question for the human

**Should backfill run?** Tier B history before 2026 is final-state only and
therefore barred from backtests — so capturing it buys nothing for modelling.
It would, however, give a baseline to diff future captures against, which makes
"did this designation change?" answerable from the first week rather than the
second. Costs about 1 MB per season. Cheap either way; the plan does not do it.
