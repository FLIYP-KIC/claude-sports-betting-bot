from __future__ import annotations
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd

CURRENT_SEASON = "2025-26"


@dataclass
class NBAGame:
    game_id: str
    game_date: date
    home_team: str
    away_team: str
    home_team_id: int
    away_team_id: int
    is_home_b2b: bool = False
    is_away_b2b: bool = False


def get_todays_games() -> list[NBAGame]:
    try:
        from nba_api.stats.endpoints import ScoreboardV2, TeamGameLog
        from nba_api.stats.static import teams as nba_teams

        sb = ScoreboardV2()
        games_df = sb.game_header.get_data_frame()
        team_map = {t["id"]: t["full_name"] for t in nba_teams.get_teams()}
        games = []
        for _, row in games_df.iterrows():
            home_id = int(row["HOME_TEAM_ID"])
            away_id = int(row["VISITOR_TEAM_ID"])
            time.sleep(0.6)
            game = NBAGame(
                game_id=str(row["GAME_ID"]),
                game_date=date.today(),
                home_team=team_map.get(home_id, str(home_id)),
                away_team=team_map.get(away_id, str(away_id)),
                home_team_id=home_id,
                away_team_id=away_id,
                is_home_b2b=_check_b2b(home_id),
                is_away_b2b=_check_b2b(away_id),
            )
            games.append(game)
        return games
    except Exception:
        return []


def _check_b2b(team_id: int) -> bool:
    try:
        from nba_api.stats.endpoints import TeamGameLog
        two_days_ago = (datetime.now() - timedelta(days=2)).strftime("%m/%d/%Y")
        today = datetime.now().strftime("%m/%d/%Y")
        log = TeamGameLog(
            team_id=team_id,
            season=CURRENT_SEASON,
            date_from_nullable=two_days_ago,
            date_to_nullable=today,
        )
        df = log.get_data_frames()[0]
        time.sleep(0.6)
        return len(df) >= 2
    except Exception:
        return False


def get_player_season_averages(season: str = CURRENT_SEASON) -> pd.DataFrame:
    try:
        from nba_api.stats.endpoints import LeagueDashPlayerStats
        stats = LeagueDashPlayerStats(season=season, per_mode_simple="PerGame")
        return stats.get_data_frames()[0]
    except Exception:
        return pd.DataFrame()


def get_player_last_n_games(player_id: int, last_n: int = 5) -> pd.DataFrame:
    try:
        from nba_api.stats.endpoints import PlayerGameLog
        log = PlayerGameLog(player_id=player_id, season=CURRENT_SEASON)
        df = log.get_data_frames()[0]
        return df.head(last_n)
    except Exception:
        return pd.DataFrame()
