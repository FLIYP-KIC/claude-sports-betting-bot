# Strategy Redesign — Plan 1: Funnel & Bankroll Core — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Widen the pick funnel (odds −200/+300, F1 override −200/+1000, EV ≥ 0, caps 5/12/20%) and fix the Kelly floor bug so weak edges are dropped instead of over-sized.

**Architecture:** All thresholds move from hard-coded literals (in `agents/orchestrator.py` and the orchestrator prompt) into `config.py` constants plus a per-sport odds-band helper. The orchestrator reads them at runtime. `analysis/bankroll.py::size_bet()` changes its floor behavior. No new modules; no schema changes.

**Tech Stack:** Python 3, pytest, dataclasses. Existing project conventions: tests use `monkeypatch` on `tracker.database.DB_PATH`; type annotations on all signatures; black/ruff formatting.

**Source spec:** `docs/superpowers/specs/2026-05-23-strategy-redesign-design.md` (sections 1, 2, 6 — "Funnel & Bankroll Changes", "Kelly Floor Bug Fix", "Orchestrator Changes").

---

## File Structure

- **Modify** `config.py` — add `MIN_EV_THRESHOLD=0.0`, `MAX_DAILY_EXPOSURE_PCT=0.20`, `ODDS_MIN_AMERICAN`, `ODDS_MAX_AMERICAN`, `SPORT_ODDS_OVERRIDES`, `odds_band_for()`, `MAX_PICKS_PER_SPORT=5`, `MAX_PICKS_PER_DAY=12`.
- **Modify** `analysis/bankroll.py` — `size_bet()` drops sub-1% Kelly instead of flooring up.
- **Modify** `agents/orchestrator.py` — `filter_picks_by_odds_range()` reads per-sport bands; orchestrator enforces caps from config; EV gate uses config.
- **Modify** `agents/prompts.py` — orchestrator system prompt reflects new EV/odds/cap rules.
- **Modify** `tests/test_orchestrator_filters.py` — update expected boundaries to new bands.
- **Modify** `tests/test_bankroll.py` — update floor test to new drop behavior.
- **Create** `tests/test_funnel_thresholds.py` — per-sport odds bands + EV gate.
- **Create** `tests/test_volume_caps.py` — orchestrator pick-count + exposure caps.

---

## Task 1: Add funnel constants and per-sport odds helper to config

**Files:**
- Modify: `config.py` (bankroll constants block, ~lines 24-31)
- Test: `tests/test_funnel_thresholds.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_funnel_thresholds.py`:

```python
"""Tests for config funnel thresholds and per-sport odds bands."""
import config


def test_min_ev_threshold_is_zero():
    assert config.MIN_EV_THRESHOLD == 0.0


def test_max_daily_exposure_is_twenty_pct():
    assert config.MAX_DAILY_EXPOSURE_PCT == 0.20


def test_default_odds_band():
    assert config.ODDS_MIN_AMERICAN == -200
    assert config.ODDS_MAX_AMERICAN == 300


def test_pick_caps():
    assert config.MAX_PICKS_PER_SPORT == 5
    assert config.MAX_PICKS_PER_DAY == 12


def test_odds_band_for_default_sport():
    assert config.odds_band_for("nba") == (-200, 300)


def test_odds_band_for_mlb_uses_default():
    assert config.odds_band_for("mlb") == (-200, 300)


def test_odds_band_for_f1_override():
    assert config.odds_band_for("f1") == (-200, 1000)


def test_odds_band_for_is_case_insensitive():
    assert config.odds_band_for("F1") == (-200, 1000)


def test_odds_band_for_unknown_sport_default():
    assert config.odds_band_for("cricket") == (-200, 300)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `source .venv/bin/activate && python -m pytest tests/test_funnel_thresholds.py -v`
Expected: FAIL — `AttributeError: module 'config' has no attribute 'odds_band_for'` (and assertion failures on changed constants).

- [ ] **Step 3: Update config.py**

Replace the existing bankroll-constants block in `config.py` (currently):

```python
# Bankroll management constants
MAX_UNIT_PCT = 0.03
MIN_UNIT_PCT = 0.01
MAX_DAILY_EXPOSURE_PCT = 0.10
STOP_LOSS_PCT = 0.20
MIN_EV_THRESHOLD = 0.04
MAX_PARLAY_LEGS = 3
MAX_PARLAY_EXPOSURE_PCT = 0.05
```

with:

```python
# Bankroll management constants
MAX_UNIT_PCT = 0.03
MIN_UNIT_PCT = 0.01
MAX_DAILY_EXPOSURE_PCT = 0.20          # was 0.10
STOP_LOSS_PCT = 0.20
MIN_EV_THRESHOLD = 0.0                  # was 0.04 — Kelly + 1% floor now controls quality
MAX_PARLAY_LEGS = 3
MAX_PARLAY_EXPOSURE_PCT = 0.05

