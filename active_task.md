# Active Task

**Last updated:** 2026-07-12
**Phase:** Model Rebuild — Anchor + Alpha + Gate
**Master plan:** `docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md` ← SINGLE SOURCE OF TRUTH
**Mode:** Phases 0–2 approved and in flight (wave-1 subagents dispatched)
**Branch:** `claude/sports-bet-model-diagnosis-e9bc5a`

> NOTE (2026-07-12): The June-1 roadmap below (Plans 2/3/5) is superseded — absorbed into the
> master plan above. Resume work from the master plan's first unchecked checkbox.

> See [status.md](./status.md) for the full project context. This file tracks only what we're working on *right now*.

---

## Current Task

Brainstorm + spec **Sub-Project A: Strategy Redesign** — overhauling pick timing, EV/odds funnel, pick volume, sport heuristics, and daily diagnostics. Output is a design doc at `docs/superpowers/specs/2026-05-23-strategy-redesign-design.md`, then an implementation plan via the writing-plans skill.

---

## Decisions Locked This Session

| # | Decision | Status |
|---|---|---|
| 1 | Sport-specific pick timing (NBA/MLB/Soccer 10am ET, Tennis 8am, UFC Sat 12pm, F1 Sat 4pm) | ✅ confirmed |
| 2 | Funnel widened: odds `-200 / +300`, `MIN_EV_THRESHOLD = 0.0` | ✅ confirmed |
| 3 | Pick caps: 5/sport, 12/day, 20% daily exposure | ✅ confirmed |
| 4 | Kelly floor bug fix: sub-1% Kelly returns `$0` instead of forcing 1% | ✅ confirmed |
| 5 | New `pipeline_runs` Supabase table for digest source-of-truth | ✅ confirmed |
| 6 | One unified daily digest at noon ET via safety-net task | ✅ confirmed |
| 7 | Trigger.dev schedule changes documented (10/10 schedules used) | ✅ confirmed |
| 8 | Heuristic overhaul scope: **deep — replace bullets with projection inputs per sport** | ✅ confirmed this turn |
| 9 | F1 odds range: per-sport override `f1: (-200, 1000)`, others stay -200/+300 | ✅ confirmed |
| 10 | Build feedback loop (CLV + calibration) **next**, as Sub-Project D, after A ships | ✅ confirmed this turn |

---

## Status

Spec **approved by user** (2026-05-23) → `docs/superpowers/specs/2026-05-23-strategy-redesign-design.md`. All decisions locked. Now writing the implementation plan via `superpowers:writing-plans`.

---

## Next Steps (after this spec ships)

1. **Sub-Project D — Feedback Loop** (newly queued): closing-odds capture in `auto-grade`, CLV columns in `bets` table, `analysis/calibration.py` activation, Langfuse tracing on Claude calls.
2. **Sub-Project B — Sport Coverage Fixes**: ESPN-based UFC card fetcher, Optic Odds key onboarding, pre-flight checks.
3. **Sub-Project C — Dashboard Rebuild**: custom Next.js dashboard against Supabase schema, replace `web/` FLIYP kit.

---

## Files Likely Touched By This Spec

- `config.py` — new constants
- `agents/orchestrator.py` — read caps + odds range from config
- `agents/prompts.py` — updated orchestrator system prompt; per-sport prompts replaced with projection inputs
- `analysis/bankroll.py` — Kelly floor fix
- `analysis/nba_model.py`, `mlb_model.py`, `ufc_model.py`, `f1_model.py`, `tennis_model.py`, `soccer_model.py` — projection-input rewrites
- `pipeline/run_report.py` — NEW
- `run_daily.py` — `RunReport` wiring, idempotency guard
- `notifications/sender.py` — `format_pipeline_digest`
- `supabase/migrations/20260523_pipeline_runs.sql` — NEW
- `trigger/src/amilli-*-picks.ts` — new crons + `silent_digest: true`
- `tests/test_funnel_thresholds.py`, `test_bankroll_floor_fix.py`, `test_run_report.py`, `test_pipeline_digest.py`, `test_idempotency.py`, `test_volume_caps.py` — NEW

