# Phase A: Bug Fixes + Strategy Baseline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix 3 live bugs: next-day game filter, team name alignment for correct odds, and hard cap picks to -150/+200 odds range.

**Architecture:** Three targeted edits — one shared utility in `odds.ts`, one in `espn.ts`, and prompt/filter changes in both the TypeScript and Python orchestrators. No new files created except tests.

**Tech Stack:** TypeScript (trigger.dev), Python (orchestrator), Vitest (new, for TS utility tests), pytest (existing, for Python tests)

---

## File Map

| Action | File | Change |
|--------|------|--------|
| Modify | `trigger/src/lib/odds.ts` | Add `isNextCalendarDayET()`, `isInOddsRange()`, `normalizeTeamName()` |
| Modify | `trigger/src/nightly-picks-amilli.ts` | Filter games by `isNextCalendarDayET()` before Claude analysis |
| Modify | `trigger/src/lib/claude.ts` | Add odds range hard rule to `ORCHESTRATOR_SYSTEM` |
| Modify | `trigger/src/lib/espn.ts` | Use `normalizeTeamName()` in `buildGameContext()` team matching |
| Modify | `agents/prompts.py` | Add odds range rule to `ORCHESTRATOR_SYSTEM` |
| Modify | `agents/orchestrator.py` | Add odds range filter before passing picks to Claude |
| Create | `trigger/src/__tests__/odds.test.ts` | Unit tests for the 3 new utility functions |
| Create | `tests/test_orchestrator_filters.py` | Unit tests for Python odds range filter |
| Modify | `trigger/package.json` | Add vitest dev dependency |

---

## Task 1: Add Vitest for TypeScript utility testing

**Files:**
- Modify: `trigger/package.json`
- Create: `trigger/vitest.config.ts`

- [ ] **Step 1: Add vitest to package.json**

Open `trigger/package.json`. Replace the `"devDependencies"` block with:

```json
"devDependencies": {
  "typescript": "^5.4.0",
  "vitest": "^1.6.0",
  "@types/node": "^20.0.0"
},
"scripts": {
  "dev": "npx trigger.dev@latest dev",
  "deploy": "npx trigger.dev@4.4.5 deploy",
  "test": "vitest run",
  "test:watch": "vitest"
}
```

- [ ] **Step 2: Create vitest config**

Create `trigger/vitest.config.ts`:

```typescript
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["src/__tests__/**/*.test.ts"],
  },
});
```

- [ ] **Step 3: Install dependencies**

```bash
cd trigger && npm install
```

Expected: vitest and @types/node appear in node_modules.

- [ ] **Step 4: Verify vitest works**

```bash
cd trigger && npx vitest run --reporter=verbose 2>&1 | head -10
```

Expected: "No test files found" or 0 tests run (not an error).

- [ ] **Step 5: Commit**

```bash
git add trigger/package.json trigger/vitest.config.ts trigger/package-lock.json
git commit -m "chore: add vitest for TypeScript utility testing"
```

---

## Task 2: Add utility functions to odds.ts

**Files:**
- Modify: `trigger/src/lib/odds.ts`
- Create: `trigger/src/__tests__/odds.test.ts`

- [ ] **Step 1: Write the failing tests first**

Create `trigger/src/__tests__/odds.test.ts`:

