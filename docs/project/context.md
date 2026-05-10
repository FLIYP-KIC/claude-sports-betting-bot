# Project Context

## What This Is

An automated multi-agent sports betting system. Claude AI analyzes live odds and verified game data, picks the best bets daily, sends them to Telegram, tracks results in Google Sheets (CLV format), and auto-grades W/L from ESPN scores.

**Starting bankroll:** $500 | **Target window:** 6 months (May–October 2026)

---

## Current Build State (as of 2026-05-10)

**Status: Live and running on trigger.dev. Picks pipeline confirmed working.**

Last confirmed: Dry run produced 2 picks — "Anthony Edwards Under 23.5 Points" and "Mariners" — delivered to Telegram.

### API Keys Configured

| Key | Status |
|-----|--------|
| `ANTHROPIC_API_KEY` | ✅ Set (locally + trigger.dev) |
| `ODDS_API_KEY` | ✅ Set (500 credits/month) |
| `AMILLI_BOT_TOKEN` | ✅ 8713881503:... |
| `AMILLI_CHAT_ID` | ✅ 1948991814 |
| `GOOGLE_SHEET_ID` | ✅ 1RWbuFDHfyiiXo3nyWdnrxQpg3i-cV2TpTdGzO94Tqjw |
| `GOOGLE_SERVICE_ACCOUNT_B64` | ✅ Set (locally + trigger.dev) |
| `OPTIC_ODDS_API_KEY` | ❌ Not yet |

---

## Dev Stack

| Tool | Role |
|------|------|
| **Trigger.dev** `proj_buyuhinpznerrlsdetxs` | Cloud scheduler (6 tasks) |
| **Claude API** | haiku per sport, opus orchestrator |
| **Telegram @amilli99_bot** | Picks + interactive Q&A |
| **Google Sheets** | Pick tracker (CLV format, 8 tabs) |
| **The Odds API** | Live odds |
| **ESPN hidden API** | Schedules, injuries, scores (free) |
| **GitHub** | FLIYP-KIC/claude-sports-betting-bot |
| **Python (local)** | run_daily.py, FastF1, nba_api |
| **SQLite (local)** | data/bets.db |
| **Streamlit (local)** | dashboard/app.py |

**Not in use:** Railway, GitHub Actions

---

## Trigger.dev Tasks

| Task | Schedule | Purpose |
|------|----------|---------|
| `amilli-nightly-picks` | 11pm ET | NFL/F1 advance picks |
| `amilli-morning-picks` | 8am ET | NBA/MLB same-day picks |
| `amilli-line-check` | 12/2/4/6/8am ET | Line movement alerts |
| `amilli-auto-grade` | 1am + 3am ET | W/L auto-grade from ESPN |
| `amilli-telegram-poll` | Every minute | Q&A + bet logging |
| `amilli-manual-test` | Manual | `{ "mode": "dry-run" }` |

---

## Sports Active in May 2026

NBA (playoffs) ✅ | MLB (regular) ✅ | UFC (year-round) ✅ | Tennis/Roland Garros ✅ | Soccer/MLS ✅ | NFL ❌ off-season | F1 ✅ race weekends

---

## Immediate Next Items

1. **Supabase** — user has account ready; replace SQLite with Postgres for cloud-accessible data
2. **Optic Odds API key** — contact opticodds.com for UFC/Tennis data
3. **Langfuse tracing** — `pip install langfuse` + wrap Claude calls to track pick quality
4. **DSPy** — viable after 50+ graded bets (~2-3 months of live data)
