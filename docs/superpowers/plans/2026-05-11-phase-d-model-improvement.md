# Phase D: Model Improvement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Status 2026-05-12:** Implemented and deployed as Trigger.dev version `20260512.2`. Supabase CLV columns are applied and Langfuse production traces are visible. This file remains as the implementation plan; see `docs/project/context.md` and `docs/project/tasks.md` for current operating status.

**Goal:** Build a CLV (Closing Line Value) feedback loop, historical win-rate calibration script, and Langfuse observability tracing for all Claude API calls.

**Architecture:** CLV: extend `amilli-auto-grade` to fetch closing odds and store in Supabase `bets` table. Calibration: a standalone Python script that reads historical Supabase data and outputs multipliers. Langfuse: wrap all `anthropic.messages.create()` calls in both Python and TypeScript with trace decorators.

**Tech Stack:** TypeScript (auto-grade task), Python/pandas (calibration), Langfuse Python + TS SDKs, Supabase

**Prerequisite:** Phase A, B, C complete. At least a few picks graded in Supabase `bets` table. Langfuse account created at cloud.langfuse.com (free tier available).

---

## File Map

| Action | File | Change |
|--------|------|--------|
| Modify | `trigger/src/auto-grade-amilli.ts` | Add closing odds fetch + CLV calculation |
| Modify | `trigger/src/lib/db.ts` | Add `updateBetCLV()` function |
| Create | `scripts/calibrate_models.py` | Read Supabase historical data, output calibration multipliers |
| Create | `analysis/calibration.py` | Calibration multiplier data + `apply_calibration()` function |
| Modify | `analysis/nba_model.py` | Import and apply calibration multipliers |
| Modify | `analysis/mlb_model.py` | Import and apply calibration multipliers |
| Modify | `requirements.txt` | Add `langfuse` |
| Modify | `trigger/package.json` | Add `langfuse` dependency |
| Modify | `agents/orchestrator.py` | Wrap Claude calls with Langfuse tracing |
| Modify | `agents/sport_agents.py` | Wrap Claude calls with Langfuse tracing |
| Modify | `trigger/src/lib/claude.ts` | Wrap Claude calls with Langfuse TS SDK |
| Modify | `.env.example` | Add `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` |
| Create | `tests/test_calibration.py` | Unit tests for calibration math |

---

## Task 1: Add CLV columns to Supabase bets table

- [ ] **Step 1: Apply migration in Supabase SQL Editor**

Run in Supabase dashboard SQL Editor for project `ikuuayarxwixhwusjdos`:

```sql
ALTER TABLE bets
  ADD COLUMN IF NOT EXISTS closing_odds     REAL,
  ADD COLUMN IF NOT EXISTS clv_points       REAL,
  ADD COLUMN IF NOT EXISTS closing_fetched  BOOLEAN DEFAULT FALSE;

ALTER TABLE bankroll_snapshots
  ADD COLUMN IF NOT EXISTS avg_clv_20 REAL;
```

- [ ] **Step 2: Verify columns exist**

```sql
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'bets'
  AND column_name IN ('closing_odds', 'clv_points', 'closing_fetched');
```

Expected: 3 rows returned.

- [ ] **Step 3: Commit migration record**

```bash
git commit --allow-empty -m "db: add CLV columns to bets and avg_clv_20 to bankroll_snapshots"
```

---

## Task 2: Add updateBetCLV() to db.ts

**Files:**
- Modify: `trigger/src/lib/db.ts`

- [ ] **Step 1: Read db.ts to understand current structure**

```bash
cat trigger/src/lib/db.ts 2>&1
```

- [ ] **Step 2: Add updateBetCLV() function**

Open `trigger/src/lib/db.ts`. After the last existing function, add:

