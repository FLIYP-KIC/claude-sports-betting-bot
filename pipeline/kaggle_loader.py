"""
Kaggle Dataset Loader

Downloads NBA and MLB historical datasets from Kaggle, processes them into
team-level season summaries, and loads into Supabase historical stats tables.

One-time initial load + quarterly refresh. NOT called during pick generation.

Setup — two supported formats:

  New token format (KGAT_... token from kaggle.com/settings → API):
    Option A: mkdir -p ~/.kaggle && echo "KGAT_..." > ~/.kaggle/access_token && chmod 600 ~/.kaggle/access_token
    Option B: set KAGGLE_API_TOKEN=KGAT_... in .env

  Old key format (legacy kaggle.json):
    set KAGGLE_USERNAME + KAGGLE_KEY in .env
"""
from __future__ import annotations

import os
from pathlib import Path

# Load .env from project root (two levels up from pipeline/)
_env_path = Path(__file__).parent.parent / ".env"
if _env_path.exists():
    from dotenv import load_dotenv
    load_dotenv(_env_path, override=False)
import zipfile
from pathlib import Path

import pandas as pd

DATA_DIR = Path("data/kaggle")


def _setup_kaggle_env() -> None:
    """
    Configure Kaggle credentials from env vars if credential files not present.
    Supports both the new KGAT_ token format and the legacy username/key format.
    """
    kaggle_dir = Path.home() / ".kaggle"
    kaggle_dir.mkdir(exist_ok=True)

    # New format: KAGGLE_API_TOKEN=KGAT_... → ~/.kaggle/access_token
    new_token = os.getenv("KAGGLE_API_TOKEN")
    access_token_file = kaggle_dir / "access_token"
    if new_token and not access_token_file.exists():
        access_token_file.write_text(new_token)
        access_token_file.chmod(0o600)
        return

    # Old format: KAGGLE_USERNAME + KAGGLE_KEY → ~/.kaggle/kaggle.json
    kaggle_json = kaggle_dir / "kaggle.json"
    username = os.getenv("KAGGLE_USERNAME")
    key = os.getenv("KAGGLE_KEY")
    if not kaggle_json.exists() and username and key:
        kaggle_json.write_text(f'{{"username":"{username}","key":"{key}"}}')
        kaggle_json.chmod(0o600)


def download_dataset(dataset_slug: str, dest_dir: Path) -> None:
    """Download a Kaggle dataset to dest_dir. Skips if already downloaded."""
    _setup_kaggle_env()
    dest_dir.mkdir(parents=True, exist_ok=True)
    marker = dest_dir / ".downloaded"
    if marker.exists():
        print(f"[kaggle] {dataset_slug}: already downloaded, skipping")
        return
    from kaggle.api.kaggle_api_extended import KaggleApi  # type: ignore
    api = KaggleApi()
    api.authenticate()
    print(f"[kaggle] Downloading {dataset_slug}...")
    api.dataset_download_files(dataset_slug, path=str(dest_dir), unzip=True)
    marker.touch()
    print(f"[kaggle] {dataset_slug}: done")


def _nba_season_from_date(date_str: str) -> int:
    """
    Convert a date string to NBA season year (start year of the season).
    e.g. "2026-05-10 19:30:00" → 2025 (the 2025-26 season).
    NBA seasons start in October, so month >= 10 → current year is start year.
    """
    try:
        month = int(str(date_str)[5:7])
        year = int(str(date_str)[:4])
        return year if month >= 10 else year - 1
    except Exception:
        return 0


