---
phase: 02-fix-daily-picks-execution
plan: "01"
subsystem: tracker/supabase
tags: [supabase, rpc, pipeline, startup, bug-fix]
dependency_graph:
  requires: []
  provides: [get_performance_summary_rpc, hardened_supabase_startup]
  affects: [run_daily.py, tracker/supabase_db.py]
tech_stack:
  added: []
  patterns: [try/except fallback, module-level zero constant]
key_files:
  created:
    - supabase/migrations/20260513_get_performance_summary.sql
  modified:
    - tracker/supabase_db.py
decisions:
  - "_PERF_ZERO defined as module-level constant (not inline dict) so both the empty-response and exception paths share a single source of truth"
  - "except Exception (not except APIError) because supabase-py raises KeyError on missing env vars before any RPC call is made"
metrics:
  duration: "~8 minutes"
  completed: "2026-05-16"
  tasks_completed: 2
  tasks_total: 2
  files_created: 1
  files_modified: 1
---

# Phase 02 Plan 01: Fix get_performance_summary Startup Crash Summary

**One-liner:** Added missing PostgreSQL RPC `get_performance_summary` and hardened Python caller so pipeline startup never crashes on absent/broken Supabase function.

## What Was Built

### Task 1: SQL Migration (commit 35d1aab)

Created `supabase/migrations/20260513_get_performance_summary.sql` — a PostgreSQL `CREATE OR REPLACE FUNCTION` that aggregates the `bets` table into 7 metrics: `total_bets`, `wins`, `losses`, `total_wagered`, `total_pl`, `roi_pct`, `win_rate`. Uses `COALESCE` throughout so it returns all-zeros safely on an empty table.

**IMPORTANT — Manual step required:** This migration is NOT auto-applied. It must be copy-pasted into the Supabase SQL Editor for project `ikuuayarxwixhwusjdos` before the next Trigger.dev cloud run.

### Task 2: Python Hardening (commit 72f6be1)

Modified `tracker/supabase_db.py:get_performance_summary()`:
- Added `_PERF_ZERO` module-level constant (zero dict, single source of truth)
- Wrapped entire RPC call in `try/except Exception`
- On any exception: prints `[supabase] get_performance_summary failed (RPC may not exist yet): {e}` and returns `dict(_PERF_ZERO)`
- Pipeline startup now always succeeds — uses starting bankroll when RPC is unavailable

## Verification Results

| Check | Result |
|-------|--------|
| `grep -c "CREATE OR REPLACE FUNCTION" migration.sql` | 1 |
| `grep -c "_PERF_ZERO" tracker/supabase_db.py` | 3 (definition + 2 return sites) |
| `grep "except Exception" tracker/supabase_db.py` | present |
| `python -c "from tracker.supabase_db import get_performance_summary"` | exit 0 |
| Fallback test (no env vars) | returns zero dict, prints warning, no crash |

## Commits

| Task | Commit | Message |
|------|--------|---------|
| 1 | 35d1aab | feat(02-01): add get_performance_summary SQL migration |
| 2 | 72f6be1 | fix(02-01): harden get_performance_summary to never crash on missing RPC |

## Deviations from Plan

None — plan executed exactly as written.

## Known Stubs

None — no placeholder data or stub values introduced.

## Threat Flags

None — no new network endpoints, auth paths, or schema changes at trust boundaries beyond what the plan's threat model already covers (T-B-01, T-B-02).

## Self-Check: PASSED

- `supabase/migrations/20260513_get_performance_summary.sql` — FOUND
- `tracker/supabase_db.py` (modified) — FOUND
- commit 35d1aab — FOUND
- commit 72f6be1 — FOUND
