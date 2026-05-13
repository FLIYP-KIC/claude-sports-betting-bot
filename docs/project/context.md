# Project Context

## What This Is

An automated multi-agent sports betting system. Claude analyzes live odds and verified game data, selects positive-EV bets, sends picks to Telegram, tracks results in Google Sheets/SQLite/Supabase, auto-grades settled bets from ESPN scores, and now records CLV plus Langfuse traces for model improvement.

**Starting bankroll:** $500 | **Target window:** 6 months (May-October 2026)

---

## Current Build State (as of 2026-05-13)

**Status: Live on Trigger.dev, pushed to GitHub, Supabase CLV migration applied, Langfuse tracing active. Deployed version `20260512.2`; latest local/GitHub commit is `087c108 feat: ship trigger phases and phase d feedback loop`.**

Phases A-D are implemented:

- Phase A: runtime bug fixes, odds cap, team/date guards
- Phase B: per-sport Trigger.dev task decomposition
- Phase C: sharper data-source scaffolding and historical stats pipeline
- Phase D: CLV feedback loop, calibration scaffolding, Langfuse tracing

### API Keys Configured

Local `.env` presence was checked on 2026-05-13 without exposing values.

| Key | Status |
|-----|--------|
| `ANTHROPIC_API_KEY` | Set locally + Trigger.dev |
| `ODDS_API_KEY` | Set locally + Trigger.dev |
| `AMILLI_BOT_TOKEN` | Set locally + Trigger.dev |
| `AMILLI_CHAT_ID` | Set locally + Trigger.dev |
| `GOOGLE_SHEET_ID` | Set locally + Trigger.dev |
| `GOOGLE_SERVICE_ACCOUNT_B64` | Set locally + Trigger.dev |
| `SUPABASE_URL` | Set locally + Trigger.dev |
| `SUPABASE_KEY` | Set locally + Trigger.dev |
| `LANGFUSE_PUBLIC_KEY` | Set locally + Trigger.dev |
| `LANGFUSE_SECRET_KEY` | Set locally + Trigger.dev |
| `LANGFUSE_BASE_URL` | `https://us.cloud.langfuse.com` |
| `KAGGLE_API_TOKEN` | Set locally |
| `OPTIC_ODDS_API_KEY` | Not set |
| `PROPHETX_ACCESS_KEY` / `PROPHETX_SECRET_KEY` | Not set |

---

## Dev Stack

| Tool | Role |
|------|------|
| **Trigger.dev** `proj_buyuhinpznerrlsdetxs` | Cloud scheduler, deployed version `20260512.2` |
| **Claude API** | Haiku per-sport analysis, Opus orchestration |
| **Langfuse** | Tracing for Python and Trigger.dev Claude calls |
| **Telegram @amilli99_bot** | Picks, grading summaries, interactive Q&A |
| **Google Sheets** | CLV-format pick tracker |
| **The Odds API** | Live odds and best available lines |
| **Optic Odds API** | Planned primary source for UFC/Tennis/Soccer/player props once key is added |
| **ProphetX** | Planned prediction-market odds source |
| **ESPN hidden API** | Schedules, scores, injuries, news |
| **Supabase** `ikuuayarxwixhwusjdos` | Cloud Postgres for picks, bets, snapshots, historical stats, CLV fields |
| **SQLite** | Local tracker at `data/bets.db` |
| **Streamlit** | Local dashboard at `dashboard/app.py` |
| **FastAPI** | Optional/legacy webhook surface at `api/main.py`; current production scheduling runs through Trigger.dev tasks |

---

## Trigger.dev Tasks — 9 Scheduled, 1 Manual

Use `cd trigger && npm run deploy` to deploy. The package scripts pin Trigger CLI `4.4.5` so it matches `@trigger.dev/sdk` and `@trigger.dev/build`.

