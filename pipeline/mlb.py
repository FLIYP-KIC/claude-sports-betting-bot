from __future__ import annotations
from dataclasses import dataclass
from datetime import date

import statsapi


@dataclass
class MLBGame:
    game_id: int
    game_date: date
    home_team: str
    away_team: str
    home_pitcher: str
    away_pitcher: str
    venue: str
    venue_id: int = 0


def get_todays_games() -> list[MLBGame]:
    today = date.today().strftime("%m/%d/%Y")
    try:
        schedule = statsapi.schedule(start_date=today, end_date=today)
        games = []
        for g in schedule:
            if g.get("status") in ("Final", "Game Over"):
                continue
            games.append(MLBGame(
                game_id=g["game_id"],
                game_date=date.today(),
                home_team=g.get("home_name", ""),
                away_team=g.get("away_name", ""),
                home_pitcher=g.get("home_probable_pitcher", "TBD"),
                away_pitcher=g.get("away_probable_pitcher", "TBD"),
                venue=g.get("venue_name", ""),
                venue_id=g.get("venue_id", 0) or 0,
            ))
        return games
    except Exception:
        return []


# Per-process memo cache for pitcher lookups, keyed by normalized name.
# Negative results ({}) are cached too, so a miss costs one lookup per run.
_PITCHER_CACHE: dict[str, dict] = {}

_FIP_CONSTANT = 3.15


def _clear_pitcher_cache() -> None:
    """Empty the pitcher stats memo cache (test hook)."""
    _PITCHER_CACHE.clear()


def _ip_to_float(ip) -> float:
    """Convert MLB innings-pitched notation to a real float.

    statsapi reports innings pitched as a string like "95.1" where the digit
    after the dot counts THIRDS of an inning (.1 = 1/3, .2 = 2/3), so
    "95.1" -> 95.333... Handles "95", "95.0", "95.2", "", and None.
    """
    if ip is None:
        return 0.0
    text = str(ip).strip()
    if not text:
        return 0.0
    try:
        if "." in text:
            whole_text, _, frac_text = text.partition(".")
            first_frac = frac_text[:1]
            if first_frac in ("", "0", "1", "2"):
                thirds = int(first_frac or 0)
                return int(whole_text or 0) + thirds / 3.0
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def _coerce_float(value, default=None):
    """float(value), or ``default`` for None/''/unparseable input.

    statsapi returns most rate stats as strings ("2.45"), counts as ints.
    """
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def get_pitcher_stats(pitcher_name: str) -> dict:
    """Season pitching stats for a probable starter via MLB-StatsAPI.

    Returns ``{"era", "whip", "k_per_9", "bb_per_9", "innings", "fip", "xfip"}``.
    ``xfip`` is always None (statsapi has no xFIP) but the key is kept for
    backward compatibility with existing consumers. Returns ``{}`` for
    missing/TBD names, lookup misses, and ANY API failure — this runs inside
    the daily pipeline and must never raise. Results (including misses) are
    memo-cached per process.
    """
    try:
        if not pitcher_name:
            return {}
        name = " ".join(str(pitcher_name).split())
        if not name or name.upper() == "TBD":
            return {}
        cache_key = name.lower()
        if cache_key in _PITCHER_CACHE:
            return dict(_PITCHER_CACHE[cache_key])
        stats = _fetch_pitcher_stats(name)
        _PITCHER_CACHE[cache_key] = stats
        return dict(stats)
    except Exception:
        return {}


def _fetch_pitcher_stats(name: str) -> dict:
    """Uncached statsapi lookup; ``{}`` on miss or any error."""
    try:
        players = statsapi.lookup_player(name) or []
        if not players:
            last_name = name.split()[-1]
            if last_name.lower() != name.lower():
                players = statsapi.lookup_player(last_name) or []
        if not players:
            return {}
        player_id = players[0].get("id")
        if player_id is None:
            return {}

        data = statsapi.player_stat_data(player_id, group="pitching", type="season") or {}
        groups = [g for g in data.get("stats", []) or [] if isinstance(g, dict)]
        entry = next(
            (g for g in groups if str(g.get("group", "")).lower() == "pitching"),
            groups[0] if groups else None,
        )
        if not entry:
            return {}
        raw = entry.get("stats", {}) or {}

        innings = _ip_to_float(raw.get("inningsPitched"))
        strikeouts = _coerce_float(raw.get("strikeOuts"), 0.0)
        walks = _coerce_float(raw.get("baseOnBalls"), 0.0)
        home_runs = _coerce_float(raw.get("homeRuns"), 0.0)

        k_per_9 = _coerce_float(raw.get("strikeoutsPer9Inn"))
        if k_per_9 is None and innings > 0:
            k_per_9 = 9.0 * strikeouts / innings
        bb_per_9 = _coerce_float(raw.get("walksPer9Inn"))
        if bb_per_9 is None and innings > 0:
            bb_per_9 = 9.0 * walks / innings

        fip = None
        if innings > 0:
            fip = (13.0 * home_runs + 3.0 * walks - 2.0 * strikeouts) / innings + _FIP_CONSTANT

        return {
            "era": _coerce_float(raw.get("era"), 0.0),
            "whip": _coerce_float(raw.get("whip"), 0.0),
            "k_per_9": k_per_9,
            "bb_per_9": bb_per_9,
            "innings": innings,
            "fip": fip,
            "xfip": None,  # statsapi has no xFIP; key kept for legacy consumers
        }
    except Exception:
        return {}
