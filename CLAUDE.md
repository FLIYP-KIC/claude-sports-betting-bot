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
- `espn.py` — ESPN hidden API (no key). Injuries, schedules, news RSS.
- `nba.py`, `mlb.py` — Sport-specific stat fetchers using `nba_api` and `MLB-StatsAPI`. NBA detects back-to-back games automatically. The NFL fetcher was deleted 2026-08-16 (it called a nflreadpy function that does not exist); the real one arrives with the NFL build.
- `weather.py` — Open-Meteo (no key). Keyed by stadium name → (lat, lon) in `STADIUMS` dict.

### 2. Analysis Models (`analysis/`)

Pure functions — no I/O, no API calls.

- `edge.py` — Core math: `calculate_ev()`, `vig_adjusted_prob()`, `has_edge()`
- `bankroll.py` — `BankrollState` + `kelly_fraction()` + `size_bet()` (25% fractional Kelly, capped 1–3%) + `is_drawdown_halted()` (20% stop-loss)
- `calibration.py` — Two independent mechanisms. (1) Legacy per-context multipliers, empty by default. (2) The live calibration stage: `calibrate_alpha(sport, alpha)` maps a model probability through a fitted monotone curve loaded from `analysis/calibration_maps/<sport>.json`. Fails open to the identity — no map means pricing is unchanged — and `None` (abstention) always passes through untouched. Fit the map with `scripts/fit_calibration.py`; see `docs/superpowers/plans/2026-08-14-calibration-live-pricing.md`.
- `mlb_alpha.py` — the MLB alpha: log5 team strength, HFA, starter/bullpen FIP. Abstains (returns `None`) rather than guessing.
- `budget.py` / `budget_state.py` — Odds API credit budget: month pacing, per-sport apportionment, per-phase reserve. See §Credit budget.

### 3. Agent Layer (`agents/`)

**No LLM is in the probability path.** Pricing is deterministic (anchor → alpha →
blend → gate); the models below only filter, annotate, and explain. The per-sport
LLM candidate generator (`sport_agents.py`) was deleted 2026-08-17.

- `orchestrator.py` — `claude-opus-4-7`. Enforces 4% EV minimum, max 2 picks/sport, max 4 total, Kelly sizing. Returns final picks.
- `chat_agent.py` — Interactive Q&A for Telegram. Fetches live odds + ESPN news, applies strategy rules, answers game questions.
- `prompts.py` — `ORCHESTRATOR_SYSTEM`, the orchestrator's system prompt. `SPORT_CONTEXTS` and `SPORT_AGENT_SYSTEM` went with `sport_agents.py` (2026-08-17).
- `tracing.py` — Optional Langfuse tracing wrapper. Must remain best-effort so tracing failures never break picks.

### 4. Tracker (`tracker/`)

- `models.py` — Pydantic v2 models: `Pick`, `Bet`, `BankrollSnapshot`
- `database.py` — SQLite at `data/bets.db`. `DB_PATH` monkeypatched in tests to `tmp_path`.
- `excel_export.py` — Local Excel: `data/betting_tracker_YYYY-MM-DD.xlsx`
- `clv_export.py` — CLV-format Excel matching `docs/reference/OnePage_EV_Kelly_CLV.xlsx` template
- `model_evaluations` (table, in `database.py`) — **every game the engine
  priced, bet or not**: morning anchor, raw + calibrated alpha, `p_final`, the
  `w` and calibration map in force, the closing anchor, and the outcome.
  `odds_snapshots` cannot serve this purpose — it records only games that
  became picks, a sample selected on `|p_final − anchor|`, the exact quantity
  `BLEND_WEIGHTS` controls, so it can never fit `w` at any size. Written by
  `run_daily.build_mlb_candidates` (before the gate), closed by
  `scripts/capture_closing.py`, graded by `scripts/auto_grade.py`. Capture is
  best-effort by contract: instrumentation must never stop the pick run.
  Sizing is measured and sobering — see
  `docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md` §2.
- `sheets_export.py` — Google Sheets sync, called from the LOCAL path: `run_daily` writes picks, `scripts/auto_grade.py` writes results. Auth resolves `GOOGLE_SERVICE_ACCOUNT_B64` first, then `credentials/google_token.json`; this Mac uses the env var (verified 2026-08-15), so the 'local means OAuth token' split in older notes is wrong. Creates 5 tabs: All Sports, NBA, MLB, NFL, Summary. The MMA/Tennis/Soccer tabs stopped being created 2026-08-17 with those sports; `setup_sheet_tabs()` only ever creates, so any existing tabs and their history are untouched.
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