```typescript
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { isNextCalendarDayET, isInOddsRange, normalizeTeamName } from "../lib/odds.js";

describe("isNextCalendarDayET", () => {
  it("returns true for a UTC string that is tomorrow in ET", () => {
    // Freeze time: May 11 2026 at 23:00 ET (= May 12 2026 03:00 UTC)
    const fakeNow = new Date("2026-05-12T03:00:00Z");
    vi.setSystemTime(fakeNow);

    // A game starting May 12 2026 at 17:00 ET = May 12 2026 21:00 UTC
    const gameUTC = "2026-05-12T21:00:00Z";
    expect(isNextCalendarDayET(gameUTC)).toBe(true);
  });

  it("returns false for a game happening today in ET", () => {
    const fakeNow = new Date("2026-05-12T03:00:00Z"); // still May 11 ET
    vi.setSystemTime(fakeNow);

    // A game on May 11 2026 at 19:00 ET = May 11 2026 23:00 UTC
    const gameUTC = "2026-05-11T23:00:00Z";
    expect(isNextCalendarDayET(gameUTC)).toBe(false);
  });

  it("returns false for a game two days out", () => {
    const fakeNow = new Date("2026-05-12T03:00:00Z");
    vi.setSystemTime(fakeNow);

    const gameUTC = "2026-05-13T21:00:00Z";
    expect(isNextCalendarDayET(gameUTC)).toBe(false);
  });
});

describe("isInOddsRange", () => {
  it("returns true for -150", () => expect(isInOddsRange(-150)).toBe(true));
  it("returns true for +200", () => expect(isInOddsRange(200)).toBe(true));
  it("returns true for -110", () => expect(isInOddsRange(-110)).toBe(true));
  it("returns false for -151", () => expect(isInOddsRange(-151)).toBe(false));
  it("returns false for +201", () => expect(isInOddsRange(201)).toBe(false));
  it("returns false for +350", () => expect(isInOddsRange(350)).toBe(false));
});

describe("normalizeTeamName", () => {
  it("lowercases and strips city prefix", () => {
    expect(normalizeTeamName("San Antonio Spurs")).toBe("spurs");
  });
  it("handles single-word team names", () => {
    expect(normalizeTeamName("Lakers")).toBe("lakers");
  });
  it("handles full city+name from Odds API", () => {
    expect(normalizeTeamName("Los Angeles Lakers")).toBe("lakers");
  });
  it("handles two-word team names correctly", () => {
    expect(normalizeTeamName("Golden State Warriors")).toBe("warriors");
  });
  it("handles already-normalized names", () => {
    expect(normalizeTeamName("lakers")).toBe("lakers");
  });
});

// Cleanup fake timers after each test
beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd trigger && npx vitest run src/__tests__/odds.test.ts --reporter=verbose 2>&1
```

Expected: FAIL — "isNextCalendarDayET is not a function" (or similar import error).

- [ ] **Step 3: Add the three utility functions to odds.ts**

Open `trigger/src/lib/odds.ts`. Append these exports after the `fmt()` function at the bottom of the file (after line 93):

```typescript
/**
 * Returns true if the UTC string represents a game starting tomorrow in ET.
 * Used by the nightly task to filter out same-day and future games.
 */
export function isNextCalendarDayET(utcString: string): boolean {
  const toETDateStr = (d: Date): string =>
    d.toLocaleDateString("en-CA", { timeZone: "America/New_York" }); // "YYYY-MM-DD"

  const nowETStr = toETDateStr(new Date());
  const [y, m, d] = nowETStr.split("-").map(Number);
  // Build tomorrow's date string without any timezone math
  const tomorrowDate = new Date(y, m - 1, d + 1);
  const tomorrowETStr = tomorrowDate.toLocaleDateString("en-CA");

  return toETDateStr(new Date(utcString)) === tomorrowETStr;
}

/**
 * Returns true if American odds are within the acceptable risk range.
 * Hard cap: -150 to +200. Anything outside is too volatile for consistent ROI.
 */
export function isInOddsRange(americanOdds: number): boolean {
  return americanOdds >= -150 && americanOdds <= 200;
}

/**
 * Strips city prefix from team name and lowercases.
 * Handles "San Antonio Spurs" -> "spurs", "Lakers" -> "lakers".
 * Used when matching Odds API team names against ESPN game data.
 */
export function normalizeTeamName(name: string): string {
  const parts = name.trim().split(/\s+/);
  // Last word is typically the team name (Spurs, Lakers, Warriors)
  return (parts[parts.length - 1] ?? name).toLowerCase();
}
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
cd trigger && npx vitest run src/__tests__/odds.test.ts --reporter=verbose 2>&1
```

Expected: All 11 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add trigger/src/lib/odds.ts trigger/src/__tests__/odds.test.ts
git commit -m "feat: add isNextCalendarDayET, isInOddsRange, normalizeTeamName utilities"
```

---

## Task 3: Apply next-day filter in nightly task

**Files:**
- Modify: `trigger/src/nightly-picks-amilli.ts`

- [ ] **Step 1: Update the import line in nightly-picks-amilli.ts**

In `trigger/src/nightly-picks-amilli.ts`, change line 10:

```typescript
// Before:
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";

