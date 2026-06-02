# Project Status — Claude Sports Betting Bot (FLIYP / amilli)

**Last updated:** 2026-05-23
**Branch:** `main`
**Project root:** `/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot`

> Single-source-of-truth reference for this project. Update this file at the end of every session and whenever a major decision, schema change, or scope shift lands. For current in-flight work see [active_task.md](./active_task.md).

---

## 1. What This Project Is

Automated multi-sport betting bot (**A-local architecture** as of 2026-05-23):

- Fetches odds + game/player data for NBA, MLB, NFL, UFC, F1, Tennis, Soccer
- Sport-specific analysis models compute vig-adjusted probability + EV per opportunity
- Claude **Haiku 4.5** per-sport sub-agents propose candidate picks
- Claude **Opus 4.7** orchestrator selects the final 1–N picks given bankroll state
- **One brain: Python.** Runs via local `launchd` cron on the always-on Mac mini (Trigger.dev retired)
- Picks saved to **Supabase** (cloud backup + dashboard source), exported to Excel + Google Sheets
- **Telegram sent directly by Python** (`notifications/sender.py`) — picks confirmation, daily digest, alerts, Q&A
- User places bets manually; the bot tracks confirmed bets + overall progress in a **local dashboard**

**Goal:** Profitable paper-trading track record through Oct 2026.

**Architecture decision (2026-05-23):** Retired the TypeScript brain (`trigger/src/`) and Trigger.dev
scheduling. The cloud pipeline was a separate 1,658-line TS reimplementation that never ran the Python
code, causing the two to drift. Now a single Python brain runs locally via `launchd`, sends Telegram
directly, and writes to Supabase. See `docs/superpowers/specs/2026-05-23-strategy-redesign-design.md`
(architecture revision banner).

---

## 2. Current Phase

**Phase 2 — Fix Daily Picks Execution** (in progress; plan 02-03 still open per `.planning/ROADMAP.md`)

**In-flight work this session:** Sub-project A — Strategy Redesign brainstorm + spec. See [active_task.md](./active_task.md).

**Last decisions made (this session):**

