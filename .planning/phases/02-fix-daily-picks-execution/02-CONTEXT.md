# Phase 2: Fix Daily Picks Execution — Context

**Gathered:** 2026-05-13
**Status:** Ready for planning
**Source:** Session diagnostic (dry-run + codebase exploration on 2026-05-13)

<domain>
## Phase Boundary

Fix the end-to-end picks pipeline so that every day the bot:
1. Fetches odds for all active sports (including NBA, which currently silently skips)
2. Runs Claude sub-agents and the orchestrator
3. Saves picks + bets to Supabase (currently 0 rows despite Trigger.dev being deployed)
4. Sends a Telegram message confirming picks saved with total exposure

Out of scope: data source upgrades (Phase 3), strategy changes (Phase 4).
</domain>

<decisions>
## Implementation Decisions

### D-01: Root-cause the Supabase zero-bets problem first
The dry-run (`python run_daily.py --dry-run`) produces valid picks (3 today: MLB ×2, Soccer ×1).
Supabase `bets` table has 0 rows. This means either:
- Trigger.dev tasks are not firing (check dashboard)
- Cloud runs fire but `--cloud` flag is missing from task command
- Supabase writes are silently failing (exception swallowed)
- The `get_performance_summary` RPC doesn't exist so the Supabase client errors on startup

Diagnosis must happen before any code changes. Check Trigger.dev runs, inspect logs, test `python run_daily.py --cloud --dry-run` manually.

### D-02: Fix NBA date filter (nba_api format mismatch)
`build_nba_payload` calls `filter_games_for_date(nba_games())`. The Odds API returned 2 NBA games today but NBA sub-agent never ran — meaning `enriched` list came out empty (no `nba_games()` matches after date filter).

The `nba_api` library returns `datetime` objects; `_date_from_value_et` handles datetimes. The mismatch is likely that `nba_games()` returns game objects with a `date` attribute that is a bare `date` string ("YYYYMMDD" format used by nba_api) rather than ISO 8601. Fix `_date_from_value_et` to parse "YYYYMMDD" format, or fix the NBA payload builder to convert before filtering.

### D-03: Unified daily picks Trigger.dev task
Current: 9 sport-specific tasks (NBA at 11pm, MLB at 8am, etc.) — if NBA has no games, NBA task produces nothing and there is no fallback.
Fix: Add a single `amilli-daily-picks` task that runs `run_daily.py --cloud` across all active sports at a consistent time (e.g., 10am ET). Keep sport-specific tasks for now; the unified task supplements them.
Note: Free Trigger.dev plan allows 10 schedules (currently using 9/10) — add 1 unified task.

### D-04: Telegram confirmation after Supabase write
After `save_picks()` in `--cloud` mode, send a Telegram message:
"✓ {N} picks saved · $X.XX exposure · bankroll $Y.YY"
This is the user's only signal that the cloud run worked. Currently the run logs to Trigger.dev but there is no Telegram success confirmation tied to the Supabase write.

### D-05: Manual end-to-end test protocol
After fixes: run `python run_daily.py --cloud` (not dry-run), confirm:
- `bets` table row count increases in Supabase
- Telegram message received
- Dashboard `/api/data` returns non-empty BET_LOG

### Claude's Discretion
- Whether to fix the existing Trigger.dev sport tasks or only add the unified task
- Exact Trigger.dev schedule for the unified task
- Error message format for Telegram confirmation

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Pipeline and runner
- `run_daily.py` — main entry point; `--cloud` flag, `save_picks()`, `maybe_add_sport_data()`
- `pipeline/nba.py` — `get_todays_games()` return type and date field format
- `run_daily.py:_date_from_value_et()` and `filter_games_for_date()` — date normalization logic

### Cloud persistence
- `tracker/supabase_db.py` — `insert_pick()`, `insert_bet()`, `get_performance_summary()` (RPC)
- `supabase/migrations/` — check if `get_performance_summary` RPC exists

### Notifications
- `notifications/sender.py` — `send_message()`, `send_daily_picks()`

### Trigger.dev tasks
- `trigger/src/amilli-nba-picks.ts` — example of existing sport task structure
- `trigger/src/lib/db.ts` — Supabase client used in TypeScript tasks

### Config
- `config.py` — `STARTING_BANKROLL`, API keys
- `.env` — `SUPABASE_URL`, `SUPABASE_KEY`, `AMILLI_BOT_TOKEN`, `AMILLI_CHAT_ID`

</canonical_refs>

<specifics>
## Specific Ideas

- The `get_performance_summary` function in `supabase_db.py` calls `_client().rpc("get_performance_summary")` — if this PostgreSQL function doesn't exist in Supabase, it will throw on every run. This is the most likely root cause of zero bets.
- `nba_api` date format: `nba_api.stats.endpoints.scoreboard.Scoreboard` returns game dates as "YYYYMMDD" strings in the `GAME_DATE` field. `_date_from_value_et` tries `datetime.fromisoformat()` which won't parse "20260513" format.
- Trigger.dev free plan: 10 schedule slots, currently using 9. One slot available for unified task.
- The `run_daily.py --cloud` flag is used in `api/main.py` POST `/run-picks` but NOT in any Trigger.dev TypeScript task — those tasks call the Python pipeline directly or via the FastAPI webhook.
</specifics>

<deferred>
## Deferred Ideas

- ProphetX integration (no credentials available yet)
- Optic Odds key (Phase 3)
- Per-sport CLV snapshots (Phase 3)
- Strategy tuning (Phase 4)
</deferred>

---

*Phase: 02-fix-daily-picks-execution*
*Context gathered: 2026-05-13 via session diagnostic*
