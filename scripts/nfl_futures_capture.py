"""Capture the NFL futures board — the market's view of team strength.

Daily through the preseason, weekly once the season is under way. The board
moves most before Week 1, which is exactly when it matters as a prior.

WHY IT CANNOT WAIT: there is no historical archive of preseason boards. The
2026 board is live now and gone at Week 1, so a day not captured is market
history that cannot be reconstructed at any price — the same argument that
forced the nflverse Tier B capture.

WHAT IT IS NOT FOR: validating a backtest. A market prior is Tier B, so it can
never enter a pre-2026 fold. P2b's backtestable prior comes from Tier A alone.

Costs 1 Odds API credit per capture, capped at config.ODDS_FUTURES_DAILY_CALLS
and enforced inside OddsClient — not here, because a guard a caller can skip is
not a guard.

    python scripts/nfl_futures_capture.py
    python scripts/nfl_futures_capture.py --force    # ignore the cadence rule
    python scripts/nfl_futures_capture.py --dry-run  # report, spend nothing
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import NFL_SEASON_OPENER  # noqa: E402
from pipeline.nfl import market, snapshot  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--force", action="store_true",
                    help="capture even if the cadence says not today")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would happen, spend no credits")
    args = ap.parse_args()

    # UTC, not local. snapshot_date is derived from snapshot_ts in UTC, so
    # comparing it against a LOCAL today is the bug that already bit the
    # as_of partition prune in P1a-3: on this Mac (MST, UTC-7) an evening
    # capture stamps tomorrow's UTC date, `last < today` reads False, and the
    # NEXT day's capture is silently skipped — halving the preseason cadence.
    today = datetime.now(timezone.utc).date()
    opener = date.fromisoformat(NFL_SEASON_OPENER)
    last = snapshot.latest_snapshot_date(market.TABLE)
    due = args.force or market.should_capture_today(today, opener, last)

    phase = "preseason (daily)" if today < opener else "in-season (weekly)"
    print(f"[nfl-futures] {today} · {phase} · last capture: {last or 'never'}")

    if not due:
        print("  not due today — nothing spent")
        return 0
    if args.dry_run:
        print("  DUE — would capture (dry run, no credit spent)")
        return 0

    stamp = datetime.now(timezone.utc)
    result = market.capture(now=stamp)
    if not result["written"]:
        # Distinguish a budget block from an outage: both return no rows, and
        # reporting them identically is how a broken job goes unnoticed.
        print(f"  NOT CAPTURED: {result.get('reason', 'unknown')}")
        return 1

    print(f"  ok  {result['rows']} quotes · {result['books']} books · "
          f"{result['teams']} teams")
    strength = market.implied_strength(
        snapshot.read_snapshots(market.TABLE, as_of=stamp).collect()
        .filter(__import__("polars").col("snapshot_ts") == stamp)
    )
    for row in strength.head(5).iter_rows(named=True):
        print(f"      {row['team']:<4} {row['market_prob']:6.2%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
