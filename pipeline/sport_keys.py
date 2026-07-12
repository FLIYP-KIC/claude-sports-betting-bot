"""Dynamic sport-key resolution for The Odds API.

The static ``config.SPORT_KEYS`` pins tennis to a single tournament key
(e.g. ``tennis_atp_french_open``) which goes dead the moment that
tournament ends — The Odds API uses per-tournament tennis keys. This
module resolves the currently active tennis keys at runtime from the
``/v4/sports`` index endpoint and degrades gracefully to the static
config value when the fetch fails.

Wired into ``run_daily.py`` in Phase 2 — nothing imports this yet.
"""
from __future__ import annotations

import requests

import config

SPORTS_INDEX_URL = "https://api.the-odds-api.com/v4/sports/"
REQUEST_TIMEOUT_SECONDS = 10

# Lower-tier tennis circuits we never want picks from.
_EXCLUDED_TENNIS_SUBSTRINGS = ("challenger", "itf")

# ATP main tour ranks ahead of WTA, everything else after; stable within tier.
_TOUR_RANK = {"atp": 0, "wta": 1}


def get_active_sports(api_key: str | None = None, session=None) -> list[dict]:
    """Fetch the full sports index from The Odds API.

    The ``/v4/sports`` index endpoint costs 0 credits, so calling it every
    run is free. Returns the raw list of sport dicts (``key``, ``group``,
    ``active``, ...) or ``[]`` on any failure or when no API key is set.

    ``api_key`` defaults to ``config.ODDS_API_KEY``; ``session`` defaults to
    the ``requests`` module (anything with a matching ``.get`` works).
    """
    key = api_key if api_key is not None else config.ODDS_API_KEY
    if not key:
        return []
    http = session if session is not None else requests
    try:
        resp = http.get(
            SPORTS_INDEX_URL,
            params={"apiKey": key},
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        if getattr(resp, "status_code", None) != 200:
            return []
        data = resp.json()
        return data if isinstance(data, list) else []
    except Exception:
        return []


def get_active_tennis_keys(api_key: str | None = None, session=None) -> list[str]:
    """Active main-tour tennis tournament keys, ATP before WTA.

    Filters the sports index to ``group == "Tennis"`` entries that are
    active, excluding challenger/ITF circuits (case-insensitive). Returns
    ``[]`` when the index fetch fails.
    """
    sports = get_active_sports(api_key=api_key, session=session)
    keys: list[str] = []
    for sport in sports:
        if not isinstance(sport, dict):
            continue
        if str(sport.get("group", "")).strip().lower() != "tennis":
            continue
        if not sport.get("active"):
            continue
        key = str(sport.get("key", ""))
        if not key:
            continue
        lowered = key.lower()
        if any(circuit in lowered for circuit in _EXCLUDED_TENNIS_SUBSTRINGS):
            continue
        keys.append(key)
    return sorted(keys, key=_tour_rank)


def _tour_rank(key: str) -> int:
    lowered = key.lower()
    for tour, rank in _TOUR_RANK.items():
        if tour in lowered:
            return rank
    return len(_TOUR_RANK)


def resolve_sport_keys(api_key: str | None = None, session=None) -> dict[str, str | list[str]]:
    """``config.SPORT_KEYS`` with ``"tennis"`` swapped for the dynamic list.

    Returns a NEW dict — ``config.SPORT_KEYS`` is never mutated. When the
    index fetch fails or finds no active main-tour tennis, the static
    (possibly stale) config value is kept so callers degrade gracefully
    instead of raising.
    """
    resolved: dict[str, str | list[str]] = dict(config.SPORT_KEYS)
    tennis_keys = get_active_tennis_keys(api_key=api_key, session=session)
    if tennis_keys:
        resolved["tennis"] = tennis_keys
    return resolved
