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

from pipeline.nfl import capture, nflverse, tiers  # noqa: E402


def main() -> int:
    nflverse.use_shared_cache()   # disk cache: see its docstring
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
