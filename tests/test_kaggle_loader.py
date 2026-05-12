"""Tests for Kaggle data processing functions (no API calls)."""
import pandas as pd
import pytest


def test_compute_nba_team_stats_basic():
    from pipeline.kaggle_loader import compute_nba_team_stats

    # Matches actual TeamStatistics.csv column structure from eoinamoore dataset.
    # Season 2024 = 2024-25 NBA season (games in Jan 2025 → season_year = 2024).
    df = pd.DataFrame({
        "gameDateTimeEst": [
            "2025-01-10 20:00:00", "2025-01-12 20:00:00",
            "2025-01-10 20:00:00", "2025-01-12 20:00:00",
        ],
        "teamCity":     ["Los Angeles", "Los Angeles", "Golden State", "Golden State"],
        "teamName":     ["Lakers",      "Lakers",      "Warriors",     "Warriors"],
        "home":         [1, 0, 0, 1],
        "win":          [1, 0, 0, 1],
        "teamScore":    [120, 105, 100, 115],
        "opponentTeamName": ["Warriors", "Celtics", "Lakers", "Nuggets"],
    })

    result = compute_nba_team_stats(df, season=2024)

    assert "Los Angeles Lakers" in result["team_name"].values
    assert "Golden State Warriors" in result["team_name"].values
    lakers = result[result["team_name"] == "Los Angeles Lakers"].iloc[0]
    assert lakers["total_games"] == 2
    assert lakers["wins"] == 1
    assert lakers["season"] == 2024


def test_compute_mlb_team_stats_basic():
    from pipeline.kaggle_loader import compute_mlb_team_stats

    df = pd.DataFrame({
        "yearID": [2024, 2024, 2024],
        "teamID": ["NYA", "NYA", "BOS"],
        "W": [95, 95, 82],
        "L": [67, 67, 80],
        "R": [820, 820, 750],
        "RA": [650, 650, 700],
        "G": [162, 162, 162],
    })

    result = compute_mlb_team_stats(df, season=2024)
    assert "NYA" in result["team_id"].values
    nya = result[result["team_id"] == "NYA"].iloc[0]
    assert nya["wins"] == 95
    assert nya["season"] == 2024
