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
# Run today's picks (saves to DB + exports Excel + syncs Google Sheets)
python run_daily.py

# Dry run — shows picks without saving anything
python run_daily.py --dry-run

# Cloud mode — skips SQLite, writes to Supabase + Google Sheets.
# Nothing schedules this any more; kept for manual/cloud use.
python run_daily.py --cloud

# Open the Streamlit dashboard
bash scripts/start_dashboard.sh
# or: source .venv/bin/activate && streamlit run dashboard/app.py

# Set up Google Sheets auth (one-time)
python scripts/setup_google_sheets.py

# Run all tests
python -m pytest tests/ -v

# Run a single test file
python -m pytest tests/test_edge.py -v

# Run a single test by name
python -m pytest tests/test_edge.py::test_ev_positive -v

# Generate calibration multipliers after enough graded bets exist
python scripts/calibrate_models.py

# Walk-forward validation + fit of the MLB alpha calibration map (report-only)
python scripts/fit_calibration.py
```

## Architecture

The pipeline runs left-to-right on every `run_daily.py` execution:

```
pipeline/ → analysis/ → agents/ → tracker/ → notifications/
```

### 1. Data Pipeline (`pipeline/`)

Each module is a self-contained fetcher returning dataclasses — never raw dicts. All API calls are wrapped in `try/except` and return empty lists on failure so a broken source never crashes the pipeline.

- `odds.py` — The Odds API (500 free credits/month). `OddsClient.get_odds(sport_key)` → `list[OddsGame]`
- `optic_odds.py` — **Primary source for UFC, Tennis, Soccer, and player props.** `OpticOddsClient.build_sport_payload(sport_key)` → enriched dict. Requires `OPTIC_ODDS_API_KEY`.
- `espn.py` — ESPN hidden API (no key). Injuries, schedules, news RSS.
- `nba.py`, `mlb.py`, `nfl.py` — Sport-specific stat fetchers using `nba_api`, `MLB-StatsAPI`, `nflreadpy`. NBA detects back-to-back games automatically.
- `weather.py` — Open-Meteo (no key). Keyed by stadium name → (lat, lon) in `STADIUMS` dict.

### 2. Analysis Models (`analysis/`)

Pure functions — no I/O, no API calls.

- `edge.py` — Core math: `calculate_ev()`, `vig_adjusted_prob()`, `has_edge()`
- `bankroll.py` — `BankrollState` + `kelly_fraction()` + `size_bet()` (25% fractional Kelly, capped 1–3%) + `is_drawdown_halted()` (20% stop-loss)
- `calibration.py` — Two independent mechanisms. (1) Legacy per-context multipliers, empty by default. (2) The live calibration stage: `calibrate_alpha(sport, alpha)` maps a model probability through a fitted monotone curve loaded from `analysis/calibration_maps/<sport>.json`. Fails open to the identity — no map means pricing is unchanged — and `None` (abstention) always passes through untouched. Fit the map with `scripts/fit_calibration.py`; see `docs/superpowers/plans/2026-08-14-calibration-live-pricing.md`.
- `nba_model.py`, `mlb_model.py`, etc. — Sport-specific edge detection with domain logic
- `f1_model.py` — F1 race winner + podium finish edge model. Grid position → historical win/podium rates, championship form multipliers. Activates only on race weekends.

### 3. Agent Layer (`agents/`)

Two-tier Claude architecture:

- `sport_agents.py` — `claude-haiku-4-5` per sport. Receives structured payload + sport context from `prompts.py`. Returns JSON candidate picks.
- `orchestrator.py` — `claude-opus-4-7`. Enforces 4% EV minimum, max 2 picks/sport, max 4 total, Kelly sizing. Returns final picks.
- `chat_agent.py` — Interactive Q&A for Telegram. Fetches live odds + ESPN news, applies strategy rules, answers game questions.
- `prompts.py` — `SPORT_CONTEXTS` dict with analysis rules per sport.
- `tracing.py` — Optional Langfuse tracing wrapper. Must remain best-effort so tracing failures never break picks.

### 4. Tracker (`tracker/`)

- `models.py` — Pydantic v2 models: `Pick`, `Bet`, `BankrollSnapshot`
- `database.py` — SQLite at `data/bets.db`. `DB_PATH` monkeypatched in tests to `tmp_path`.
- `excel_export.py` — Local Excel: `data/betting_tracker_YYYY-MM-DD.xlsx`
- `clv_export.py` — CLV-format Excel matching `docs/reference/OnePage_EV_Kelly_CLV.xlsx` template
- `sheets_export.py` — Google Sheets sync, called from the LOCAL path: `run_daily` writes picks, `scripts/auto_grade.py` writes results. Auth resolves `GOOGLE_SERVICE_ACCOUNT_B64` first, then `credentials/google_token.json`; this Mac uses the env var (verified 2026-08-15), so the 'local means OAuth token' split in older notes is wrong. Creates 8 tabs: All Sports, NBA, MLB, NFL, MMA, Tennis, Soccer, Summary.
- `supabase_db.py` — Cloud persistence for `--cloud` mode only. Nothing schedules `--cloud` since the Trigger.dev project was retired (2026-08-15); the launchd jobs all run local mode.

### 5. Monitor (`monitor/`)

- `line_monitor.py` — Checks pending bets for line movement and injury news every 2 hours. Silent if nothing actionable.

### 6. Notifications (`notifications/`)

- `sender.py` — All outbound Telegram messages. Formatters + async send via `python-telegram-bot`. Uses `AMILLI_BOT_TOKEN` / `AMILLI_CHAT_ID`.
- `bet_logger.py` — Parses "placed X at Y for $Z" messages from Telegram and logs to Google Sheets.

### 7. Dashboard (`dashboard/app.py`)

Streamlit app. Three tabs: Performance (bankroll chart + sport P&L), All Bets (styled table), Grade Bets (manual result entry). Export to Excel in sidebar.

### 8. Scheduling — LOCAL ONLY (launchd)

**There is no cloud scheduler. The `trigger/` directory was deleted 2026-08-15.**

Production runs entirely from this checkout on the Mac via five launchd jobs
(`scripts/launchd/*.plist`, installed by `scripts/install_launchd.sh`). Times
are the Mac's LOCAL clock — launchd has no timezone field:

| Job | Local time | Action |
|---|---|---|
| `com.amilli.picks-morning` | 07:00 daily | `run_daily.py` — picks, digest, Sheets sync |
| `com.amilli.digest-noon` | 09:00 daily | `run_daily.py` — second pass, idempotency-guarded |
| `com.amilli.close-capture` | 15:45 daily | `capture_closing.py` — CLV close leg (silent) |
| `com.amilli.autograde-nightly` | 22:30 daily | `auto_grade.py` — grade, snapshot, Sheets results |
| `com.amilli.weekly-summary` | Mon 07:30 | `weekly_summary.py` |

Logs live in `~/Library/Logs/amilli/` — never move them under `~/Documents`,
which TCC blocks, silently killing the jobs.

#### Why the Trigger.dev project was retired

Eleven tasks ran in parallel with the local jobs against the same API quotas
and the same Telegram chat. They duplicated work, ignored `ENABLED_SPORTS`
(so they messaged about sports disabled locally), and one — `amilli-daily-picks`
— had been erroring daily since deploy on an `API_BASE_URL` that was never set.

Deleting this directory does NOT stop a deployed Trigger.dev project: it keeps
running its last deployed version. Retiring it requires archiving the project
in the dashboard, or deploying a build without the tasks. The code is removed
here so a future `npm run deploy` cannot resurrect them; recover it from git
history if the interactive Telegram bot (`amilli-telegram-poll`, the only
capability with no local equivalent) is ever wanted back.

## Configuration

All constants in `config.py` (loaded from `.env`):

| Constant | Default | Meaning |
|----------|---------|---------|
| `MIN_EV_THRESHOLD` | 0.04 | Minimum 4% EV required |
| `MIN_UNIT_PCT` | 0.01 | Floor bet size: 1% of bankroll |
| `MAX_UNIT_PCT` | 0.03 | Ceiling bet size: 3% of bankroll |
| `STOP_LOSS_PCT` | 0.20 | 20% drawdown halts all picks |
| `MAX_DAILY_EXPOSURE_PCT` | 0.10 | Max 10% of bankroll per day |
| `ORCHESTRATOR_MODEL` | `claude-opus-4-7` | Final pick selection |
| `SUBAGENT_MODEL` | `claude-haiku-4-5-20251001` | Per-sport analysis |

## API Keys (`.env`)

| Key | Source | Used by |
|-----|--------|---------|
| `ANTHROPIC_API_KEY` | console.anthropic.com | `agents/` |
| `ODDS_API_KEY` | the-odds-api.com | `pipeline/odds.py` |
| `OPTIC_ODDS_API_KEY` | opticodds.com | `pipeline/optic_odds.py` |
| `AMILLI_BOT_TOKEN` | @BotFather on Telegram | `notifications/sender.py` |
| `AMILLI_CHAT_ID` | 1948991814 | `notifications/sender.py` |
| `GOOGLE_SHEET_ID` | Google Sheets URL | `tracker/sheets_export.py` |
| `GOOGLE_SERVICE_ACCOUNT_B64` | Google Cloud service account | `tracker/sheets_export.py` (cloud) |
| `SUPABASE_URL` | Supabase project URL | `tracker/supabase_db.py` (`--cloud` only) |
| `SUPABASE_KEY` | Supabase anon/service role key | `tracker/supabase_db.py` (`--cloud` only) |
| `LANGFUSE_PUBLIC_KEY` | Langfuse project API key | Python tracing |
| `LANGFUSE_SECRET_KEY` | Langfuse project API key | Python tracing |
| `LANGFUSE_BASE_URL` | Langfuse region URL | `https://us.cloud.langfuse.com` for US region |

## Adding a New Sport

1. Add fetcher in `pipeline/<sport>.py` returning a dict with `"games"` key
2. Add model in `analysis/<sport>_model.py` using `edge.vig_adjusted_prob()` and `edge.calculate_ev()`
3. Add sport context to `agents/prompts.py:SPORT_CONTEXTS`
4. Add `build_<sport>_payload()` in `run_daily.py` and wire into `main()`
5. Add Optic Odds identifiers to `pipeline/optic_odds.py:SPORT_LEAGUES`

## Test Patterns

Tests use `monkeypatch` to redirect `tracker.database.DB_PATH` to `tmp_path` — never touches `data/bets.db`. Integration tests in `test_integration.py` verify the full edge→Kelly→orchestrator chain with no API calls.

## Folder Reference

```
pipeline/       data fetchers (odds, ESPN, NBA, MLB, NFL, F1, weather)
analysis/       pure math (EV, Kelly, 7 sport models incl. F1)
agents/         Claude AI (orchestrator, sport agents, chat agent)
tracker/        SQLite DB, Excel/Sheets export
monitor/        line movement + injury checking
notifications/  Telegram sender + bet logger
dashboard/      Streamlit UI
scripts/        one-off utilities (Google Sheets setup, dashboard launcher, calibration)
supabase/       migrations for cloud schema changes
tests/          pytest suite
docs/
  plans/        implementation plans
  project/      context, audit, decisions, next steps
  reference/    OnePage_EV_Kelly_CLV.xlsx template
data/           runtime output — gitignored (SQLite, Excel files)
credentials/    gitignored (Google auth files)
```
