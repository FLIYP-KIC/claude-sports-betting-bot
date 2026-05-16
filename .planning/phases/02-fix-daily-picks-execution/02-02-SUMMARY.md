---
phase: 02-fix-daily-picks-execution
plan: "02"
subsystem: pipeline, notifications
tags: [bug-fix, date-parsing, nba, telegram, cloud-mode]
dependency_graph:
  requires: []
  provides: [correct-nba-date-filtering, cloud-mode-telegram-confirmation]
  affects: [run_daily.py, notifications/sender.py]
tech_stack:
  added: []
  patterns: [TDD-red-green, try-except-non-fatal]
key_files:
  created:
    - tests/test_date_filter.py
  modified:
    - run_daily.py
    - notifications/sender.py
decisions:
  - "Bare date strings (YYYY-MM-DD) returned without UTC-to-ET conversion to prevent off-by-one errors"
  - "YYYYMMDD compact format detected by length==8 and isdigit() check before fromisoformat"
  - "Telegram send in cloud mode is non-fatal: wrapped in try/except so Sheets sync always runs"
metrics:
  duration_minutes: 15
  completed_date: "2026-05-16"
  tasks_completed: 2
  files_changed: 3
---

# Phase 02 Plan 02: NBA Date Filter + Cloud Telegram Confirmation Summary

Fixed YYYYMMDD compact date parsing in `_date_from_value_et` (eliminating silent NBA game drops) and added non-fatal Telegram confirmation after Supabase writes in cloud mode.

## Tasks Completed

| Task | Name | Commit | Files |
|------|------|--------|-------|
| 1 | Fix _date_from_value_et to parse YYYYMMDD strings | 8d31043 | run_daily.py, tests/test_date_filter.py |
| 2 | Add Telegram confirmation after Supabase write in cloud mode | 6446e58 | notifications/sender.py, run_daily.py |

## What Was Built

**Task 1 — YYYYMMDD date parsing fix**

`_date_from_value_et()` in `run_daily.py` previously called `datetime.fromisoformat()` on all strings. The `nba_api` library's `GAME_DATE` field returns compact `YYYYMMDD` strings (e.g. `"20260513"`), which `fromisoformat` cannot parse — they silently returned `None`, causing `filter_games_for_date` to drop all NBA games.

Fix: detect `len(value) == 8 and value.isdigit()` first, then use `datetime.strptime(value, "%Y%m%d").date()` returning the date directly (no TZ conversion needed for compact dates). Also fixed a secondary issue: bare ISO date strings like `"2026-05-13"` were being converted through UTC-to-ET, producing an off-by-one date. Now bare date strings (midnight, no tzinfo) are returned directly as `.date()`.

7 tests added in `tests/test_date_filter.py` with TDD (RED confirmed tests 1 and 7 failed before fix).

**Task 2 — Telegram confirmation in cloud mode**

Added `format_picks_saved_confirmation(picks, bankroll)` to `notifications/sender.py`. After `save_picks()` completes in `--cloud` mode, `run_daily.py` now calls this formatter and sends the message via `send_message()`. The call is wrapped in `try/except` so a Telegram failure prints a `[WARN]` and does not prevent the subsequent Google Sheets sync.

## Deviations from Plan

**1. [Rule 1 - Bug] Also fixed bare ISO date string UTC-to-ET off-by-one**

- **Found during:** Task 1 RED phase — test 2 (`"2026-05-13"` returning `date(2026, 5, 12)`)
- **Issue:** `datetime.fromisoformat("2026-05-13")` produces `datetime(2026, 5, 13, 0, 0)` with no tzinfo, which is then treated as UTC midnight → converted to ET gives May 12.
- **Fix:** After `fromisoformat`, check if hour/minute/second are all 0 and tzinfo is None; if so, return `.date()` directly without timezone conversion.
- **Files modified:** run_daily.py
- **Commit:** 8d31043

## Known Stubs

None — all data paths are wired.

## Threat Flags

None — the only new network path (Telegram send) was already in the plan's threat model (T-B-03, T-B-04) and the non-fatal wrapper satisfies T-B-04 mitigation.

## Self-Check: PASSED

- [x] `tests/test_date_filter.py` exists — confirmed
- [x] `8d31043` commit exists — confirmed
- [x] `6446e58` commit exists — confirmed
- [x] All 7 tests pass — confirmed (pytest output above)
- [x] `format_picks_saved_confirmation` importable from `notifications.sender` — confirmed
- [x] Cloud mode wire-up present in `run_daily.py` — confirmed
- [x] Non-fatal Telegram (`WARN.*Telegram`) present — confirmed