- Per-sport pick timing (NBA/MLB/Soccer 10am ET, Tennis 8am, UFC Sat 12pm, F1 Sat 4pm)
- Funnel widened: odds `-200/+300`, `MIN_EV_THRESHOLD = 0.0` (Kelly + 1% floor controls quality)
- Pick caps raised: 5/sport, 12/day, 20% daily exposure
- Always-on Telegram daily digest via new `pipeline_runs` Supabase table; one digest at noon
- Kelly floor bug fix: sub-1% fractional Kelly → drop pick (don't floor up to 1%)
- Heuristic overhaul: deep — projection inputs per sport (see [active_task.md](./active_task.md))
- F1 odds range widening pending decision
- Feedback loop (CLV + calibration) deferred to next spec / sub-project after Strategy Redesign ships

---

## 3. Repository Architecture

```
pipeline/        data fetchers (odds, ESPN, NBA, MLB, NFL, F1, weather)
analysis/        pure math (EV, Kelly, 7 sport models incl. F1)
agents/          Claude AI (orchestrator, sport agents, chat agent)
tracker/         SQLite DB, Excel/Sheets/Supabase export
monitor/         line movement + injury checking
notifications/   Telegram sender + bet logger
dashboard/       Streamlit (legacy) + web/ FastAPI+React (current)
trigger/         trigger.dev TypeScript tasks (cloud scheduling)
scripts/         one-off utilities
supabase/        migrations for cloud schema changes
tests/           pytest suite
.planning/       GSD planning (ROADMAP, REQUIREMENTS, STATE, phases/)
docs/            plans, project context, reference templates, superpowers specs
```

---

## 4. Configuration (current values)

| Constant | Value | File |
|---|---|---|
| `STARTING_BANKROLL` | `500.00` | `config.py` |
| `MIN_EV_THRESHOLD` | `0.0` | `config.py` |
| `MIN_UNIT_PCT` | `0.01` | `config.py` |
| `MAX_UNIT_PCT` | `0.03` | `config.py` |
| `MAX_DAILY_EXPOSURE_PCT` | `0.20` | `config.py` |
| `STOP_LOSS_PCT` | `0.20` | `config.py` |
| `ORCHESTRATOR_MODEL` | `claude-opus-4-7` | `config.py` |
| `SUBAGENT_MODEL` | `claude-haiku-4-5-20251001` | `config.py` |
| Odds range | `-200 / +300` (F1 override `-200 / +1000`) | `config.py` (`odds_band_for`) |
| Max picks/sport | `5` | `config.py` |
| Max picks/day | `12` | `config.py` |

*Plan 1 (Funnel & Bankroll Core) shipped 2026-05-23 — values above are live.*

---

## 5. API Keys & Data Sources

| Key | Source | Used by | Status |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | console.anthropic.com | `agents/` | ✅ live |
| `ODDS_API_KEY` | the-odds-api.com (500 free credits/mo) | `pipeline/odds.py` | ✅ live (low credits per Phase 3 risk) |
| `OPTIC_ODDS_API_KEY` | opticodds.com | `pipeline/optic_odds.py` (primary for UFC/Tennis/Soccer/Props) | ❌ **MISSING — blocks UFC/Tennis/Soccer coverage** |
| `AMILLI_BOT_TOKEN` | @BotFather | `notifications/sender.py` | ✅ live |
| `AMILLI_CHAT_ID` | `1948991814` | `notifications/sender.py` | ✅ live |
| `GOOGLE_SHEET_ID` | Sheets URL | `tracker/sheets_export.py` | ✅ live |
| `GOOGLE_SERVICE_ACCOUNT_B64` | GCP service account | cloud sheets sync | ✅ live |
| `SUPABASE_URL` / `SUPABASE_KEY` | Supabase project `ikuuayarxwixhwusjdos` | `tracker/supabase_db.py`, `trigger/src/lib/db.ts` | ✅ live |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | Langfuse (US region) | `agents/tracing.py` | ✅ live |
| `PROPHETX_ACCESS_KEY` / `PROPHETX_SECRET_KEY` | prophetexchange.com | `trigger/src/lib/odds.ts` (sandbox) | ❌ pending |

**Free data sources (no key):** ESPN hidden API, Open-Meteo weather, `nba_api`, `MLB-StatsAPI`, `nflreadpy`, FastF1.

---

## 6. Supabase Schema (project `ikuuayarxwixhwusjdos`)

| Table | Purpose |
|---|---|
| `picks` | One row per pick taken |
| `bets` | Stake + grading per pick |
| `bankroll_snapshots` | Daily bankroll trajectory |
| `nba_historical_stats` | 162 rows, 2021–2025 |
| `mlb_historical_stats` | 300 rows, 2006–2015 |
| `pipeline_runs` *(planned)* | Per-sport status per run for daily digest |

Migrations live in `supabase/migrations/`. Most recent: `20260513_get_performance_summary.sql`.

---

## 7. Scheduling — local `launchd` cron (Trigger.dev RETIRED)

As of 2026-05-23 the project uses macOS `launchd` jobs on the Mac mini running
`python run_daily.py --cloud`. The Trigger.dev project and `trigger/src/` TS brain are being
retired (see architecture decision in §1). Per-sport pick times (target launchd schedule):

| Sport | ET time | launchd cron | Notes |
|---|---|---|---|
| NBA | 10am day-of | `0 10 * * *` | Was night-before → game-day; playoffs only remain |
| MLB | 10am | `0 10 * * *` | Starting pitchers confirmed |
| UFC | Sat 12pm | `0 12 * * 6` | Blocked: needs `OPTIC_ODDS_API_KEY` |
| F1 | Sat 4pm | `0 16 * * 6` | Post-qualifying |
| Tennis | 8am | `0 8 * * *` | Order of play posted |
| Soccer | 10am | `0 10 * * *` | Injury news firmed up |
| (digest) | 12pm | `0 12 * * *` | End-of-day run sends the daily digest inline |

Implementation detail: a single `run_daily.py` invocation handles all in-season sports; per-sport
timing is achieved with separate `launchd` plists OR one combined morning run + sport-specific
weekend runs. Final plist layout defined in the Local Automation plan.

**Telegram:** still sent, but directly from Python (`notifications/sender.py`), not Trigger.dev.

---

## 8. Roadmap (per `.planning/ROADMAP.md`)

| Phase | Status |
|---|---|
| 1 — Dashboard | ✓ Complete |
| 2 — Fix Daily Picks Execution | ⏳ In progress (plan 02-03 open) |
| 3 — Data Source Health + Odds API Conservation | ⏸ Pending |
| 4 — Strategy Review + Model Tuning | ⏸ Pending — partially being addressed by current Sub-Project A spec |

**Sub-projects from current session:**

- **A. Strategy Redesign** — IN PROGRESS (this session)
- **B. Sport Coverage Fixes** — pending (depends on Optic Odds key)
- **C. Dashboard Rebuild From Scratch** — pending
- **D. Feedback Loop (CLV + Calibration)** — pending, queued as next spec after A ships

---

## 9. Known Issues

1. **NBA picks currently fire night-before** → outdated by tipoff (fix in active spec)
2. **UFC dark** without `OPTIC_ODDS_API_KEY` (blocks Phase B)
3. **Empty payloads silently swallowed** (fix via diagnostics in active spec)
4. **Kelly floor over-sizes weak edges** to 1% (fix in active spec)
5. **Odds API credit burn** — ~24 days runway at current rate (Phase 3)
6. **Dashboard mock data leaking** — FLIYP template kit ships placeholders (sub-project C)

---

## 10. Pointers

- Setup, commands, architecture: [`CLAUDE.md`](./CLAUDE.md)
- Active work: [`active_task.md`](./active_task.md)
- Roadmap + requirements: [`.planning/ROADMAP.md`](./.planning/ROADMAP.md), [`.planning/REQUIREMENTS.md`](./.planning/REQUIREMENTS.md)
- GSD machine state: [`.planning/STATE.md`](./.planning/STATE.md)
- Memory: `~/.claude/projects/-Users-foleyfamily-Documents-Projects-Claude-OS-Trading-Bots-Claude-Sports-Betting-Bot/memory/`