def compute_nba_team_stats(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """
    Process TeamStatistics.csv from eoinamoore/historical-nba-data-and-player-box-scores.
    Actual columns: gameDateTimeEst, teamName, teamCity, home, win, teamScore, ...
    season = start year of the NBA season (e.g. 2025 for the 2025-26 season).
    """
    if "gameDateTimeEst" not in df.columns:
        return pd.DataFrame()

    df = df.copy()
    df["season_year"] = df["gameDateTimeEst"].apply(_nba_season_from_date)
    df["team_full"] = df["teamCity"].fillna("") + " " + df["teamName"].fillna("")
    df["team_full"] = df["team_full"].str.strip()

    season_df = df[df["season_year"] == season]
    if season_df.empty:
        return pd.DataFrame()

    grouped = season_df.groupby("team_full").agg(
        total_games=("win", "count"),
        wins=("win", "sum"),
        home_games=("home", "sum"),
        avg_points=("teamScore", "mean"),
    ).reset_index()
    grouped.columns = ["team_name", "total_games", "wins", "home_games", "avg_points"]

    grouped["win_pct"] = (grouped["wins"] / grouped["total_games"]).round(4)
    grouped["home_wins"] = grouped.apply(
        lambda r: int(season_df[
            (season_df["team_full"] == r["team_name"]) &
            (season_df["home"] == 1) & (season_df["win"] == 1)
        ].shape[0]),
        axis=1,
    )
    grouped["home_win_pct"] = (grouped["home_wins"] / grouped["home_games"].clip(lower=1)).round(4)
    grouped["away_win_pct"] = (
        (grouped["wins"] - grouped["home_wins"]) /
        (grouped["total_games"] - grouped["home_games"]).clip(lower=1)
    ).round(4)
    grouped["season"] = season
    grouped["avg_points"] = grouped["avg_points"].round(1)

    return grouped[["team_name", "season", "total_games", "wins", "win_pct",
                     "home_win_pct", "away_win_pct", "avg_points"]]


def compute_mlb_team_stats(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """
    Process team.csv from seanlahman/the-history-of-baseball (Lahman database).
    Actual columns: year, team_id, w, l, g, r, ra (all lowercase).
    """
    # Support both Lahman column casings (lowercase in this dataset)
    col_map = {}
    for actual, canonical in [("year", "yearID"), ("team_id", "teamID"),
                               ("w", "W"), ("l", "L"), ("g", "G"), ("r", "R"), ("ra", "RA")]:
        if actual in df.columns:
            col_map[actual] = canonical
    df = df.rename(columns=col_map)

    required = {"yearID", "team_id" if "team_id" in df.columns else "teamID", "W", "L", "G", "R", "RA"}
    # After rename, check canonical names
    if not {"yearID", "W", "L", "G", "R", "RA"}.issubset(df.columns):
        return pd.DataFrame()

    # team_id column may be named team_id or teamID depending on rename
    team_col = "teamID" if "teamID" in df.columns else "team_id"

    season_df = df[df["yearID"] == season].copy()
    if season_df.empty:
        return pd.DataFrame()

    season_df = season_df.groupby(team_col).first().reset_index()
    season_df["win_pct"] = (season_df["W"] / season_df["G"].clip(lower=1)).round(4)
    season_df["run_diff_per_game"] = (
        (season_df["R"] - season_df["RA"]) / season_df["G"].clip(lower=1)
    ).round(3)
    season_df["season"] = season

    return season_df.rename(columns={
        team_col: "team_id", "W": "wins", "L": "losses",
        "R": "runs_scored", "RA": "runs_allowed", "G": "games"
    })[["team_id", "season", "games", "wins", "losses", "win_pct",
        "runs_scored", "runs_allowed", "run_diff_per_game"]]


def _clean_record(record: dict) -> dict:
    """
    Convert NaN/inf to None and numpy scalar types to native Python types.
    Supabase (PostgreSQL) rejects '48.0' for integer columns.
    """
    import math
    import numpy as np
    result = {}
    for k, v in record.items():
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            result[k] = None
        elif isinstance(v, (np.integer,)):
            result[k] = int(v)
        elif isinstance(v, (np.floating,)):
            result[k] = None if math.isnan(float(v)) else round(float(v), 6)
        elif isinstance(v, float) and v == int(v) and abs(v) < 2**31:
            # e.g. 48.0 → 48 only when it's a whole number that fits integer
            result[k] = int(v)
        else:
            result[k] = v
    return result


def load_to_supabase(table: str, records: list[dict]) -> None:
    """Upsert records into a Supabase table."""
    import os
    from supabase import create_client
    url = os.environ.get("SUPABASE_URL", "")
    key = os.environ.get("SUPABASE_KEY", "")
    if not url or not key:
        print(f"[kaggle] SUPABASE_URL/KEY not set — skipping load into {table}")
        return
    if not records:
        print(f"[kaggle] No records to load into {table}")
        return
    client = create_client(url, key)
    cleaned = [_clean_record(r) for r in records]
    for i in range(0, len(cleaned), 500):
        batch = cleaned[i : i + 500]
        client.table(table).upsert(batch).execute()
    print(f"[kaggle] Loaded {len(cleaned)} rows into {table}")


def run_nba_pipeline(seasons: list[int] | None = None) -> None:
    """Download NBA Kaggle data and load team summaries into Supabase."""
    dest = DATA_DIR / "nba"
    download_dataset("eoinamoore/historical-nba-data-and-player-box-scores", dest)
    # TeamStatistics.csv has per-game results with home/win/teamScore columns
    csv_path = dest / "TeamStatistics.csv"
    if not csv_path.exists():
        csv_path = next(dest.glob("*[Tt]eam*[Ss]tat*.csv"), None)
    if not csv_path or not csv_path.exists():
        print(f"[kaggle] NBA: TeamStatistics.csv not found. Files: {[f.name for f in dest.glob('*.csv')]}")
        return
    df = pd.read_csv(csv_path, low_memory=False)
    # Derive available seasons from dates in the data
    df["_season"] = df["gameDateTimeEst"].apply(_nba_season_from_date)
    available = sorted(df["_season"].dropna().unique().astype(int))
    available = [s for s in available if s > 2010]
    target_seasons = seasons or available[-5:]
    print(f"[kaggle] NBA: processing seasons {target_seasons}")
    all_records: list[dict] = []
    for season in target_seasons:
        stats = compute_nba_team_stats(df, season)
        if not stats.empty:
            all_records.extend(stats.where(stats.notna(), other=None).to_dict("records"))
    load_to_supabase("nba_historical_stats", all_records)


def run_mlb_pipeline(seasons: list[int] | None = None) -> None:
    """Download MLB Kaggle data and load team summaries into Supabase."""
    dest = DATA_DIR / "mlb"
    download_dataset("seanlahman/the-history-of-baseball", dest)
    # Lahman dataset uses team.csv (lowercase), not Teams.csv
    teams_csv = dest / "team.csv"
    if not teams_csv.exists():
        teams_csv = next(dest.glob("[Tt]eam.csv"), None)
    if not teams_csv or not teams_csv.exists():
        print(f"[kaggle] MLB: team.csv not found. Files: {[f.name for f in dest.glob('*.csv')][:10]}")
        return
    df = pd.read_csv(teams_csv, low_memory=False)
    # Detect year column (Lahman uses lowercase 'year')
    year_col = "year" if "year" in df.columns else "yearID"
    available = sorted(df[year_col].dropna().unique().astype(int))
    target_seasons = seasons or available[-10:]
    print(f"[kaggle] MLB: processing seasons {target_seasons}")
    all_records: list[dict] = []
    for season in target_seasons:
        stats = compute_mlb_team_stats(df, season)
        if not stats.empty:
            all_records.extend(stats.where(stats.notna(), other=None).to_dict("records"))
    load_to_supabase("mlb_historical_stats", all_records)


if __name__ == "__main__":
    print("Running NBA pipeline...")
    run_nba_pipeline()
    print("Running MLB pipeline...")
    run_mlb_pipeline()
    print("Done.")
