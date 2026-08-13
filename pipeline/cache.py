"""Disk-backed TTL cache for slow/rate-limited upstream reads.

Two scheduled jobs (picks-morning 07:00 and digest-noon 09:00 local) each run
the full pipeline, and close-capture runs again at 15:45. Every one of them
re-fetches the same standings, schedules, and news. This caches those reads
across processes so a second run in the same window is fast and cheap.

WHAT IS DELIBERATELY *NOT* CACHED
---------------------------------
Live odds. A cached price is a price that may no longer exist, and acting on
one manufactures an edge that was never available — the exact failure class
Phase 1 was built to eliminate (frankenline aggregation, stale suspended
books). `run_daily._fetch_odds()` therefore stays uncached. Credits are not the
binding constraint anyway: with MLB the only enabled sport the pipeline spends
roughly 3-5 Odds API credits a day against a 500/month allowance.

Cache anything whose truth changes slowly (standings, season stats, schedules).
Never cache anything you would place a bet at.

Design notes
------------
- Best-effort by contract: every failure path (unreadable file, corrupt JSON,
  unserializable value, read-only disk) degrades to a live call. A cache must
  never be able to take the pipeline down.
- Keyed by caller-supplied string; values must be JSON-serializable.
- TTL is checked on read, so an expired entry simply misses. Sweeping happens
  opportunistically on write, keeping the directory bounded without a cron.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"

# Conservative defaults. Standings move once a day; season pitching lines move
# once per start; ESPN news is only used for veto context.
TTL_STANDINGS = 6 * 3600
TTL_PITCHER_STATS = 12 * 3600
TTL_NEWS = 3600
TTL_SCHEDULE = 3600

_SWEEP_EVERY = 50   # writes between opportunistic expiry sweeps
_writes_since_sweep = 0


def _path_for(key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    return CACHE_DIR / f"{digest}.json"


def _sweep() -> None:
    """Delete expired entries. Best-effort; never raises."""
    now = time.time()
    try:
        for f in CACHE_DIR.glob("*.json"):
            try:
                with f.open() as fh:
                    entry = json.load(fh)
                if now >= entry.get("expires_at", 0):
                    f.unlink(missing_ok=True)
            except Exception:
                # Corrupt or racing entry — drop it rather than let it linger.
                f.unlink(missing_ok=True)
    except Exception:
        pass


def get(key: str) -> tuple[bool, Any]:
    """Return (hit, value). A miss is (False, None) — never raises."""
    try:
        path = _path_for(key)
        if not path.exists():
            return False, None
        with path.open() as fh:
            entry = json.load(fh)
        if time.time() >= entry.get("expires_at", 0):
            return False, None
        return True, entry.get("value")
    except Exception:
        return False, None


def put(key: str, value: Any, ttl: int) -> None:
    """Store a JSON-serializable value. Best-effort; never raises."""
    global _writes_since_sweep
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        payload = {"expires_at": time.time() + ttl, "value": value}
        path = _path_for(key)
        # Write-then-rename so a reader never sees a half-written file.
        tmp = path.with_suffix(".tmp")
        with tmp.open("w") as fh:
            json.dump(payload, fh)
        tmp.replace(path)

        _writes_since_sweep += 1
        if _writes_since_sweep >= _SWEEP_EVERY:
            _writes_since_sweep = 0
            _sweep()
    except Exception:
        pass


def cached_call(key: str, ttl: int, producer: Callable[[], Any]) -> Any:
    """Return cached value for `key`, else call `producer()` and store it.

    A producer exception propagates and is NOT cached — a transient upstream
    failure must not be pinned for the whole TTL (same posture as
    mlb_alpha's in-process memo).

    Empty results ([], {}, None) are also not cached: for this pipeline an
    empty standings/schedule read is nearly always an upstream hiccup, and
    caching it would suppress a real fetch for hours.
    """
    hit, value = get(key)
    if hit:
        return value
    value = producer()
    if _is_nonempty(value):
        put(key, value, ttl)
    return value


def _is_nonempty(value: Any) -> bool:
    """Truthiness that is safe for values which refuse bool().

    A pandas DataFrame raises "The truth value of a DataFrame is ambiguous"
    on bool(), so a bare `if value:` here crashed the caller rather than
    declining to cache. Anything whose emptiness cannot be determined is
    treated as non-empty — put() is best-effort and will decline it anyway if
    it is not JSON-serializable.
    """
    if value is None:
        return False
    try:
        return len(value) > 0
    except TypeError:
        pass
    try:
        return bool(value)
    except Exception:
        return True


def clear() -> int:
    """Remove every entry. Returns count removed. Used by tests and ops."""
    removed = 0
    try:
        for f in CACHE_DIR.glob("*.json"):
            f.unlink(missing_ok=True)
            removed += 1
    except Exception:
        pass
    return removed
