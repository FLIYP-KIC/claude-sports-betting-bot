"""Append-only, point-in-time raw store for NFL data.

Layout:

    data/nfl/raw/<table>/season=<yyyy>/snapshot_date=<yyyy-mm-dd>/<ts>-<wallclock>.parquet

Nothing is ever overwritten. A revised injury designation is a NEW row with a
later snapshot_ts, never an edit — overwriting would reproduce exactly the
upstream limitation this store exists to escape (nflverse serves final state
only; see pipeline/nfl/tiers.py).

polars alone covers both write and point-in-time read, so no DuckDB. Writes
build the hive layout manually — season=<yyyy>/snapshot_date=<yyyy-mm-dd>/
<ts>-<wallclock>.parquet — rather than through write_parquet(partition_by=...):
that call reuses one generated filename per run, so a second same-day capture
silently clobbered the first (verified 2026-08-17 via a failing test). The
caller-supplied snapshot_ts alone is not enough to fix that either: two calls
can carry the identical value (verified the same way — a test passes the same
snapshot_ts to two writes), so the filename also carries the real wall-clock
write time, which two calls in one process cannot share (the clock
is microsecond-granular, but a full parquet write separates them). The manual layout
still reads back through scan_parquet(hive_partitioning=True) with the
partition columns recovered, and filtering on snapshot_date gives the as-of
semantics.
"""
from __future__ import annotations

