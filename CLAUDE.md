# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Environment Setup

All commands must run inside the virtual environment:

```bash
source .venv/bin/activate
```

Create it fresh if it doesn't exist:

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```

## Common Commands

```bash
# Run today's picks (saves to DB + exports Excel)
python run_daily.py

# Dry run — shows picks without saving anything
python run_daily.py --dry-run

# Open the Streamlit dashboard (tracks bets, grades results, exports Excel)
bash start_dashboard.sh
# or: source .venv/bin/activate && streamlit run dashboard/app.py

# Export Excel tracker manually
python tracker/excel_export.py

# Start the 8am daily automation
python scheduler/cron_runner.py

# Run all tests
python -m pytest tests/ -v

# Run a single test file
python -m pytest tests/test_edge.py -v

# Run a single test by name
python -m pytest tests/test_edge.py::test_ev_positive -v
```

## Architecture

The pipeline runs left-to-right on every `run_daily.py` execution:

```
data_pipeline/ → analysis/ → agents/ → tracker/ → dashboard/
```

### 1. Data Pipeline (`data_pipeline/`)

Each module is a self-contained fetcher that returns dataclasses — never dicts directly. All API calls are wrapped in `try/except` and return empty lists on failure so a broken data source never crashes the pipeline.

- `odds.py` — The Odds API (500 free credits/month). Fetches moneyline, spread, and total for all sportsbooks. `OddsClient.get_odds(sport_key)` returns `list[OddsGame]`.
- `optic_odds.py` — **Primary source for UFC, Tennis, Soccer, and player props.** Uses Optic Odds REST API (`https://api.opticodds.com/api/v3`, `X-Api-Key` header). `OpticOddsClient.build_sport_payload(sport_key)` returns a fully enriched dict ready for the agent layer. Requires `OPTIC_ODDS_API_KEY` in `.env`.
- `espn.py` — ESPN hidden API (no key required). Used for injuries, schedules, and news RSS.
- `nba.py`, `mlb.py`, `nfl.py` — Sport-specific stat fetchers using `nba_api`, `MLB-StatsAPI`, and `nflreadpy` respectively. NBA fetcher detects back-to-back games automatically.
- `weather.py` — Open-Meteo (no key required). Keyed by stadium name → (lat, lon) lookup in `STADIUMS` dict.

### 2. Analysis Models (`analysis/`)

Pure functions — no I/O, no API calls. All take win probabilities and odds as floats/ints.

- `edge.py` — Core math: `calculate_ev()`, `vig_adjusted_prob()`, `has_edge()`. Everything else builds on these.
- `bankroll.py` — `BankrollState` dataclass + `kelly_fraction()` + `size_bet()` (25% fractional Kelly, capped 1–3% of bankroll) + `is_drawdown_halted()` (halts at 20% drawdown).
- `nba_model.py`, `mlb_model.py`, etc. — Sport-specific edge detection. Each imports from `edge.py` and adds domain logic (B2B fades, park factors, xFIP scoring, Poisson xG, surface adjustments).

### 3. Agent Layer (`agents/`)

Two-tier Claude architecture:

- **Sport sub-agents** (`sport_agents.py`) — `claude-haiku-4-5` per sport. Each receives structured data payload + sport-specific context from `prompts.py:SPORT_CONTEXTS`. Returns a JSON array of candidate picks.
- **Orchestrator** (`orchestrator.py`) — `claude-opus-4-7`. Receives all candidates + bankroll state. Enforces minimum 4% EV, max 2 picks per sport, max 4 total picks. Applies Kelly sizing (pre-calculated) and adds reasoning. Returns final picks as a JSON array.

Both agents are built to return safe fallbacks (top-EV candidates) if the API key is missing or the Claude call fails.

### 4. Tracker (`tracker/`)

- `models.py` — Pydantic v2 models: `Pick`, `Bet`, `BankrollSnapshot`.
- `database.py` — SQLite at `data/bets.db`. `DB_PATH` is monkeypatched in tests to a tmp path. Tables: `picks`, `bets`, `bankroll_snapshots`.
- `excel_export.py` — Generates `data/betting_tracker_YYYY-MM-DD.xlsx` with three sheets: All Bets (color-coded), Summary, By Sport. Called automatically at end of each live `run_daily.py` run.

### 5. Dashboard (`dashboard/app.py`)

Streamlit app. Three tabs: Performance (bankroll chart + sport P&L bar), All Bets (styled table), Grade Bets (manual result entry). Export to Excel button in sidebar. Must be run from the venv — use `start_dashboard.sh`.

## Configuration

All constants live in `config.py` (loaded from `.env`). Key values:

| Constant | Default | Meaning |
|---|---|---|
| `MIN_EV_THRESHOLD` | 0.04 | Minimum 4% EV required for a pick |
| `MIN_UNIT_PCT` | 0.01 | Floor bet size: 1% of bankroll |
| `MAX_UNIT_PCT` | 0.03 | Ceiling bet size: 3% of bankroll |
| `STOP_LOSS_PCT` | 0.20 | 20% drawdown halts all picks |
| `MAX_DAILY_EXPOSURE_PCT` | 0.10 | Max 10% of bankroll per day |
| `ORCHESTRATOR_MODEL` | `claude-opus-4-7` | Final pick selection |
| `SUBAGENT_MODEL` | `claude-haiku-4-5-20251001` | Per-sport analysis |

## API Keys (`.env`)

| Key | Source | Used by |
|---|---|---|
| `ODDS_API_KEY` | the-odds-api.com | `data_pipeline/odds.py` |
| `ANTHROPIC_API_KEY` | console.anthropic.com | `agents/` |
| `OPTIC_ODDS_API_KEY` | opticodds.com (contact sales) | `data_pipeline/optic_odds.py` |

Optic Odds also has an MCP server for Claude — ask their sales team for the MCP Integration Guide when getting your API key.

## Adding a New Sport

1. Add a fetcher in `data_pipeline/<sport>.py` that returns a dict with a `"games"` key.
2. Add an analysis model in `analysis/<sport>_model.py` using `edge.vig_adjusted_prob()` and `edge.calculate_ev()`.
3. Add sport context to `agents/prompts.py:SPORT_CONTEXTS`.
4. Add a `build_<sport>_payload()` function in `run_daily.py` and wire it into `main()`.
5. Add the Optic Odds sport/league identifiers to `data_pipeline/optic_odds.py:SPORT_LEAGUES`.

## Test Patterns

Tests use `monkeypatch` to redirect `tracker.database.DB_PATH` to a `tmp_path` fixture — never touch `data/bets.db` in tests. The integration tests in `test_integration.py` verify the full edge→Kelly→orchestrator chain with no API calls (ANTHROPIC_API_KEY is unset in test environment).
