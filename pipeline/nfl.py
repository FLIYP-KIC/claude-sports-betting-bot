from __future__ import annotations
from dataclasses import dataclass
from datetime import date
from typing import Optional
import pandas as pd


@dataclass
class NFLGame:
    game_id: str
    game_date: date
    home_team: str
    away_team: str
    venue: str
    is_divisional: bool = False


def get_weekly_schedule() -> list[NFLGame]:
    try:
        import nflreadpy as nfl
        sched = nfl.import_schedules([date.today().year])
        if sched is None or sched.empty:
            return []
        today = date.today()
        week_games = sched[sched["gameday"].apply(
            lambda d: _within_days(str(d), 7)
        )]
        games = []
        for _, row in week_games.iterrows():
            games.append(NFLGame(
                game_id=str(row.get("game_id", "")),
                game_date=today,
                home_team=str(row.get("home_team", "")),
                away_team=str(row.get("away_team", "")),
                venue=str(row.get("stadium", "")),
                is_divisional=bool(row.get("div_game", False)),
            ))
        return games
    except Exception:
        return []


def _within_days(datestr: str, days: int) -> bool:
    from datetime import timedelta
    try:
        d = date.fromisoformat(datestr[:10])
        return date.today() <= d <= date.today() + timedelta(days=days)
    except Exception:
        return False


def get_team_stats(season: int = None) -> pd.DataFrame:
    if season is None:
        season = date.today().year
    try:
        import nflreadpy as nfl
        return nfl.import_weekly_data([season])
    except Exception:
        return pd.DataFrame()
