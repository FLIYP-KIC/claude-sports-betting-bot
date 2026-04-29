from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import Optional
import requests
from config import API_SPORTS_KEY

BASE_URL = "https://v1.tennis.api-sports.io"

SURFACE_TYPES = {"clay", "hard", "grass", "indoor hard"}


@dataclass
class TennisMatch:
    match_id: int
    tournament: str
    surface: str
    player_a: str
    player_b: str
    match_date: date
    player_a_rank: Optional[int] = None
    player_b_rank: Optional[int] = None


def _headers() -> dict:
    return {"x-apisports-key": API_SPORTS_KEY}


def get_todays_matches() -> list[TennisMatch]:
    if not API_SPORTS_KEY:
        return []
    today = date.today().strftime("%Y-%m-%d")
    try:
        resp = requests.get(
            f"{BASE_URL}/games",
            headers=_headers(),
            params={"date": today},
            timeout=15,
        )
        if resp.status_code != 200:
            return []
        matches = []
        for g in resp.json().get("response", []):
            players = g.get("players", {})
            home = players.get("home", {})
            away = players.get("away", {})
            tournament = g.get("tournament", {})
            matches.append(TennisMatch(
                match_id=g.get("id", 0),
                tournament=tournament.get("name", ""),
                surface=tournament.get("surface", "hard").lower(),
                player_a=home.get("name", ""),
                player_b=away.get("name", ""),
                match_date=date.today(),
                player_a_rank=home.get("rank"),
                player_b_rank=away.get("rank"),
            ))
        return matches
    except Exception:
        return []
