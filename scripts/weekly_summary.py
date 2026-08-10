"""Weekly CLV/ROI summary to Telegram (Phase 3, T3.3 leg 3).

Runs Mondays (launchd: com.amilli.weekly-summary, 10:30 ET) and reports the
plan's headline KPI — avg CLV of the last 30 picks > 0
(docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §3) — alongside
graded volume and ROI.

format_weekly_summary() and the CLV capture chain already existed and were
tested; this job is the missing delivery leg. Without it the numbers were being
computed and stored but never surfaced.

Best-effort throughout: on any failure the digest still goes to stdout (and so
into the launchd log) and the process exits 0, so a Telegram outage or a bad
database read never silently kills the launchd slot.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notifications.sender import format_weekly_summary, send_message  # noqa: E402
from tracker.database import get_all_bets, get_performance_summary, init_db  # noqa: E402

# format_weekly_summary() already caps the CLV window at the leading 30 rows;
# pulling 200 gives it plenty of history to find non-null clv_points in while
# staying bounded.
BETS_LOOKBACK = 200


def send_weekly_summary() -> bool:
    """Build and deliver the weekly summary. Returns True when Telegram took it."""
    try:
        init_db()
        perf = get_performance_summary()
        bets = get_all_bets(limit=BETS_LOOKBACK)
        summary = format_weekly_summary(perf, bets)
    except Exception as e:
        print(f"[weekly-summary] failed to build summary: {e}")
        return False

    try:
        delivered = send_message(summary)
    except Exception as e:  # send_message never raises, but belt-and-braces
        print(f"[weekly-summary] send failed: {e}")
        delivered = False

    if not delivered:
        # Keep the digest visible in the launchd log so a delivery outage is
        # not also a data outage (same contract as run_daily._emit_digest).
        print(f"\n{summary}\n")
    return delivered


if __name__ == "__main__":
    send_weekly_summary()
