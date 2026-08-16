"""Today's per-sport Odds API call counts, persisted across processes.

picks-morning, digest-noon, and close-capture are three separate processes on
the same day. An in-memory counter would let each spend the full daily
allowance, which is exactly the over-spend this exists to prevent — so the
counts go to disk.

Every failure path degrades to "unenforced" rather than raising. This runs
inside the daily pick loop, and a budget bookkeeping problem must never be
able to stop the pipeline from producing picks.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parent.parent / "data" / "odds_budget.json"


def _load() -> dict:
    """Parse the state file, or return an empty dict on any failure."""
    try:
        payload = json.loads(STATE_PATH.read_text())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def calls_today(sport: str, today: date) -> int:
    """Calls ``sport`` has already made today, or 0.

    A state file stamped with any other date reads as 0 — that IS the daily
    reset, so no separate rollover job is needed.
    """
    payload = _load()
    if payload.get("date") != today.isoformat():
        return 0
    calls = payload.get("calls")
    if not isinstance(calls, dict):
        return 0
    try:
        return int(calls.get(str(sport or "").strip().lower(), 0))
    except (TypeError, ValueError):
        return 0


def record_call(sport: str, today: date) -> None:
    """Increment ``sport``'s count for today, rolling the day over if needed.

    Never raises. An unwritable data directory means the budget goes
    unenforced, which is strictly better than a crashed daily run.
    """
    key = str(sport or "").strip().lower()
    payload = _load()
    if payload.get("date") != today.isoformat():
        payload = {"date": today.isoformat(), "calls": {}}
    calls = payload.setdefault("calls", {})
    if not isinstance(calls, dict):
        calls = {}
        payload["calls"] = calls
    try:
        calls[key] = int(calls.get(key, 0)) + 1
    except (TypeError, ValueError):
        calls[key] = 1
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(payload))
    except Exception:
        pass
