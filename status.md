# Project Status — Claude Sports Betting Bot (FLIYP / amilli)

**Last updated:** 2026-05-23
**Branch:** `main`
**Project root:** `/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot`

> Single-source-of-truth reference for this project. Update this file at the end of every session and whenever a major decision, schema change, or scope shift lands. For current in-flight work see [active_task.md](./active_task.md).

---

## 1. What This Project Is

Automated multi-sport betting bot:

- Fetches odds + game/player data for NBA, MLB, NFL, UFC, F1, Tennis, Soccer
- Sport-specific analysis models compute vig-adjusted probability + EV per opportunity
- Claude **Haiku 4.5** per-sport sub-agents propose candidate picks
- Claude **Opus 4.7** orchestrator selects the final 1–N picks given bankroll state
- Picks saved to Supabase (cloud) or SQLite (local), exported to Excel + Google Sheets
- Telegram notifications: picks confirmation, line-movement alerts, daily digest, Q&A bot
- Trigger.dev runs the cloud schedule

**Goal:** Profitable paper-trading track record through Oct 2026.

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
| `MIN_EV_THRESHOLD` | `0.04` *(→ becoming `0.0` this session)* | `config.py` |
| `MIN_UNIT_PCT` | `0.01` | `config.py` |
| `MAX_UNIT_PCT` | `0.03` | `config.py` |
| `MAX_DAILY_EXPOSURE_PCT` | `0.10` *(→ `0.20`)* | `config.py` |
| `STOP_LOSS_PCT` | `0.20` | `config.py` |
| `ORCHESTRATOR_MODEL` | `claude-opus-4-7` | `config.py` |
| `SUBAGENT_MODEL` | `claude-haiku-4-5-20251001` | `config.py` |
| Odds range | `-150 / +200` *(→ `-200 / +300`)* | hard-coded `agents/orchestrator.py` |
| Max picks/sport | `2` *(→ `5`)* | hard-coded prompt |
| Max picks/day | `4` *(→ `12`)* | hard-coded prompt |

*Italic = scheduled change from active spec, not yet shipped.*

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

## 7. Trigger.dev Tasks (`proj_buyuhinpznerrlsdetxs`)

Free-tier cap: 10 schedules. Currently 9/10 used.

| Task | Current cron (ET) | Planned cron (ET) | Notes |
|---|---|---|---|
| `amilli-nba-picks` | 11pm prev day | 10am day-of | Was night-before → game-day |
| `amilli-mlb-picks` | 8am | 10am | |
| `amilli-ufc-picks` | Sat 6pm | Sat 12pm | Blocked: needs `OPTIC_ODDS_API_KEY` |
| `amilli-f1-picks` | Fri/Sat 6pm | Sat 4pm | Post-quali |
| `amilli-tennis-picks` | 8am | 8am | Unchanged |
| `amilli-soccer-picks` | 10am | 10am | Unchanged |
| `amilli-daily-picks` | 10am | 12pm | Safety-net + digest source |
| `amilli-line-check` | 12/2/4/6/8am | unchanged | |
| `amilli-auto-grade` | 1am + 3am | unchanged | |
| `amilli-telegram-poll` | every minute | unchanged | |
| `amilli-manual-test` | manual | unchanged | |

CLI version pinned to `4.4.5` for deploy compatibility.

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