---

## Session Log

- **2026-05-20:** Brainstorm started. Decisions 1–7 locked. Hit decision point on heuristics + F1 + feedback loop.
- **2026-05-23:** Resumed. User chose deep heuristic overhaul. User added feedback loop as next-spec (Sub-Project D). Created `status.md` + `active_task.md`. F1 range decided. Spec approved.
- **2026-05-23:** Wrote 3-plan split. **Plan 1 (Funnel & Bankroll Core) implemented — all 6 tasks, 70/70 tests green.** Decisions 2, 3, 4, 9 shipped (in Python only).
- **2026-05-23 — ARCHITECTURE PIVOT:** Discovered the cloud pipeline (Trigger.dev) is a **separate TypeScript reimplementation** (`trigger/src/lib/math.ts`, `claude.ts`) that never runs the Python code. Plan 1 changed local `run_daily.py` only — production cloud bot is unaffected (still 4% EV, -150/+200, Kelly floor bug, max 2/sport). The `amilli-daily-picks.ts` safety-net calls a `/run-picks` Python webhook that **does not exist**. User chose to PAUSE strategy work and rethink the architecture.
- **2026-05-23 — ARCHITECTURE RESOLVED (A-local):** One Python brain, run by local `launchd` cron on the always-on Mac mini. **Trigger.dev fully retired**, TS brain (`trigger/src/`) to be deleted. Telegram sent directly by Python. **Supabase retained** (cloud backup + dashboard source + backtesting). User places bets manually; bot tracks progress in a local dashboard. Spec updated with revision banner. status.md updated.

---

## Live Dry-Run Findings (2026-06-01)

Ran `python run_daily.py --dry-run` against live data. Result: **0 picks** — reproduced the
user's core complaint. Root causes found (NOT timing/funnel):

1. **Odds aggregation broken** (`pipeline/odds.py::_parse_game`): `best_home_odds`/`best_away_odds`
   each take `max()` across bookmakers *independently*, so the two sides come from different books →
   incoherent two-sided market → `vig_adjusted_prob()` produces garbage. `best_total` grabs the first
   book's point (16.5 vs 15.5 inconsistency). **This is the "wrong odds / +350 picks" bug.**
2. **No sanity-filtering**: ingests suspended/placeholder markets (raw API had Detroit −10000 ML,
   16.5 total, −4.5 run line for Rays/Tigers). These should be dropped or flagged.
3. **`get_pitcher_stats()` returns `{}`** (`pipeline/mlb.py`): MLB agent has no xFIP/WHIP/K9 signal.
4. ✅ Date filters + team-name joins work correctly (MLB: 9 games, all matched).
5. ✅ NBA/Soccer legitimately had no games (no NBA game June 1; no Optic key for soccer).

Odds API credits: 500 → 470 this session.

## Revised Plan Roadmap (post-architecture + dry-run findings)

| Plan | Title | Status |
|---|---|---|
| 1 | Funnel & Bankroll Core (Python) | ✅ DONE (70/70 tests) |
| **2** | **Data Integrity Fixes (NEW — TOP PRIORITY)** | ⏳ to write — fix odds aggregation to coherent single-book market + no-vig; sanity-filter absurd lines; fix `get_pitcher_stats()`. Upstream of everything. |
| 3 | Diagnostics & Daily Digest (local, Python-sent) | ⏳ to write — RunReport + `pipeline_runs` + inline digest; now surfaces data-integrity reasons too |
| 4 | Local Automation & Trigger.dev Retirement | ⏳ to write — `launchd` plists; delete `trigger/src/` TS brain |
| 5 | Projection Overhaul (deep heuristics) | ⏳ to write — spec §5; depends on Plan 2 (needs coherent odds first) |
| (later) D | Feedback Loop (CLV + calibration) | queued |
| (later) B | Sport Coverage (Optic Odds key, UFC fetcher) | queued |
| (later) C | Dashboard Rebuild | queued — user's stated end goal |
