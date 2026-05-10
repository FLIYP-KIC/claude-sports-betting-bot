# Tasks

## Status Key
- ✅ Done
- 🔄 In Progress / Partially Done
- ⏳ Blocked (waiting on something external)
- 📋 Queued (ready to start)

---

## Foundation
- ✅ Project structure, virtual environment, requirements.txt
- ✅ config.py with all bankroll constants and API key loading
- ✅ Edge calculator — EV, implied probability, vig removal
- ✅ Kelly Criterion bankroll manager with fractional sizing and drawdown halt
- ✅ Bet tracker — SQLite schema, Pydantic models, full CRUD
- ✅ All 6 data pipeline fetchers
- ✅ All 6 sport analysis models
- ✅ Claude agent layer — sport sub-agents (haiku) + orchestrator (opus)
- ✅ Daily runner (run_daily.py) with dry-run mode
- ✅ Streamlit dashboard — performance charts, bet history, grade bets tab
- ✅ APScheduler 8am automation
- ✅ Excel export with 3 sheets (All Bets, Summary, By Sport)
- ✅ CLAUDE.md codebase documentation
- ✅ project/ context files

---

## Immediate (Unblocked — Do These Now)

- ⏳ **Add ANTHROPIC_API_KEY to .env** — paste key from console.anthropic.com
  - File: `.env` line: `ANTHROPIC_API_KEY=`

- ⏳ **Get Optic Odds API key** — contact sales at opticodds.com
  - File: `.env` line: `OPTIC_ODDS_API_KEY=`
  - Also ask for MCP Integration Guide (connects Optic Odds natively to Claude)

- 📋 **First dry run** — after ANTHROPIC_API_KEY is set:
  ```bash
  cd "Claude Sports Betting Bot"
  source .venv/bin/activate
  python run_daily.py --dry-run
  ```

- 📋 **First live run** — after verifying dry run output looks correct:
  ```bash
  python run_daily.py
  ```

- 📋 **Start the scheduler** — runs 8am ET daily automatically:
  ```bash
  python scheduler/cron_runner.py
  ```

---

## Short-Term Enhancements (After First Live Run)

- 📋 **Auto-grade results** — currently requires manual grading in the dashboard Grade tab. Add a result fetcher using ESPN scores API to auto-grade bets that have settled.

- 📋 **Slack/push notifications** — `SLACK_WEBHOOK_URL` is already in `.env` and config; the webhook call just needs to be wired into `run_daily.py` after picks are saved.

- 📋 **Optic Odds MCP server** — once API key is active, get MCP Integration Guide from Optic Odds to enable natural-language odds queries directly inside Claude sessions.

- 📋 **Parlay builder** — config already has `MAX_PARLAY_LEGS=3` and `MAX_PARLAY_EXPOSURE_PCT=0.05`; the orchestrator prompt needs a parlay selection mode added.

---

## Ongoing (Every Day After Launch)

- 🔄 Grade previous day's bets in dashboard (Grade Bets tab)
- 🔄 Review picks output each morning
- 🔄 Monitor bankroll drawdown — halt threshold is 20%
- 🔄 Rotate Odds API credits carefully (500/month free; one morning run ≈ 4–6 credits)

---

## Known Limitations

- **NBA data**: `nba_api` calls stats.nba.com which occasionally returns 429s during peak hours. The pipeline degrades gracefully (returns empty list) but may miss NBA picks if the API is slow.
- **MLB pitcher stats**: `pybaseball` scrapes Baseball Reference — may be slow on first call of the day (no local cache).
- **Optic Odds props**: Player prop fetching makes multiple API calls per fixture (one per prop market). With `API_SPORTS_KEY` not yet set, UFC/Tennis/Soccer picks are skipped entirely.
- **No live odds polling**: Odds are fetched once at 8am. Lines that move significantly before game time are not re-evaluated.
