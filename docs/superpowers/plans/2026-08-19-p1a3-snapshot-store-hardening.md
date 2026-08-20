# P1a-3 — Snapshot Store Hardening

> **For agentic workers:** use the `execute-phase-plan` skill. Run
> `python scripts/plan_task_diff.py <this file> --task N` before each spec review.

**Goal:** Make `pipeline/nfl/snapshot.py` safe to run unattended. P1a's review found
five defects and deferred them deliberately to keep that phase to its plan. The launchd
job is now installed and captures seven tables daily, which is exactly the context
where the deferred failures actually happen.

**Baseline: 862 tests. This plan ends at 869.**

**Tech Stack:** Python 3.14, `polars` 1.40.1. **No new dependencies.**

---

## Environment

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/p1a-hardening"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

The venv is in the MAIN checkout, never the worktree.

**A parallel session may be working on the MLB cadence trim.** Do not touch
`run_daily.py`, `analysis/`, `pipeline/odds.py`, `tracker/`, `config.py`, or
`scripts/launchd/`. Do not `pip install` — the venv is shared. This plan edits exactly
one production file: `pipeline/nfl/snapshot.py`.

After every task:

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

---

## What is being fixed, and why now

Four of the five deferred items remain. The fifth — `rosters_weekly` being the one
Tier B table no test pinned — was closed by P1a-2's
`test_the_tier_b_set_is_exactly_these_seven`.

**1. Writes are not atomic.** `write_parquet` writes straight to its destination. A
crash, OOM, or full disk mid-write leaves a truncated file, and polars then raises
`ComputeError: expected parquet magic bytes "PAR1" in footer` on *every* read of that
table until a human finds and deletes it. The repo already solved this once:
`data/odds_budget.json` goes through `os.replace` so "a crash cannot leave a torn file
that reads as a fresh allowance."

**2. `latest_snapshot_date()` reports success for a failed write.** It reads directory
names, and `mkdir(parents=True, exist_ok=True)` runs *before* `write_parquet`. So a
write that dies still leaves the directory, and the staleness report — whose entire
purpose is catching "a table that silently stopped updating" — announces the table as
fresh. The one failure it exists to catch is the one it misreports.

**3. The empty `LazyFrame` has no schema.** `read_snapshots` on a never-captured table
returns a bare `pl.LazyFrame()`, so any caller that filters gets
`ColumnNotFoundError` rather than an empty result. The docstring promises "a caller
mid-season is not crashed," which currently holds only for a caller that does nothing
but `.collect()`. P1b's `as_of(game_id, ts)` will filter.

**4. `as_of` scans every partition.** It filters on `snapshot_ts`, a data column, so
partition pruning never happens. Adding a coarser hive prefilter on `snapshot_date`
first lets polars skip whole directories. The date filter is strictly coarser than the
timestamp filter, so results are identical by construction. At one capture a day, a
season is ~120 partitions per table; P1b makes this a hot path.

---

## Task 1: Atomic writes and an honest staleness report

**Files:** Modify `pipeline/nfl/snapshot.py`, modify `tests/test_nfl_snapshot.py`

- [ ] **Step 1: Add the failing tests**

```python
# tests/test_nfl_snapshot.py (APPEND — leave the existing tests untouched)


def test_a_torn_write_cannot_break_reads():
    """A crash mid-write must not poison every later read of the table.

    write_parquet writes straight to its destination, so a killed process
    leaves a truncated file and polars then raises ComputeError on EVERY read
    until a human deletes it. Writing to a temp name and renaming means a
    crash leaves only an ignored *.tmp.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    part = next(snapshot.RAW_ROOT.rglob("*.parquet")).parent

    # Simulate the debris a killed write leaves behind.
    (part / "interrupted.parquet.tmp").write_bytes(b"not a parquet file")

    got = snapshot.read_snapshots("injuries").collect()
    assert got.height == 1, "a leftover .tmp must not be read as data"


def test_a_successful_write_leaves_no_temp_files():
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    assert list(snapshot.RAW_ROOT.rglob("*.tmp")) == []


def test_latest_snapshot_date_ignores_a_directory_with_no_data():
    """mkdir runs before write_parquet, so a failed write leaves an empty dir.

    Reporting that as a successful capture means the staleness check lies about
    precisely the failure it exists to catch.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(9))
    # The debris of a write that died after mkdir.
    (snapshot.RAW_ROOT / "injuries" / "season=2026" /
     "snapshot_date=2026-09-30").mkdir(parents=True)

    assert snapshot.latest_snapshot_date("injuries") == _ts(9).date()


def test_latest_snapshot_date_is_none_when_every_directory_is_empty():
    (snapshot.RAW_ROOT / "injuries" / "season=2026" /
     "snapshot_date=2026-09-30").mkdir(parents=True)
    assert snapshot.latest_snapshot_date("injuries") is None
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_nfl_snapshot.py -q
```

