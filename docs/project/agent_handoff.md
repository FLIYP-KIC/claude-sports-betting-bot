# Agent Handoff Guide

This file is for any coding agent picking up this project mid-session. Read this first, then read the files listed below before taking any action.

---

## Read These Files First (in order)

1. **[context.md](context.md)** — What the project is, current build state, API key status
2. **[tasks.md](tasks.md)** — What's done, what's in progress, what's blocked
3. **[audit.md](audit.md)** — Full current-state audit, gaps, and roadmap
4. **[next_steps.md](next_steps.md)** — Recommended next build and operating checklist
5. **[decisions.md](decisions.md)** — Why the architecture is the way it is (read before proposing changes)
6. **[../../CLAUDE.md](../../CLAUDE.md)** — Commands, architecture reference, config table

---

## Quick Project Summary

Automated sports betting bot. Trigger.dev runs per-sport scheduled tasks. The pipeline fetches odds and stats, Claude agents find positive-EV bets, Kelly sizing sets stake recommendations, Telegram sends picks, Google Sheets/Supabase track bets, ESPN auto-grades results, and Langfuse traces model calls.

**Current state:** Phases A-D implemented and pushed. Trigger.dev deployment `20260512.2` is live, Supabase CLV columns are applied, Langfuse production traces have been verified, and GitHub contains commit `087c108 feat: ship trigger phases and phase d feedback loop`.

---

## How to Verify the Project is Working

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
source .venv/bin/activate
python -m pytest tests/ -v
python -m compileall -q . -x './\.venv|./trigger/node_modules|./data|./credentials'

cd trigger
npm test -- --run
npx tsc --noEmit
```

All Python tests, Trigger tests, and TypeScript compile should pass. `pip check` and `npm audit` currently have known dependency warnings documented in `tasks.md`.

---

## Most Common Tasks

**Run today's local picks (dry run, no DB write):**
```bash
source .venv/bin/activate && python run_daily.py --dry-run
```

**Run local live picks (saves to DB + exports Excel):**
```bash
source .venv/bin/activate && python run_daily.py
```

**Deploy Trigger.dev tasks:**
```bash
cd trigger && npm run deploy
```

**Open dashboard:**
```bash
bash scripts/start_dashboard.sh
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
| Odds fetching | `pipeline/odds.py` (The Odds API) |
| UFC/Tennis/Soccer/Props | `pipeline/optic_odds.py` (Optic Odds) |
| Injuries/schedules | `pipeline/espn.py` (ESPN hidden API, free) |
| EV math | `analysis/edge.py` |
| Bet sizing | `analysis/bankroll.py` |
| Calibration | `analysis/calibration.py`, `scripts/calibrate_models.py` |
| Claude agents | `agents/` (prompts, sport_agents, orchestrator) |
| Langfuse tracing | `agents/tracing.py`, `trigger/src/lib/langfuse.ts` |
| Database | `tracker/database.py` → `data/bets.db` |
| Excel output | `tracker/excel_export.py` → `data/betting_tracker_*.xlsx` |
| Dashboard | `dashboard/app.py` |
| Cloud automation | `trigger/src/` |

---

## Critical Rules for This Codebase

1. **Always activate the venv** before running anything: `source .venv/bin/activate`
2. **Never write to `data/bets.db` in tests** — use `monkeypatch` on `tracker.database.DB_PATH` to redirect to `tmp_path`
3. **All data pipeline fetchers must return empty lists on failure** — never raise exceptions that bubble up to `run_daily.py`
4. **Bankroll constants live only in `config.py`** — do not hardcode thresholds in analysis or agent files
5. **Claude agents return JSON arrays** — both sub-agents and orchestrator. Parsing is always `text[text.find("["):text.rfind("]")+1]`
6. **Tracing must be best-effort** — Langfuse failures must never break model calls or scheduled tasks

---

## Current Gaps (Things Not Yet Built)

- Optic Odds key and ProphetX credentials are not configured yet
- CLV capture is best-effort until pre-game odds snapshots or a paid historical odds endpoint is added
- Calibration multipliers should not be generated until enough graded bets exist
- Streamlit currently reads local SQLite, not live Supabase production data
- No CI workflow is configured yet
- Parlay builder exists only as constants/config, not an implemented strategy
