# Phase C: Data Sources Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate 3 layers of sharper data: (1) Novig/ProphetX/DraftKings odds APIs for better EV calculation, (2) Kaggle NBA/MLB historical datasets loaded into Supabase, (3) expanded nba_api stats feeding into the NBA model.

**Architecture:** Layer 1 adds sources to existing `trigger/src/lib/odds.ts`. Layer 2 is a one-time Python ETL script (`pipeline/kaggle_loader.py`) that downloads Kaggle CSVs and loads team-level summaries into Supabase. Layer 3 expands `pipeline/nba.py` with advanced stats and wires them into `analysis/nba_model.py`.

**Tech Stack:** TypeScript (Layer 1), Python/pandas/kaggle SDK (Layer 2), nba_api/Python (Layer 3), Supabase (storage), pytest (tests)

**Prerequisite:** Phase A and Phase B complete. `OPTIC_ODDS_API_KEY` must be obtained from opticodds.com and set in `.env` and trigger.dev environment variables.

---

## File Map

| Action | File | Change |
|--------|------|--------|
| Modify | `trigger/src/lib/odds.ts` | Add `fetchNovigOdds()`, `fetchDraftKingsMovement()` |
| Modify | `trigger/src/lib/claude.ts` | Accept `consensusSignal` field in pick context |
| Create | `pipeline/kaggle_loader.py` | Download + process + load Kaggle datasets to Supabase |
| Modify | `tracker/supabase_db.py` | Add `nba_historical_stats` and `mlb_historical_stats` table writes |
| Modify | `pipeline/nba.py` | Add advanced stats: team ratings, pace, last-10, home/away splits |
| Modify | `analysis/nba_model.py` | Consume new nba_api fields in win probability calculation |
| Modify | `.env.example` | Add `OPTIC_ODDS_API_KEY`, `KAGGLE_USERNAME`, `KAGGLE_KEY` |
| Modify | `requirements.txt` | Add `kaggle` package |
| Create | `tests/test_kaggle_loader.py` | Unit tests for data processing functions |

---

## Task 1: Update .env.example and requirements.txt

**Files:**
- Modify: `.env.example`
- Modify: `requirements.txt`

- [ ] **Step 1: Add new keys to .env.example**

Open `.env.example`. Add these lines in the API keys section:

```bash
# Sharp odds sources (via Optic Odds — get key at opticodds.com)
OPTIC_ODDS_API_KEY=your_optic_odds_key_here

# Kaggle datasets (get from kaggle.com/settings → API → Create New Token)
KAGGLE_USERNAME=your_kaggle_username
KAGGLE_KEY=your_kaggle_api_key
```

- [ ] **Step 2: Add kaggle to requirements.txt**

Open `requirements.txt`. Add:

```
kaggle>=1.6.0
```

- [ ] **Step 3: Install kaggle package**

```bash
source .venv/bin/activate && pip install kaggle 2>&1
```

Expected: `Successfully installed kaggle-1.6.x`

- [ ] **Step 4: Commit**

```bash
git add .env.example requirements.txt
git commit -m "chore: add Optic Odds and Kaggle env vars + kaggle dependency"
```

---

## Task 2: Add Novig odds source to odds.ts (Layer 1)

Novig is available via Optic Odds API. It provides no-vig (juice-free) prices which give the true implied probability without bookmaker markup.

**Files:**
- Modify: `trigger/src/lib/odds.ts`

- [ ] **Step 1: Add NovigOdds interface and fetchNovigOdds() to odds.ts**

Open `trigger/src/lib/odds.ts`. After the `OddsGame` interface (after line 17), add:

```typescript
export interface NovigLine {
  gameId:          string;
  homeTeam:        string;
  awayTeam:        string;
  commenceTime:    string;
  novigHomeProb:   number;  // true implied probability (no-vig), e.g. 0.54
  novigAwayProb:   number;
  novigHomeOdds:   number;  // American odds representation of novigHomeProb
  novigAwayOdds:   number;
}
```