```typescript
/**
 * Update a bet record with its closing line odds and CLV.
 * CLV points = (our bet odds in decimal) - (closing odds in decimal)
 * Positive = we beat the closing line (sharp pick signal).
 */
export async function updateBetCLV(
  betId: string,
  closingOdds: number,
  ourOdds: number,
): Promise<void> {
  const toDecimal = (american: number): number =>
    american > 0 ? american / 100 + 1 : 100 / Math.abs(american) + 1;

  const clvPoints = parseFloat(
    (toDecimal(ourOdds) - toDecimal(closingOdds)).toFixed(4)
  );

  await supabase
    .from("bets")
    .update({
      closing_odds:    closingOdds,
      clv_points:      clvPoints,
      closing_fetched: true,
    })
    .eq("id", betId);
}
```

- [ ] **Step 3: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 4: Commit**

```bash
git add trigger/src/lib/db.ts
git commit -m "feat: add updateBetCLV() to track closing line value"
```

---

## Task 3: Extend auto-grade task with CLV fetching

**Files:**
- Modify: `trigger/src/auto-grade-amilli.ts`

- [ ] **Step 1: Read the current auto-grade task**

```bash
cat trigger/src/auto-grade-amilli.ts 2>&1
```

Note the existing grading logic before editing.

- [ ] **Step 2: Add closing odds fetch to auto-grade-amilli.ts**

In `trigger/src/auto-grade-amilli.ts`, add the import for `updateBetCLV` at the top:

```typescript
import { updateBetCLV } from "./lib/db.js";
import { fetchOdds, SPORT_KEYS } from "./lib/odds.js";
```

After grading each bet (inside the loop where `result` is determined), add the closing line fetch:

```typescript
// Attempt to fetch closing odds for CLV tracking
// Use the last available odds snapshot as proxy for closing line
try {
  const sportKey = SPORT_KEYS[bet.sport?.toLowerCase() ?? ""];
  if (sportKey && bet.americanOdds && !bet.closingFetched) {
    const currentOdds = await fetchOdds(sportKey);
    const matchingGame = currentOdds.find((g) =>
      g.homeTeam.toLowerCase().includes(bet.selection?.toLowerCase() ?? "") ||
      g.awayTeam.toLowerCase().includes(bet.selection?.toLowerCase() ?? "")
    );
    if (matchingGame) {
      const relevantOdds = matchingGame.bestHomeOdds ?? matchingGame.bestAwayOdds;
      if (relevantOdds) {
        await updateBetCLV(bet.id, relevantOdds, bet.americanOdds);
        console.log(`[grade] CLV recorded for bet ${bet.id}: closing ${relevantOdds}, ours ${bet.americanOdds}`);
      }
    }
  }
} catch (e) {
  console.log(`[grade] CLV fetch failed for bet ${bet.id}: ${e}`);
}
```

- [ ] **Step 3: Update Telegram grade message to include CLV**

Find the message formatter in `auto-grade-amilli.ts`. After the W/L result line, add CLV display:

```typescript
// After the existing W/L emoji line, add:
const clvLine = bet.clvPoints != null
  ? `CLV: ${bet.clvPoints > 0 ? "+" : ""}${bet.clvPoints.toFixed(3)} (${bet.clvPoints > 0 ? "beat the line ✓" : "behind the line"})`
  : "";
if (clvLine) lines.push(`  ${clvLine}`);
```

- [ ] **Step 4: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 5: Commit**

```bash
git add trigger/src/auto-grade-amilli.ts
git commit -m "feat: auto-grade task now tracks CLV for graded bets"
```

---

## Task 4: Create calibration system

**Files:**
- Create: `scripts/calibrate_models.py`
- Create: `analysis/calibration.py`
- Create: `tests/test_calibration.py`

- [ ] **Step 1: Write failing test**

Create `tests/test_calibration.py`:

