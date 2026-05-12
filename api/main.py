"""
FastAPI webhook server — called by trigger.dev on schedule.

Endpoints:
  POST /run-picks    — 11pm ET nightly full pipeline
  POST /check-lines  — every 2 hours (12,2,4,6,8am ET) line monitor
  GET  /health       — Railway health check

Deploy to Railway: Procfile runs this with uvicorn.
All endpoints require Authorization: Bearer <API_SECRET> header.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import os
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import JSONResponse

app = FastAPI(title="Sports Betting Bot API", docs_url=None, redoc_url=None)

API_SECRET = os.getenv("API_SECRET", "")


def verify_token(authorization: str = Header(...)) -> None:
    """Simple bearer token auth — prevents unauthorized calls."""
    if not API_SECRET:
        return  # No secret configured — allow (dev mode)
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != API_SECRET:
        raise HTTPException(status_code=403, detail="Invalid token")


@app.get("/health")
def health():
    return {"status": "ok", "time": datetime.now(timezone.utc).isoformat()}


@app.post("/run-picks")
def run_picks(_: None = Depends(verify_token)):
    """
    Full nightly pipeline — generates picks for tomorrow.
    Called by trigger.dev at 11pm ET (4am UTC).
    """
    try:
        # Import here so Railway startup is fast
        import run_daily
        run_daily.main()

        # Send picks via Telegram
        from tracker.database import get_all_bets, get_performance_summary
        from notifications.sender import send_daily_picks
        from config import STARTING_BANKROLL

        perf = get_performance_summary()
        current_bankroll = STARTING_BANKROLL + (perf.get("total_pl") or 0)

        from datetime import date
        today_bets = [b for b in get_all_bets(50) if str(b.get("placed_at",""))[:10] == str(date.today())]
        if today_bets:
            picks_for_msg = [{
                "sport": b.get("sport"), "event": b.get("event"),
                "selection": b.get("selection"), "american_odds": b.get("american_odds"),
                "ev": b.get("ev", 0), "model_win_prob": b.get("model_win_prob", 0),
                "recommended_dollars": b.get("amount_wagered", 0),
                "sportsbook": b.get("sportsbook", ""), "reasoning": b.get("notes", ""),
            } for b in today_bets]
            send_daily_picks(picks_for_msg, current_bankroll)

        # Sync to Google Sheets
        try:
            from tracker.sheets_export import sync_to_sheets
            sync_to_sheets()
        except Exception:
            pass

        return {"status": "ok", "picks_generated": len(today_bets)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/check-lines")
def check_lines(_: None = Depends(verify_token)):
    """
    2-hour line movement check.
    Called at 12am, 2am, 4am, 6am, 8am ET.
    Only sends Telegram if something actionable found.
    """
    try:
        from monitor.line_monitor import run_line_check
        from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
        from notifications.sender import send_message

        result = run_line_check()
        msg = result.get("message")
        if msg and TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
            send_message(msg)
            return {"status": "alerted", "alert_count": len(result["alerts"]) + len(result["news"])}

        return {"status": "quiet", "message": "No significant changes found"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