import time
import os
from datetime import date, datetime, timezone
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

    The filename combines snapshot_ts with the real wall-clock write time, so
    two captures on the same calendar day — even ones passed the identical
    snapshot_ts — coexist rather than the second clobbering the first. That
    matters on Sundays, when inactives land 90 minutes before kickoff and the
    same day's earlier snapshot must survive.
    """
    if snapshot_ts.tzinfo is None:
        # The store's read path declares snapshot_ts as UTC. A naive stamp
        # would be stored as a distinct dtype, so a table mixing the two reads
        # back with every naive timestamp reinterpreted as UTC — a silent
        # multi-hour shift. Refuse rather than corrupt.
        raise ValueError(
            f"snapshot_ts must be timezone-aware, got naive {snapshot_ts!r}. "
            "Use datetime.now(timezone.utc)."
        )
    if df.is_empty():
        return None

    # snapshot_date is compared against a UTC date on the read path, so derive
    # it from UTC here rather than from the caller's local date. Both current
    # callers pass datetime.now(timezone.utc), but that is an assumption about
    # callers, not an invariant — and read_snapshots now has a production
    # consumer in features._raw.
    snapshot_ts_utc = snapshot_ts.astimezone(timezone.utc)
    stamped = df.with_columns(
        pl.lit(snapshot_ts).alias(SNAPSHOT_TS_COL),
        pl.lit(snapshot_ts_utc.date().isoformat()).alias(SNAPSHOT_DATE_COL),
    )
    if "season" not in stamped.columns:
        # Some tables (teams) are season-less; partition them under the
        # capture year so the layout stays uniform.
        stamped = stamped.with_columns(
            pl.lit(snapshot_ts.year, dtype=pl.Int64).alias("season")
        )
    else:
        # A null season would be LOST, not just misfiled: the per-season loop
        # below selects with `pl.col("season") == value`, and that comparison
        # is null — never true — for a null row. The row would silently vanish
        # and the resulting `season=None` directory would make every later
        # read of this table raise ComputeError on the hive value. In a store
        # whose one invariant is that no row is ever lost, that must not be
        # reachable. No registered table has null seasons today; this keeps it
        # that way if an upstream schema drifts.
        # Cast to a single dtype as well as filling nulls: nflverse returns
        # season as Int32, Int64 or Float64 depending on the call form, and a
        # Float64 season writes partition directories named `season=2009.0`.
        # One dtype keeps directory names uniform and lets an empty read
        # concat with a populated one.
        stamped = stamped.with_columns(
            pl.col("season").fill_null(snapshot_ts.year).cast(pl.Int64, strict=False)
        )

    root = _table_root(table)
    snapshot_date_str = snapshot_ts_utc.date().isoformat()
    # snapshot_ts alone is not enough to disambiguate: it is caller-supplied
    # and two calls can carry the identical value (a retry, or two same-day
    # revisions timestamped to the same minute). Appending the real wall-clock
    # write time in nanoseconds guarantees this write never lands on a
    # filename an earlier write already used.
    filename = f"{snapshot_ts:%H%M%S%f}-{time.time_ns()}.parquet"
    for season_value in stamped["season"].unique().to_list():
        partition_dir = (
            root
            / f"season={season_value}"
            / f"{SNAPSHOT_DATE_COL}={snapshot_date_str}"
        )
        partition_dir.mkdir(parents=True, exist_ok=True)
        # Write to a temp name and rename. os.replace is atomic within a
        # filesystem, so a reader sees either no file or a complete one —
        # never a half-written parquet. A crash leaves a *.tmp, which the
        # *.parquet read glob ignores. (Not fsynced, so a power loss or kernel
        # panic could still surface the name over unwritten data — far smaller
        # than the failure this fixes, and loud rather than silent.) Without this a killed write left a
        # TRUNCATED .parquet, and polars then raised ComputeError on every
        # later read of that table until a human deleted it. Same fix and
        # reasoning as data/odds_budget.json.
        final = partition_dir / filename
        tmp = partition_dir / f"{filename}.tmp"
        stamped.filter(pl.col("season") == season_value).write_parquet(
            tmp, compression="zstd"
        )
        os.replace(tmp, final)
    return root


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
        # Typed, not bare: a bare pl.LazyFrame() has no schema, so any caller
        # that filters gets ColumnNotFoundError instead of an empty result.
        return pl.LazyFrame(
            schema={
                "season": pl.Int64,
                SNAPSHOT_TS_COL: pl.Datetime("us", "UTC"),
                SNAPSHOT_DATE_COL: pl.String,
            }
        )

    scan = pl.scan_parquet(root / "**/*.parquet", hive_partitioning=True)
    if as_of is not None:
        # snapshot_date is a UTC calendar date — both writers stamp
        # datetime.now(timezone.utc) — but as_of.date() is the LOCAL date. In
        # any negative-offset zone that names an EARLIER day than the
        # timestamp filter admits, silently dropping rows. Measured: as_of
        # 2026-09-13T21:00-04:00 lost a 2026-09-14T00:30Z capture, which is
        # exactly the Sunday-inactives case this store exists for. Normalizing
        # first makes the date filter genuinely coarser than the timestamp
        # filter, which is what lets it prune without changing results.
        as_of_utc = as_of.astimezone(timezone.utc) if as_of.tzinfo else as_of
        # Prune whole partitions first: snapshot_date is a hive key, so polars
        # skips directories without opening them. snapshot_ts is a data column
        # and can only reach row-group statistics.
        scan = scan.filter(
            pl.col(SNAPSHOT_DATE_COL) <= as_of_utc.date().isoformat()
        )
        scan = scan.filter(pl.col(SNAPSHOT_TS_COL) <= as_of_utc)
    return scan


def latest_snapshot_date(table: str) -> date | None:
    """Most recent capture date for ``table``, or None if never captured.

    Counts a date only if its directory actually holds a parquet file.
    ``mkdir`` runs before ``write_parquet``, so a write that died leaves the
    directory behind; treating that as a capture would make this report a
    success for the exact failure it exists to catch — a table that silently
    stopped updating, which costs history nobody can get back.
    """
    root = _table_root(table)
    if not root.exists():
        return None
    dates = []
    for p in root.rglob(f"{SNAPSHOT_DATE_COL}=*"):
        if not p.is_dir():
            continue
        # Non-empty, not merely present: a zero-byte parquet is legacy debris
        # that polars skips on read, so counting it would report a capture
        # holding no rows.
        if not any(f.stat().st_size > 0 for f in p.glob("*.parquet")):
            continue
        try:
            dates.append(date.fromisoformat(p.name.split("=", 1)[1]))
        except ValueError:
            # A hand-made or corrupted directory name must not take down the
            # staleness report — the data is already safely written by now.
            continue
    return max(dates) if dates else None