# Pick volume caps
MAX_PICKS_PER_SPORT = 5                 # was hard-coded 2 in orchestrator prompt
MAX_PICKS_PER_DAY = 12                  # was hard-coded 4 in orchestrator prompt

# Odds range — default band applied to any sport without an override
ODDS_MIN_AMERICAN = -200               # was -150
ODDS_MAX_AMERICAN = 300                # was +200

# Per-sport odds band overrides — (min_american, max_american)
SPORT_ODDS_OVERRIDES: dict[str, tuple[int, int]] = {
    "f1": (-200, 1000),                # podium props + longshot winners
}


def odds_band_for(sport: str) -> tuple[int, int]:
    """Return the (min, max) american-odds band for a sport, honoring overrides."""
    return SPORT_ODDS_OVERRIDES.get(sport.lower(), (ODDS_MIN_AMERICAN, ODDS_MAX_AMERICAN))
```

- [ ] **Step 4: Run test to verify it passes**

Run: `source .venv/bin/activate && python -m pytest tests/test_funnel_thresholds.py -v`
Expected: PASS (all 9 tests).

- [ ] **Step 5: Commit**

```bash
git add config.py tests/test_funnel_thresholds.py
git commit -m "feat: widen funnel thresholds + per-sport odds bands in config"
```

---

## Task 2: Fix the Kelly floor bug in size_bet

**Files:**
- Modify: `analysis/bankroll.py:24-36` (`size_bet`)
- Modify: `tests/test_bankroll.py:19-22` (`test_size_bet_minimum_floor`)
- Test: `tests/test_bankroll.py` (add new cases)

- [ ] **Step 1: Update the existing floor test + add new cases**

In `tests/test_bankroll.py`, REPLACE `test_size_bet_minimum_floor` (lines 19-22) with the following, and append the new tests:

```python
def test_size_bet_floors_genuine_edge_to_one_pct():
    # A real but small edge whose fractional Kelly lands between 1% and 3%
    # should be sized at no less than the 1% floor.
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.55, american_odds=-110, state=state)
    assert bet >= 500.0 * 0.01
    assert bet <= 500.0 * 0.03


def test_size_bet_drops_subfloor_edge():
    # Fractional Kelly below the 1% floor must return 0.0 (drop), not floor up.
    # win_prob 0.515 @ -110 → tiny positive Kelly, *0.25 cap → well under 1%.
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.515, american_odds=-110, state=state)
    assert bet == 0.0


def test_size_bet_zero_when_no_edge():
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.45, american_odds=-110, state=state)
    assert bet == 0.0


def test_size_bet_caps_at_three_pct():
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.90, american_odds=+150, state=state)
    assert bet == round(500.0 * 0.03, 2)
