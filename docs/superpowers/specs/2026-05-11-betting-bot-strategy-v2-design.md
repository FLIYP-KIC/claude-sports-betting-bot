# Sports Betting Bot — Strategy V2 Design
**Date:** 2026-05-11
**Status:** Approved

---

## Overview

Four sequential phases that fix live bugs, decompose the monolithic trigger.dev tasks into per-sport tasks, integrate sharper data sources, and build a model improvement feedback loop.

**Core strategy constraint (applies to all phases):** All pick selections must use American odds between **-150 and +200** only. Outside this range is rejected regardless of EV.

---

## Phase A — Bug Fixes + Strategy Baseline (Urgent)

### Fix 1: Next-day game filter (nightly task)
- **File:** `trigger/src/lib/odds.ts`
- **Change:** Add `isNextCalendarDayET(utcString: string): boolean` utility. Convert UTC ISO `commence_time` to ET timezone, compare date only against `tomorrow`.
- **Apply in:** `trigger/src/nightly-picks-amilli.ts` — filter games array before passing to Claude. Morning picks task keeps same-day logic.

### Fix 2: Odds range hard cap
- **File 1:** `trigger/src/lib/claude.ts` — add to orchestrator system prompt:
  > "HARD RULE: Only select picks where American odds are between -150 and +200. Any pick with odds below -150 or above +200 MUST be rejected regardless of EV percentage."
- **File 2:** `agents/orchestrator.py` — add post-EV filter:
  ```python
  if pick.american_odds > 200 or pick.american_odds < -150:
      continue  # reject outside risk range
  ```

### Fix 3: Team/odds alignment
- **Files:** `trigger/src/lib/odds.ts`, `trigger/src/lib/espn.ts`
- **Change:** Add `normalizeTeamName(name: string): string` that strips city prefixes and lowercases for matching (e.g., "San Antonio Spurs" → "spurs"). Use this when merging Odds API game objects with ESPN schedule data. Log name mismatches to console for debugging.

---

## Phase B — Per-Sport Trigger.dev Architecture

### New task roster

| Task | Schedule | Sport | Season Guard |
|------|----------|-------|--------------|
| `amilli-nba-picks` | 11pm ET nightly | NBA | Check if NBA season/playoffs active via ESPN |
| `amilli-mlb-picks` | 8am ET mornings | MLB | April–October (exit if no games today) |
| `amilli-ufc-picks` | Sat 6pm ET | UFC | Check for upcoming UFC event within 24h |
| `amilli-f1-picks` | Fri/Sat 6pm ET | F1 | `isF1RaceWeekend()` — race within 72h |
| `amilli-tennis-picks` | 8am ET daily | Tennis | Active tournament detection via ESPN |
| `amilli-soccer-picks` | 10am ET daily | Soccer/MLS | Season detection + games today check |

### Deleted tasks
- `amilli-nightly-picks` — removed, replaced by sport-specific tasks
- `amilli-morning-picks` — removed, replaced by sport-specific tasks

### Unchanged tasks
- `amilli-line-check` — every 2h, all sports
- `amilli-auto-grade` — 1am + 3am ET
- `amilli-telegram-poll` — every minute
- `amilli-manual-test` — manual trigger

### Shared library (`trigger/src/lib/`)
All sport tasks import from existing shared modules: `odds.ts`, `espn.ts`, `claude.ts`, `db.ts`. No duplication. Each task adds only its sport-specific system prompt section and season guard logic.

### Season guard pattern (apply to every task)
```typescript
// At top of every sport task handler:
const hasGamesToday = await checkSportActive('nba'); // sport-specific check
if (!hasGamesToday) {
  logger.info('No NBA games today — task exiting silently');
  return { status: 'no_games', picks: [] };
}
```

### F1 race weekend detection
`isF1RaceWeekend()` queries ESPN F1 calendar endpoint. Returns `true` if a race event is within 72 hours. Used as the season guard for `amilli-f1-picks`.

---

## Phase C — Data Sources Integration

### Layer 1: Sharp odds APIs (TypeScript, `trigger/src/lib/odds.ts`)

**Novig API** (via Optic Odds):
- Provides no-vig pricing — removes bookmaker juice to get true implied probabilities
- When Novig line exists for a game, use as `model_win_prob` input (overrides vig-adjusted Odds API price)
- Config key: `OPTIC_ODDS_API_KEY` (already in .env.example, not yet set)

**ProphetX**:
- Prediction market prices — crowd-sourced probabilities
- Added as a third signal alongside Novig
- High-confidence indicator: when ProphetX and Novig agree within 3 implied-probability percentage points (e.g., both imply 52–55% win probability), flag as `consensus: true` in pick payload

**DraftKings via Optic Odds**:
- Sharpest US sportsbook — their lines move first on sharp action
- Used for line movement detection: DK line has moved >1.5 points since market open = sharp action signal
- Feeds into `monitor/line_monitor.py` and `amilli-line-check` task

### Layer 2: Kaggle historical datasets (Python, `pipeline/kaggle_loader.py`)

New script using `kaggle` Python package:
```python
# kaggle package required: pip install kaggle
# Requires ~/.kaggle/kaggle.json with {"username":"..","key":".."}
# Get key from: kaggle.com → Account → API → Create New Token
from kaggle.api.kaggle_api_extended import KaggleApi
```

