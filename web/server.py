"""
FLIYP Dashboard — local dev server.

Serves the React frontend as static files and exposes a single
/api/data endpoint that pulls live data from Supabase.

Run with:
  source .venv/bin/activate
  uvicorn web.server:app --port 8080 --reload
"""
from __future__ import annotations
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import os
from datetime import date
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="FLIYP", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

WEB_DIR = Path(__file__).parent


# ── API ───────────────────────────────────────────────────────────────────────

@app.get("/api/data")
def api_data() -> JSONResponse:
    try:
        from tracker.supabase_db import get_performance_summary, get_all_bets, _client
        from config import STARTING_BANKROLL

        perf = get_performance_summary()
        bets = get_all_bets(300)

        # Equity curve — cumulative P&L per unique calendar day
        graded = sorted(
            [b for b in bets if b.get("status") in ("won", "lost", "push") and b.get("placed_at")],
            key=lambda b: b["placed_at"],
        )
        running = 0.0
        equity: list[dict] = []
        seen: set[str] = set()
        for b in graded:
            day = str(b["placed_at"])[:10]
            running += float(b.get("profit_loss") or 0)
            label = f"{int(day[5:7])}/{int(day[8:10])}"
            if label not in seen:
                equity.append({"v": round(running, 2), "label": label})
                seen.add(label)

        # Sport breakdown
        sport_stats: dict[str, dict] = {}
        for b in bets:
            sp = (b.get("sport") or "?").upper()
            if sp not in sport_stats:
                sport_stats[sp] = {"sport": sp, "n": 0, "pl": 0.0, "wagered": 0.0}
            sport_stats[sp]["n"] += 1
            sport_stats[sp]["pl"] += float(b.get("profit_loss") or 0)
            sport_stats[sp]["wagered"] += float(b.get("amount_wagered") or 0)
        breakdown = []
        for sp, s in sorted(sport_stats.items(), key=lambda x: x[1]["n"], reverse=True):
            roi = round(s["pl"] / s["wagered"] * 100, 1) if s["wagered"] else 0.0
            breakdown.append({
                "sport": sp, "n": s["n"],
                "roi": roi, "units": round(s["pl"], 1),
                "tone": "pos" if roi >= 0 else "neg",
            })

        # Tonight's picks — from picks table for today
        raw_picks: list[dict] = []
        try:
            today = str(date.today())
            resp = _client().table("picks").select("*") \
                .gte("game_date", today).lte("game_date", today) \
                .order("created_at", desc=True).limit(10).execute()
            raw_picks = resp.data or []
        except Exception:
            pass

        picks = []
        for p in raw_picks:
            odds = int(p.get("american_odds") or 0)
            ev = float(p.get("ev") or 0) * 100
            conf = float(p.get("model_win_prob") or 0) * 100
            stake = float(p.get("recommended_unit_pct") or 0) * 100
            picks.append({
                "sport": (p.get("sport") or "?").upper(),
                "line": p.get("selection") or "",
                "match": p.get("event") or "",
                "time": str(p.get("game_date") or "")[:10],
                "confidence": round(conf, 1),
                "edge": round(ev, 1),
                "odds": f"+{odds}" if odds > 0 else str(odds),
                "stake": round(stake, 1),
                "bigEdge": ev >= 8.0,
            })

        # Bet log
        bet_log = []
        for b in bets[:100]:
            placed = str(b.get("placed_at") or "")
            day = placed[:10] if len(placed) >= 10 else ""
            date_label = f"{int(day[5:7])}/{int(day[8:10])}" if len(day) >= 10 else "?"
            odds_raw = b.get("american_odds")
            bet_log.append({
                "date": date_label,
                "time": placed[11:16] if len(placed) >= 16 else "",
                "sport": (b.get("sport") or "?").upper(),
                "line": b.get("selection") or "",
                "match": b.get("event") or "",
                "odds": f"+{odds_raw}" if isinstance(odds_raw, (int, float)) and odds_raw > 0 else str(odds_raw or ""),
                "stake": round(float(b.get("amount_wagered") or 0), 2),
                "status": b.get("status") or "pending",
                "pl": round(float(b.get("profit_loss") or 0), 2) if b.get("profit_loss") is not None else None,
            })

        # Historical — last 20 graded, newest first
        historical = []
        for b in reversed(graded[-20:]):
            day = str(b.get("placed_at") or "")[:10]
            odds_raw = b.get("american_odds")
            closing = b.get("closing_odds")
            historical.append({
                "date": day,
                "sport": (b.get("sport") or "?").upper(),
                "match": f"{b.get('event', '')} · {b.get('selection', '')}",
                "open": f"+{odds_raw}" if isinstance(odds_raw, (int, float)) and odds_raw > 0 else str(odds_raw or ""),
                "close": f"+{closing}" if isinstance(closing, (int, float)) and closing > 0 else (str(closing) if closing else "—"),
                "result": b.get("actual_result") or "—",
                "conf": 0,
                "hit": (b.get("status") == "won") if b.get("status") in ("won", "lost") else None,
            })

        # KPI summary
        total_pl = float(perf.get("total_pl") or 0)
        total_bets = int(perf.get("total_bets") or 0)
        current_bankroll = STARTING_BANKROLL + total_pl

        # Count open bets
        open_bets = sum(1 for b in bets if b.get("status") in ("pending", "in-play", "in_play"))

        # Recent P&L windows
        today_bets = [b for b in bets if str(b.get("placed_at") or "")[:10] == str(date.today())]
        today_pl = sum(float(b.get("profit_loss") or 0) for b in today_bets if b.get("status") in ("won", "lost", "push"))

        # Model features (factors Claude weighs)
        features = [
            {"name": "vig_adjusted_prob", "group": "market",   "weight": 0.32, "delta": 0.0},
            {"name": "ev_threshold",      "group": "model",    "weight": 0.24, "delta": 0.0},
            {"name": "kelly_fraction",    "group": "sizing",   "weight": 0.18, "delta": 0.0},
            {"name": "injury_news",       "group": "context",  "weight": 0.12, "delta": 0.0},
            {"name": "b2b_rest_diff",     "group": "schedule", "weight": 0.08, "delta": 0.0},
            {"name": "line_movement",     "group": "market",   "weight": 0.06, "delta": 0.0},
        ]

        training_runs = [
            {
                "version": "claude-opus-4-7",
                "date": str(date.today()) + " (live)",
                "acc": round(float(perf.get("win_rate") or 0), 1),
                "roi": round(float(perf.get("roi_pct") or 0), 1),
                "ll": 0.0,
                "n": total_bets,
                "latest": True,
            }
        ]

        return JSONResponse({
            "EQUITY_DATA": equity,
            "TONIGHT_PICKS": picks,
            "BET_LOG": bet_log,
            "SPORT_BREAKDOWN": breakdown,
            "FEATURES": features,
            "TRAINING_RUNS": training_runs,
            "HISTORICAL": historical,
            "KPI": {
                "roi": round(float(perf.get("roi_pct") or 0), 1),
                "net_pl": round(total_pl, 2),
                "win_rate": round(float(perf.get("win_rate") or 0), 1),
                "total_bets": total_bets,
                "bankroll": round(current_bankroll, 2),
                "starting_bankroll": STARTING_BANKROLL,
                "open_bets": open_bets,
                "today_pl": round(today_pl, 2),
            },
        })

    except Exception as exc:
        # Return empty data so the dashboard falls back to mock data
        return JSONResponse({"error": str(exc)}, status_code=500)


# ── Dashboard root + static files ─────────────────────────────────────────────

@app.get("/", include_in_schema=False)
def dashboard_root():
    # Redirect so the browser's base URL becomes /ui_kits/dashboard/,
    # making relative script paths (data.js, App.jsx, etc.) resolve correctly.
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/ui_kits/dashboard/")


# Must come AFTER explicit routes so /api/* is not shadowed.
# html=True makes StaticFiles serve index.html for directory paths.
app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="static")
