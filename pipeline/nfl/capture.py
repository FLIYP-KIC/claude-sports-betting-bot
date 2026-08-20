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
        try:
            path = snapshot.write_snapshot(table, df, stamp)
        except Exception as e:  # noqa: BLE001 — see below
            # load_table already isolates loader failures, but the WRITE was
            # unguarded, so one full disk aborted the whole run and the five
            # tables after it lost the day entirely — while format_report(),
            # which exists to report exactly that, never got to run. Isolating
            # here is what makes this module's "a dead source costs one table,
            # not the day" promise actually true.
            print(f"  [nfl] {table}: write failed ({type(e).__name__}: {e})")
            report[table] = {"rows": df.height, "written": False, "error": str(e)}
            continue
        report[table] = {"rows": df.height, "written": path is not None}
    return report


def format_report(report: dict[str, dict], stamp: datetime) -> str:
    """Human-readable summary, for the log and any digest."""
    lines = [f"[nfl-capture] {stamp.isoformat(timespec='seconds')}"]
    for table in sorted(report):
        r = report[table]
        last = snapshot.latest_snapshot_date(table)
        mark = "ok  " if r["written"] else ("FAILED" if r.get("error") else "EMPTY")
        lines.append(
            f"  {mark} {table:<16} {r['rows']:>7,} rows   latest={last or 'never'}"
        )
    failed = [t for t, r in report.items() if r.get("error")]
    if failed:
        lines.append(
            f"  ERROR: {len(failed)} table(s) FAILED TO WRITE: {', '.join(sorted(failed))}. "
            "Not an out-of-season empty — that day's data for them is lost."
        )
    empty = [t for t, r in report.items() if not r["written"] and not r.get("error")]
    if empty:
        lines.append(
            f"  NOTE: {len(empty)} table(s) returned nothing: {', '.join(sorted(empty))}. "
            "Normal out of season; investigate if it persists once games start."
        )
    return "\n".join(lines)