After the `fetchOdds()` function (after line 43), add:

```typescript
const OPTIC_BASE = "https://api.opticodds.com/api/v3";

/**
 * Fetch no-vig lines from Novig via Optic Odds API.
 * Returns null for each game if Optic key not configured.
 * Novig prices remove bookmaker juice → gives true implied probability.
 */
export async function fetchNovigOdds(sportKey: string): Promise<NovigLine[]> {
  const key = process.env.OPTIC_ODDS_API_KEY;
  if (!key) return [];
  try {
    const res = await fetch(
      `${OPTIC_BASE}/fixtures/odds?` +
      `sport=${sportKey}&sportsbook=novig&odds_format=american&key=${key}`,
      { signal: AbortSignal.timeout(12_000) },
    );
    if (!res.ok) return [];
    const data: any = await res.json();
    const fixtures: any[] = data.data ?? [];
    return fixtures.flatMap((f: any) => {
      const markets: any[] = f.odds ?? [];
      const h2h = markets.find((m: any) => m.market_name === "moneyline");
      if (!h2h) return [];
      const home = h2h.outcomes?.find((o: any) => o.side === "home");
      const away = h2h.outcomes?.find((o: any) => o.side === "away");
      if (!home || !away) return [];

      // Convert American odds to decimal then to probability
      const toProb = (american: number): number =>
        american > 0
          ? 100 / (american + 100)
          : Math.abs(american) / (Math.abs(american) + 100);

      return [{
        gameId:        f.id ?? "",
        homeTeam:      f.home_team ?? "",
        awayTeam:      f.away_team ?? "",
        commenceTime:  f.start_date ?? "",
        novigHomeProb: parseFloat(toProb(home.american_odds).toFixed(4)),
        novigAwayProb: parseFloat(toProb(away.american_odds).toFixed(4)),
        novigHomeOdds: home.american_odds,
        novigAwayOdds: away.american_odds,
      }];
    });
  } catch {
    return [];
  }
}

/**
 * Build a lookup map: normalized team name -> NovigLine.
 * Used to enrich OddsGame objects with true implied probabilities.
 */
export function buildNovigMap(novigLines: NovigLine[]): Map<string, NovigLine> {
  const map = new Map<string, NovigLine>();
  for (const line of novigLines) {
    map.set(normalizeTeamName(line.homeTeam), line);
    map.set(normalizeTeamName(line.awayTeam), line);
  }
  return map;
}
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add trigger/src/lib/odds.ts
git commit -m "feat: add fetchNovigOdds() for no-vig true probability source"
```

---

## Task 3: Add DraftKings line movement detection (Layer 1)

DraftKings is the sharpest US sportsbook. When their line moves >1.5 points since market open, it signals sharp action.

**Files:**
- Modify: `trigger/src/lib/odds.ts`
- Modify: `trigger/src/line-check-amilli.ts`

- [ ] **Step 1: Add fetchDraftKingsLines() to odds.ts**

In `trigger/src/lib/odds.ts`, after `buildNovigMap()`, add:

```typescript
export interface DKLineSnapshot {
  gameId:       string;
  homeTeam:     string;
  awayTeam:     string;
  homeOdds:     number;
  awayOdds:     number;
  fetchedAt:    string; // ISO timestamp
}

/**
 * Fetch current DraftKings moneylines via Optic Odds.
 * Used for sharp action detection: DK moves first when sharp money comes in.
 */
export async function fetchDraftKingsLines(sportKey: string): Promise<DKLineSnapshot[]> {
  const key = process.env.OPTIC_ODDS_API_KEY;
  if (!key) return [];
  try {
    const res = await fetch(
      `${OPTIC_BASE}/fixtures/odds?` +
      `sport=${sportKey}&sportsbook=draftkings&odds_format=american&key=${key}`,
      { signal: AbortSignal.timeout(12_000) },
    );
    if (!res.ok) return [];
    const data: any = await res.json();
    const fetchedAt = new Date().toISOString();
    return (data.data ?? []).flatMap((f: any) => {
      const h2h = (f.odds ?? []).find((m: any) => m.market_name === "moneyline");
      if (!h2h) return [];
      const home = h2h.outcomes?.find((o: any) => o.side === "home");
      const away = h2h.outcomes?.find((o: any) => o.side === "away");
      if (!home || !away) return [];
      return [{
        gameId:    f.id ?? "",
        homeTeam:  f.home_team ?? "",
        awayTeam:  f.away_team ?? "",
        homeOdds:  home.american_odds,
        awayOdds:  away.american_odds,
        fetchedAt,
      }];
    });
  } catch {
    return [];
  }
}
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add trigger/src/lib/odds.ts
git commit -m "feat: add fetchDraftKingsLines() for sharp action detection"
```

