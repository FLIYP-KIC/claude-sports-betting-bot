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


def fetch_team_advanced_stats(season: str = "2024-25") -> dict[str, dict]:
    """
    Fetch per-team advanced stats for the current season via nba_api:
    offensive/defensive rating, pace, net rating, home/away win pct.

    Returns dict keyed by last-word team name (lowercase), e.g. "lakers".
    Call at most once per day — nba_api has rate limits (use with caution).
    Returns {} silently on any error so pipeline never blocks picks.
    """
    from nba_api.stats.endpoints import leaguedashteamstats  # type: ignore

    result: dict[str, dict] = {}
    try:
        # Advanced stats: off/def rating, pace, net rating
        adv = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            measure_type_detailed="Advanced",
            per_mode_detailed="PerGame",
            timeout=30,
        )
        for _, row in adv.get_data_frames()[0].iterrows():
            key = row["TEAM_NAME"].split()[-1].lower()
            result[key] = {
                "team_name":   row["TEAM_NAME"],
                "off_rating":  round(float(row.get("OFF_RATING", 110)), 1),
                "def_rating":  round(float(row.get("DEF_RATING", 110)), 1),
                "pace":        round(float(row.get("PACE", 100)), 1),
                "net_rating":  round(float(row.get("NET_RATING", 0)), 1),
                "home_win_pct": None,
                "away_win_pct": None,
            }
        time.sleep(0.6)

        # Home splits
        home = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            measure_type_detailed="Base",
            per_mode_detailed="PerGame",
            location_nullable="Home",
            timeout=30,
        )
        for _, row in home.get_data_frames()[0].iterrows():
            key = row["TEAM_NAME"].split()[-1].lower()
            if key in result:
                g = int(row.get("GP", 1))
                w = int(row.get("W", 0))
                result[key]["home_win_pct"] = round(w / max(g, 1), 3)
        time.sleep(0.6)

        # Away splits
        away = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            measure_type_detailed="Base",
            per_mode_detailed="PerGame",
            location_nullable="Road",
            timeout=30,
        )
        for _, row in away.get_data_frames()[0].iterrows():
            key = row["TEAM_NAME"].split()[-1].lower()
            if key in result:
                g = int(row.get("GP", 1))
                w = int(row.get("W", 0))
                result[key]["away_win_pct"] = round(w / max(g, 1), 3)

    except Exception as e:
        print(f"[nba_api] fetch_team_advanced_stats error: {e}")

    return result
