# FLIYP Sports Betting Bot — Roadmap

**Project:** Automated multi-sport betting bot with Claude AI agents, live odds, Supabase persistence, and FLIYP dashboard.
**Started:** 2026-05-13
**Target:** Profitable paper-trading track record through Oct 2026

---

## Phase 1: Dashboard — COMPLETE ✓

**Goal:** FLIYP web dashboard running at localhost:8080, connected to live Supabase data.
**Status:** Complete

Delivered:

- `web/server.py` FastAPI serving the FLIYP React dashboard
- `/api/data` endpoint wiring Supabase → dashboard globals
- Redirect routing so all JSX files resolve correctly
- `scripts/start_web.sh` startup script

---

## Phase 2: Fix Daily Picks Execution [REQ-B-01, REQ-B-02, REQ-B-03, REQ-B-04]

**Goal:** The bot reliably places picks every day, saves them to Supabase, and delivers a Telegram summary — confirmed with at least one graded bet in the `bets` table.

**Plans:** 3 plans

- [ ] 02-01-PLAN.md — Create missing get_performance_summary RPC migration + harden supabase_db fallback
- [ ] 02-02-PLAN.md — Fix NBA YYYYMMDD date filter bug + add Telegram confirmation after Supabase write
- [ ] 02-03-PLAN.md — Add unified amilli-daily-picks Trigger.dev task + manual e2e verification checkpoint

**Problems to fix:**

1. Supabase `bets` table has 0 rows despite Trigger.dev being deployed — root cause unknown
2. NBA sub-agent never runs (date filter mismatch between `nba_api` and `filter_games_for_date`)
3. Trigger.dev tasks are sport-specific (NBA-only at 11pm, MLB-only at 8am) — if a sport has no qualifying games, nothing runs
4. No Telegram confirmation that picks were saved

**Deliverables:**

- Diagnose and fix why Supabase writes are failing
- Fix `nba_api` date format so NBA games pass `filter_games_for_date`
- Create a unified daily all-sports picks task in Trigger.dev
- Telegram daily summary confirms picks saved to Supabase
- Manual test: run `python run_daily.py --cloud` and confirm Supabase row appears

---

## Phase 3: Data Source Health + Odds API Conservation [REQ-C-01, REQ-C-02, REQ-C-03]

**Goal:** Extend runway on the 500-credit Odds API free tier; add Optic Odds key for UFC/Tennis/Soccer coverage; fix any other data pipeline gaps.

**Problems:**

- Only 361 Odds API credits remain (~24 days at current burn rate)
- No Optic Odds key — UFC/Tennis/Soccer degrade to ESPN-only fallback
- NBA `nba_api` library is the only sport with a dedicated stats client; others rely on ESPN hidden API

**Deliverables:**

- Cache Odds API responses to disk (avoid repeated fetches for same sport/day)
- Add `OPTIC_ODDS_API_KEY` when available; verify payload quality for UFC/Tennis/Soccer
- Document credit burn rate and add a low-credits alert

---

## Phase 4: Strategy Review + Model Tuning [REQ-D-01, REQ-D-02]

**Goal:** Review betting strategy rules, calibrate the model after enough graded bets, and report CLV in the dashboard.

**Depends on:** Phase 2 (need graded bets), Phase 3 (need data coverage)

**Deliverables:**

- Evaluate odds range cap (-150 to +200) — consider widening if data supports it
- Run `scripts/calibrate_models.py` after 20+ graded NBA/MLB bets
- Add CLV column to dashboard Bet Log
- Weekly Telegram P&L summary with CLV trend

---
