from __future__ import annotations
import requests
import xml.etree.ElementTree as ET
from dataclasses import dataclass

SITE_API = "https://site.api.espn.com/apis/site/v2/sports"
CORE_API = "https://sports.core.api.espn.com/v2/sports"

SPORT_PATHS = {
    "nfl":    ("football", "nfl"),
    "nba":    ("basketball", "nba"),
    "mlb":    ("baseball", "mlb"),
    "soccer": ("soccer", "usa.1"),
    "ufc":    ("mma", "ufc"),
}


@dataclass
class InjuryReport:
    player_name: str
    team: str
    sport: str
    status: str
    injury_type: str


def get_schedule(sport: str, limit: int = 10) -> list[dict]:
    sport_path, league = SPORT_PATHS.get(sport, ("football", "nfl"))
    url = f"{SITE_API}/{sport_path}/{league}/scoreboard"
    try:
        resp = requests.get(url, params={"limit": limit}, timeout=10)
        resp.raise_for_status()
        events = resp.json().get("events", [])
        games = []
        for e in events:
            competitions = e.get("competitions", [{}])
            comp = competitions[0] if competitions else {}
            competitors = comp.get("competitors", [])
            teams = [c.get("team", {}).get("displayName", "") for c in competitors]
            home = next((c for c in competitors if c.get("homeAway") == "home"), {})
            away = next((c for c in competitors if c.get("homeAway") == "away"), {})
            games.append({
                "game_id": e.get("id"),
                "name": e.get("name", ""),
                "date": e.get("date", ""),
                "home_team": home.get("team", {}).get("displayName", teams[0] if teams else ""),
                "away_team": away.get("team", {}).get("displayName", teams[1] if len(teams) > 1 else ""),
                "venue": comp.get("venue", {}).get("fullName", ""),
                "status": e.get("status", {}).get("type", {}).get("description", ""),
            })
        return games
    except requests.RequestException:
        return []


def get_news_headlines(sport: str, limit: int = 10) -> list[str]:
    rss_map = {
        "nfl": "https://www.espn.com/espn/rss/nfl/news",
        "nba": "https://www.espn.com/espn/rss/nba/news",
        "mlb": "https://www.espn.com/espn/rss/mlb/news",
        "soccer": "https://www.espn.com/espn/rss/soccer/news",
    }
    url = rss_map.get(sport)
    if not url:
        return []
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        items = root.findall(".//item/title")
        return [item.text for item in items[:limit] if item.text]
    except Exception:
        return []


def get_team_injuries(sport: str, team_id: int) -> list[InjuryReport]:
    sport_path, league = SPORT_PATHS.get(sport, ("football", "nfl"))
    url = f"{CORE_API}/{sport_path}/leagues/{league}/teams/{team_id}/injuries"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        reports = []
        for item in items[:10]:  # limit to avoid too many ref requests
            ref = item.get("$ref", "")
            if not ref:
                continue
            ref_resp = requests.get(ref, timeout=8)
            if ref_resp.status_code != 200:
                continue
            data = ref_resp.json()
            athlete = data.get("athlete", {})
            reports.append(InjuryReport(
                player_name=athlete.get("displayName", "Unknown"),
                team=str(team_id),
                sport=sport,
                status=data.get("status", "Unknown"),
                injury_type=data.get("type", {}).get("description", "Unknown"),
            ))
        return reports
    except requests.RequestException:
        return []
