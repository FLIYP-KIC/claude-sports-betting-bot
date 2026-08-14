"""Backfill historical as-of-date bullpen quality (Phase B, plan §B1).

Populates `bullpen_stats` with one snapshot per as-of date per season so the
walk-forward fit has bullpen history to work with.

    .venv/bin/python scripts/backfill_bullpen.py --seasons 2023 2024 2025
    .venv/bin/python scripts/backfill_bullpen.py --seasons 2026 --dry-run

WEEKLY SNAPSHOTS, NOT DAILY
---------------------------
A game on date D wants bullpen state as of D-1. Snapshotting every date would
be ~180 requests per season; weekly is ~26, and a game then reads a snapshot at
most 6 days stale. Season-to-date bullpen FIP over 100+ innings moves very
little in six days, so this trades a negligible amount of precision for a 7x
reduction in load on a source that has already rate-limited us once. Use
--step-days 1 if that trade ever looks wrong.

RATE LIMITING IS THE MAIN CONSTRAINT
------------------------------------
Baseball Reference throttles hard and pybaseball does not surface it: a 429
arrives as ``IndexError: list index out of range`` from parsing an error page
as a stats table (confirmed by curling the URL directly). Defences here:

  * a deliberate delay between requests, defaulting to well under BR's limit;
  * resumability — dates already stored are skipped, so an interrupted or
    banned run continues instead of restarting;
  * a HARD STOP on the first suspected rate-limit rather than hammering on and
    earning a longer ban.

Safe to re-run. Never deletes; upserts on (as_of_date, team).
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.bullpen import LAST_DROP_STATS, fetch_bullpen_stats  # noqa: E402
from tracker.database import get_bullpen_stats, init_db, upsert_bullpen_stats  # noqa: E402

# BR's documented ceiling is ~20 requests/minute. 6s (10/min) is half that —
# this job is not latency-sensitive and a ban costs far more than the wait.
DEFAULT_DELAY_SECONDS = 6.0
DEFAULT_STEP_DAYS = 7

# Regular season runs roughly late March to early October. Starting at March 1
# keeps the window start before any opening day; the first snapshots simply
# return few or no qualifying teams and are skipped by the innings floor.
SEASON_WINDOW_START = "{season}-03-01"
SEASON_FIRST_SNAPSHOT = (4, 15)   # mid-April: enough innings to clear the floor
SEASON_LAST_SNAPSHOT = (10, 1)


def snapshot_dates(season: int, step_days: int) -> list[date]:
    """As-of dates to capture for a season, oldest first."""
    start = date(season, *SEASON_FIRST_SNAPSHOT)
    end = date(season, *SEASON_LAST_SNAPSHOT)
    today = date.today()
    if end > today:
        end = today - timedelta(days=1)      # never ask for the future
    out: list[date] = []
    cursor = start
    while cursor <= end:
        out.append(cursor)
        cursor += timedelta(days=step_days)
    return out


def backfill_season(
    season: int,
    step_days: int = DEFAULT_STEP_DAYS,
    delay: float = DEFAULT_DELAY_SECONDS,
    dry_run: bool = False,
) -> dict:
    """Capture one season. Returns counters; stops early on rate limiting."""
    window_start = SEASON_WINDOW_START.format(season=season)
    dates = snapshot_dates(season, step_days)
    stats = {"season": season, "planned": len(dates), "fetched": 0,
             "skipped_existing": 0, "empty": 0, "rate_limited": False}

    print(f"\n[{season}] {len(dates)} snapshot dates "
          f"(every {step_days}d, {delay}s apart, ~{len(dates)*delay/60:.1f} min)")

    for i, as_of in enumerate(dates, 1):
        as_of_str = as_of.isoformat()

        if get_bullpen_stats(as_of_str):
            stats["skipped_existing"] += 1
            continue                                  # resumable

        if dry_run:
            print(f"  [{i}/{len(dates)}] would fetch {window_start}..{as_of_str}")
            continue

        teams = fetch_bullpen_stats(window_start, as_of_str)
        if not teams:
            # fetch_bullpen_stats already printed the reason. An empty result
            # this deep into a season is far more likely throttling than a
            # genuinely empty slate, so stop rather than risk a longer ban.
            stats["empty"] += 1
            if as_of.month >= 5:
                stats["rate_limited"] = True
                print(f"  [{i}/{len(dates)}] {as_of_str}: empty mid-season — "
                      f"stopping. Re-run later; completed dates are kept.")
                break
            print(f"  [{i}/{len(dates)}] {as_of_str}: no qualifying teams (early season)")
        else:
            written = upsert_bullpen_stats(as_of_str, season, window_start, teams)
            stats["fetched"] += 1
            dropped = LAST_DROP_STATS.get("multi_team_rows", 0)
            unmapped = LAST_DROP_STATS.get("unmapped_names") or set()
            note = f" (+{dropped} traded dropped)" if dropped else ""
            note += f" [UNMAPPED: {sorted(unmapped)}]" if unmapped else ""
            print(f"  [{i}/{len(dates)}] {as_of_str}: {written} teams{note}")

        time.sleep(delay)                              # throttle

    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", type=int, nargs="+", required=True)
    parser.add_argument("--step-days", type=int, default=DEFAULT_STEP_DAYS)
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    init_db()
    print("=" * 62)
    print("  Bullpen backfill")
    print("=" * 62)

    totals = {"fetched": 0, "skipped_existing": 0, "rate_limited": False}
    for season in args.seasons:
        s = backfill_season(season, args.step_days, args.delay, args.dry_run)
        totals["fetched"] += s["fetched"]
        totals["skipped_existing"] += s["skipped_existing"]
        if s["rate_limited"]:
            totals["rate_limited"] = True
            print("\n[STOP] rate limited — remaining seasons not attempted.")
            break

    print("\n" + "=" * 62)
    print(f"  captured {totals['fetched']} new, "
          f"skipped {totals['skipped_existing']} already stored")
    if totals["rate_limited"]:
        print("  INCOMPLETE — re-run later to resume where it stopped.")
    print("=" * 62)
    return 1 if totals["rate_limited"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
