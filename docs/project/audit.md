# Project Audit — 2026-05-13

## Executive Summary

This project is now a live multi-sport betting workflow, not just a scaffold. It can fetch odds and sports context, ask Claude agents for candidate bets, enforce risk rules, size wagers, send Telegram picks, write Google Sheets/Supabase records, auto-grade results, and trace model calls in Langfuse.

The strongest next move is to improve feedback quality: build pre-game odds snapshots, then expose CLV in the dashboard/reports. More sports and fancier models matter less until the system can reliably answer, "Did our line beat the market?"

---

## What Is Built

### Local Python Pipeline

- `run_daily.py` supports live, dry-run, and cloud modes.
- Sport/date guards skip off-season sports and filter games to the target ET date.
- Local runs can save to SQLite, export Excel, export CLV workbook format, and sync Google Sheets.
- Cloud mode can write directly to Supabase and Google Sheets.

### Data Sources

- The Odds API is wired for moneyline/spread/total odds.
- ESPN hidden APIs are wired for schedules, scores, injuries, headlines, and auto-grade context.
- NBA/MLB/NFL Python fetchers exist with sport-specific enrichment.
- F1 uses Jolpica/FastF1-style context and has race-weekend guards.
- Kaggle historical NBA/MLB loader can populate Supabase historical stat tables.
- Optic Odds and ProphetX scaffolding exists but is inactive until credentials/endpoints are configured.

### Analysis And Risk

- EV math, implied probability, vig removal, and Kelly sizing are implemented.
- Bet sizing uses 25% fractional Kelly with 1-3% bankroll caps.
- A 20% drawdown halt is implemented.
- Odds are capped to the strategy range of `-150` through `+200`.
- NBA, MLB, NFL, UFC, Tennis, Soccer, and F1 model helpers exist.
- NBA/MLB calibration helpers exist but multipliers are intentionally empty until enough graded bets accumulate.

### Agent Layer

- Python agent path: sport agents plus orchestrator in `agents/`.
- Trigger path: pure TypeScript Claude calls in `trigger/src/lib/claude.ts`.
- Per-sport agents return JSON candidate picks.
- Orchestrator selects final picks, applies limits, and falls back gracefully if Claude/API parsing fails.
- Interactive Telegram Q&A can answer picks/results/odds-style questions.

### Cloud Automation

- Trigger.dev project `proj_buyuhinpznerrlsdetxs` has 10 tasks: 9 scheduled, 1 manual.
- Deployed version: `20260512.2`.
- Current pushed commit: `087c108 feat: ship trigger phases and phase d feedback loop`.
- CLI/package versions are pinned to Trigger `4.4.5` for deploy compatibility.

### Persistence And Exports

- SQLite local tracker exists at `data/bets.db`.
- Supabase cloud tracker is wired for production tasks.
- Google Sheets tracker writes picks/results/CLV columns.
- Excel and CLV-format workbook exports exist.
- Supabase Phase D migration added `closing_odds`, `clv_points`, `closing_fetched`, and `avg_clv_20`.

### Notifications And Operations

- Telegram sends picks, dry-run results, line alerts, auto-grade summaries, and Q&A responses.
- Line monitor checks pending bets for meaningful odds movement and injury/news alerts.
- Manual Trigger test supports Telegram, dry-run, and line-check modes.

### Observability And Tests

- Langfuse tracing is active for Python and Trigger Claude calls.
- Tracing is best-effort and should never block betting tasks.
- Python tests cover EV, bankroll, tracker, CLV, calibration, runtime guards, and orchestration filters.
- Trigger tests cover date filtering, odds-range filtering, and team normalization.

---

## What Is Live Right Now

- Trigger.dev scheduled production tasks are live.
- Supabase CLV migration has been applied.
- Langfuse production traces have been verified.
- `.env` has local values for Anthropic, The Odds API, Telegram, Google Sheets, Supabase, Langfuse, and Kaggle.
- `OPTIC_ODDS_API_KEY`, `PROPHETX_ACCESS_KEY`, and `PROPHETX_SECRET_KEY` are not set.
- GitHub is up to date with the Phase D implementation.

