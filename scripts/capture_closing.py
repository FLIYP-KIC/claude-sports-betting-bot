"""Capture the market's closing prices (Phase 3, CLV leg 2).

TWO jobs, deliberately:

  1. phase='close' odds_snapshots for every PENDING BET, which auto_grade.py
     turns into that bet's CLV. The money path.
  2. the closing anchor for every GAME THE ENGINE PRICED that day, written
     onto its model_evaluations row beside the morning anchor and p_final.
     The measurement path.

(2) exists because this script used to return early whenever there were no
pending bets — so across the 2026-08-13 -> 09-07 MLB drought it stored
nothing at all, 25 days in which the market went unobserved even though
observing it was free. And when it did run it paid for the whole slate
(~15 games, 2 credits) and kept only the one or two games we bet, a sample
selected on the very quantity we want to measure.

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
from tracker import database  # noqa: E402
from tracker.database import (  # noqa: E402
    get_gradable_bets,
    init_db,
    insert_odds_snapshot,
)
from tracker.models import OddsSnapshot  # noqa: E402


def _today_et():
    """ET calendar date — the clock the whole pipeline dates its slate by.

    Picks are dated by run_daily.today_et(); this Mac's clock is MST. Late
    evening MST the ET date is already tomorrow, so cutting off at the system
    date would hide tonight's picks from close-capture. Seam so tests can pin it.
    """
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo

    return _dt.now(ZoneInfo("America/New_York")).date()


def capture_closing_snapshots(odds_client: OddsClient | None = None) -> int:
    """Write 'close' snapshots for all pending picks whose markets are live."""
    client = odds_client or OddsClient()
    # Picks are dated by ET (run_daily.today_et()); this Mac's clock is MST.
    # Late-evening MST the ET calendar is already tomorrow, so cutting off at
    # the system date would hide tonight's picks from close-capture. ET date
    # is always >= system date here, so it is the safe as_of for both.
    et_today = _today_et()
    bets = get_gradable_bets(as_of=et_today)
    evaluations = database.get_evaluations_without_close(et_today.isoformat())
    if not bets and not evaluations:
        # Nothing to attach a close to. Only here is skipping right: it costs
        # a credit to look, and there is nothing to look on behalf of.
        print("[close-capture] no pending bets and no priced games — nothing to capture")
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
    # ── The slate leg. Runs even with zero pending bets, which is the whole
    # point: a day we place no bet still teaches us where the market closed
    # against the price our model published that morning.
    closed = 0
    if evaluations:
        try:
            sport_key = SPORT_KEYS.get("mlb")
            if "mlb" not in odds_cache and sport_key:
                games = client.get_odds(sport_key, phase="close")
                odds_cache["mlb"] = {
                    f"{g.home_team} vs {g.away_team}": g for g in games
                }
            slate = odds_cache.get("mlb") or {}
            for row in evaluations:
                game = slate.get(row["event"])
                if game is None:
                    continue  # started, postponed, or market pulled — stays NULL
                anchor = game.consensus_home_prob
                if anchor is None:
                    continue
                database.set_evaluation_closing_anchor(
                    row["event"], row["game_date"], float(anchor)
                )
                closed += 1
        except Exception as e:
            # Instrumentation must never take down the bet-CLV leg above it.
            print(f"[close-capture] WARN slate capture failed: {e}")

    print(
        f"[close-capture] {written} close snapshots stored for {len(bets)} "
        f"pending bets; {closed}/{len(evaluations)} priced games closed"
    )
    return written


if __name__ == "__main__":
    init_db()
    capture_closing_snapshots()
