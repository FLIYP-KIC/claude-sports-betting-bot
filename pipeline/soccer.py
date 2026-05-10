from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import Optional
import requests
from config import API_SPORTS_KEY

BASE_URL = "https://v3.football.api-sports.io"

ACTIVE_LEAGUES = {
    "mls": 253,
    "premier_league": 39,
    "champions_league": 2,
    "la_liga": 140,
    "bundesliga": 78,
}


@dataclass
class SoccerMatch:
    fixture_id: int
    league: str
    home_team: str
    away_team: str
    match_date: date
    home_xg: Optional[float] = None
    away_xg: Optional[float] = None
    venue: str = ""


def _headers() -> dict:
    return {"x-apisports-key": API_SPORTS_KEY}


def get_todays_fixtures(league_id: int = 253) -> list[SoccerMatch]:
    if not API_SPORTS_KEY:
        return []
    today = date.today().strftime("%Y-%m-%d")
    try:
        resp = requests.get(
            f"{BASE_URL}/fixtures",
            headers=_headers(),
            params={"league": league_id, "date": today},
            timeout=15,
        )
        if resp.status_code != 200:
            return []
        matches = []
        for f in resp.json().get("response", []):
            fixture = f.get("fixture", {})
            teams = f.get("teams", {})
            matches.append(SoccerMatch(
                fixture_id=fixture.get("id", 0),
                league=f.get("league", {}).get("name", ""),
                home_team=teams.get("home", {}).get("name", ""),
                away_team=teams.get("away", {}).get("name", ""),
                match_date=date.today(),
                venue=fixture.get("venue", {}).get("name", ""),
            ))
        return matches
    except Exception:
        return []