- [ ] **Step 3: Implement the atomic write**

In `write_snapshot`, replace the body of the per-season loop. The rest of the function
— the empty check, the stamping, the season fallback and fill_null, the filename
construction — stays exactly as it is.

```python
# pipeline/nfl/snapshot.py (fragment — the per-season write loop)
    for season_value in stamped["season"].unique().to_list():
        partition_dir = (
            root
            / f"season={season_value}"
            / f"{SNAPSHOT_DATE_COL}={snapshot_date_str}"
        )
        partition_dir.mkdir(parents=True, exist_ok=True)
        # Write to a temp name and rename. os.replace is atomic within a
        # filesystem, so a reader sees either no file or a complete one — never
        # a half-written parquet. A crash leaves a *.tmp, which the *.parquet
        # read glob ignores. Same reasoning as data/odds_budget.json.
        final = partition_dir / filename
        tmp = partition_dir / f"{filename}.tmp"
        stamped.filter(pl.col("season") == season_value).write_parquet(
            tmp, compression="zstd"
        )
        os.replace(tmp, final)
```

- [ ] **Step 4: Implement the honest staleness report**

```python
# pipeline/nfl/snapshot.py (fragment — replace latest_snapshot_date)
def latest_snapshot_date(table: str) -> date | None:
    """Most recent capture date for ``table``, or None if never captured.

    Counts a date only if its directory actually holds a parquet file.
    ``mkdir`` runs before ``write_parquet``, so a write that died leaves the
    directory behind; treating that as a capture would make this report a
    success for the exact failure it exists to catch — a table that silently
    stopped updating.
    """
    root = _table_root(table)
    if not root.exists():
        return None
    dates = [
        p.name.split("=", 1)[1]
        for p in root.rglob(f"{SNAPSHOT_DATE_COL}=*")
        if p.is_dir() and any(p.glob("*.parquet"))
    ]
    if not dates:
        return None
    return date.fromisoformat(max(dates))
```

- [ ] **Step 5: Verify green, then commit**

```bash
python -m pytest tests/test_nfl_snapshot.py -q
```

```bash
git add pipeline/nfl/snapshot.py tests/test_nfl_snapshot.py
git commit -F - <<'EOF'
fix: atomic snapshot writes and an honest staleness report

Both deferred from P1a. They matter now because the launchd job runs
unattended over seven tables daily, which is the context where a killed
write actually happens.

write_parquet wrote straight to its destination, so a crash, OOM, or full
disk mid-write left a truncated file and polars then raised ComputeError
on EVERY read of that table until a human found and deleted it. Writes now
go to a temp name and os.replace into place — atomic within a filesystem,
so a reader sees either no file or a complete one. A crash leaves a *.tmp,
which the read glob ignores. Same fix and same reasoning as
data/odds_budget.json.

latest_snapshot_date() read directory names, and mkdir runs BEFORE
write_parquet — so a failed write still reported the table as freshly
captured. The one failure the staleness report exists to catch was the one
it misreported. It now counts a date only if the directory holds a parquet.
EOF
```

---

## Task 2: A usable empty read, and partition pruning

**Files:** Modify `pipeline/nfl/snapshot.py`, modify `tests/test_nfl_snapshot.py`

- [ ] **Step 1: Add the failing tests**

```python
# tests/test_nfl_snapshot.py (APPEND)


def test_reading_a_never_captured_table_survives_being_filtered():
    """The empty LazyFrame needs a schema, or a filtering caller crashes.

    read_snapshots promises a caller mid-season is not crashed by a source
    that has not started publishing. Without a schema that holds only for a
    caller who does nothing but .collect(); anyone who filters gets
    ColumnNotFoundError. P1b's as_of(game_id, ts) filters.
    """
    lf = snapshot.read_snapshots("injuries")
    got = lf.filter(pl.col(snapshot.SNAPSHOT_TS_COL) <= _ts(9)).collect()
    assert got.height == 0


def test_the_empty_read_declares_the_columns_every_row_carries():
    schema = snapshot.read_snapshots("injuries").collect_schema()
    assert snapshot.SNAPSHOT_TS_COL in schema
    assert snapshot.SNAPSHOT_DATE_COL in schema


def test_as_of_still_excludes_later_snapshots_across_a_date_boundary():
    """The hive prefilter must not change as-of semantics.

    Filtering snapshot_date first is strictly coarser than filtering
    snapshot_ts, so the combined result is identical — this pins that.
    """
    snapshot.write_snapshot("injuries", _frame(2026, "Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _frame(2026, "Out"), _ts(10))

    # Same calendar day as the second write, but earlier than it.
    midday = datetime(2026, 9, 10, 6, 0, tzinfo=timezone.utc)
    got = snapshot.read_snapshots("injuries", as_of=midday).collect()
    assert got.height == 1
    assert got["status"][0] == "Questionable"
```

