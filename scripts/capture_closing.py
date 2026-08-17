"""Capture phase='close' odds snapshots for pending picks (Phase 3, CLV leg 2).

Runs pre-start (launchd: com.amilli.close-capture, 18:45 ET daily; safe to run
repeatedly — the latest row before first pitch wins, and OddsClient.get_odds
already excludes started games, so late runs simply capture nothing for games
underway). For each pending bet, fetch its sport's current odds, compute the
side's consensus no-vig probability and best executable price, and store a
'close' snapshot. auto_grade.py then computes CLV from the pick/close pair.

Best-effort throughout: any per-bet failure prints and continues; never raises.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import SPORT_KEYS  # noqa: E402
from pipeline.odds import OddsClient  # noqa: E402
from tracker.database import get_gradable_bets, init_db, insert_odds_snapshot  # noqa: E402
from tracker.models import OddsSnapshot  # noqa: E402


def capture_closing_snapshots(odds_client: OddsClient | None = None) -> int:
    """Write 'close' snapshots for all pending picks whose markets are live."""
    client = odds_client or OddsClient()
    # Picks are dated by ET (run_daily.today_et()); this Mac's clock is MST.
    # Late-evening MST the ET calendar is already tomorrow, so cutting off at
    # the system date would hide tonight's picks from close-capture. ET date
    # is always >= system date here, so it is the safe as_of for both.
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo
    et_today = _dt.now(ZoneInfo("America/New_York")).date()
    bets = get_gradable_bets(as_of=et_today)
    if not bets:
        print("[close-capture] no pending bets — nothing to capture")
        return 0

    odds_cache: dict[str, dict[str, object]] = {}
    written = 0
    for bet in bets:
        try:
            sport = str(bet.get("sport", "")).lower()
            sport_key = SPORT_KEYS.get(sport)
            if not sport_key:
                continue
            if sport not in odds_cache:
                # phase="close" draws on the reservation held for this leg
                # (config.ODDS_CLOSE_RESERVE). Fetching as "picks" would
                # compete with the 07:00 run, which has already spent it —
                # this script then saw no games and stored nothing, silently
                # costing the CLV on every pick that day.
                games = client.get_odds(sport_key, phase="close")
                odds_cache[sport] = {
                    f"{g.home_team} vs {g.away_team}": g for g in games
                }
            game = odds_cache[sport].get(str(bet.get("event", "")))
            if game is None:  # started, postponed, or market pulled
                continue
            anchor_home = game.consensus_home_prob
            selection = str(bet.get("selection", ""))
            is_home = selection.startswith(game.home_team)
            consensus = None
            if anchor_home is not None:
                consensus = anchor_home if is_home else 1.0 - anchor_home
            best = game.best_home if is_home else game.best_away
            if best is None:
                continue
            book, odds = best
            insert_odds_snapshot(OddsSnapshot(
                sport=sport,
                event=str(bet.get("event", "")),
                market=str(bet.get("bet_type", "moneyline")),
                selection=selection,
                sportsbook=book,
                american_odds=int(odds),
                consensus_prob=consensus,
                commence_time=str(game.commence_time),
                fetched_at=datetime.now(timezone.utc).isoformat(),
                phase="close",
            ))
            written += 1
        except Exception as e:
            print(f"[close-capture] WARN {bet.get('event')}: {e}")
    print(f"[close-capture] {written} close snapshots stored for {len(bets)} pending bets")
    return written


if __name__ == "__main__":
    init_db()
    capture_closing_snapshots()