Production runs entirely from this checkout on the Mac via launchd
(`scripts/launchd/*.plist`, installed by `scripts/install_launchd.sh`). All
**nine** committed plists are loaded, and each installed copy is byte-identical
to the one in this repo — verified 2026-08-24 with `launchctl list` and a
`diff` of every plist against `~/Library/LaunchAgents/`. Times are the Mac's
LOCAL clock — launchd has no timezone field, so the ET targets are
hand-converted in each plist's header:

| Job | Local time | Action |
|---|---|---|
| `com.amilli.picks-morning` | 07:00 daily | `run_daily.py` — picks, digest, Sheets sync |
| `com.amilli.nfl-capture` | 08:00 daily | `nfl_capture.py` — Tier B snapshots |
| `com.amilli.nfl-futures` | 08:15 daily | `nfl_futures_capture.py` — Super Bowl futures, the Tier B market prior |
| `com.amilli.nfl-backup` | 08:30 daily | `backup_nfl_store.py` — verified mirror of `data/nfl/raw/` to iCloud |
| `com.amilli.close-capture-early` | 08:45 daily | `capture_closing.py` — the DAY-GAME close leg (11:45 ET, ahead of the 12:05 ET earliest first pitch) |
| `com.amilli.digest-noon` | 11:00 daily | `run_daily.py` — second pass, timed for confirmed MLB starters |
| `com.amilli.close-capture` | 15:45 daily | `capture_closing.py` — the NIGHT-GAME close leg (18:45 ET) |
| `com.amilli.autograde-nightly` | 22:30 daily | `auto_grade.py` — grade, snapshot, Sheets results |
| `com.amilli.weekly-summary` | Mon 07:30 | `weekly_summary.py` |

The three NFL jobs run back-to-back on purpose: capture writes the day's
snapshots, futures adds the market prior, and only then does the backup mirror
what is on disk. Backing up before the write would verify yesterday.

**There are TWO close-capture passes, and both are load-bearing.** A single
15:45 pass (18:45 ET) reaches only night games: measured 2026-09-07 over every
MLB bet ever placed, the 4 with no closing line were exactly the 4 day games
(first pitch 13:36–14:11 ET) and all 6 with one were night games. CLV — the
primary KPI — was missing on 40% of bets, and that 40% was a *selected*
subset. The 08:45 pass (11:45 ET) covers the day slate. Each pass spends one
call, so `ODDS_CLOSE_RESERVE` is 2; `tests/test_launchd_plists.py` pins that
the reserve covers every pass, because a short reserve starves the later one
silently.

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
| `AMILLI_BOT_TOKEN` | @BotFather on Telegram | `notifications/sender.py` |
| `AMILLI_CHAT_ID` | 1948991814 | `notifications/sender.py` |
| `GOOGLE_SHEET_ID` | Google Sheets URL | `tracker/sheets_export.py` |
| `GOOGLE_SERVICE_ACCOUNT_B64` | Google Cloud service account | `tracker/sheets_export.py` (cloud) |
| `SUPABASE_URL` | Supabase project URL | `tracker/supabase_db.py` (`--cloud` only) |
| `SUPABASE_KEY` | Supabase anon/service role key | `tracker/supabase_db.py` (`--cloud` only) |
| `LANGFUSE_PUBLIC_KEY` | Langfuse project API key | Python tracing |
| `LANGFUSE_SECRET_KEY` | Langfuse project API key | Python tracing |
| `LANGFUSE_BASE_URL` | Langfuse region URL | `https://us.cloud.langfuse.com` for US region |

## Credit budget (Odds API)

The free tier is **500 credits per calendar month**. One `get_odds()` call costs
**2 credits**; `GET /sports/` (the remaining-credits read) costs **0**. Both
measured, not inferred — see `scripts/probe_books.py`.

Enforcement lives **inside `OddsClient.get_odds()`**, not in a caller-side
helper. It used to sit in `run_daily._fetch_odds()`, which meant
`scripts/capture_closing.py` and `monitor/line_monitor.py` called the client
directly and spent credits under no guard at all. A guard a caller can skip is
not a guard.

How the daily allowance is derived:

1. `remaining_credits // days_left_in_month // ODDS_CREDITS_PER_CALL` → calls
   affordable today. The quota resets on the **calendar month**.