- [ ] **Step 2: Run to verify they fail**

- [ ] **Step 3: Implement**

```python
# pipeline/nfl/snapshot.py (fragment — replace read_snapshots)
def read_snapshots(table: str, as_of: datetime | None = None) -> pl.LazyFrame:
    """Every captured row for ``table``, optionally as of a timestamp.

    ``as_of`` is INCLUSIVE: a snapshot taken at exactly that instant was
    available then. Returns an EMPTY-BUT-TYPED LazyFrame when the table has
    never been captured, so a caller mid-season is not crashed by a source
    that has not started publishing yet — including a caller that filters,
    which a bare pl.LazyFrame() would fail with ColumnNotFoundError.
    """
    root = _table_root(table)
    if not root.exists() or not any(root.rglob("*.parquet")):
        return pl.LazyFrame(
            schema={
                SNAPSHOT_TS_COL: pl.Datetime("us", "UTC"),
                SNAPSHOT_DATE_COL: pl.String,
            }
        )

    scan = pl.scan_parquet(root / "**/*.parquet", hive_partitioning=True)
    if as_of is not None:
        # Prune whole partitions first. snapshot_date is a hive key, so this
        # skips directories without opening them; snapshot_ts is a data column
        # and can only reach row-group statistics. The date filter is strictly
        # coarser than the timestamp filter, so the result is unchanged.
        scan = scan.filter(
            pl.col(SNAPSHOT_DATE_COL) <= as_of.date().isoformat()
        )
        scan = scan.filter(pl.col(SNAPSHOT_TS_COL) <= as_of)
    return scan
```

- [ ] **Step 4: Verify green, then commit**

```bash
git add pipeline/nfl/snapshot.py tests/test_nfl_snapshot.py
git commit -F - <<'EOF'
fix: typed empty read and hive partition pruning for as_of

read_snapshots returned a bare pl.LazyFrame() for a never-captured table,
so its promise that "a caller mid-season is not crashed" held only for a
caller that does nothing but .collect() — anyone who filtered got
ColumnNotFoundError. P1b's as_of(game_id, ts) filters. The empty frame now
declares the two columns every row carries.

as_of also filtered only on snapshot_ts, a data column, so partition
pruning never happened and every capture in the store was opened. It now
filters the snapshot_date hive key first, which lets polars skip whole
directories. The date filter is strictly coarser than the timestamp
filter, so results are identical by construction — pinned by a test that
reads as-of a time earlier in the same day as a later snapshot.
EOF
```

---

## Task 3: Verify unattended-safety end to end

- [ ] **Step 1: Full suite** — expect **869 passed** (862 + 4 + 3).

- [ ] **Step 2: MLB untouched**

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
git diff --stat origin/main...HEAD -- run_daily.py analysis/ pipeline/odds.py tracker/ config.py scripts/launchd/
```

Must print nothing — a parallel session owns those paths.

- [ ] **Step 3: Real capture still works, and is still append-only**

```bash
python scripts/nfl_capture.py
python scripts/nfl_capture.py
python -c "
from pipeline.nfl import snapshot, capture
for t in capture.tier_b_tables():
    df = snapshot.read_snapshots(t).collect()
    print(f'{t:<16} {df.height:>9,} rows  {df[\"snapshot_ts\"].n_unique()} snapshot_ts')
print('tmp files left:', list(snapshot.RAW_ROOT.rglob('*.tmp')))
"
```

Every table must show 2 distinct `snapshot_ts` and no `.tmp` debris.

- [ ] **Step 4: Prove the torn-write fix on real data**

Kill a capture mid-write and confirm reads still work:

```bash
python scripts/nfl_capture.py &
sleep 2 && kill %1
python -c "
from pipeline.nfl import snapshot, capture
for t in capture.tier_b_tables():
    try:
        print(f'{t:<16} reads OK ({snapshot.read_snapshots(t).collect().height:,} rows)')
    except Exception as e:
        print(f'{t:<16} BROKEN {type(e).__name__}')
"
```

Every table must still read. Before this plan, a kill landing inside a `write_parquet`
would break that table permanently.

- [ ] **Step 5: Update MASTER_NOTES.md** — move the hardening items out of
  Deferred / Owed into a Decisions entry, and add a P1a-3 Phase status row.

- [ ] **Step 6: Commit and open the PR.**

---

## What is deliberately NOT here

- **The feature store `as_of(game_id, ts)`** — P1b. This plan makes the primitive it
  will read through safe and prunable; it does not build it.
- **MLB cadence trim** — a parallel session owns it.
- **Any model or pricing code** — P2 onward.