```

- [ ] **Step 2: Run tests to verify the new drop test fails**

Run: `source .venv/bin/activate && python -m pytest tests/test_bankroll.py::test_size_bet_drops_subfloor_edge -v`
Expected: FAIL — current code floors the sub-1% bet up to `500.0 * 0.01 = 5.0`, so `bet == 0.0` fails.

- [ ] **Step 3: Fix size_bet in analysis/bankroll.py**

Replace the `size_bet` function body (lines 24-36) with:

```python
def size_bet(
    win_prob: float,
    american_odds: int | float,
    state: BankrollState,
    kelly_fraction_cap: float = 0.25,
) -> float:
    """Dollar amount to wager using fractional Kelly.

    Edges whose fractional Kelly is below MIN_UNIT_PCT are dropped (return 0.0)
    rather than floored up — this keeps weak edges from being over-sized.
    Edges between MIN_UNIT_PCT and MAX_UNIT_PCT are sized as-is; anything above
    MAX_UNIT_PCT is capped.
    """
    kf = kelly_fraction(win_prob, american_odds)
    if kf <= 0:
        return 0.0
    fractional = kf * kelly_fraction_cap
    if fractional < MIN_UNIT_PCT:
        return 0.0
    pct = min(MAX_UNIT_PCT, fractional)
    return round(state.current * pct, 2)
```

- [ ] **Step 4: Run the full bankroll test file**

Run: `source .venv/bin/activate && python -m pytest tests/test_bankroll.py -v`
Expected: PASS (all tests, including the two pre-existing `test_kelly_*`, `test_size_bet_respects_max`, `test_drawdown_*`).

- [ ] **Step 5: Commit**

```bash
git add analysis/bankroll.py tests/test_bankroll.py
git commit -m "fix: drop sub-1% Kelly edges instead of flooring them up to 1%"
```

---

## Task 3: Make filter_picks_by_odds_range use per-sport bands

**Files:**
- Modify: `agents/orchestrator.py:20-30` (`filter_picks_by_odds_range`)
- Modify: `tests/test_orchestrator_filters.py` (update boundary expectations)

- [ ] **Step 1: Rewrite the existing orchestrator-filter tests for new bands**

Replace the entire contents of `tests/test_orchestrator_filters.py` with:

```python
"""Tests for per-sport odds range filtering in the Python orchestrator."""
import pytest


