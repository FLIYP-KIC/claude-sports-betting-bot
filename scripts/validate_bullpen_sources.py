"""Compare boxscore-derived bullpen FIP against the Baseball Reference path (H4).

    .venv/bin/python scripts/validate_bullpen_sources.py

This is a FALSIFIABLE PREDICTION, not a smoke test. The boxscore harvest exists
because BR drops traded relievers as unsplittable "Minnesota,New York" rows —
18.6% of 2025 relief innings, biased toward deadline moves. If that diagnosis is
right:

  * PRE-deadline (before ~Jul 31) the two sources should AGREE closely — few
    players have been traded yet, so BR loses almost nothing.
  * POST-deadline they should DIVERGE, with boxscores carrying innings BR
    dropped.

Outcomes and what each would mean:
  - agree pre / diverge post  -> diagnosis confirmed, harvest was necessary
  - agree everywhere          -> BR's loss does not actually move team FIP;
                                 this whole phase was unnecessary
  - disagree pre-deadline     -> one of the two implementations has a bug, and
                                 the fit must not run until it is found

Read-only. Compares only dates where BR snapshots already exist.
"""
from __future__ import annotations

import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.bullpen_history import all_bullpen_fip_as_of  # noqa: E402
from tracker.database import get_connection  # noqa: E402

DEADLINE_MONTH_DAY = (7, 31)     # MLB trade deadline, close enough across years
AGREEMENT_TOLERANCE = 0.15       # runs of FIP; beyond this is a real difference


def _br_snapshot_dates() -> list[tuple[str, int]]:
    with get_connection() as conn:
        return [
            (r["as_of_date"], r["season"])
            for r in conn.execute(
                "SELECT DISTINCT as_of_date, season FROM bullpen_stats "
                "ORDER BY as_of_date"
            )
        ]


def _br_stats(as_of_date: str) -> dict[str, float]:
    with get_connection() as conn:
        return {
            r["team"]: r["bullpen_fip"]
            for r in conn.execute(
                "SELECT team, bullpen_fip FROM bullpen_stats WHERE as_of_date = ?",
                (as_of_date,),
            )
        }


def _is_post_deadline(as_of_date: str) -> bool:
    month, day = int(as_of_date[5:7]), int(as_of_date[8:10])
    return (month, day) > DEADLINE_MONTH_DAY


def _box_stats_br_method(as_of_date: str, min_ip: float = 50.0) -> dict[str, float]:
    """Boxscore data aggregated the way Baseball Reference does it.

    Needed for a LIKE-FOR-LIKE comparison. The two sources differ in three
    ways, and only one of them is the bias under test:

      1. traded players — BR drops them entirely (THE HYPOTHESIS);
      2. swingmen — BR's `GS == 0` filter excludes any pitcher who started a
         game that season, so his relief innings never count as bullpen. The
         harvest classifies each APPEARANCE by role, which is more correct;
      3. position players — BR counts a mopping-up infielder as a reliever
         (he has no starts); the harvest excludes him.

    Comparing the production method against BR conflates all three: measured
    0.166 runs mean difference, versus 0.076 once (2) is neutralised. This
    function reproduces (2) so the comparison isolates the traded-player
    effect instead of blaming methodology on a bug.
    """
    season = int(as_of_date[:4])
    out: dict[str, float] = {}
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT team, SUM(innings) ip, SUM(walks) bb,
                      SUM(strikeouts) so, SUM(home_runs) hr
               FROM reliever_appearances
               WHERE is_starter = 0 AND season = ? AND game_date < ?
                 AND pitcher_id NOT IN (
                     SELECT DISTINCT pitcher_id FROM reliever_appearances
                     WHERE season = ? AND is_starter = 1 AND game_date < ?)
               GROUP BY team""",
            (season, as_of_date, season, as_of_date),
        ).fetchall()
    for r in rows:
        if r["ip"] and r["ip"] >= min_ip:
            out[r["team"]] = (13 * (r["hr"] or 0) + 3 * (r["bb"] or 0)
                              - 2 * (r["so"] or 0)) / r["ip"] + 3.15
    return out


def main() -> int:
    dates = _br_snapshot_dates()
    if not dates:
        print("No BR snapshots stored — nothing to compare against.")
        return 1

    pre_diffs: list[float] = []
    post_diffs: list[float] = []
    rows: list[tuple] = []

    for as_of, _season in dates:
        br = _br_stats(as_of)
        # Like-for-like: neutralise the swingman methodology difference so the
        # comparison measures the traded-player bias, which is the hypothesis.
        box = _box_stats_br_method(as_of)
        common = sorted(set(br) & set(box))
        if len(common) < 20:               # too thin to say anything
            continue
        diffs = [abs(br[t] - box[t]) for t in common]
        mean_diff = statistics.mean(diffs)
        (post_diffs if _is_post_deadline(as_of) else pre_diffs).extend(diffs)
        rows.append((as_of, len(common), mean_diff, max(diffs),
                     "POST" if _is_post_deadline(as_of) else "pre"))

    print("=" * 70)
    print("  Boxscore vs Baseball Reference — bullpen FIP")
    print("=" * 70)
    print(f"\n{'date':<12}{'teams':>6}{'mean |diff|':>13}{'max |diff|':>12}   window")
    for as_of, n, mean_d, max_d, window in rows:
        print(f"{as_of:<12}{n:>6}{mean_d:>13.3f}{max_d:>12.3f}   {window}")

    print("\n" + "-" * 70)
    if pre_diffs:
        print(f"  PRE-deadline : {len(pre_diffs):>5} team-dates, "
              f"mean |diff| = {statistics.mean(pre_diffs):.3f} runs")
    if post_diffs:
        print(f"  POST-deadline: {len(post_diffs):>5} team-dates, "
              f"mean |diff| = {statistics.mean(post_diffs):.3f} runs")

    print("\n  VERDICT")
    if not pre_diffs or not post_diffs:
        print("    Not enough data on both sides of the deadline to judge.")
        return 0

    pre_mean, post_mean = statistics.mean(pre_diffs), statistics.mean(post_diffs)
    pre_agrees = pre_mean <= AGREEMENT_TOLERANCE
    diverges = post_mean > pre_mean * 1.5

    if pre_agrees and diverges:
        print("    CONFIRMED — sources agree pre-deadline and diverge after it.")
        print("    The traded-player loss is real and the harvest was necessary.")
    elif pre_agrees and not diverges:
        print("    NOT CONFIRMED — the sources agree throughout, so BR's dropped")
        print("    rows do not materially move team FIP. The harvest may have")
        print("    been unnecessary; say so rather than assuming otherwise.")
    else:
        print("    BUG SUSPECTED — the sources disagree even PRE-deadline, where")
        print("    BR loses almost nothing. One implementation is wrong; do not")
        print("    run the fit until this is explained.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
