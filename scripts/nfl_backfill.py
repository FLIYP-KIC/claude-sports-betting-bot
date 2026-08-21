"""ONE-TIME baseline backfill of the NFL Tier B tables. Not scheduled.

This is deliberately NOT the daily capture path, and it breaks that path's one
rule on purpose: it DOES pass explicit seasons, because it is asking for
history rather than "current". Run it by hand, once, outside the Week 1
rollover window. `scripts/nfl_capture.py` remains the scheduled job and still
never names a season.

WHAT THIS BUYS, AND WHAT IT DOES NOT
------------------------------------
Pre-2026 Tier B data is final-state only, so it stays barred from backtest
folds by pipeline/nfl/tiers.assert_backtestable() — this backfill does not
change that and is not trying to. What it buys is a diff baseline: with it,
"did this designation change?" is answerable from the first in-season capture
instead of the second.

It is also safe against leaking into a point-in-time read, structurally rather
than by convention. Every backfilled row carries TODAY's snapshot_ts, so a
read like read_snapshots("injuries", as_of=2019-09-01) filters it straight out
— we did not observe this data in 2019, and the store says so.

WHY THIS WRITES TO ITS OWN ROOT AND NOT INTO data/nfl/raw/
----------------------------------------------------------
Measured 2026-08-18: the multi-season call form and the no-arg form return
genuinely INCOMPATIBLE schemas for the same table, so the two cannot share a
directory. Writing the baseline into the live store made three of the four
tables unreadable:

    injuries         week          Int32  vs Float64
    rosters_weekly   jersey_number Int32  vs String
    depth_charts     whole columns present in one form, absent in the other

The first and third are survivable with polars scan cast options. The second
is not — no read-side option bridges integer against string. So the baseline
lives under data/nfl/backfill/, and `snapshot.read_snapshots()` over the live
root stays clean and uniform. Diffing a capture against the baseline means
reading two roots deliberately, which is the honest shape: these are two
different observations made by two different call forms, not one series.

TWO MORE UPSTREAM QUIRKS THIS HAS TO ABSORB (same measurement)
-------------------------------------------------------------
1. `load_injuries(seasons=True)` returns `season` as Float64, while
   `load_injuries()` returns Int32 — with zero nulls either way, so it is a
   concat artifact upstream, not missing data. Left alone it would produce
   `season=2009.0` partition directories. Every frame is cast to Int64 before
   writing so the partition layout stays uniform.

2. `load_depth_charts(seasons=True)` raises
   `TypeError: '<' not supported between instances of 'int' and 'NoneType'`
   inside nflreadpy. Cause is quirk 3. So depth_charts is pulled one season at
   a time, with failures isolated and reported.

3. depth_charts from 2025 onward has NO `season` column at all (2009-2024 do,
   as Int32). Without help, snapshot.write_snapshot()'s missing-column fallback
   would file every one of those rows under the CAPTURE year, collapsing all
   the modern seasons into one partition. So when the column is absent, the
   requested season is injected explicitly.

Three of the seven Tier B tables — ff_rankings, players, contracts — have no
`seasons` parameter at all, so there is nothing to backfill: they only ever
describe now. They fail per-table here and are skipped, which is correct and
is why failures are isolated rather than fatal.

Costs zero Odds API credits. nflverse is free.

    python scripts/nfl_backfill.py            # the backfillable Tier B tables
    python scripts/nfl_backfill.py --table injuries
    python scripts/nfl_backfill.py --dry-run  # measure, write nothing
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import polars as pl  # noqa: E402

import nflreadpy as nfl  # noqa: E402

from pipeline.nfl import capture, nflverse, snapshot  # noqa: E402

# Earliest season each per-season table can be asked for, MEASURED against
# nflreadpy 0.1.5 on 2026-08-21 rather than assumed.
#
# This used to be one global 2002, justified by a comment listing the floors of
# snap_counts (2013), injuries (2009) and rosters_weekly (2002) — none of which
# take this code path at all, because they load their whole history in a single
# seasons=True call. The only table that walks season by season is
# depth_charts, and its floor is 2001. So the constant was set one year too
# high for the one table it governed, and documented in terms of three tables
# it did not, which is why nobody noticed 2001 was missing: 36,736 rows that
# upstream serves and we never asked for.
#
# The lesson is the shape, not the year: a per-table limit expressed as one
# global number is only right by coincidence.
SEASON_FLOORS = {"depth_charts": 2001}

# For any per-season table without a measured floor. Deliberately late enough
# to be safe; a table that starts earlier belongs in SEASON_FLOORS with its
# measured year, not here.
DEFAULT_EARLIEST_SEASON = 2002

# Pulled season-by-season because seasons=True raises upstream (quirk 2).
PER_SEASON_TABLES = {"depth_charts"}


def earliest_season(table: str) -> int:
    """First season to ask ``table`` for."""
    return SEASON_FLOORS.get(table, DEFAULT_EARLIEST_SEASON)

# The baseline gets its own root, sibling to the live store — see the module
# docstring for the measured schema incompatibility that forces this.
BACKFILL_ROOT = snapshot.RAW_ROOT.parent / "backfill"


def _normalize_season(df: pl.DataFrame, season: int | None) -> pl.DataFrame:
    """Give ``df`` an Int64 ``season`` column so partitions stay uniform.

    Absent column -> inject ``season`` when we know which one we asked for
    (quirk 3). Float or other numeric dtype -> cast (quirk 1). The store's own
    fallback handles a genuinely season-less table; this only overrides it
    where we have better information than the capture year.
    """
    if "season" not in df.columns:
        if season is None:
            return df  # let snapshot.write_snapshot() use the capture year
        return df.with_columns(pl.lit(season, dtype=pl.Int64).alias("season"))
    return df.with_columns(pl.col("season").cast(pl.Int64, strict=False))


def _load_all_seasons(table: str) -> pl.DataFrame:
    """Full history in one call, for the tables where that works."""
    loader = nflverse.LOADERS[table]
    return _normalize_season(loader(seasons=True), None)


def _load_per_season(table: str, latest: int) -> pl.DataFrame:
    """Full history one season at a time, isolating per-season failures."""
    loader = nflverse.LOADERS[table]
    frames: list[pl.DataFrame] = []
    for season in range(earliest_season(table), latest + 1):
        try:
            df = loader(seasons=[season])
        except Exception as e:  # noqa: BLE001 — a missing season is expected
            print(f"    {season}: unavailable ({type(e).__name__})")
            continue
        if df is None or df.is_empty():
            continue
        frames.append(_normalize_season(df, season))
    if not frames:
        return pl.DataFrame()
    return pl.concat(frames, how="diagonal_relaxed")


def existing_snapshots(table: str) -> list[str]:
    """Snapshot dates already present in the BASELINE store for ``table``."""
    root = BACKFILL_ROOT / table
    if not root.exists():
        return []
    return sorted({
        part.name.split("=", 1)[1]
        for part in root.rglob("snapshot_date=*")
        if part.is_dir()
    })


def drop_superseded(table: str, keep: str) -> int:
    """Remove every baseline snapshot for ``table`` except ``keep``.

    Called only AFTER the replacement has been written, so a failed fetch
    leaves the existing baseline untouched rather than destroying it in
    anticipation of a run that never finished.
    """
    removed = 0
    for part in sorted((BACKFILL_ROOT / table).rglob("snapshot_date=*")):
        if not part.is_dir() or part.name == f"snapshot_date={keep}":
            continue
        shutil.rmtree(part)
        removed += 1
    return removed


def backfill_table(table: str, latest: int, dry_run: bool) -> dict:
    print(f"  {table}:")
    try:
        if table in PER_SEASON_TABLES:
            df = _load_per_season(table, latest)
        else:
            df = _load_all_seasons(table)
    except Exception as e:  # noqa: BLE001 — one dead source must not kill the run
        print(f"    FAILED: {type(e).__name__}: {e}")
        return {"rows": 0, "written": False, "seasons": 0}

    seasons = (
        sorted(s for s in df["season"].unique().to_list() if s is not None)
        if "season" in df.columns and not df.is_empty()
        else []
    )
    span = f"{seasons[0]}-{seasons[-1]} ({len(seasons)})" if seasons else "none"
    print(f"    {df.height:,} rows, {df.width} cols, seasons {span}")

    if dry_run:
        return {"rows": df.height, "written": False, "seasons": len(seasons)}

    stamp = datetime.now(timezone.utc)
    path = snapshot.write_snapshot(table, df, stamp)
    return {"rows": df.height, "written": path is not None,
            "seasons": len(seasons), "stamp": stamp.date().isoformat()}


def main() -> int:
    nflverse.use_shared_cache()   # disk cache: see its docstring
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--table", action="append", dest="tables",
                    help="backfill only this table (repeatable)")
    ap.add_argument("--dry-run", action="store_true",
                    help="measure and report without writing")
    ap.add_argument("--replace", action="store_true",
                    help="re-run a table that already has a baseline, "
                         "discarding the superseded snapshot once the new one "
                         "is written")
    args = ap.parse_args()

    targets = args.tables or capture.tier_b_tables()

    # A ONE-TIME baseline that silently doubles on a second run is a trap, and
    # it sprang on 2026-08-21: re-running depth_charts to pick up season 2001
    # appended a whole second copy beside the first, taking the table from
    # 1,386,664 rows to 2,810,064. Nothing failed and nothing said anything.
    # That is the same shape as the injury count that summed every capture.
    if not args.dry_run and not args.replace:
        already = {t: existing_snapshots(t) for t in targets}
        blocked = {t: d for t, d in already.items() if d}
        if blocked:
            print("[nfl-backfill] REFUSING: these tables already have a baseline")
            for table, dates in sorted(blocked.items()):
                print(f"    {table}: {', '.join(dates)}")
            print("\n  This script writes an append-only store, so running it "
                  "again\n  adds a SECOND full copy rather than replacing the "
                  "first — which\n  double-counts for any reader that does not "
                  "dedupe by snapshot.\n\n  Pass --replace to write a fresh "
                  "baseline and drop the old one,\n  or --dry-run to see what "
                  "would be fetched.")
            return 1
    latest = nfl.utils_date.get_current_season()

    # Redirect the store to the baseline root for the duration of this run.
    # Same mechanism the tests use; snapshot.py needs no knowledge of backfill.
    snapshot.RAW_ROOT = BACKFILL_ROOT

    # The floor is per table, so a single range in the header would be a
    # comfortable lie — it is what hid the missing depth_charts 2001.
    floor = min(earliest_season(t) for t in targets)
    print(f"[nfl-backfill] one-time baseline, seasons {floor}-{latest}"
          f"{' (DRY RUN)' if args.dry_run else ''}")
    for table in sorted(t for t in targets if t in SEASON_FLOORS):
        print(f"               {table} floor {earliest_season(table)} (measured)")
    print(f"               writing to {BACKFILL_ROOT}")
    report = {t: backfill_table(t, latest, args.dry_run) for t in targets}

    if args.replace and not args.dry_run:
        for table, result in sorted(report.items()):
            if result.get("written") and result.get("stamp"):
                dropped = drop_superseded(table, result["stamp"])
                if dropped:
                    print(f"  replaced {table}: dropped {dropped} superseded "
                          f"partition(s)")

    print("\n[nfl-backfill] summary")
    for table in sorted(report):
        r = report[table]
        mark = "ok  " if r["written"] else ("dry " if args.dry_run else "EMPTY")
        print(f"  {mark} {table:<16} {r['rows']:>9,} rows   "
              f"{r['seasons']:>2} seasons   latest={snapshot.latest_snapshot_date(table) or 'never'}")

    if args.dry_run:
        return 0
    return 0 if any(r["written"] for r in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
