"""Supabase implementation of the tracker database interface.

Matches the public API of tracker/database.py exactly so run_daily.py
can swap between SQLite (local) and Supabase (cloud) via a single
conditional import.
"""
from __future__ import annotations
import os
from datetime import datetime
from supabase import create_client, Client
from tracker.models import Pick, Bet, BankrollSnapshot


def _client() -> Client:
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_KEY"]
    return create_client(url, key)


def get_client() -> Client:
    """Public alias for _client() — used by data pipeline scripts."""
    return _client()


def init_db() -> None:
    """No-op: schema is managed via Supabase migrations."""


def insert_pick(pick: Pick) -> int:
    response = _client().table("picks").insert({
        "created_at": pick.created_at.isoformat(),
        "sport": pick.sport,
        "event": pick.event,
        "bet_type": pick.bet_type,
        "selection": pick.selection,
        "american_odds": pick.american_odds,
        "model_win_prob": pick.model_win_prob,
        "ev": pick.ev,
        "recommended_unit_pct": pick.recommended_unit_pct,
        "recommended_dollars": pick.recommended_dollars,
        "sportsbook": pick.sportsbook,
        "game_date": pick.game_date.isoformat(),
        "notes": pick.notes,
    }).execute()
    return response.data[0]["id"]


def insert_bet(bet: Bet) -> int:
    response = _client().table("bets").insert({
        "pick_id": bet.pick_id,
        "placed_at": bet.placed_at.isoformat(),
        "amount_wagered": bet.amount_wagered,
        "american_odds": bet.american_odds,
        "status": bet.status,
        "profit_loss": bet.profit_loss,
        "graded_at": bet.graded_at.isoformat() if bet.graded_at else None,
        "actual_result": bet.actual_result,
        "closing_odds": bet.closing_odds,
        "clv_points": bet.clv_points,
        "closing_fetched": bet.closing_fetched,
    }).execute()
    return response.data[0]["id"]


def update_bet_result(bet_id: int, status: str, profit_loss: float, actual_result: str) -> None:
    _client().table("bets").update({
        "status": status,
        "profit_loss": profit_loss,
        "graded_at": datetime.now().isoformat(),
        "actual_result": actual_result,
    }).eq("id", bet_id).execute()


def _american_to_decimal(american: int | float) -> float:
    return american / 100 + 1 if american > 0 else 100 / abs(american) + 1


def calculate_clv_points(our_odds: int | float, closing_odds: int | float) -> float:
    """Positive means our placed/recommended line beat the closing line."""
    return round(_american_to_decimal(our_odds) - _american_to_decimal(closing_odds), 4)


def update_bet_clv(bet_id: int, closing_odds: int, our_odds: int | None = None) -> float:
    if our_odds is None:
        response = _client().table("bets").select("american_odds").eq("id", bet_id).single().execute()
        if not response.data:
            raise ValueError(f"Bet not found: {bet_id}")
        our_odds = int(response.data["american_odds"])
    clv = calculate_clv_points(our_odds, closing_odds)
    _client().table("bets").update({
        "closing_odds": closing_odds,
        "clv_points": clv,
        "closing_fetched": True,
    }).eq("id", bet_id).execute()
    return clv


def get_pending_bets() -> list[dict]:
    response = _client().table("bets").select(
        "*, picks(selection, sport, event)"
    ).eq("status", "pending").execute()
    rows = []
    for row in response.data:
        pick = row.pop("picks", None) or {}
        row["selection"] = pick.get("selection", "")
        row["sport"] = pick.get("sport", "")
        row["event"] = pick.get("event", "")
        rows.append(row)
    return rows


def get_all_bets(limit: int = 200) -> list[dict]:
    response = _client().table("bets").select(
        "*, picks(selection, sport, event, bet_type)"
    ).order("placed_at", desc=True).limit(limit).execute()
    rows = []
    for row in response.data:
        pick = row.pop("picks", None) or {}
        row["selection"] = pick.get("selection", "")
        row["sport"] = pick.get("sport", "")
        row["event"] = pick.get("event", "")
        row["bet_type"] = pick.get("bet_type", "")
        rows.append(row)
    return rows


_PERF_ZERO = {
    "total_bets": 0, "wins": 0, "losses": 0,
    "total_wagered": 0.0, "total_pl": 0.0,
    "roi_pct": 0.0, "win_rate": 0.0,
}


def get_performance_summary() -> dict:
    try:
        response = _client().rpc("get_performance_summary").execute()
        if not response.data:
            return dict(_PERF_ZERO)
        row = response.data[0]
        return {
            "total_bets": int(row["total_bets"] or 0),
            "wins": int(row["wins"] or 0),
            "losses": int(row["losses"] or 0),
            "total_wagered": float(row["total_wagered"] or 0),
            "total_pl": float(row["total_pl"] or 0),
            "roi_pct": float(row["roi_pct"] or 0),
            "win_rate": float(row["win_rate"] or 0),
        }
    except Exception as e:
        print(f"[supabase] get_performance_summary failed (RPC may not exist yet): {e}")
        return dict(_PERF_ZERO)


def upsert_snapshot(snap: BankrollSnapshot) -> None:
    _client().table("bankroll_snapshots").upsert({
        "snapshot_date": snap.snapshot_date.isoformat(),
        "balance": snap.balance,
        "total_wagered": snap.total_wagered,
        "total_profit_loss": snap.total_profit_loss,
        "win_count": snap.win_count,
        "loss_count": snap.loss_count,
        "roi_pct": snap.roi_pct,
        "avg_clv_20": snap.avg_clv_20,
    }, on_conflict="snapshot_date").execute()