| Task | Schedule | Purpose |
|------|----------|---------|
| `amilli-nba-picks` | 11pm ET | NBA-only picks, season guard |
| `amilli-mlb-picks` | 8am ET | MLB-only picks, season guard |
| `amilli-ufc-picks` | Sat 6pm ET | UFC-only picks, odds guard |
| `amilli-f1-picks` | Fri/Sat 6pm ET | F1 race-weekend picks |
| `amilli-tennis-picks` | 8am ET | Tennis picks, odds guard |
| `amilli-soccer-picks` | 10am ET | Soccer/MLS picks, odds guard |
| `amilli-line-check` | 12/2/4/6/8am ET | Line movement alerts |
| `amilli-auto-grade` | 1am + 3am ET | ESPN W/L grading plus best-effort CLV capture |
| `amilli-telegram-poll` | Every minute | Q&A + bet logging |
| `amilli-manual-test` | Manual | Dry-run/test harness |

**Free plan cap:** 10 schedules. Currently using 9/10.

---

## Strategy Rules

- Odds range: -150 to +200 American odds
- Minimum EV: 4%
- Max picks per sport: 2
- Max daily total picks: 4
- Kelly sizing: 25% fractional, capped 1-3% of bankroll
- Stop-loss: 20% drawdown halts picks
- Local runner guards inactive sports by season and filters games to the target ET calendar day

---

## Supabase Tables

| Table | Purpose |
|-------|---------|
| `picks` | All pick selections |
| `bets` | Placed bets, results, `closing_odds`, `clv_points`, `closing_fetched` |
| `bankroll_snapshots` | Bankroll history plus `avg_clv_20` |
| `nba_historical_stats` | Team stats from Kaggle |
| `mlb_historical_stats` | Team stats from Kaggle |

The Phase D migration lives at `supabase/migrations/20260511_phase_d_clv.sql` and has been applied to Supabase.

---

## Phase D Feedback Loop

### CLV

- `amilli-auto-grade` fetches current best odds during grading and writes them as best-effort closing odds.
- Google Sheets column S and Supabase `bets.closing_odds` are now populated when a closing line is available.
- CLV points are decimal-odds deltas: positive means our line beat the closing line.
- Limitation: The Odds API may stop returning odds after game start. A future upgrade should snapshot pre-game lines or use a paid historical odds endpoint.

### Calibration

- `analysis/calibration.py` is intentionally empty by default.
- `scripts/calibrate_models.py` reads graded Supabase NBA/MLB bets and regenerates calibration multipliers after enough sample exists.
- Run after at least 20-50 graded bets, then review `analysis/calibration.py` before committing the generated values.

### Langfuse

- Python agents use `agents/tracing.py`.
- Trigger.dev agents use `trigger/src/lib/langfuse.ts`.
- Confirmed traces include local preflight traces and production `nba/mlb/nfl-sport-agent` traces.

---

## Current Gaps

1. `OPTIC_ODDS_API_KEY` is not configured, so UFC/Tennis/Soccer/player props are still limited to current fallback coverage.
2. ProphetX credentials and final market-data endpoint are not configured, so prediction-market consensus is scaffolded but inactive.
3. CLV capture is best-effort because it fetches odds during auto-grade; pre-game snapshots are not built yet.
4. Calibration multipliers are intentionally empty until enough graded bets exist.
5. The Streamlit dashboard reads local SQLite only and does not yet show live Supabase CLV/production metrics.
6. No CI workflow is configured yet; verification is run manually.

---

## Current Priorities

1. Monitor the next scheduled production runs for stable Langfuse traces, Sheets writes, Supabase writes, and auto-grade CLV fields.
2. Build pre-game odds snapshots in Supabase so CLV is reliable even when post-game odds disappear.
3. Add CLV reporting to the dashboard and/or a daily Telegram summary.
4. Add `OPTIC_ODDS_API_KEY` when available, then verify UFC/Tennis/Soccer/player-prop payload quality.
5. Add ProphetX only after credentials and production endpoint details are confirmed.
6. Run calibration generation after at least 20-50 graded NBA/MLB bets, then review before committing generated multipliers.