```python
"""Tests for calibration multiplier logic."""


def test_apply_calibration_returns_clamped_probability():
    from analysis.calibration import apply_calibration

    # Home team that historically wins 60% as home favorite
    result = apply_calibration(base_prob=0.55, context="home_favorite", sport="nba")
    assert 0.0 <= result <= 1.0


def test_apply_calibration_no_context_returns_base():
    from analysis.calibration import apply_calibration

    result = apply_calibration(base_prob=0.55, context="unknown_context", sport="nba")
    # Unknown context → no adjustment → return base prob
    assert abs(result - 0.55) < 0.05


def test_compute_calibration_multipliers_from_records():
    from analysis.calibration import compute_multipliers_from_history

    history = [
        {"context": "home_favorite", "sport": "nba", "won": True},
        {"context": "home_favorite", "sport": "nba", "won": True},
        {"context": "home_favorite", "sport": "nba", "won": False},
        {"context": "road_underdog", "sport": "nba", "won": False},
        {"context": "road_underdog", "sport": "nba", "won": False},
    ]

    multipliers = compute_multipliers_from_history(history)

    assert "nba" in multipliers
    assert "home_favorite" in multipliers["nba"]
    # 2/3 = 0.667 win rate for home_favorite
    assert abs(multipliers["nba"]["home_favorite"] - 0.667) < 0.01
```

- [ ] **Step 2: Run to confirm failure**

```bash
source .venv/bin/activate && python -m pytest tests/test_calibration.py -v 2>&1
```

Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.calibration'`

- [ ] **Step 3: Create analysis/calibration.py**

Create `analysis/calibration.py`:

```python
"""
Model Calibration

Stores calibration multipliers derived from historical bet outcomes.
Provides apply_calibration() for use by sport models.

Multipliers are generated by scripts/calibrate_models.py.
Update quarterly or when 50+ new graded bets accumulate.
"""
from __future__ import annotations

# Default multipliers (1.0 = no adjustment).
# Updated by calibrate_models.py after enough graded bets accumulate.
CALIBRATION_MULTIPLIERS: dict[str, dict[str, float]] = {
    "nba": {
        "home_favorite":   1.0,   # home team favored (moneyline favorite)
        "road_underdog":   1.0,   # road team as underdog
        "b2b_home":        0.95,  # home team on back-to-back (historically 5% worse)
        "b2b_road":        0.92,  # road team on back-to-back (historically 8% worse)
    },
    "mlb": {
        "home_favorite":   1.0,
        "road_underdog":   1.0,
        "f5_pitching_edge": 1.0,  # strong pitcher matchup for F5 bets
    },
}


def apply_calibration(base_prob: float, context: str, sport: str) -> float:
    """
    Apply a calibration multiplier to a base win probability.
    Clamps result to [0.05, 0.95] to prevent extreme values.
    """
    multiplier = CALIBRATION_MULTIPLIERS.get(sport, {}).get(context, 1.0)
    adjusted = base_prob * multiplier
    return max(0.05, min(0.95, adjusted))


def compute_multipliers_from_history(
    records: list[dict],
) -> dict[str, dict[str, float]]:
    """
    Compute win rate per (sport, context) from graded bet history.
    Each record must have: {'sport': str, 'context': str, 'won': bool}
    Returns dict of {sport: {context: win_rate}} — ready to write to CALIBRATION_MULTIPLIERS.
    """
    from collections import defaultdict

    wins: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    totals: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))

    for record in records:
        sport = record.get("sport", "")
        ctx = record.get("context", "")
        if not sport or not ctx:
            continue
        totals[sport][ctx] += 1
        if record.get("won"):
            wins[sport][ctx] += 1

    result: dict[str, dict[str, float]] = {}
    for sport, contexts in totals.items():
        result[sport] = {}
        for ctx, total in contexts.items():
            if total >= 10:  # only calibrate with meaningful sample size
                result[sport][ctx] = round(wins[sport][ctx] / total, 3)
    return result
```

- [ ] **Step 4: Create scripts/calibrate_models.py**

Create `scripts/calibrate_models.py`:

