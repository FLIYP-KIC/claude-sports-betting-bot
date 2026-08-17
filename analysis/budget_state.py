"""Today's per-(sport, phase) Odds API call counts, persisted across processes.

picks-morning, digest-noon, and close-capture are three separate processes on
the same day. An in-memory counter would let each spend the full daily
allowance, which is exactly the over-spend this exists to prevent — so the
counts go to disk.

Counts are keyed by sport AND phase, not by sport alone. The close leg holds a
reservation off the top (config.ODDS_CLOSE_RESERVE); a shared counter would let
the 07:00 picks run exhaust it, which is the regression that silently killed
CLV capture.

Every failure path degrades to "unenforced" rather than raising. This runs
inside the daily pick loop, and a budget bookkeeping problem must never be
able to stop the pipeline from producing picks. Where a failure is unavoidable
the state is left as it was, never half-written — see _write.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import date
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parent.parent / "data" / "odds_budget.json"


def _key(sport: str, phase: str) -> str:
    """Storage key for one (sport, phase) counter.

    Both halves are normalised identically here so that the only place the key
    is built is the only place it can drift. analysis/budget.phase_allowance
    normalises the phase the same way; if the two disagreed, a call could be
    granted under one key and counted under another — an unbounded allowance.
    """
    clean_sport = str(sport or "").strip().lower()
    clean_phase = str(phase or "").strip().lower()
    return f"{clean_sport}:{clean_phase}"


def _load() -> dict:
    """Parse the state file, or return an empty dict on any failure."""
    try:
        payload = json.loads(STATE_PATH.read_text())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _count(calls: dict, key: str) -> int:
    """One stored counter, clamped at 0.

    A negative value — hand-edited, or a partially written integer — would
    otherwise GRANT extra calls, loosening the guard in the one direction it
    must never move. Unparseable values read as 0 for the same reason.
    """
    try:
        return max(0, int(calls.get(key, 0)))
    except (TypeError, ValueError):
        return 0


def _write(payload: dict) -> None:
    """Replace the state file atomically. Never raises.

    write_text() truncates before writing, so a crash between the two left a
    zero-length file that parses as {} — which reads as a whole FRESH
    allowance, the exact opposite of the safe direction for a credit guard.
    Writing a sibling temp file and os.replace()-ing it means a reader sees
    either the old contents or the new ones, never a torn file.

    The temp file is created in the destination directory so the replace is a
    same-filesystem rename, and is removed if anything goes wrong so a failing
    write cannot litter the data directory.
    """
    tmp_name = None
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(STATE_PATH.parent), prefix=".odds_budget-", suffix=".tmp"
        )
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(payload))
        os.replace(tmp_name, STATE_PATH)
        tmp_name = None
    except Exception:
        pass
    finally:
        if tmp_name is not None:
            try:
                os.unlink(tmp_name)
            except Exception:
                pass


def calls_today(sport: str, today: date, phase: str) -> int:
    """Calls ``sport`` has already made today in ``phase``, or 0.

    A state file stamped with any other date reads as 0 — that IS the daily
    reset, so no separate rollover job is needed.
    """
    payload = _load()
    if payload.get("date") != today.isoformat():
        return 0
    calls = payload.get("calls")
    if not isinstance(calls, dict):
        return 0
    return _count(calls, _key(sport, phase))


def record_call(sport: str, today: date, phase: str) -> None:
    """Increment ``(sport, phase)``'s count for today, rolling the day over if
    needed.

    Never raises. An unwritable data directory means the budget goes
    unenforced, which is strictly better than a crashed daily run.
    """
    key = _key(sport, phase)
    payload = _load()
    if payload.get("date") != today.isoformat():
        payload = {"date": today.isoformat(), "calls": {}}
    calls = payload.setdefault("calls", {})
    if not isinstance(calls, dict):
        calls = {}
        payload["calls"] = calls
    calls[key] = _count(calls, key) + 1
    _write(payload)
