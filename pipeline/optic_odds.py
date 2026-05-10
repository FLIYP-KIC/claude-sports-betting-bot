"""
Optic Odds API client — replaces api-sports.io.
Covers 25+ sports, 200+ sportsbooks, player props, injuries.

Docs: https://developer.opticodds.com
Auth: X-Api-Key header
Base: https://api.opticodds.com/api/v3
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional
import requests
from config import OPTIC_ODDS_API_KEY

BASE_URL = "https://api.opticodds.com/api/v3"

# Optic Odds sport/league identifiers
SPORT_LEAGUES = {
    "nba":    ("basketball", "NBA"),
    "mlb":    ("baseball",   "MLB"),
    "nfl":    ("football",   "NFL"),
    "ufc":    ("mma",        "UFC"),
    "tennis": ("tennis",     "ATP"),   # swap to "WTA" as needed
    "soccer": ("soccer",     "MLS"),   # swap to "EPL", "UCL", etc.
}

SPORTSBOOKS = ["DraftKings", "FanDuel", "BetMGM", "Caesars", "PointsBet"]


@dataclass
class OpticFixture:
    fixture_id: str
    sport: str
    league: str
    home_team: str
    away_team: str
    start_time: str
    venue: str = ""
    status: str = "unplayed"


@dataclass
class OpticOdds:
    fixture_id: str
    market: str
    sportsbook: str
    home_price: Optional[int] = None
    away_price: Optional[int] = None
    draw_price: Optional[int] = None
    spread_home: Optional[float] = None
    spread_price: Optional[int] = None
    total_line: Optional[float] = None
    over_price: Optional[int] = None
    under_price: Optional[int] = None


@dataclass
class OpticProp:
    fixture_id: str
    player_name: str
    market: str          # e.g. "Player Points"
    line: float
    over_price: int
    under_price: int
    sportsbook: str


@dataclass
class OpticInjury:
    player_name: str
    team: str
    sport: str
    status: str
    description: str = ""


class OpticOddsClient:
    def __init__(self, api_key: str = OPTIC_ODDS_API_KEY):
        self.api_key = api_key
        self.session = requests.Session()
        self.session.headers.update({"X-Api-Key": api_key})

    def _get(self, endpoint: str, params: dict = None) -> dict:
        if not self.api_key:
            return {}
        try:
            resp = self.session.get(
                f"{BASE_URL}/{endpoint.lstrip('/')}",
                params=params or {},
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as e:
            print(f"[OpticOdds] {endpoint} failed: {e}")
            return {}

    # ── Fixtures ────────────────────────────────────────────────────────────

    def get_todays_fixtures(self, sport_key: str) -> list[OpticFixture]:
        sport, league = SPORT_LEAGUES.get(sport_key, ("basketball", "NBA"))
        today = date.today().isoformat()
        data = self._get("fixtures/active", {
            "sport": sport,
            "league": league,
            "status": "unplayed",
            "start_date_after": f"{today}T00:00:00Z",
            "start_date_before": f"{today}T23:59:59Z",
        })
        fixtures = []
        for f in data.get("data", []):
            home = f.get("home_team_display", f.get("home_team", ""))
            away = f.get("away_team_display", f.get("away_team", ""))
            fixtures.append(OpticFixture(
                fixture_id=str(f.get("id", "")),
                sport=sport_key,
                league=league,
                home_team=home,
                away_team=away,
                start_time=f.get("start_date", ""),
                venue=f.get("stadium", {}).get("name", "") if isinstance(f.get("stadium"), dict) else "",
                status=f.get("status", "unplayed"),
            ))
        return fixtures

    # ── Odds ────────────────────────────────────────────────────────────────

    def get_game_odds(self, fixture_id: str) -> OpticOdds:
        odds = OpticOdds(fixture_id=fixture_id, market="Moneyline", sportsbook="best")
        for market, key in [("Moneyline", "h2h"), ("Spread", "spread"), ("Total", "total")]:
            data = self._get("fixtures/odds", {
                "fixture_id": fixture_id,
                "sportsbook": SPORTSBOOKS,
                "market": market,
                "odds_format": "AMERICAN",
                "is_main": "true",
            })
            for entry in data.get("data", [{}])[:1]:
                prices = entry.get("prices", [])
                for p in prices:
                    name = p.get("name", "").lower()
                    price = p.get("price")
                    point = p.get("points")
                    if market == "Moneyline":
                        if "home" in name or p.get("selection") == "home":
                            odds.home_price = int(price) if price else None
                        elif "away" in name or p.get("selection") == "away":
                            odds.away_price = int(price) if price else None
                        elif "draw" in name:
                            odds.draw_price = int(price) if price else None
                    elif market == "Spread" and "home" in name:
                        odds.spread_home = float(point) if point else None
                        odds.spread_price = int(price) if price else None
                    elif market == "Total":
                        if "over" in name:
                            odds.total_line = float(point) if point else None
                            odds.over_price = int(price) if price else None
                        elif "under" in name:
                            odds.under_price = int(price) if price else None
        return odds

    def get_odds_for_fixtures(self, fixtures: list[OpticFixture]) -> dict[str, OpticOdds]:
        return {f.fixture_id: self.get_game_odds(f.fixture_id) for f in fixtures}

    # ── Player Props ─────────────────────────────────────────────────────────

    def get_player_props(self, fixture_id: str, sport_key: str = "nba") -> list[OpticProp]:
        sport, _ = SPORT_LEAGUES.get(sport_key, ("basketball", "NBA"))
        prop_markets = {
            "nba":  ["Player Points", "Player Rebounds", "Player Assists"],
            "nfl":  ["Player Rushing Yards", "Player Receiving Yards", "Player Pass Touchdowns"],
            "mlb":  ["Player Strikeouts", "Player Hits", "Player Total Bases"],
            "ufc":  ["Fighter to Win by KO/TKO", "Fighter to Win by Submission"],
        }
        markets = prop_markets.get(sport_key, ["Player Points"])
        props = []
        for market in markets:
            data = self._get("fixtures/odds", {
                "fixture_id": fixture_id,
                "sportsbook": "DraftKings",
                "market": market,
                "odds_format": "AMERICAN",
            })
            for entry in data.get("data", []):
                player = entry.get("participant", entry.get("name", ""))
                prices = entry.get("prices", [])
                over_p = under_p = line = None
                for p in prices:
                    name = p.get("name", "").lower()
                    if "over" in name:
                        over_p = int(p["price"]) if p.get("price") else None
                        line = float(p.get("points", 0))
                    elif "under" in name:
                        under_p = int(p["price"]) if p.get("price") else None
                if player and over_p and under_p and line:
                    props.append(OpticProp(
                        fixture_id=fixture_id,
                        player_name=player,
                        market=market,
                        line=line,
                        over_price=over_p,
                        under_price=under_p,
                        sportsbook="DraftKings",
                    ))
        return props

    # ── Injuries ─────────────────────────────────────────────────────────────

    def get_injuries(self, sport_key: str) -> list[OpticInjury]:
        sport, league = SPORT_LEAGUES.get(sport_key, ("basketball", "NBA"))
        data = self._get("injuries", {"sport": sport, "league": league})
        injuries = []
        for item in data.get("data", []):
            injuries.append(OpticInjury(
                player_name=item.get("player", {}).get("name", "") if isinstance(item.get("player"), dict) else str(item.get("player", "")),
                team=item.get("team", {}).get("name", "") if isinstance(item.get("team"), dict) else str(item.get("team", "")),
                sport=sport_key,
                status=item.get("status", ""),
                description=item.get("description", ""),
            ))
        return injuries

    # ── Convenience: full sport payload for agent ─────────────────────────────

    def build_sport_payload(self, sport_key: str) -> dict:
        """Return a complete data payload for a sport — fixtures + odds + props + injuries."""
        fixtures = self.get_todays_fixtures(sport_key)
        if not fixtures:
            return {}

        odds_map = self.get_odds_for_fixtures(fixtures)
        injuries = self.get_injuries(sport_key)

        games = []
        for f in fixtures:
            o = odds_map.get(f.fixture_id, OpticOdds(f.fixture_id, "", ""))
            entry = {
                "fixture_id": f.fixture_id,
                "event": f"{f.home_team} vs {f.away_team}",
                "home_team": f.home_team,
                "away_team": f.away_team,
                "start_time": f.start_time,
                "venue": f.venue,
                "home_ml": o.home_price,
                "away_ml": o.away_price,
                "draw_ml": o.draw_price,
                "spread": o.spread_home,
                "spread_odds": o.spread_price,
                "total": o.total_line,
                "over_odds": o.over_price,
                "under_odds": o.under_price,
            }
            if sport_key in ("nba", "nfl", "mlb"):
                props = self.get_player_props(f.fixture_id, sport_key)
                entry["player_props"] = [
                    {"player": p.player_name, "market": p.market,
                     "line": p.line, "over": p.over_price, "under": p.under_price}
                    for p in props[:10]
                ]
            games.append(entry)

        return {
            "games": games,
            "injuries": [
                {"player": i.player_name, "team": i.team, "status": i.status}
                for i in injuries[:20]
            ],
        }
