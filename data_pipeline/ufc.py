from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import requests
from config import API_SPORTS_KEY

BASE_URL = "https://v1.mma.api-sports.io"


@dataclass
class UFCFight:
    fight_id: int
    event_name: str
    fighter_a: str
    fighter_b: str
    weight_class: str
    fighter_a_wins: int = 0
    fighter_a_losses: int = 0
    fighter_b_wins: int = 0
    fighter_b_losses: int = 0


def _headers() -> dict:
    return {"x-apisports-key": API_SPORTS_KEY}


def get_upcoming_fights() -> list[UFCFight]:
    if not API_SPORTS_KEY:
        return []
    try:
        resp = requests.get(
            f"{BASE_URL}/fights",
            headers=_headers(),
            params={"league": 1, "season": 2026},
            timeout=15,
        )
        if resp.status_code != 200:
            return []
        fights = []
        for f in resp.json().get("response", []):
            fighters = f.get("fighters", {})
            home = fighters.get("home", {})
            away = fighters.get("away", {})
            fights.append(UFCFight(
                fight_id=f.get("id", 0),
                event_name=f.get("event", {}).get("name", ""),
                fighter_a=home.get("name", ""),
                fighter_b=away.get("name", ""),
                weight_class=f.get("category", ""),
                fighter_a_wins=home.get("record", {}).get("wins", 0),
                fighter_a_losses=home.get("record", {}).get("losses", 0),
                fighter_b_wins=away.get("record", {}).get("wins", 0),
                fighter_b_losses=away.get("record", {}).get("losses", 0),
            ))
        return fights
    except Exception:
        return []
