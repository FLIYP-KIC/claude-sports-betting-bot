# Next Steps

This file tracks the immediate path from the current Phase D deployment to a clean GitHub push and the next operating cycle.

---

## 1. Finish Review And Commit

Run the full verification suite:

```bash
source .venv/bin/activate
python -m pytest tests/ -v
python -m compileall -q . -x './\.venv|./trigger/node_modules|./data|./credentials'

cd trigger
npm test -- --run
npx tsc --noEmit
```

Expected:

- Python tests pass
- Trigger tests pass
- TypeScript compile passes
- `pip check` may still report the known `python-telegram-bot` / `httpx` conflict
- `npm audit` may still report Trigger-related transitive vulnerabilities

Before pushing, inspect:

```bash
git status --short
git diff --stat
```

Do not commit `.env`, `data/`, `.venv/`, credentials, or `trigger/node_modules/`.

---

## 2. Push Phase D

Suggested commit shape:

```bash
git add \
  .env.example \
  config.py requirements.txt run_daily.py api/main.py \
  agents/tracing.py agents/chat_agent.py agents/orchestrator.py agents/sport_agents.py \
  analysis/calibration.py analysis/nba_model.py analysis/mlb_model.py \
  scripts/calibrate_models.py \
  tracker/models.py tracker/database.py tracker/supabase_db.py tracker/clv_export.py tracker/sheets_export.py \
  trigger/package.json trigger/package-lock.json \
  trigger/src/lib/langfuse.ts trigger/src/lib/claude.ts trigger/src/lib/db.ts trigger/src/lib/odds.ts \
  trigger/src/auto-grade-amilli.ts \
  supabase/migrations/20260511_phase_d_clv.sql \
  tests/test_calibration.py tests/test_clv.py tests/test_runtime_guards.py \
  docs/project/context.md docs/project/next_steps.md docs/project/tasks.md docs/project/agent_handoff.md docs/project/decisions.md \
  docs/plans/2026-04-29-trigger-dev-tasks.md CLAUDE.md

git commit -m "feat: activate phase d feedback loop"
git push
```

`AGENTS.md` is currently untracked. Decide whether it should become part of the repository before staging it.

---

## 3. Monitor Production

After the next scheduled run or manual test:

- Trigger.dev should not show `[Langfuse] setup failed`.
- Langfuse should receive production traces named like `nba-sport-agent`, `mlb-sport-agent`, `trigger-orchestrator`, or `telegram-answer-question`.
- Auto-grade should write result values to Google Sheets column R and best-effort closing odds to column S.
- Supabase `bets` should fill `closing_odds`, `clv_points`, and `closing_fetched` when closing odds are available.

Useful Supabase check:

```sql
select id, status, american_odds, closing_odds, clv_points, closing_fetched
from bets
order by id desc
limit 20;
```

---

## 4. Calibrate After Enough Bets

Wait for at least 20-50 graded NBA/MLB bets before generating calibration multipliers.

```bash
source .venv/bin/activate
python scripts/calibrate_models.py
git diff analysis/calibration.py
```

Commit generated calibration only after reviewing the sample size and contexts.

---

## 5. Data Source Upgrades

Highest-value external setup still pending:

- `OPTIC_ODDS_API_KEY`: enables primary UFC/Tennis/Soccer/player-prop payloads.
- ProphetX access/secret keys: enables prediction-market price comparison once production endpoint details are confirmed.
- CLV improvement: add pre-game odds snapshots or a paid historical odds endpoint if The Odds API no longer returns lines during auto-grade.
