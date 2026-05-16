---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
status: executing
last_updated: "2026-05-16T04:43:09.499Z"
last_activity: 2026-05-16
progress:
  total_phases: 4
  completed_phases: 0
  total_plans: 3
  completed_plans: 0
  percent: 0
---

# Project State

**Project:** FLIYP Sports Betting Bot
**Last Activity:** 2026-05-16
**Status:** Executing Phase 02

## Phase Status

| Phase | Name | Status | Plans |
|-------|------|--------|-------|
| 1 | Dashboard | ✓ Complete | — |
| 2 | Fix Daily Picks Execution | ○ Ready to plan | 0 |
| 3 | Data Source Health | ○ Pending | 0 |
| 4 | Strategy Review + Model Tuning | ○ Pending | 0 |

## Key Decisions

- Dashboard: FLIYP CDN+Babel approach retained (no Vite rebuild needed)
- Server: FastAPI at `web/server.py`, port 8080, redirect `/` → `/ui_kits/dashboard/`
- Picks storage: Supabase (`--cloud` mode) for Trigger.dev runs, SQLite for local
- Orchestrator model: `claude-opus-4-7`
- Sub-agent model: `claude-haiku-4-5-20251001`
- Odds range: -150 to +200 (may be widened in Phase 4)
- Kelly fraction: 25% fractional, 1–3% of bankroll per bet
- Min EV: 4%
- Stop-loss: 20% drawdown halts picks