---

## Task 4: Create kaggle_loader.py (Layer 2)

**Files:**
- Create: `pipeline/kaggle_loader.py`
- Create: `tests/test_kaggle_loader.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_kaggle_loader.py`:

```python
"""Tests for Kaggle data processing functions (no API calls)."""
import pandas as pd
import pytest


def test_compute_nba_team_stats_basic():
    from pipeline.kaggle_loader import compute_nba_team_stats

    # Minimal fake game log data
    df = pd.DataFrame({
        "TEAM_NAME": ["Lakers", "Lakers", "Warriors", "Warriors"],
        "GAME_DATE": ["2025-01-01", "2025-01-03", "2025-01-01", "2025-01-03"],
        "MATCHUP": ["LAL vs. GSW", "LAL @ BOS", "GSW @ LAL", "GSW vs. DEN"],
        "WL": ["W", "L", "L", "W"],
        "PTS": [120, 105, 100, 115],
        "SEASON_YEAR": [2025, 2025, 2025, 2025],
    })

    result = compute_nba_team_stats(df, season=2025)

    assert "Lakers" in result["team_name"].values
    assert "Warriors" in result["team_name"].values

    lakers = result[result["team_name"] == "Lakers"].iloc[0]
    assert lakers["total_games"] == 2
    assert lakers["wins"] == 1
    assert lakers["season"] == 2025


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
```

- [ ] **Step 2: Run to confirm failure**

```bash
source .venv/bin/activate && python -m pytest tests/test_kaggle_loader.py -v 2>&1
```

Expected: FAIL — `ModuleNotFoundError: No module named 'pipeline.kaggle_loader'`

- [ ] **Step 3: Create pipeline/kaggle_loader.py**

Create `pipeline/kaggle_loader.py`:

```python
"""
Kaggle Dataset Loader

Downloads NBA and MLB historical datasets from Kaggle, processes them into
team-level season summaries, and loads into Supabase historical stats tables.

One-time initial load + quarterly refresh. NOT called during pick generation.

Setup required:
  1. pip install kaggle
  2. Place ~/.kaggle/kaggle.json (from kaggle.com/settings → API)
     OR set env vars: KAGGLE_USERNAME, KAGGLE_KEY
"""
from __future__ import annotations

import os
import zipfile
from pathlib import Path

import pandas as pd

DATA_DIR = Path("data/kaggle")


# ── Download helpers ──────────────────────────────────────────────────────────

def _setup_kaggle_env() -> None:
    """Configure Kaggle credentials from env vars if JSON file not present."""
    kaggle_dir = Path.home() / ".kaggle"
    kaggle_json = kaggle_dir / "kaggle.json"
    if not kaggle_json.exists() and os.getenv("KAGGLE_USERNAME") and os.getenv("KAGGLE_KEY"):
        kaggle_dir.mkdir(exist_ok=True)
        kaggle_json.write_text(
            f'{{"username":"{os.getenv("KAGGLE_USERNAME")}","key":"{os.getenv("KAGGLE_KEY")}"}}'
        )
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


# ── NBA processing ─────────────────────────────────────────────────────────────

def compute_nba_team_stats(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """
    Process raw NBA game log DataFrame into team-level season summary.
    Expects columns: TEAM_NAME, GAME_DATE, MATCHUP, WL, PTS, SEASON_YEAR.
    Returns DataFrame with one row per team with summary stats.
    """
    season_df = df[df["SEASON_YEAR"] == season].copy()
    if season_df.empty:
        return pd.DataFrame()

    season_df["is_home"] = season_df["MATCHUP"].str.contains(" vs\.", regex=True)
    season_df["won"] = season_df["WL"] == "W"

    grouped = season_df.groupby("TEAM_NAME").agg(
        total_games=("WL", "count"),
        wins=("won", "sum"),
        home_games=("is_home", "sum"),
        home_wins=(
            "won",
            lambda x: (x & season_df.loc[x.index, "is_home"]).sum(),
        ),
        avg_points=("PTS", "mean"),
    ).reset_index()

    grouped.columns = ["team_name", "total_games", "wins", "home_games", "home_wins", "avg_points"]
    grouped["win_pct"] = (grouped["wins"] / grouped["total_games"]).round(4)
    grouped["home_win_pct"] = (grouped["home_wins"] / grouped["home_games"].clip(lower=1)).round(4)
    grouped["away_win_pct"] = (
        (grouped["wins"] - grouped["home_wins"]) /
        (grouped["total_games"] - grouped["home_games"]).clip(lower=1)
    ).round(4)
    grouped["season"] = season

    return grouped[["team_name", "season", "total_games", "wins", "win_pct",
                     "home_win_pct", "away_win_pct", "avg_points"]]


# ── MLB processing ─────────────────────────────────────────────────────────────

def compute_mlb_team_stats(df: pd.DataFrame, season: int) -> pd.DataFrame:
    """
    Process Lahman Teams.csv into team-level season summary.
    Expects columns: yearID, teamID, W, L, R, RA, G.
    Returns DataFrame with one row per team.
    """
    season_df = df[df["yearID"] == season].copy()
    if season_df.empty:
        return pd.DataFrame()

    season_df = season_df.groupby("teamID").first().reset_index()
    season_df["win_pct"] = (season_df["W"] / season_df["G"].clip(lower=1)).round(4)
    season_df["run_diff_per_game"] = ((season_df["R"] - season_df["RA"]) / season_df["G"].clip(lower=1)).round(3)
    season_df["season"] = season

    return season_df.rename(columns={"teamID": "team_id", "W": "wins", "L": "losses", "R": "runs_scored", "RA": "runs_allowed", "G": "games"})[
        ["team_id", "season", "games", "wins", "losses", "win_pct", "runs_scored", "runs_allowed", "run_diff_per_game"]
    ]


# ── Supabase loader ───────────────────────────────────────────────────────────

def load_to_supabase(table: str, records: list[dict]) -> None:
    """Upsert records into a Supabase table."""
    from tracker.supabase_db import get_client
    client = get_client()
    if not records:
        print(f"[kaggle] No records to load into {table}")
        return
    # Upsert in batches of 500
    for i in range(0, len(records), 500):
        batch = records[i : i + 500]
        client.table(table).upsert(batch).execute()
    print(f"[kaggle] Loaded {len(records)} rows into {table}")


# ── Main pipeline ─────────────────────────────────────────────────────────────

def run_nba_pipeline(seasons: list[int] | None = None) -> None:
    """Download NBA Kaggle data and load team summaries into Supabase."""
    dest = DATA_DIR / "nba"
    download_dataset("eoinamoore/historical-nba-data-and-player-box-scores", dest)

    # Look for the game logs CSV (dataset has multiple files)
    csv_path = next(dest.glob("*[Gg]ame*[Ll]og*.csv"), None) or next(dest.glob("*.csv"), None)
    if not csv_path:
        print("[kaggle] NBA: no CSV found in download")
        return

    df = pd.read_csv(csv_path, low_memory=False)
    required_cols = {"TEAM_NAME", "MATCHUP", "WL", "PTS", "SEASON_YEAR"}
    if not required_cols.issubset(df.columns):
        print(f"[kaggle] NBA CSV missing columns. Found: {list(df.columns)[:10]}")
        return

    target_seasons = seasons or sorted(df["SEASON_YEAR"].dropna().unique().astype(int))[-5:]
    all_records: list[dict] = []
    for season in target_seasons:
        stats = compute_nba_team_stats(df, season)
        all_records.extend(stats.to_dict("records"))

    load_to_supabase("nba_historical_stats", all_records)


def run_mlb_pipeline(seasons: list[int] | None = None) -> None:
    """Download MLB Kaggle data and load team summaries into Supabase."""
    dest = DATA_DIR / "mlb"
    download_dataset("seanlahman/the-history-of-baseball", dest)

    teams_csv = next(dest.glob("[Tt]eams.csv"), None) or next(dest.glob("*.csv"), None)
    if not teams_csv:
        print("[kaggle] MLB: no Teams.csv found")
        return

    df = pd.read_csv(teams_csv, low_memory=False)
    required_cols = {"yearID", "teamID", "W", "L", "R", "RA", "G"}
    if not required_cols.issubset(df.columns):
        print(f"[kaggle] MLB CSV missing columns. Found: {list(df.columns)[:10]}")
        return

    target_seasons = seasons or sorted(df["yearID"].dropna().unique().astype(int))[-10:]
    all_records: list[dict] = []
    for season in target_seasons:
        stats = compute_mlb_team_stats(df, season)
        all_records.extend(stats.to_dict("records"))

    load_to_supabase("mlb_historical_stats", all_records)


if __name__ == "__main__":
    print("Running NBA pipeline...")
    run_nba_pipeline()
    print("Running MLB pipeline...")
    run_mlb_pipeline()
    print("Done.")
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
source .venv/bin/activate && python -m pytest tests/test_kaggle_loader.py -v 2>&1
```

