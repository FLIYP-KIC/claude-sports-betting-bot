# Claude Agent Handoff Guide

This file is for any Claude Code agent picking up this project mid-session. Read this first, then read the files listed below before taking any action.

---

## Read These Files First (in order)

1. **[context.md](context.md)** — What the project is, current build state, API key status
2. **[tasks.md](tasks.md)** — What's done, what's in progress, what's blocked
3. **[next_steps.md](next_steps.md)** — Exact actions to take next with commands
4. **[decisions.md](decisions.md)** — Why the architecture is the way it is (read before proposing changes)
5. **[../CLAUDE.md](../CLAUDE.md)** — All commands, full architecture reference, config table

---

## Quick Project Summary

Automated sports betting bot. Runs daily at 8am. Fetches odds and stats → Claude AI agents find positive-EV bets → sizes via Kelly Criterion → saves to SQLite + Excel → Streamlit dashboard for tracking.

**Current state:** Fully built, 26 tests passing. Needs `ANTHROPIC_API_KEY` in `.env` to run live picks.

---

## How to Verify the Project is Working

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
source .venv/bin/activate
python -m pytest tests/ -v
```

All 26 tests should pass. If any fail, check `analysis/edge.py` and `tracker/database.py` first — these are the foundation everything depends on.

---

## Most Common Tasks

**Run today's picks (dry run, no DB write):**
```bash
source .venv/bin/activate && python run_daily.py --dry-run
```

**Run live picks (saves to DB + exports Excel):**
```bash
source .venv/bin/activate && python run_daily.py
```

**Open dashboard:**
```bash
bash start_dashboard.sh
```

**Export Excel manually:**
```bash
source .venv/bin/activate && python tracker/excel_export.py
```

---

## Where Everything Lives

| What | Where |
|------|-------|
| API keys | `.env` (never commit) |
| All constants | `config.py` |
| Odds fetching | `data_pipeline/odds.py` (The Odds API) |
| UFC/Tennis/Soccer/Props | `data_pipeline/optic_odds.py` (Optic Odds) |
| Injuries/schedules | `data_pipeline/espn.py` (ESPN hidden API, free) |
| EV math | `analysis/edge.py` |
| Bet sizing | `analysis/bankroll.py` |
| Claude agents | `agents/` (prompts, sport_agents, orchestrator) |
| Database | `tracker/database.py` → `data/bets.db` |
| Excel output | `tracker/excel_export.py` → `data/betting_tracker_*.xlsx` |
| Dashboard | `dashboard/app.py` |
| Daily automation | `scheduler/cron_runner.py` (fires 8am ET) |

---

## Critical Rules for This Codebase

1. **Always activate the venv** before running anything: `source .venv/bin/activate`
2. **Never write to `data/bets.db` in tests** — use `monkeypatch` on `tracker.database.DB_PATH` to redirect to `tmp_path`
3. **All data pipeline fetchers must return empty lists on failure** — never raise exceptions that bubble up to `run_daily.py`
4. **Bankroll constants live only in `config.py`** — do not hardcode thresholds in analysis or agent files
5. **Claude agents return JSON arrays** — both sub-agents and orchestrator. Parsing is always `text[text.find("["):text.rfind("]")+1]`

---

## Current Gaps (Things Not Yet Built)

- Auto-grading of settled bets (manual via dashboard Grade tab for now)
- Slack notifications (config exists, webhook call not yet wired in)
- Parlay builder (constants exist in config, not yet implemented)
- Historical backtesting runner