```python
"""
Model Calibration Script

Reads graded bets from Supabase, computes win rates by game context,
and writes updated multipliers to analysis/calibration.py.

Run when: 50+ new graded bets have accumulated, or quarterly.

Usage:
    source .venv/bin/activate
    python scripts/calibrate_models.py
"""
from __future__ import annotations

import ast
import textwrap
from pathlib import Path

from analysis.calibration import compute_multipliers_from_history
from tracker.supabase_db import get_client


def classify_context(bet: dict) -> str | None:
    """
    Map a bet record to a calibration context key.
    Returns None if context cannot be determined.
    """
    odds = bet.get("american_odds") or bet.get("americanOdds")
    reasoning = (bet.get("reasoning") or "").lower()

    if odds is None:
        return None

    # B2B detection from reasoning text
    if "b2b" in reasoning or "back-to-back" in reasoning:
        if "home" in reasoning:
            return "b2b_home"
        return "b2b_road"

    # Home/away from odds
    if odds <= 0:
        return "home_favorite"  # favorites are usually home
    return "road_underdog"      # underdogs are usually road


def run_calibration() -> None:
    client = get_client()
    result = client.table("bets").select(
        "sport, american_odds, americanOdds, reasoning, result"
    ).not_.is_("result", "null").execute()

    bets = result.data or []
    if len(bets) < 10:
        print(f"[calibrate] Only {len(bets)} graded bets — need at least 10 to calibrate. Skipping.")
        return

    records = []
    for bet in bets:
        context = classify_context(bet)
        if not context:
            continue
        won = str(bet.get("result", "")).upper() == "W"
        records.append({
            "sport":   bet.get("sport", ""),
            "context": context,
            "won":     won,
        })

    multipliers = compute_multipliers_from_history(records)
    print(f"[calibrate] Computed multipliers from {len(records)} records:")
    for sport, ctxs in multipliers.items():
        for ctx, val in ctxs.items():
            print(f"  {sport}.{ctx} = {val}")

    # Write back to analysis/calibration.py
    cal_path = Path("analysis/calibration.py")
    content = cal_path.read_text()

    new_multipliers = "CALIBRATION_MULTIPLIERS: dict[str, dict[str, float]] = " + repr(multipliers)
    # Replace only the CALIBRATION_MULTIPLIERS assignment block
    lines = content.split("\n")
    start = next((i for i, l in enumerate(lines) if l.startswith("CALIBRATION_MULTIPLIERS")), None)
    if start is None:
        print("[calibrate] Could not find CALIBRATION_MULTIPLIERS in calibration.py — aborting")
        return

    # Find end of the dict (lines until next empty line or function def)
    end = start + 1
    while end < len(lines) and not (lines[end] == "" or lines[end].startswith("def ")):
        end += 1

    lines[start:end] = new_multipliers.split("\n")
    cal_path.write_text("\n".join(lines))
    print(f"[calibrate] Updated {cal_path} with new multipliers.")


if __name__ == "__main__":
    run_calibration()
```

- [ ] **Step 5: Run tests to confirm they pass**

```bash
source .venv/bin/activate && python -m pytest tests/test_calibration.py -v 2>&1
```

Expected: All 3 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add analysis/calibration.py scripts/calibrate_models.py tests/test_calibration.py
git commit -m "feat: add calibration system with win-rate multipliers"
```

---

## Task 5: Add Langfuse tracing

**Files:**
- Modify: `requirements.txt`
- Modify: `trigger/package.json`
- Modify: `agents/orchestrator.py`
- Modify: `agents/sport_agents.py`
- Modify: `trigger/src/lib/claude.ts`
- Modify: `.env.example`

- [ ] **Step 1: Add Langfuse dependencies**

Open `requirements.txt`. Add:

```
langfuse>=2.0.0
```

Open `trigger/package.json`. In `"dependencies"`, add:

```json
"langfuse": "^3.0.0"
```

Install both:

```bash
source .venv/bin/activate && pip install langfuse 2>&1
cd trigger && npm install 2>&1
```

- [ ] **Step 2: Add Langfuse env vars to .env.example**

Open `.env.example`. Add:

```bash
# Langfuse observability (cloud.langfuse.com — free tier)
LANGFUSE_PUBLIC_KEY=your_langfuse_public_key
LANGFUSE_SECRET_KEY=your_langfuse_secret_key
LANGFUSE_HOST=https://cloud.langfuse.com
```

- [ ] **Step 3: Add Python Langfuse tracing to orchestrator.py**

Open `agents/orchestrator.py`. After the existing imports (after line 8), add:

```python
import os


