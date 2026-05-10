from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
import requests
from config import ODDS_API_KEY, ODDS_REGIONS, ODDS_BOOKMAKERS

BASE_URL = "https://api.the-odds-api.com/v4"


@dataclass
class OddsGame:
    game_id: str
    sport_key: str
    commence_time: datetime
    home_team: str
    away_team: str
    best_home_odds: Optional[int] = None
    best_away_odds: Optional[int] = None
    best_spread: Optional[float] = None
    best_spread_odds: Optional[int] = None
    best_total: Optional[float] = None
    best_over_odds: Optional[int] = None
    best_under_odds: Optional[int] = None
    sportsbook: str = ""


class OddsClient:
    def __init__(self, api_key: str = ODDS_API_KEY):
        self.api_key = api_key
        self.session = requests.Session()

    def get_odds(self, sport_key: str) -> list[OddsGame]:
        if not self.api_key:
            return []
        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": ODDS_REGIONS,
                    "markets": "h2h,spreads,totals",
                    "bookmakers": ODDS_BOOKMAKERS,
                    "oddsFormat": "american",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                return []
            return [self._parse_game(g) for g in resp.json()]
        except requests.RequestException:
            return []

    def get_remaining_credits(self) -> Optional[int]:
        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/",
                params={"apiKey": self.api_key},
                timeout=10,
            )
            return int(resp.headers.get("x-requests-remaining", -1))
        except Exception:
            return None

    def _parse_game(self, raw: dict) -> OddsGame:
        game = OddsGame(
            game_id=raw["id"],
            sport_key=raw["sport_key"],
            commence_time=datetime.fromisoformat(raw["commence_time"].replace("Z", "+00:00")),
            home_team=raw["home_team"],
            away_team=raw["away_team"],
        )
        for bm in raw.get("bookmakers", []):
            for market in bm.get("markets", []):
                outcomes = {o["name"]: o for o in market["outcomes"]}
                if market["key"] == "h2h":
                    home_o = outcomes.get(raw["home_team"], {})
                    away_o = outcomes.get(raw["away_team"], {})
                    hp = home_o.get("price")
                    ap = away_o.get("price")
                    if hp and (game.best_home_odds is None or hp > game.best_home_odds):
                        game.best_home_odds = int(hp)
                        game.sportsbook = bm["key"]
                    if ap and (game.best_away_odds is None or ap > game.best_away_odds):
                        game.best_away_odds = int(ap)
                elif market["key"] == "spreads":
                    home_o = outcomes.get(raw["home_team"], {})
                    if home_o and game.best_spread is None:
                        game.best_spread = home_o.get("point")
                        game.best_spread_odds = int(home_o.get("price", -110))
                elif market["key"] == "totals":
                    for o in market["outcomes"]:
                        if o["name"] == "Over" and game.best_over_odds is None:
                            game.best_total = o.get("point")
                            game.best_over_odds = int(o["price"])
                        elif o["name"] == "Under" and game.best_under_odds is None:
                            game.best_under_odds = int(o["price"])
        return game