def make_pick(american_odds: int, ev: float = 0.08, sport: str = "nba") -> dict:
    return {
        "sport": sport,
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
    from agents.orchestrator import filter_picks_by_odds_range
    return filter_picks_by_odds_range(picks)


def test_accepts_minus_200_default():
    assert len(filter_odds_range([make_pick(-200)])) == 1


def test_accepts_plus_300_default():
    assert len(filter_odds_range([make_pick(300)])) == 1


def test_accepts_minus_110_default():
    assert len(filter_odds_range([make_pick(-110)])) == 1


def test_rejects_minus_201_default():
    assert len(filter_odds_range([make_pick(-201)])) == 0


def test_rejects_plus_301_default():
    assert len(filter_odds_range([make_pick(301)])) == 0


def test_f1_accepts_plus_800_via_override():
    assert len(filter_odds_range([make_pick(800, sport="f1")])) == 1


def test_f1_rejects_plus_1001():
    assert len(filter_odds_range([make_pick(1001, sport="f1")])) == 0


def test_nba_rejects_plus_800_no_override():
    assert len(filter_odds_range([make_pick(800, sport="nba")])) == 0


def test_filters_mixed_list_per_sport():
    picks = [
        make_pick(-110, sport="nba"),    # keep
        make_pick(800, sport="nba"),     # drop (nba band max 300)
        make_pick(800, sport="f1"),      # keep (f1 band max 1000)
        make_pick(-201, sport="mlb"),    # drop (below default min)
    ]
    result = filter_odds_range(picks)
    assert len(result) == 2
    kept = {(p["sport"], p["american_odds"]) for p in result}
    assert kept == {("nba", -110), ("f1", 800)}
```

- [ ] **Step 2: Run to verify failure**

Run: `source .venv/bin/activate && python -m pytest tests/test_orchestrator_filters.py -v`
Expected: FAIL — current `filter_picks_by_odds_range` hard-codes `-150 <= odds <= 200`, so the new boundary and per-sport tests fail.

- [ ] **Step 3: Rewrite filter_picks_by_odds_range**

In `agents/orchestrator.py`, update the import line at the top (currently `from config import ANTHROPIC_API_KEY, ORCHESTRATOR_MODEL, STARTING_BANKROLL`) to also import the helper:

```python
from config import ANTHROPIC_API_KEY, ORCHESTRATOR_MODEL, STARTING_BANKROLL, odds_band_for
```

Then replace `filter_picks_by_odds_range` (lines 20-30) with:

```python
def filter_picks_by_odds_range(picks: list[dict]) -> list[dict]:
    """Remove picks outside their sport's american-odds band (see config.odds_band_for)."""
    result = []
    for p in picks:
        try:
            odds = int(p.get("american_odds") or 0)
            lo, hi = odds_band_for(str(p.get("sport", "")))
            if lo <= odds <= hi:
                result.append(p)
        except (TypeError, ValueError):
            pass  # drop picks with non-numeric or missing odds
    return result
```

- [ ] **Step 4: Run to verify pass**

Run: `source .venv/bin/activate && python -m pytest tests/test_orchestrator_filters.py -v`
Expected: PASS (all 9 tests).

- [ ] **Step 5: Commit**

```bash
git add agents/orchestrator.py tests/test_orchestrator_filters.py
git commit -m "feat: per-sport odds bands in orchestrator filter"
```

---

## Task 4: Enforce volume + exposure caps from config in the orchestrator

**Files:**
- Modify: `agents/orchestrator.py` (import block + new `_apply_caps` helper + call it in `orchestrate_daily_picks`)
- Test: `tests/test_volume_caps.py`

**Context:** Today the per-sport (2) and per-day (4) caps live only in the prompt text, so the deterministic fallback paths (no API key / orchestrator error) don't enforce them, and Claude can ignore them. We add a deterministic post-filter that always runs on the orchestrator's output.

- [ ] **Step 1: Write the failing test**

Create `tests/test_volume_caps.py`:

```python
"""Tests for deterministic pick-volume and exposure caps."""
import pytest
from agents.orchestrator import apply_caps


def pick(sport: str, ev: float, dollars: float, odds: int = -110) -> dict:
    return {
        "sport": sport,
        "event": f"{sport} game",
        "selection": "x",
        "american_odds": odds,
        "model_win_prob": 0.55,
        "ev": ev,
        "recommended_dollars": dollars,
        "sportsbook": "draftkings",
    }


def test_caps_per_sport_to_five():
    picks = [pick("nba", ev=0.10 - i * 0.001, dollars=5.0) for i in range(8)]
    result = apply_caps(picks, bankroll=1000.0)
    assert len(result) == 5
    # keeps the five highest-EV nba picks
    assert all(p["sport"] == "nba" for p in result)


def test_caps_total_to_twelve():
    picks = (
        [pick("nba", ev=0.20 - i * 0.001, dollars=5.0) for i in range(5)]
        + [pick("mlb", ev=0.18 - i * 0.001, dollars=5.0) for i in range(5)]
        + [pick("f1", ev=0.16 - i * 0.001, dollars=5.0, odds=500) for i in range(5)]
    )
    result = apply_caps(picks, bankroll=1000.0)
    assert len(result) == 12


def test_exposure_capped_at_twenty_pct():
    # 10 nba picks would be 5 after per-sport cap; make each large so dollars dominate.
    picks = [pick("nba", ev=0.20 - i * 0.001, dollars=60.0) for i in range(5)]
    result = apply_caps(picks, bankroll=1000.0)
    total = sum(p["recommended_dollars"] for p in result)
    assert total <= 1000.0 * 0.20  # 200.0 cap → at most 3 of the $60 picks


def test_empty_input_returns_empty():
    assert apply_caps([], bankroll=1000.0) == []
```

- [ ] **Step 2: Run to verify failure**

Run: `source .venv/bin/activate && python -m pytest tests/test_volume_caps.py -v`
Expected: FAIL — `ImportError: cannot import name 'apply_caps'`.

- [ ] **Step 3: Implement apply_caps and call it in orchestrate_daily_picks**

In `agents/orchestrator.py`, update the import to add the cap constants:

```python
from config import (
    ANTHROPIC_API_KEY,
    ORCHESTRATOR_MODEL,
    STARTING_BANKROLL,
    odds_band_for,
    MAX_PICKS_PER_SPORT,
    MAX_PICKS_PER_DAY,
    MAX_DAILY_EXPOSURE_PCT,
)
```

Add this helper directly below `filter_picks_by_odds_range`:

```python
def apply_caps(picks: list[dict], bankroll: float) -> list[dict]:
    """Deterministically enforce per-sport count, per-day count, and exposure caps.

    Picks are ranked by EV (desc). Per-sport cap is applied first, then the
    global day cap, then the daily-exposure dollar cap (drop lowest-EV picks
    until total recommended_dollars fits MAX_DAILY_EXPOSURE_PCT of bankroll).
    """
    ranked = sorted(picks, key=lambda p: float(p.get("ev", 0)), reverse=True)

    per_sport: dict[str, int] = {}
    after_sport_cap: list[dict] = []
    for p in ranked:
        sport = str(p.get("sport", "")).lower()
        count = per_sport.get(sport, 0)
        if count >= MAX_PICKS_PER_SPORT:
            continue
        per_sport[sport] = count + 1
        after_sport_cap.append(p)

    capped = after_sport_cap[:MAX_PICKS_PER_DAY]

    exposure_limit = bankroll * MAX_DAILY_EXPOSURE_PCT
    selected: list[dict] = []
    running = 0.0
    for p in capped:  # already EV-desc, so we keep the strongest that fit
        dollars = float(p.get("recommended_dollars", 0) or 0)
        if running + dollars > exposure_limit:
            continue
        running += dollars
        selected.append(p)
    return selected
```

Then, in `orchestrate_daily_picks`, apply caps to whatever the orchestrator returns. Find the success path:

```python
        if start == -1 or end == 0:
            return flat_picks[:2]
        return json.loads(text[start:end])
```

Replace it with:

```python
        if start == -1 or end == 0:
            return apply_caps(flat_picks, current_bankroll)
        selected = json.loads(text[start:end])
        return apply_caps(selected, current_bankroll)
```

And update the two fallback `return` paths so they also respect caps:

- The no-API-key path (currently `return sorted(flat_picks, key=lambda x: x.get("ev", 0), reverse=True)[:2]`) becomes:

```python
        return apply_caps(flat_picks, current_bankroll)
```

- The exception path (currently `return sorted(flat_picks, key=lambda x: x.get("ev", 0), reverse=True)[:2]`) becomes:

```python
        return apply_caps(flat_picks, current_bankroll)
```

- [ ] **Step 4: Run to verify pass**

Run: `source .venv/bin/activate && python -m pytest tests/test_volume_caps.py -v`
Expected: PASS (all 4 tests).

- [ ] **Step 5: Commit**

```bash
git add agents/orchestrator.py tests/test_volume_caps.py
git commit -m "feat: deterministic per-sport/day/exposure caps in orchestrator"
```

---

## Task 5: Update the orchestrator system prompt to match new rules

**Files:**
- Modify: `agents/prompts.py:1-34` (`ORCHESTRATOR_SYSTEM`)

**Context:** The prompt still says "minimum 4% required," "max 2 picks per sport," and "−150 and +200." These now contradict the code. Align the prompt so Claude's selection matches the deterministic caps it will be post-filtered by.

- [ ] **Step 1: Update ORCHESTRATOR_SYSTEM**

In `agents/prompts.py`, replace the numbered selection rules block inside `ORCHESTRATOR_SYSTEM` (currently):

```
2. Select the BEST 1-4 picks for today based on:
   - Highest EV (minimum 4% required — reject anything below)
   - Portfolio diversification (max 2 picks per sport)
   - Bankroll state (return [] if drawdown > 20%)
   - Confidence (prefer model_win_prob > 0.54)
   - HARD RULE: Only select picks where american_odds is between -150 and +200 (inclusive). Reject any pick outside this range regardless of EV.
```

with:

```
2. Select up to 12 total picks for today (max 5 per sport) based on:
   - Positive expected value (EV >= 0). Bet sizing already reflects edge via Kelly;
     prefer higher-EV picks but you do not need a 4% minimum.
   - Portfolio diversification across sports where edges are comparable
   - Bankroll state (return [] if drawdown > 20%)
   - Confidence: prefer higher model_win_prob, all else equal
   - Odds bands are validated upstream per sport; do not re-filter on odds yourself.
     (Most sports allow -200..+300; F1 allows up to +1000 for podium/longshot props.)
```

Then replace the two trailing lines:

```
If no picks meet the quality bar today, return an empty JSON array: []
Never recommend a bet with EV below 0.04."""
```

with:

```
If no positive-EV picks exist today, return an empty JSON array: []
Never recommend a bet with negative EV."""
```

- [ ] **Step 2: Verify the module still imports**

Run: `source .venv/bin/activate && python -c "from agents.prompts import ORCHESTRATOR_SYSTEM; print('ok' if '12 total picks' in ORCHESTRATOR_SYSTEM else 'MISSING')"`
Expected: `ok`

- [ ] **Step 3: Commit**

```bash
git add agents/prompts.py
git commit -m "docs: align orchestrator prompt with new EV/odds/cap rules"
```

---

## Task 6: Full regression run + sync project docs

**Files:**
- Modify: `status.md` (config table — flip italic "scheduled" values to live)
- Modify: `active_task.md` (mark Plan 1 done)

- [ ] **Step 1: Run the entire suite**

Run: `source .venv/bin/activate && python -m pytest tests/ -v`
Expected: PASS. Pay attention to `test_integration.py` (full edge→Kelly→orchestrator chain) — if it asserts old caps/odds, update those assertions to the new values and note it in the commit. Do not weaken a test to pass; correct the expected value to the new intended behavior.

- [ ] **Step 2: Update status.md config table**

In `status.md` section 4, change these rows from the italic "scheduled change" form to live values (remove the `*(→ ...)*` notes):

- `MIN_EV_THRESHOLD` → `0.0`
- `MAX_DAILY_EXPOSURE_PCT` → `0.20`
- `Odds range` → `-200 / +300 (config.py; F1 override -200/+1000)`
- `Max picks/sport` → `5 (config.py)`
- `Max picks/day` → `12 (config.py)`

- [ ] **Step 3: Update active_task.md**

Add to the Session Log: `Plan 1 (Funnel & Bankroll Core) implemented + tests green.` and check off decisions 2, 3, 4, 9 as shipped.

- [ ] **Step 4: Commit**

```bash
git add status.md active_task.md
git commit -m "docs: mark funnel/bankroll changes live in project status"
```

---

## Self-Review

**Spec coverage (spec sections 1, 2, 6):**
- §1 Funnel & Bankroll: MIN_EV_THRESHOLD, MAX_DAILY_EXPOSURE_PCT, odds bands, overrides, caps → Task 1. ✓
- §1 odds_band_for + per-sport override → Task 1 + Task 3. ✓
- §2 Kelly floor fix → Task 2. ✓
- §6 orchestrator config-driven caps + per-sport bands → Tasks 3, 4. ✓
- §6 orchestrator prompt update → Task 5. ✓
- Deferred to Plans 2/3: pipeline_runs, RunReport, digest, projections, Trigger crons. (Correctly out of scope here.)

**Placeholder scan:** No TBD/TODO; every code step shows full code. ✓

**Type consistency:** `odds_band_for(sport: str) -> tuple[int,int]` defined in Task 1, consumed in Task 3. `apply_caps(picks: list[dict], bankroll: float) -> list[dict]` defined and consumed in Task 4. Constant names (`MAX_PICKS_PER_SPORT`, `MAX_PICKS_PER_DAY`, `MAX_DAILY_EXPOSURE_PCT`) consistent across Tasks 1 and 4. ✓

**Note for executor:** Task 6 Step 1 may surface assertions in `test_integration.py` that encode the old `-150/+200` band or 4% EV. Update them to the new intended values — this is expected, not a regression.
