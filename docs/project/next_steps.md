# Next Steps

This file tracks the next operating cycle after Phase D was deployed and pushed.

---

## Recommended Starting Point

Build **pre-game odds snapshots** next. This is the highest-leverage missing piece because it turns CLV from best-effort into a dependable feedback signal.

Target outcome:

- A Supabase table stores current market lines before games start.
- Scheduled tasks snapshot lines for active sports before pick windows and before game start.
- Auto-grade calculates CLV from the stored snapshot when live odds are no longer available.
- Dashboard/Sheets can show average CLV over the last 20 graded bets.

---

## 1. Monitor Production

After the next scheduled run or manual test:

- Trigger.dev should not show `[Langfuse] setup failed`.
- Langfuse should receive production traces named like `nba-sport-agent`, `mlb-sport-agent`, `nfl-sport-agent`, or `daily-pick-orchestrator`.
- Pick tasks should write to Telegram, Google Sheets, and Supabase.
- Auto-grade should write result values to Google Sheets column R and best-effort closing odds to column S when available.
- Supabase `bets` should fill `closing_odds`, `clv_points`, and `closing_fetched` when closing odds are available.

Useful Supabase check:

```sql
select id, status, american_odds, closing_odds, clv_points, closing_fetched
from bets
order by id desc
limit 20;
```

---

## 2. Build Reliable CLV Snapshots

Add a migration for an `odds_snapshots` table. Suggested columns:

- `id`
- `sport`
- `event_id`
- `event`
- `market`
- `selection`
- `sportsbook`
- `american_odds`
- `point`
- `commence_time`
- `fetched_at`

Then add a Trigger task or shared helper that stores snapshots for active games. Auto-grade should prefer the closest snapshot before game start; if no snapshot exists, keep the current best-effort live-odds fallback.

---

## 3. Add CLV Reporting

Once snapshots exist, add one or both:

- Streamlit CLV view: average CLV, last 20 CLV, CLV by sport, and CLV trend.
- Telegram weekly summary: graded bets, ROI, average CLV, and biggest positive/negative CLV moves.

This should come before model calibration, because CLV is the early signal that the model is beating the market even before win/loss sample size is large.

---

## 4. Add Data Provider Upgrades

External setup still pending:

- `OPTIC_ODDS_API_KEY`: enables stronger UFC/Tennis/Soccer/player-prop payloads.
- ProphetX access/secret keys: enables prediction-market price comparison once production endpoint details are confirmed.

After keys are added, run a dry/manual test for each sport and inspect payload quality before trusting scheduled picks.

---

## 5. Calibrate After Enough Bets

Wait for at least 20-50 graded NBA/MLB bets before generating calibration multipliers.

```bash
source .venv/bin/activate
python scripts/calibrate_models.py
git diff analysis/calibration.py
```

Commit generated calibration only after reviewing sample size, contexts, and resulting probabilities.

---

## 6. Maintenance Queue

Run verification before meaningful code changes:

```bash
source .venv/bin/activate
python -m pytest tests/ -v
python -m compileall -q . -x './\.venv|./trigger/node_modules|./data|./credentials'

cd trigger
npm test -- --run
npx tsc --noEmit
```

Known maintenance items:

- `pip check` currently reports a `python-telegram-bot==20.7` / `httpx>=0.27.0` dependency conflict.
- `npm audit --omit=dev --audit-level=high` reports Trigger-related transitive vulnerabilities. Treat this as a separate dependency-upgrade pass so deployment compatibility is not accidentally broken.
- No GitHub Actions/CI workflow is configured yet.