**One-time setup:** Download `kaggle.json` from kaggle.com/settings and place at `~/.kaggle/kaggle.json`. Add `KAGGLE_USERNAME` and `KAGGLE_KEY` to `.env.example` as alternatives to the JSON file for cloud environments.

**NBA datasets to download:**
- `eoinamoore/historical-nba-data-and-player-box-scores`
- `wyattowalsh/basketball` (comprehensive NBA stats)
- `zhimlin/nba-3-point-shooters` (3PT efficiency data)

**MLB datasets to download:**
- `seanlahman/the-history-of-baseball`
- `joyshil0599/mlb-hitting-and-pitching-stats-through-the-years`

**Processing pipeline:**
1. Download CSVs to `data/kaggle/{sport}/`
2. Process with pandas — compute team-level season averages
3. Load summaries into Supabase tables: `nba_historical_stats`, `mlb_historical_stats`
4. Schema: `(team_name, season, home_win_pct, away_win_pct, offensive_rating, defensive_rating, avg_total_points, updated_at)`

**Run frequency:** One-time initial load + quarterly refresh. Not called at pick time.

### Layer 3: nba_api expansion (Python, `pipeline/nba.py`)

Already installed (`nba_api`). Expand to fetch:
- Team offensive/defensive ratings (season-to-date)
- Pace factor
- Last-10 game record
- Home/away splits

These fields feed directly into `analysis/nba_model.py`'s `win_probability()` function to improve base probabilities.

### Additional odds types for future consideration
- **Player props** — available via Optic Odds `markets` parameter. Add in Phase C.5.
- **First-half lines** — smaller, less efficient markets. Higher edge. Add alongside props.
- **Alternative spreads** — defer to Phase E (requires more complex EV calculation).
- **Live/in-game odds** — defer to Phase E (requires near-real-time infrastructure).

---

## Phase D — Model Improvement

**Implemented 2026-05-12:** CLV fields, calibration scaffolding, and Langfuse tracing are live. Current CLV capture uses best-effort current odds during auto-grade; pre-game snapshots or a paid historical odds endpoint remain future improvements.

### CLV (Closing Line Value) Feedback Loop

**What it measures:** Did our pick odds beat the closing line? A bet placed at +120 that closes at +110 beat the closing line by 10 cents — strong signal the pick was sharp.

**Implementation:**
- `amilli-auto-grade` task fetches best-effort current odds during grading. The Odds API historical endpoint or pre-game snapshots remain future reliability upgrades.
- New Supabase `bets` columns: `closing_odds INTEGER`, `clv_points REAL`, `closing_fetched BOOLEAN`
- `bankroll_snapshots` table extended with `avg_clv_20 REAL` — rolling 20-bet average CLV
- Telegram grading messages updated to include CLV: "✅ WIN +$42 | CLV: +0.08 (beat the line)"

**Interpretation:** Track `avg_clv` over time. Positive = model is finding real edge. Negative = model is getting picked off by sharp movers.

### Historical Win-Rate Calibration

**Script:** `scripts/calibrate_models.py`

**Process:**
1. Load NBA/MLB historical data from Supabase `nba_historical_stats`, `mlb_historical_stats`
2. Compute actual win rates by game context:
   - Home favorite vs road underdog
   - Back-to-back game records
   - Team rest days (3+ days rest vs 1 day)
3. Output calibration multipliers to `analysis/calibration.py`
4. `nba_model.py` and `mlb_model.py` import and apply these multipliers

**Run trigger:** Manually after 50+ new graded bets accumulate, or quarterly.

### Langfuse Tracing

**Purpose:** Track Claude API call quality over time — which prompts produce winning picks, which sport agents are underperforming.

**Implementation:**
- Add `langfuse` to `requirements.txt`
- Wrap all `anthropic.messages.create()` calls in Python with Langfuse `trace()` and `generation()` decorators
- Wrap TypeScript `anthropic.messages.create()` calls in trigger.dev tasks with Langfuse TS SDK
- Tag each trace with: `sport`, `pick_id`, `final_ev`, `won` (boolean after grading)
- Config keys: `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` (add to .env.example)

**Dashboard:** Langfuse web UI shows pick quality trends by sport, by model (haiku vs opus), and by prompt version.

---

## Architecture Decisions

### Python vs TypeScript split — keep as-is
- **TypeScript (trigger.dev):** Cloud scheduling, Claude API calls, Telegram, Supabase writes
- **Python (local):** Data processing, statistical models, pandas/scipy, nba_api, Kaggle pipelines, backtesting
- No conversion needed. The split is working and plays to each language's strengths.

### HuggingFace — defer
- Not recommended until 6+ months of graded bets
- Claude handles reasoning well for current pick volume
- Revisit if CLV data shows systematic model weaknesses that a fine-tuned classifier could address

---

## Implementation Order

```
Phase A (this session)   → Bug fixes + odds range cap
Phase B (next session)   → Per-sport task decomposition
Phase C (2-3 weeks)      → Data sources integration
Phase D (ongoing)        → CLV loop + calibration + Langfuse
```

Each phase is independently deployable and adds value on its own.
