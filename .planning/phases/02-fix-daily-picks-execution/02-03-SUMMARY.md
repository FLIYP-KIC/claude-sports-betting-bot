---
phase: 02-fix-daily-picks-execution
plan: "03"
subsystem: trigger
tags: [trigger.dev, typescript, unified-task, scheduling]
dependency_graph:
  requires: [02-01, 02-02]
  provides: [amilli-daily-picks-task]
  affects: [trigger/src/amilli-daily-picks.ts]
tech_stack:
  added: []
  patterns: [fetch-with-abort-signal, env-guard-early-return, non-fatal-telegram-alert]
key_files:
  created:
    - trigger/src/amilli-daily-picks.ts
  modified: []
decisions:
  - "fetch + AbortSignal.timeout(270_000) used for pipeline call instead of execSync — cleaner async pattern, matches existing trigger task style"
  - "API_BASE_URL guarded at task start — early return with Telegram warning rather than crashing mid-run"
  - "Python pipeline sends its own Telegram confirmation; task only sends alerts on failure, avoiding double-notification"
metrics:
  duration: "~5 minutes"
  completed: "2026-05-16"
  tasks_completed: 1
  tasks_total: 2
  files_created: 1
  files_modified: 0
---

# Phase 02 Plan 03: Unified Daily Picks Trigger Task Summary

**One-liner:** Created `amilli-daily-picks` Trigger.dev task scheduled at 10am ET that calls Python pipeline via `POST API_BASE_URL/run-picks` with a 4.5-minute timeout and Telegram alerting on failure.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Create amilli-daily-picks.ts unified Trigger.dev task | c6835aa | trigger/src/amilli-daily-picks.ts |

## Task 2 — Checkpoint Pending

Manual end-to-end verification (Supabase row + Telegram confirmation) awaits human action. See checkpoint section.

## What Was Built

### Task 1 — amilli-daily-picks.ts (commit c6835aa)

Created `trigger/src/amilli-daily-picks.ts` with:

- **Task ID:** `amilli-daily-picks`
- **Schedule:** `0 14 * * *` (2pm UTC = 10am ET)
- **maxDuration:** 300 seconds
- **Retry:** 2 attempts, 60s base delay
- **Pipeline call:** `fetch(API_BASE_URL + "/run-picks", { method: "POST", body: { cloud: true }, signal: AbortSignal.timeout(270_000) })`
- **Failure handling:** Sends Telegram warning on missing `API_BASE_URL` or HTTP/network error
- **Success:** Logs pipeline response; defers Telegram confirmation to Python pipeline

File is 68 lines (under 100 line limit). Follows structural pattern of `amilli-nba-picks.ts` — same import style, same `schedules.task()` shape, same Telegram import.

## Verification Results

| Check | Result |
|-------|--------|
| File exists | PASS |
| `grep "amilli-daily-picks"` returns match | PASS (id + warning message) |
| `grep "0 14 \* \* \*"` returns match | PASS |
| `grep -c "API_BASE_URL"` returns 4 | PASS (guard + usage + 2 log strings) |
| `grep "AbortSignal.timeout"` returns match | PASS |
| Line count < 100 | PASS (68 lines) |

## Deviations from Plan

None — plan executed exactly as written. The plan specified the exact file content; that content was used verbatim.

## Pre-Deployment Requirements

Before `amilli-daily-picks` fires on schedule, the user must:

1. **Apply the Supabase migration** (from Plan 01) — paste `supabase/migrations/20260513_get_performance_summary.sql` into Supabase SQL Editor for project `ikuuayarxwixhwusjdos`.
2. **Run manual cloud test** — `python run_daily.py --cloud` to confirm picks save to Supabase and Telegram confirmation is received (Plan 02 fixes).
3. **Deploy trigger tasks** — `cd trigger && npm run deploy`.
4. **Set `API_BASE_URL`** in Trigger.dev environment variables — must point to deployed FastAPI endpoint (e.g. Railway, Fly.io) that exposes `POST /run-picks`.

## Known Stubs

None — no placeholder data introduced. The task is wired end-to-end; it just requires `API_BASE_URL` to point to a live FastAPI deployment.

## Threat Flags

None — the `API_BASE_URL` is sourced from Trigger.dev environment variables (project-scoped secrets), never hardcoded. AbortSignal.timeout(270_000) satisfies T-B-06 mitigation from the plan's threat model.

## Self-Check: PASSED

- `trigger/src/amilli-daily-picks.ts` — FOUND
- commit c6835aa — FOUND
