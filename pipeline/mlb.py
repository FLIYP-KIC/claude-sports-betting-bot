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
            ))
        return games
    except Exception:
        return []


def get_pitcher_stats(pitcher_name: str) -> dict:
    if not pitcher_name or pitcher_name == "TBD":
        return {}
    try:
        from pybaseball import pitching_stats_bref
        df = pitching_stats_bref(date.today().year)
        last_name = pitcher_name.split()[-1]
        row = df[df["Name"].str.contains(last_name, case=False, na=False)]
        if row.empty:
            return {}
        r = row.iloc[0]
        return {
            "era": float(r.get("ERA", 0) or 0),
            "xfip": float(r.get("xFIP", 0) or 0) if "xFIP" in r.index else None,
            "whip": float(r.get("WHIP", 0) or 0),
            "k_per_9": float(r.get("SO9", 0) or 0) if "SO9" in r.index else None,
            "innings": float(r.get("IP", 0) or 0),
        }
    except Exception:
        return {}