---

## What Is Not Built Yet

- Reliable pre-game odds snapshots for CLV.
- Supabase-backed Streamlit dashboard mode.
- CLV dashboard panels or weekly CLV report.
- Generated calibration multipliers from real graded-bet sample size.
- Active Optic Odds production integration.
- Active ProphetX consensus integration.
- CI/GitHub Actions verification.
- Historical odds paid endpoint integration.
- Parlay strategy.
- Full production-grade dependency/security maintenance pass.

---

## Key Findings

1. **CLV is the main feedback bottleneck.** The current auto-grade task can only capture closing odds if The Odds API still returns the market. Pre-game snapshots should be the next build.
2. **Production data lives in Supabase/Sheets, but the dashboard reads SQLite.** The dashboard is useful locally, but it is not yet the live production cockpit.
3. **UFC/Tennis/Soccer/player props are not at intended quality until Optic Odds is active.** The code is ready for the key, but the current data feed is weaker for these markets.
4. **ProphetX is a scaffold, not a working source.** Auth and endpoint shape still need confirmation with real credentials.
5. **Calibration is correctly delayed.** Generating multipliers before 20-50 graded NBA/MLB bets would add noise, not signal.
6. **Auto-grade and bet matching are pragmatic but not perfect.** Current matching uses Sheets rows, sport grouping, team keywords, and Claude W/L judgment. It works for the personal workflow but should be hardened if bet volume grows.
7. **The Railway/FastAPI surface appears optional/legacy.** Current production scheduling is Trigger.dev-native, so future docs and work should avoid treating Railway as required unless the architecture changes.
8. **Dependency maintenance should be separate from betting features.** `python-telegram-bot==20.7` conflicts with the current `httpx` requirement, and Trigger transitive npm audit findings should be reviewed without casually upgrading deployment-critical packages.

---

## Recommended Roadmap

### Priority 1 — Reliable CLV

- Add Supabase `odds_snapshots`.
- Snapshot active sport lines before games start.
- Auto-grade from snapshots first, live odds second.
- Add tests around CLV selection from snapshots.

### Priority 2 — CLV Visibility

- Add dashboard columns/panels for closing odds, CLV points, average CLV, and CLV by sport.
- Add a weekly Telegram performance summary.
- Track last-20 average CLV in `bankroll_snapshots.avg_clv_20`.

### Priority 3 — Data Source Upgrade

- Add `OPTIC_ODDS_API_KEY` locally and in Trigger.dev.
- Verify UFC/Tennis/Soccer/player-prop payloads before enabling larger pick volume.
- Add ProphetX only after credentials and endpoint shape are confirmed.

### Priority 4 — Calibration

- Wait for 20-50 graded NBA/MLB bets.
- Run `scripts/calibrate_models.py`.
- Review generated contexts and sample size before committing.

### Priority 5 — Maintenance

- Add CI for Python tests, compileall, Trigger tests, and TypeScript compile.
- Resolve the Python `httpx`/Telegram dependency conflict.
- Review npm audit findings with Trigger compatibility in mind.

---

## Suggested Definition Of Ready For The Next Phase

The next phase should be considered ready when:

- At least one full scheduled pick cycle writes to Telegram, Sheets, Supabase, and Langfuse without errors.
- Auto-grade successfully grades at least one completed bet.
- CLV is captured either from live odds or the new snapshot table.
- Dashboard/reporting makes CLV visible enough to review model quality.

---

## Verification Commands

```bash
source .venv/bin/activate
python -m pytest tests/ -v
python -m compileall -q . -x './\.venv|./trigger/node_modules|./data|./credentials'

cd trigger
npm test -- --run
npx tsc --noEmit
```