2. `apportion_calls()` splits that across sports by **largest-remainder
   (Hamilton)** apportionment, so the per-sport allowances sum to exactly the
   affordable total. Independent rounding does not — flooring each sport at one
   call let five sports take five calls when one was affordable.
3. Only sports that are **enabled AND in season** participate. An ineligible
   sport's share is redistributed, never sequestered.
4. Each sport's allowance splits by **phase**: `close` gets
   `ODDS_CLOSE_RESERVE` calls off the top, `picks` gets the rest. Without the
   reserve, picks-morning (07:00) took the whole allowance and close-capture
   (15:45) silently got nothing — killing CLV, the primary KPI.

`ODDS_CLOSE_RESERVE` is **2** since 2026-09-07 — one call per close pass (the
08:45 day-game leg and the 15:45 night leg). Above one affordable call the
reserve YIELDS rather than starve picks: it is capped at `total - 1`, so a
2-call day is picks 1 / close 1 rather than picks 0 / close 2. The documented
`total == 1 → picks gets 0` rule is unchanged.

Counts persist per `(sport, phase)` in `data/odds_budget.json` (gitignored)
because picks-morning, digest-noon, and close-capture are three separate
processes sharing one day's allowance. Writes go through `os.replace` so a
crash cannot leave a torn file that reads as a fresh allowance.

**Fails open** on an unreadable credit header: `None` means the header was
unavailable, not that the account is broke.

When a sport's total allowance is 1, the close reserve takes it and picks gets
0 — deliberately. Capturing the close on an existing bet is worth more than
adding a bet nobody can grade. The run warns loudly when this happens; the
remedy is more credits.

## Adding a New Sport

**Follow the MLB path — Anchor + Alpha + Gate. Do NOT create
`analysis/<sport>_model.py`.** Seven of those existed, all written against the
retired LLM pricing path, all with zero importers; they were deleted 2026-08-16.
The live architecture is deterministic and none of it goes through an LLM.

1. Fetcher in `pipeline/<sport>.py` returning dataclasses, never raw dicts.
   Wrap every API call so a failure returns empty rather than raising.
2. **Alpha model** in `analysis/<sport>_alpha.py` — an independent probability
   estimate. It MUST honor the abstention contract: return `None`, never a
   guess, when inputs are missing. `analysis/blend.py` reads `None` as w=0
   (pure market anchor → no divergence → no pick), which is what stops
   "no data" from becoming a bet. Copy `analysis/mlb_alpha.py`'s shape.
3. `config.SPORT_KEYS` — The Odds API sport key.
4. `config.SPORT_ACTIVE_MONTHS` — season months, so off-season costs nothing.
5. `config.ENABLED_SPORTS` — the single on/off switch. A sport not in this set
   is never fetched, scored, or reported.
6. `config.BLEND_WEIGHTS` — the alpha's weight in the logit blend. Absent or
   0.0 means pure market anchor, which can never diverge from the books and so
   produces no picks. That is the correct default until the alpha is fitted.
7. **`config.ODDS_SPORT_ALLOCATION`** — share of the daily API credit budget.
   A sport absent from this map gets zero calls. Rebalance the existing shares;
   they are relative weights, so they need not sum to 1.0.
8. `build_<sport>_candidates()` in `run_daily.py`, modeled on
   `build_mlb_candidates()`: fetch odds → devig to a consensus anchor →
   compute alpha → `calibration.calibrate_alpha()` → `blend.logit_blend()` →
   `decision.evaluate_game()`. Wire it into `main()`.
9. Fit a calibration map with `scripts/fit_calibration.py` once enough graded
   games exist. Until then pricing runs uncalibrated, which the run digest
   reports explicitly.
10. Grading: `scripts/auto_grade.py` must support the sport, and the pipeline
    must emit odds snapshots, or picks can never be graded or CLV-measured.
    A sport without both legs produces permanently-pending bets — that is why
    F1 was dropped.

## Test Patterns

Tests use `monkeypatch` to redirect `tracker.database.DB_PATH` to `tmp_path` — never touches `data/bets.db`. Integration tests in `test_integration.py` verify the full edge→Kelly→orchestrator chain with no API calls.

## Folder Reference

```
pipeline/       data fetchers (odds, ESPN, NBA, MLB, weather)
analysis/       pure math (EV, Kelly, blend, calibration, credit budget, MLB alpha)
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
