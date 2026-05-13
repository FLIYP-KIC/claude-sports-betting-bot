# Tasks

## Status Key

- ✅ Done
- 🔄 In Progress / Monitoring
- ⏳ Blocked by external setup
- 📋 Queued

---

## Completed Foundation

- ✅ Project structure, virtual environment, requirements.txt
- ✅ Config and bankroll constants
- ✅ EV, vig removal, Kelly sizing, drawdown halt
- ✅ SQLite tracker and Pydantic models
- ✅ Google Sheets and CLV-format Excel exports
- ✅ Streamlit dashboard
- ✅ Python local runner with dry-run/cloud modes
- ✅ Trigger.dev cloud scheduling
- ✅ Telegram notifications, Q&A, bet logging
- ✅ ESPN auto-grade task
- ✅ Supabase cloud persistence
- ✅ Per-sport Trigger.dev task architecture
- ✅ Kaggle NBA/MLB historical stats pipeline
- ✅ Local season/date runtime guards

---

## Phase D Completed

- ✅ Supabase CLV migration applied
- ✅ SQLite/Supabase `bets` now support `closing_odds`, `clv_points`, `closing_fetched`
- ✅ `bankroll_snapshots` supports `avg_clv_20`
- ✅ Trigger auto-grade writes best-effort closing odds and CLV
- ✅ Google Sheets/Excel exports include closing odds
- ✅ NBA/MLB calibration helpers added
- ✅ `scripts/calibrate_models.py` added for future generated multipliers
- ✅ Python Claude calls wrapped with optional Langfuse tracing
- ✅ Trigger.dev Claude calls wrapped with optional Langfuse tracing
- ✅ Langfuse production traces verified
- ✅ Trigger deployed as version `20260512.2`
- ✅ Phase D implementation committed and pushed to GitHub (`087c108`)

---

## Current Monitoring

- 🔄 Confirm next scheduled production tasks continue to emit Langfuse traces
- 🔄 Confirm next auto-grade writes CLV fields when odds are available
- 🔄 Confirm Google Sheets and Supabase stay in sync after scheduled pick tasks
- 🔄 Monitor Odds API credit consumption after per-sport task split

---

## Blocked / External Setup

- ⏳ Get `OPTIC_ODDS_API_KEY` and add to local + Trigger.dev env
- ⏳ Get ProphetX access/secret keys and confirm production market-data endpoint
- ⏳ Wait for 20-50 graded NBA/MLB bets before running calibration generation

---

## Future Enhancements

- 📋 Add pre-game odds snapshots for more reliable CLV capture **(recommended next build)**
- 📋 Add CLV dashboard/reporting summary
- 📋 Add Supabase-backed dashboard mode so production data is visible outside Google Sheets
- 📋 Add calibration sample-size reporting before generated multipliers are accepted
- 📋 Add GitHub Actions or another CI check for Python tests and Trigger TypeScript checks
- 📋 Add parlay builder only after straight-bet performance/CLV are stable
- 📋 Consider resolving the `python-telegram-bot` / `httpx` dependency conflict in a separate maintenance pass
- 📋 Review Trigger-related npm audit findings separately from feature work

---

## Ongoing Operations

- 🔄 Review daily picks and model reasoning in Telegram/Langfuse
- 🔄 Monitor bankroll drawdown against the 20% stop-loss
- 🔄 Watch Odds API credits
- 🔄 Periodically inspect Supabase CLV rows:

```sql
select status, american_odds, closing_odds, clv_points, closing_fetched
from bets
order by id desc
limit 20;
```
