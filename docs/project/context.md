# Project Context

## What This Is

An automated multi-agent sports betting system that runs daily, fetches odds and statistics across 6 sports, uses Claude AI to identify positive-expected-value opportunities, sizes bets using fractional Kelly Criterion, and tracks all results in a SQLite database + Excel file.

**Starting bankroll:** $500  
**Target window:** 6 months (May–October 2026)

---

## Current Build State

**Status: Built and tested. Awaiting live API keys to run first real picks.**

All 26 tests pass. The full pipeline executes end-to-end. The only blocker to running live picks is adding `ANTHROPIC_API_KEY` (and optionally `OPTIC_ODDS_API_KEY`) to `.env`.

### What's Fully Working
- Edge calculator and Kelly bankroll manager (pure math, no API dependency)
- Bet tracker — SQLite database, Pydantic models, CRUD operations
- Excel export — auto-generates `data/betting_tracker_YYYY-MM-DD.xlsx` on each run
- Streamlit dashboard — bankroll chart, bet history, manual result grading, Excel download
- All 6 sport analysis models (NBA, MLB, NFL, UFC, Tennis, Soccer)
- All data pipeline fetchers (odds, ESPN, NBA, MLB, NFL, weather)
- Claude agent layer — sport sub-agents + orchestrator (runs with or without key; degrades gracefully)
- APScheduler cron — fires `run_daily.py` at 8am ET daily
- `start_dashboard.sh` — single-click dashboard launcher

### API Key Status
| Key | Status | Effect if missing |
|-----|--------|-------------------|
| `ODDS_API_KEY` | ✅ Set | Live odds across DraftKings, FanDuel, BetMGM, Caesars, PointsBet |
| `ANTHROPIC_API_KEY` | ❌ Not set | Agents return top-EV candidates without AI selection — bot still runs |
| `OPTIC_ODDS_API_KEY` | ❌ Not set | UFC, Tennis, Soccer data skipped; NBA/MLB/NFL still work |

---

## Repository Layout

```
.
├── CLAUDE.md                  ← Claude Code guidance (architecture, commands)
├── project/                   ← Project management docs (this folder)
├── config.py                  ← All constants and API key loading
├── run_daily.py               ← Main entry point
├── start_dashboard.sh         ← Dashboard launcher
├── data_pipeline/             ← API fetchers (one file per sport/source)
├── analysis/                  ← Pure math: EV, Kelly, 6 sport models
├── agents/                    ← Claude AI layer (prompts, sub-agents, orchestrator)
├── tracker/                   ← SQLite DB, Pydantic models, Excel export
├── dashboard/app.py           ← Streamlit UI
├── scheduler/cron_runner.py   ← APScheduler 8am automation
├── tests/                     ← pytest suite (26 tests)
└── data/                      ← Runtime outputs (bets.db, Excel files) — gitignored
```

---

## Sports Coverage

| Sport | Data Sources | Bet Types Targeted |
|-------|-------------|-------------------|
| NBA | nba_api (stats.nba.com) + The Odds API | Player props, B2B fades, spreads |
| MLB | MLB StatsAPI (official) + pybaseball + The Odds API | First-5-innings, run line, totals |
| NFL | nflreadpy + ESPN hidden API + The Odds API | Road dogs, weather-adjusted totals |
| UFC | Optic Odds (requires key) | Method of victory, moneyline |
| Tennis | Optic Odds (requires key) | Surface-adjusted moneyline |
| Soccer | Optic Odds (requires key) | BTTS, Asian handicap, xG-based total |

---

## Bankroll Rules Baked In

- **Minimum EV:** 4% — picks below this are rejected automatically
- **Bet sizing:** 25% fractional Kelly, capped 1–3% of current bankroll
- **Daily exposure:** Hard cap at 10% of bankroll per day
- **Stop-loss:** 20% drawdown halts all picks until manually reviewed
- **Pick limit:** 1–4 picks per day, max 2 from any single sport