def _get_langfuse():
    """Return a Langfuse client if keys are configured, else None."""
    try:
        if os.getenv("LANGFUSE_PUBLIC_KEY"):
            from langfuse import Langfuse
            return Langfuse(
                public_key=os.environ["LANGFUSE_PUBLIC_KEY"],
                secret_key=os.environ["LANGFUSE_SECRET_KEY"],
                host=os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com"),
            )
    except Exception:
        pass
    return None
```

In `orchestrate_daily_picks()`, find the `client.messages.create()` call (around line 78). Wrap it with Langfuse tracing:

```python
    lf = _get_langfuse()
    trace = lf.trace(name="orchestrator", metadata={"sport": "all", "bankroll": current_bankroll}) if lf else None
    generation = trace.generation(
        name="orchestrate_picks",
        model=ORCHESTRATOR_MODEL,
        input=user_message,
    ) if trace else None

    try:
        client = _get_client()
        response = client.messages.create(
            model=ORCHESTRATOR_MODEL,
            max_tokens=2048,
            system=ORCHESTRATOR_SYSTEM,
            messages=[{"role": "user", "content": user_message}],
        )
        text = response.content[0].text.strip()
        if generation:
            generation.end(output=text[:500])  # truncate for storage
        # ... rest of existing parsing logic unchanged
```

- [ ] **Step 4: Add TypeScript Langfuse tracing to claude.ts**

Open `trigger/src/lib/claude.ts`. After the existing imports, add:

```typescript
// Langfuse tracing — optional, no-ops if keys not set
function getLangfuse() {
  if (!process.env.LANGFUSE_PUBLIC_KEY) return null;
  try {
    const { Langfuse } = require("langfuse");
    return new Langfuse({
      publicKey:  process.env.LANGFUSE_PUBLIC_KEY,
      secretKey:  process.env.LANGFUSE_SECRET_KEY,
      baseUrl:    process.env.LANGFUSE_HOST ?? "https://cloud.langfuse.com",
    });
  } catch {
    return null;
  }
}
```

In `analyzeSport()`, wrap the `client().messages.create()` call:

```typescript
const lf = getLangfuse();
const trace = lf?.trace({ name: "sport-agent", metadata: { sport } });
const generation = trace?.generation({ name: `analyze-${sport}`, model: HAIKU, input: dataContext.slice(0, 500) });

const msg = await client().messages.create({ /* unchanged */ });
const text = (msg.content[0] as any).text?.trim() ?? "";
generation?.end({ output: text.slice(0, 500) });
```

In `orchestratePicks()`, similarly wrap the opus call with a trace tagged `{ name: "orchestrator" }`.

- [ ] **Step 5: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 6: Run Python tests**

```bash
source .venv/bin/activate && python -m pytest tests/ -v 2>&1
```

Expected: All tests pass. (Langfuse calls are no-ops when keys not set.)

- [ ] **Step 7: Deploy**

```bash
cd trigger && npm run deploy 2>&1
```

- [ ] **Step 8: Commit everything**

```bash
git add requirements.txt trigger/package.json trigger/package-lock.json \
        agents/orchestrator.py trigger/src/lib/claude.ts .env.example
git commit -m "feat: add Langfuse tracing to Python and TypeScript Claude calls"
```

---

## Post-Phase D: Using the feedback loop

Once 20+ graded bets accumulate with CLV data:

```bash
# View CLV stats
source .venv/bin/activate
python -c "
from tracker.supabase_db import get_client
r = get_client().table('bets').select('sport,clv_points,result').not_.is_('clv_points','null').execute()
import statistics
clv = [b['clv_points'] for b in r.data if b['clv_points'] is not None]
print(f'Bets with CLV: {len(clv)}')
print(f'Avg CLV: {statistics.mean(clv):.4f}')
print(f'Positive CLV: {sum(1 for c in clv if c > 0)}/{len(clv)}')
"
```

Once 50+ graded bets:

```bash
# Run model calibration
python scripts/calibrate_models.py
# Review changes to analysis/calibration.py
git diff analysis/calibration.py
# If multipliers look reasonable, commit:
git add analysis/calibration.py && git commit -m "data: update model calibration multipliers"
```

View Langfuse pick quality dashboard at: cloud.langfuse.com → your project → Traces → filter by name "orchestrator" or "sport-agent".