// After:
import { fetchOdds, oddsToContext, SPORT_KEYS, isNextCalendarDayET } from "./lib/odds.js";
```

- [ ] **Step 2: Add the date filter after fetchOdds in the sport loop**

In `trigger/src/nightly-picks-amilli.ts`, find this block (around line 109–113):

```typescript
const [odds, headlines] = await Promise.all([
  fetchOdds(SPORT_KEYS[sport]),
  fetchHeadlines(sport),
]);
if (!odds.length) return { sport, context: "", hasGames: false };
```

Replace with:

```typescript
const [oddsRaw, headlines] = await Promise.all([
  fetchOdds(SPORT_KEYS[sport]),
  fetchHeadlines(sport),
]);
// Nightly task: only look at games starting tomorrow ET
const odds = oddsRaw.filter((g) => isNextCalendarDayET(g.commenceTime));
if (!odds.length) return { sport, context: "", hasGames: false };
```

- [ ] **Step 3: Verify TypeScript compiles with no errors**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 4: Commit**

```bash
git add trigger/src/nightly-picks-amilli.ts
git commit -m "fix: nightly task now filters to next-day ET games only"
```

---

## Task 4: Add odds range cap to TypeScript orchestrator

**Files:**
- Modify: `trigger/src/lib/claude.ts`

- [ ] **Step 1: Update ORCHESTRATOR_SYSTEM in claude.ts**

In `trigger/src/lib/claude.ts`, find `const ORCHESTRATOR_SYSTEM` (line 44). Replace the entire constant with:

```typescript
const ORCHESTRATOR_SYSTEM = `You are a professional sports betting portfolio manager.

You receive candidate picks from multiple sports with EV, win probability, and Kelly sizing.

Select the BEST 1–4 picks for today:
- Minimum 4% EV (reject anything below)
- Max 2 picks from any single sport
- Prefer picks where model win prob > 54%
- Reject all picks if bankroll drawdown > 20%
- HARD RULE: Only select picks where americanOdds is between -150 and +200 (inclusive). Any pick with americanOdds below -150 or above +200 MUST be rejected regardless of EV or win probability. This is a non-negotiable strategy rule.

Output ONLY a valid JSON array. Each pick MUST include ALL of these fields exactly as received:
sport, event, betType, selection, americanOdds, modelWinProb, ev, sportsbook, reasoning
No prose outside the JSON.`;
```

- [ ] **Step 2: Also add a pre-filter before Claude call in orchestratePicks()**

In `trigger/src/lib/claude.ts`, update the import at the top:

```typescript
// Add to the top of the file (no existing imports from odds.ts — add this line):
import { isInOddsRange } from "./odds.js";
```

In `orchestratePicks()` (around line 120), find:

```typescript
export async function orchestratePicks(
  candidates: CandidatePick[],
  bankrollContext: string,
): Promise<CandidatePick[]> {
  if (!process.env.ANTHROPIC_API_KEY || !candidates.length) return [];
```

Change to:

```typescript
export async function orchestratePicks(
  candidates: CandidatePick[],
  bankrollContext: string,
): Promise<CandidatePick[]> {
  const filtered = candidates.filter((c) => isInOddsRange(c.americanOdds));
  if (!process.env.ANTHROPIC_API_KEY || !filtered.length) return [];
```

Then replace the first usage of `candidates` in the function body (the Claude message content) with `filtered`:

```typescript
// Find this line (~line 130):
content: `${bankrollContext}\n\nCandidates:\n${JSON.stringify(candidates, null, 2)}`,

// Replace with:
content: `${bankrollContext}\n\nCandidates:\n${JSON.stringify(filtered, null, 2)}`,
```

And the fallback return:

```typescript
// Find:
if (start === -1) return candidates.slice(0, 2); // fallback: top 2

// Replace:
if (start === -1) return filtered.slice(0, 2); // fallback: top 2
```

And the catch block:

```typescript
// Find:
return candidates.sort((a, b) => b.ev - a.ev).slice(0, 2);

// Replace:
return filtered.sort((a, b) => b.ev - a.ev).slice(0, 2);
```

- [ ] **Step 3: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 4: Commit**

```bash
git add trigger/src/lib/claude.ts
git commit -m "fix: enforce -150/+200 odds range cap in TypeScript orchestrator"
```

---

## Task 5: Add odds range cap to Python orchestrator

**Files:**
- Modify: `agents/prompts.py`
- Modify: `agents/orchestrator.py`
- Create: `tests/test_orchestrator_filters.py`

- [ ] **Step 1: Write the failing Python test**

Create `tests/test_orchestrator_filters.py`:

```python
"""Tests for odds range filtering in the Python orchestrator."""
import pytest


def make_pick(american_odds: int, ev: float = 0.08) -> dict:
    return {
        "sport": "nba",
        "event": "Lakers vs Warriors",
        "bet_type": "moneyline",
        "selection": "Lakers ML",
        "american_odds": american_odds,
        "model_win_prob": 0.56,
        "ev": ev,
        "sportsbook": "draftkings",
        "reasoning": "test pick",
    }


def filter_odds_range(picks: list[dict]) -> list[dict]:
    """Import target — will fail until implemented."""
    from agents.orchestrator import filter_picks_by_odds_range
    return filter_picks_by_odds_range(picks)


def test_accepts_minus_150():
    picks = [make_pick(-150)]
    assert len(filter_odds_range(picks)) == 1


def test_accepts_plus_200():
    picks = [make_pick(200)]
    assert len(filter_odds_range(picks)) == 1


def test_accepts_minus_110():
    picks = [make_pick(-110)]
    assert len(filter_odds_range(picks)) == 1


def test_rejects_minus_151():
    picks = [make_pick(-151)]
    assert len(filter_odds_range(picks)) == 0


def test_rejects_plus_201():
    picks = [make_pick(201)]
    assert len(filter_odds_range(picks)) == 0


def test_rejects_plus_350():
    picks = [make_pick(350)]
    assert len(filter_odds_range(picks)) == 0


def test_filters_mixed_list():
    picks = [make_pick(-110), make_pick(350), make_pick(-200), make_pick(+150)]
    result = filter_odds_range(picks)
    assert len(result) == 2
    assert all(-150 <= p["american_odds"] <= 200 for p in result)
```

- [ ] **Step 2: Run to confirm failure**

```bash
source .venv/bin/activate && python -m pytest tests/test_orchestrator_filters.py -v 2>&1
```

Expected: FAIL — `ImportError: cannot import name 'filter_picks_by_odds_range'`

- [ ] **Step 3: Add `filter_picks_by_odds_range()` to orchestrator.py**

Open `agents/orchestrator.py`. Add this function before `orchestrate_daily_picks()` (insert after line 17, after `_get_client()`):

```python
def filter_picks_by_odds_range(picks: list[dict]) -> list[dict]:
    """Remove any picks outside the -150 to +200 odds range."""
    return [
        p for p in picks
        if -150 <= int(p.get("american_odds", 0)) <= 200
    ]
```

Then in `orchestrate_daily_picks()`, find the `flat_picks` building loop (around line 44):

```python
flat_picks = []
for sport, picks in all_candidate_picks.items():
    for pick in picks:
```

After building `flat_picks` (after the loop closes, around line 58), add the filter:

```python
    if not flat_picks:
        print("[INFO] No candidate picks from any sport agent today.")
        return []

    # Apply odds range cap: reject anything outside -150 to +200
    flat_picks = filter_picks_by_odds_range(flat_picks)
    if not flat_picks:
        print("[INFO] All candidates filtered out by odds range cap (-150 to +200).")
        return []
```

- [ ] **Step 4: Update ORCHESTRATOR_SYSTEM in agents/prompts.py**

Open `agents/prompts.py`. Find `ORCHESTRATOR_SYSTEM` and add the odds range rule after the existing "reject anything below" bullet:

```python
ORCHESTRATOR_SYSTEM = """You are a professional sports betting analyst and bankroll manager.

You receive structured JSON from sport-specific sub-agents with candidate picks and the current bankroll state.

Your job:
1. Review all candidate picks across all sports
2. Select the BEST 1-4 picks for today based on:
   - Highest EV (minimum 4% required — reject anything below)
   - Portfolio diversification (max 2 picks per sport)
   - Bankroll state (return [] if drawdown > 20%)
   - Confidence (prefer model_win_prob > 0.54)
   - HARD RULE: Only select picks where american_odds is between -150 and +200 (inclusive). Reject any pick outside this range regardless of EV.
3. Attach the pre-calculated recommended_dollars to each selected pick
4. Add a one-sentence reasoning field grounded in the data

Output ONLY a valid JSON array — no prose, no markdown, no explanation outside the JSON:
[
  {
    "sport": "nba",
    "event": "Lakers vs Warriors",
    "bet_type": "spread",
    "selection": "Lakers -3.5",
    "american_odds": -110,
    "model_win_prob": 0.58,
    "ev": 0.065,
    "recommended_unit_pct": 0.02,
    "recommended_dollars": 10.00,
    "sportsbook": "draftkings",
    "reasoning": "Warriors on B2B, second game in two nights against rested Lakers at home."
  }
]

If no picks meet the quality bar today, return an empty JSON array: []
Never recommend a bet with EV below 0.04."""
```

- [ ] **Step 5: Run Python tests to confirm they pass**

```bash
source .venv/bin/activate && python -m pytest tests/test_orchestrator_filters.py -v 2>&1
```

Expected: All 7 tests PASS.

- [ ] **Step 6: Run full test suite to confirm no regressions**

```bash
source .venv/bin/activate && python -m pytest tests/ -v 2>&1
```

Expected: All existing tests still pass.

- [ ] **Step 7: Commit**

```bash
git add agents/prompts.py agents/orchestrator.py tests/test_orchestrator_filters.py
git commit -m "fix: enforce -150/+200 odds range cap in Python orchestrator"
```

---

## Task 6: Fix team name alignment in espn.ts

**Files:**
- Modify: `trigger/src/lib/espn.ts`

- [ ] **Step 1: Import normalizeTeamName in espn.ts**

Open `trigger/src/lib/espn.ts`. Add import at the top (after the existing constants on line 6):

```typescript
import { normalizeTeamName } from "./odds.js";
```

- [ ] **Step 2: Apply normalizeTeamName in buildB2BMap**

In `espn.ts`, find `buildB2BMap()` (around line 111). Inside the loop `for (const team of allTeams)`, find where `normTeam` is computed (line 130):

```typescript
// Before:
const normTeam = team.toLowerCase();

// After:
const normTeam = normalizeTeamName(team);
```

Also update the comparison lines within `playedYesterday` and `played2DaysAgo` lookups that use `g.homeTeam.toLowerCase()` and `g.awayTeam.toLowerCase()`:

```typescript
// Before (appears twice in the find() callbacks):
g.homeTeam.toLowerCase() === normTeam ||
g.awayTeam.toLowerCase() === normTeam

// After (both instances):
normalizeTeamName(g.homeTeam) === normTeam ||
normalizeTeamName(g.awayTeam) === normTeam
```

Also update the `lastG` result block that checks `lastG.homeTeam.toLowerCase() === normTeam` (around line 154):

```typescript
// Before (appears twice in the lastGame block):
lastG.homeTeam.toLowerCase() === normTeam

// After (both instances):
normalizeTeamName(lastG.homeTeam) === normTeam
```

- [ ] **Step 3: Add a mismatch log for debugging**

Inside `buildB2BMap()`, after the `factMap.set(team, ...)` call, add a debug log when the team name doesn't match any recent games:

```typescript
factMap.set(team, { team, isB2B, daysRest, lastGame });
if (!playedYesterday && !played2DaysAgo) {
  console.log(`[espn] No recent games found for "${team}" (normalized: "${normTeam}") — may be a new team or name mismatch`);
}
```

- [ ] **Step 4: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 5: Commit**

```bash
git add trigger/src/lib/espn.ts
git commit -m "fix: use normalizeTeamName for consistent team matching in B2B detection"
```

---

## Task 7: Deploy and smoke test

- [ ] **Step 1: Run full TypeScript test suite**

```bash
cd trigger && npx vitest run --reporter=verbose 2>&1
```

Expected: All tests pass.

- [ ] **Step 2: Run Python test suite**

```bash
source .venv/bin/activate && python -m pytest tests/ -v 2>&1
```

Expected: All tests pass.

- [ ] **Step 3: Deploy trigger.dev tasks**

```bash
cd trigger && npm run deploy 2>&1
```

Expected: Deployment completes, tasks visible at app.trigger.dev.

- [ ] **Step 4: Run manual test**

Trigger `amilli-manual-test` with payload `{ "mode": "dry-run" }` from the trigger.dev dashboard.

Verify in the run log:
- Nightly task shows games with `commence_time` in the next calendar day ET only
- No picks with odds outside -150 to +200 appear in candidates
- Team names in B2B detection log without "name mismatch" warnings for known teams

- [ ] **Step 5: Final commit (if any last-minute fixes)**

```bash
git add -p && git commit -m "fix: phase A smoke test adjustments"
```