Expected: Both tests PASS.

- [ ] **Step 5: Commit**

```bash
git add pipeline/kaggle_loader.py tests/test_kaggle_loader.py
git commit -m "feat: add kaggle_loader pipeline for NBA/MLB historical stats"
```

---

## Task 5: Create Supabase historical stats tables

- [ ] **Step 1: Apply the migration via Supabase MCP**

Run this SQL in the Supabase dashboard (SQL Editor) for project `ikuuayarxwixhwusjdos`:

```sql
-- NBA historical team stats (populated by kaggle_loader.py)
CREATE TABLE IF NOT EXISTS nba_historical_stats (
  id              BIGSERIAL PRIMARY KEY,
  team_name       TEXT NOT NULL,
  season          INTEGER NOT NULL,
  total_games     INTEGER,
  wins            INTEGER,
  win_pct         REAL,
  home_win_pct    REAL,
  away_win_pct    REAL,
  avg_points      REAL,
  updated_at      TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE(team_name, season)
);

-- MLB historical team stats
CREATE TABLE IF NOT EXISTS mlb_historical_stats (
  id                  BIGSERIAL PRIMARY KEY,
  team_id             TEXT NOT NULL,
  season              INTEGER NOT NULL,
  games               INTEGER,
  wins                INTEGER,
  losses              INTEGER,
  win_pct             REAL,
  runs_scored         INTEGER,
  runs_allowed        INTEGER,
  run_diff_per_game   REAL,
  updated_at          TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE(team_id, season)
);
```

- [ ] **Step 2: Verify tables exist**

Run in Supabase SQL Editor:

```sql
SELECT table_name FROM information_schema.tables
WHERE table_schema = 'public' AND table_name IN ('nba_historical_stats', 'mlb_historical_stats');
```

Expected: 2 rows returned.

- [ ] **Step 3: Run the data load (requires Kaggle credentials)**

```bash
source .venv/bin/activate && python pipeline/kaggle_loader.py 2>&1
```

Expected: Downloads datasets to `data/kaggle/`, processes summaries, loads to Supabase. Takes 2–5 minutes on first run.

- [ ] **Step 4: Verify data loaded**

Run in Supabase SQL Editor:

```sql
SELECT team_name, season, wins, win_pct FROM nba_historical_stats ORDER BY season DESC, wins DESC LIMIT 10;
SELECT team_id, season, wins, win_pct FROM mlb_historical_stats ORDER BY season DESC, wins DESC LIMIT 10;
```

Expected: Rows with team names, seasons, and win percentages.

- [ ] **Step 5: Commit**

```bash
git add pipeline/kaggle_loader.py
git commit -m "data: initial kaggle NBA/MLB historical stats load to Supabase"
```

---

## Task 6: Expand nba_api stats in pipeline/nba.py (Layer 3)

**Files:**
- Modify: `pipeline/nba.py`
- Modify: `analysis/nba_model.py`

- [ ] **Step 1: Read current nba.py before editing**

```bash
cat pipeline/nba.py 2>&1
```

Note the existing functions before making changes.

- [ ] **Step 2: Add advanced team stats fetch to nba.py**

Open `pipeline/nba.py`. Add this function at the end of the file:

```python
from nba_api.stats.endpoints import teamdashboardbygeneralsplits, leaguedashteamstats


def fetch_team_advanced_stats(season: str = "2024-25") -> dict[str, dict]:
    """
    Fetch per-team advanced stats for the current season:
    offensive rating, defensive rating, pace, last 10 record, home/away splits.

    Returns a dict keyed by team_name (lowercase last word).
    Result is safe to cache — call once per day max.
    """
    import time
    result: dict[str, dict] = {}

    try:
        # General team stats: pace, off/def rating
        league_stats = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            measure_type_detailed="Advanced",
            per_mode_detailed="PerGame",
            timeout=30,
        )
        df = league_stats.get_data_frames()[0]

        for _, row in df.iterrows():
            team_key = row["TEAM_NAME"].split()[-1].lower()
            result[team_key] = {
                "team_name":        row["TEAM_NAME"],
                "off_rating":       round(float(row.get("OFF_RATING", 110)), 1),
                "def_rating":       round(float(row.get("DEF_RATING", 110)), 1),
                "pace":             round(float(row.get("PACE", 100)), 1),
                "net_rating":       round(float(row.get("NET_RATING", 0)), 1),
                "last_10_record":   None,  # populated below
                "home_win_pct":     None,
                "away_win_pct":     None,
            }

        time.sleep(0.6)  # NBA API rate limit

        # Home/away splits
        splits = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            measure_type_detailed="Base",
            per_mode_detailed="PerGame",
            location_nullable="Home",
            timeout=30,
        )
        home_df = splits.get_data_frames()[0]
        for _, row in home_df.iterrows():
            team_key = row["TEAM_NAME"].split()[-1].lower()
            if team_key in result:
                g = int(row.get("GP", 1))
                w = int(row.get("W", 0))
                result[team_key]["home_win_pct"] = round(w / max(g, 1), 3)

        time.sleep(0.6)

        away_splits = leaguedashteamstats.LeagueDashTeamStats(
            season=season,
            measure_type_detailed="Base",
            per_mode_detailed="PerGame",
            location_nullable="Road",
            timeout=30,
        )
        away_df = away_splits.get_data_frames()[0]
        for _, row in away_df.iterrows():
            team_key = row["TEAM_NAME"].split()[-1].lower()
            if team_key in result:
                g = int(row.get("GP", 1))
                w = int(row.get("W", 0))
                result[team_key]["away_win_pct"] = round(w / max(g, 1), 3)

    except Exception as e:
        print(f"[nba_api] fetch_team_advanced_stats error: {e}")

    return result
```

- [ ] **Step 3: Wire advanced stats into nba_model.py**

Open `analysis/nba_model.py`. Read the current file to understand the existing `calculate_nba_edge()` or equivalent function. Add at the top of the function that builds the analysis context:

```python
# Attempt to enrich with live advanced stats (best-effort, never blocks picks)
try:
    from pipeline.nba import fetch_team_advanced_stats
    adv_stats = fetch_team_advanced_stats()
    home_adv = adv_stats.get(home_team_key, {})
    away_adv = adv_stats.get(away_team_key, {})
    # Use net_rating difference as a win probability adjustment
    # A 5-point net rating advantage ≈ 2% win probability boost
    net_diff = home_adv.get("net_rating", 0) - away_adv.get("net_rating", 0)
    prob_adjustment = net_diff * 0.004  # 0.4% per net rating point
except Exception:
    prob_adjustment = 0.0
```

Then apply `prob_adjustment` to the model's `win_prob` calculation where appropriate (specific line depends on current nba_model.py implementation — read it first).

- [ ] **Step 4: Run full Python test suite**

```bash
source .venv/bin/activate && python -m pytest tests/ -v 2>&1
```

Expected: All tests pass.

- [ ] **Step 5: Commit**

```bash
git add pipeline/nba.py analysis/nba_model.py
git commit -m "feat: add advanced NBA stats (ratings, pace, splits) to nba_model.py"
```

---

## Task 7: Add ProphetX consensus signal (Layer 1)

ProphetX is a prediction market — it requires reviewing their API docs at docs.prophetx.co before implementing. This task establishes the integration pattern.

**Files:**
- Modify: `trigger/src/lib/odds.ts`

- [ ] **Step 1: Review ProphetX API documentation**

Visit docs.prophetx.co and find:
- Authentication method (API key, OAuth, etc.)
- Endpoint for getting current moneyline prices
- Response format for market prices

Note the auth method and base URL before continuing.

- [ ] **Step 2: Add ProphetX interface and fetch function to odds.ts**

Open `trigger/src/lib/odds.ts`. After `buildNovigMap()`, add:

```typescript
export interface ProphetXLine {
  eventId:      string;
  homeTeam:     string;
  awayTeam:     string;
  homeImpliedProb: number;  // market-implied probability 0–1
  awayImpliedProb: number;
}

/**
 * Fetch prediction market prices from ProphetX.
 * Returns [] if PROPHETX_API_KEY not configured.
 * Replace PROPHETX_BASE and auth header based on ProphetX docs.
 */
export async function fetchProphetXLines(sportSlug: string): Promise<ProphetXLine[]> {
  const key = process.env.PROPHETX_API_KEY;
  if (!key) return [];
  try {
    // TODO: Replace with actual ProphetX API endpoint from docs.prophetx.co
    const PROPHETX_BASE = "https://api.prophetx.co/v1";  // update after reading docs
    const res = await fetch(
      `${PROPHETX_BASE}/markets?sport=${sportSlug}&market_type=moneyline`,
      {
        headers: { "Authorization": `Bearer ${key}` },
        signal: AbortSignal.timeout(10_000),
      },
    );
    if (!res.ok) return [];
    const data: any = await res.json();
    // TODO: Map data.markets to ProphetXLine[] based on actual response shape
    return (data.markets ?? []).map((m: any) => ({
      eventId:          m.event_id ?? "",
      homeTeam:         m.home_team ?? "",
      awayTeam:         m.away_team ?? "",
      homeImpliedProb:  m.home_probability ?? 0.5,
      awayImpliedProb:  m.away_probability ?? 0.5,
    }));
  } catch {
    return [];
  }
}

/**
 * Check if ProphetX and Novig agree within 3 probability percentage points.
 * When they agree, the pick has a consensus signal — higher confidence.
 */
export function hasConsensus(
  novigProb: number,
  prophetxProb: number,
  thresholdPct = 0.03,
): boolean {
  return Math.abs(novigProb - prophetxProb) <= thresholdPct;
}
```

- [ ] **Step 3: Add PROPHETX_API_KEY to .env.example**

Open `.env.example`. Add:

```bash
PROPHETX_API_KEY=your_prophetx_key_here
```

- [ ] **Step 4: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 5: Commit**

```bash
git add trigger/src/lib/odds.ts .env.example
git commit -m "feat: add ProphetX consensus signal integration (stub — fill API URL from docs)"
```
