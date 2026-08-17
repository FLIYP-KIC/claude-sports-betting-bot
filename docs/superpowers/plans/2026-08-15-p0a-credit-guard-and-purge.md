# P0a — Credit Guard and Dead-Code Purge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stop the Odds API credit bleed before the free tier exhausts (~2026-08-23), and delete every module with zero importers — without touching model behavior or the `src/` restructure.

**Architecture:** Move the credit guard from `run_daily._fetch_odds()` down into `OddsClient.get_odds()` so no caller can bypass it, and add a month-paced per-sport budget on top of the existing low-credit floor. Deletions are limited to modules with zero importers; anything wired into `run_daily.py` is deferred to P0b, which replaces that file entirely.

**Tech Stack:** Python 3.14, pytest, requests, SQLite. No new dependencies.

**Spec:** [docs/superpowers/specs/2026-08-15-nfl-bot-design.md](../specs/2026-08-15-nfl-bot-design.md) §2.3, §8

**Baseline:** 785 tests passing. Every task must leave that number at or above 785 minus only the tests deleted alongside their subject (Task 7 removes 1, Task 8 removes 1).

---

## Prerequisites

Every command in this plan runs from the repo root with the virtualenv active:

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/sports-bet-model-diagnosis-e9bc5a"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

There is no `.venv` inside the worktree; it lives in the main checkout. Confirm the baseline before starting:

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `785 passed`.

---

## File Structure

| File | Responsibility | Action |
|---|---|---|
| `scripts/probe_books.py` | One-shot diagnostic: which books return, and what one call actually costs | Create |
| `analysis/budget.py` | Pure month-pacing budget math. No I/O. | Create |
| `analysis/budget_state.py` | Read/write today's per-sport call counts to disk | Create |
| `tests/test_budget.py` | Unit tests for the pacing math | Create |
| `tests/test_budget_state.py` | Unit tests for persistence and day-rollover | Create |
| `tests/test_odds_client_guard.py` | The guard cannot be bypassed by any caller | Create |
| `pipeline/odds.py` | `OddsClient.get_odds()` consults the budget before the network call | Modify |
| `config.py` | Budget constants and per-sport allocation | Modify |
| `run_daily.py` | Delete orphaned `build_mlb_payload()` | Modify |
| `analysis/{f1,ufc,tennis,soccer,nba,nfl}_model.py` | — | Delete |
| `pipeline/nfl.py` | — | Delete |
| `analysis/nba_alpha.py`, `tests/test_nba_alpha.py` | — | Delete |
| `scripts/calibrate_models.py` | — | Delete |
| `api/`, `tests/test_runtime_guards.py::test_api_check_lines_uses_monitor_module` | — | Delete |

**Why `budget.py` and `budget_state.py` are separate:** the pacing arithmetic is pure and heavily tested; the persistence is I/O and tested separately with `tmp_path`. Mixing them would force every arithmetic test to touch the filesystem. Both land in `analysis/` for now and move to `src/common/` in P0b.

---

## Task 1: Probe the books and the real per-call cost

Answers two open questions in one ~2-credit call: **does the free tier return Pinnacle**, and **why does a call cost ~7 credits when the documented formula predicts 2**.

**Files:**
- Create: `scripts/probe_books.py`
- Create: `tests/test_probe_books.py`

- [ ] **Step 1: Write the failing test for the pure summarizer**

```python
# tests/test_probe_books.py
from scripts.probe_books import summarize_books


def test_summarize_books_counts_each_book_once_per_game():
    raw = [
        {"bookmakers": [{"key": "fanduel"}, {"key": "pinnacle"}]},
        {"bookmakers": [{"key": "fanduel"}]},
    ]
    assert summarize_books(raw) == {"fanduel": 2, "pinnacle": 1}


def test_summarize_books_handles_empty_and_malformed_entries():
    raw = [{}, {"bookmakers": None}, {"bookmakers": [{"nokey": 1}]}]
    assert summarize_books(raw) == {}
```

- [ ] **Step 2: Run it to verify it fails**

```bash
python -m pytest tests/test_probe_books.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.probe_books'`

- [ ] **Step 3: Write the probe**

```python
# scripts/probe_books.py
"""One-shot diagnostic: which bookmakers the Odds API actually returns, and
what a single get_odds() call really costs.

Answers two open questions recorded in MASTER_NOTES.md:

  1. Does the free tier return Pinnacle? config.SHARP_BOOKS lists it, but only
     fanduel and draftkings appear in production logs. If Pinnacle is absent,
     BOTH bots' anchors are soft-book consensus and their CLV is graded
     against a soft close.
  2. Why does a call cost ~7 credits? The documented formula is
     markets x regions, which predicts 2 for h2h,totals x us.

Costs roughly 2-7 credits. Run it once and record the output in MASTER_NOTES.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests  # noqa: E402

from config import (  # noqa: E402
    ODDS_API_KEY,
    ODDS_BOOKMAKERS,
    ODDS_MARKETS,
    ODDS_REGIONS,
)

BASE_URL = "https://api.the-odds-api.com/v4"
SPORT_KEY = "baseball_mlb"


def summarize_books(raw_games: list) -> dict[str, int]:
    """Count how many games each bookmaker key appears in.

    Defensive against every malformed shape the API might return — a missing
    'bookmakers' key, a null, or an entry without 'key' — because the whole
    point of a probe is to survive whatever it finds and report it.
    """
    counts: dict[str, int] = {}
    for game in raw_games or []:
        if not isinstance(game, dict):
            continue
        for book in game.get("bookmakers") or []:
            if not isinstance(book, dict):
                continue
            key = book.get("key")
            if key:
                counts[key] = counts.get(key, 0) + 1
    return counts


def _credits(resp: requests.Response) -> tuple[str, str, str]:
    h = resp.headers
    return (
        h.get("x-requests-remaining", "?"),
        h.get("x-requests-used", "?"),
        h.get("x-requests-last", "?"),
    )


def main() -> int:
    if not ODDS_API_KEY:
        print("ODDS_API_KEY not set — cannot probe.")
        return 1

    session = requests.Session()
    resp = session.get(
        f"{BASE_URL}/sports/{SPORT_KEY}/odds/",
        params={
            "apiKey": ODDS_API_KEY,
            "regions": ODDS_REGIONS,
            "markets": ODDS_MARKETS,
            "bookmakers": ODDS_BOOKMAKERS,
            "oddsFormat": "american",
        },
        timeout=15,
    )
    remaining, used, last = _credits(resp)

    print("=" * 60)
    print("ODDS API PROBE")
    print("=" * 60)
    print(f"  status        : {resp.status_code}")
    print(f"  markets       : {ODDS_MARKETS}")
    print(f"  regions       : {ODDS_REGIONS}")
    print(f"  bookmakers    : {ODDS_BOOKMAKERS}")
    print(f"  COST OF THIS CALL (x-requests-last) : {last}")
    print(f"  credits used  : {used}")
    print(f"  credits left  : {remaining}")

    if resp.status_code != 200:
        print(f"  body: {resp.text[:300]}")
        return 1

    games = resp.json()
    counts = summarize_books(games)
    print(f"  games returned: {len(games)}")
    print("  books returned:")
    for book, n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"    {book:<16} {n} games")

    print()
    for sharp in ("pinnacle", "lowvig", "betonlineag"):
        verdict = "PRESENT" if sharp in counts else "ABSENT"
        print(f"  sharp book {sharp:<14} {verdict}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m pytest tests/test_probe_books.py -v
```

Expected: PASS, 2 tests.

- [ ] **Step 5: Run the probe live**

```bash
python scripts/probe_books.py
```

Expected: a 60-char-wide report. The two lines that matter are `COST OF THIS CALL
(x-requests-last)` and the three `sharp book ...` verdicts.

**Do not run this more than once.** It spends real credits from an already-strained
budget.

- [ ] **Step 6: Record the answers in MASTER_NOTES.md**

Update the "Open questions" table: set Q1 to `resolved — <PRESENT|ABSENT>` and add a
"Measured facts" entry with the exact per-call cost. If Pinnacle is ABSENT, also add a
Gotcha entry stating that both bots' anchors are soft-book consensus and CLV is graded
against a soft close.

- [ ] **Step 7: Commit**

```bash
git add scripts/probe_books.py tests/test_probe_books.py MASTER_NOTES.md
git commit -m "feat: odds API book and per-call-cost probe

Answers two open questions in one call: whether the free tier returns
Pinnacle (config lists it; only fanduel/draftkings appear in production
logs), and why a call costs ~7 credits when markets x regions predicts 2.

Findings recorded in MASTER_NOTES.md."
```

---

## Task 2: Budget pacing math

Pure arithmetic, no I/O. Given credits remaining and the date, how many calls may a sport make today so the month does not run dry.

**Files:**
- Create: `analysis/budget.py`
- Create: `tests/test_budget.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_budget.py
from datetime import date

import pytest

from analysis.budget import days_left_in_month, daily_call_allowance


def test_days_left_in_month_counts_today_as_remaining():
    # Aug 15 through Aug 31 inclusive = 17 days.
    assert days_left_in_month(date(2026, 8, 15)) == 17


def test_days_left_in_month_on_last_day_is_one():
    assert days_left_in_month(date(2026, 8, 31)) == 1


def test_days_left_in_month_handles_february_in_a_leap_year():
    assert days_left_in_month(date(2024, 2, 27)) == 3


def test_daily_call_allowance_paces_credits_across_remaining_days():
    # 170 credits, 17 days left, 10 credits a call => 1 call a day.
    assert daily_call_allowance(170, date(2026, 8, 15), cost_per_call=10) == 1


def test_daily_call_allowance_floors_rather_than_rounds_up():
    # 170/17 = 10 credits a day; at 7 a call that is 1 call, not 1.43.
    assert daily_call_allowance(170, date(2026, 8, 15), cost_per_call=7) == 1


def test_daily_call_allowance_is_zero_when_credits_are_exhausted():
    assert daily_call_allowance(0, date(2026, 8, 15), cost_per_call=7) == 0


def test_daily_call_allowance_is_zero_for_negative_credits():
    assert daily_call_allowance(-5, date(2026, 8, 15), cost_per_call=7) == 0


def test_daily_call_allowance_rejects_non_positive_cost():
    with pytest.raises(ValueError):
        daily_call_allowance(100, date(2026, 8, 15), cost_per_call=0)
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_budget.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.budget'`

- [ ] **Step 3: Implement**

```python
# analysis/budget.py
"""Month-paced Odds API credit budgeting. Pure math, no I/O.

The pre-existing guard (run_daily.ODDS_CREDIT_GUARD_THRESHOLD) is a FLOOR: it
stops fetching below 50 remaining credits. That is an emergency brake roughly
two days from zero and does nothing to make a 500/month allowance last a month
— measured burn was ~21 credits/day against a cap that affords ~16.

This module answers a different question: how many calls may be made TODAY so
the remaining credits last until the billing month rolls over. Persistence of
today's counts lives in analysis/budget_state.py so this stays pure.
"""
from __future__ import annotations

import calendar
from datetime import date


def days_left_in_month(today: date) -> int:
    """Days remaining in ``today``'s month, counting today itself.

    Counting today as remaining is what makes the allowance spendable now
    rather than tomorrow; on the last day of the month this returns 1, never 0,
    so the division in daily_call_allowance can never hit a zero denominator.
    """
    last_day = calendar.monthrange(today.year, today.month)[1]
    return last_day - today.day + 1


def daily_call_allowance(
    remaining_credits: int,
    today: date,
    cost_per_call: int,
) -> int:
    """How many calls today, so ``remaining_credits`` survive the month.

    Floors rather than rounds: spending 1.43 calls' worth of credits a day
    exhausts the month early, and an allowance that overshoots is the exact
    failure this module exists to prevent.

    Returns 0 for exhausted or negative credit readings.

    Raises:
        ValueError: cost_per_call < 1. A zero or negative cost would imply
            calls are free, yielding an infinite allowance — always a
            configuration bug, never a real reading.
    """
    if cost_per_call < 1:
        raise ValueError(f"cost_per_call must be >= 1, got {cost_per_call}")
    if remaining_credits <= 0:
        return 0
    credits_today = remaining_credits // days_left_in_month(today)
    return credits_today // cost_per_call
```

- [ ] **Step 4: Run to verify they pass**

```bash
python -m pytest tests/test_budget.py -v
```

Expected: PASS, 7 tests.

- [ ] **Step 5: Commit**

```bash
git add analysis/budget.py tests/test_budget.py
git commit -m "feat: month-paced Odds API credit budget math

Pure arithmetic answering how many calls may be made today so remaining
credits survive the billing month. Complements the existing low-credit
floor guard, which fires ~2 days from zero and cannot pace a month."
```

---

## Task 3: Per-sport allocation

Splits the daily allowance between sports so NFL cannot starve MLB or vice versa.

**Files:**
- Modify: `config.py` (append at end of file)
- Modify: `analysis/budget.py`
- Modify: `tests/test_budget.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_budget.py`:

```python
from analysis.budget import sport_call_allowance


def test_sport_call_allowance_splits_by_configured_share(monkeypatch):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.5, "nfl": 0.5}
    )
    # 170 credits / 17 days = 10/day; at 1 credit a call that is 10 calls,
    # split evenly => 5 each.
    assert sport_call_allowance("mlb", 170, date(2026, 8, 15), 1) == 5
    assert sport_call_allowance("nfl", 170, date(2026, 8, 15), 1) == 5


def test_sport_call_allowance_gives_at_least_one_call_to_an_allocated_sport(monkeypatch):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.9, "nfl": 0.1}
    )
    # 10 calls a day * 0.1 = 1.0 -> 1. A sport with a real allocation and a
    # non-zero total budget always gets at least one call.
    assert sport_call_allowance("nfl", 170, date(2026, 8, 15), 1) == 1


def test_sport_call_allowance_is_zero_for_an_unallocated_sport(monkeypatch):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    assert sport_call_allowance("nba", 170, date(2026, 8, 15), 1) == 0


def test_sport_call_allowance_is_zero_when_the_day_budget_is_zero(monkeypatch):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.5, "nfl": 0.5}
    )
    assert sport_call_allowance("mlb", 0, date(2026, 8, 15), 1) == 0


def test_sport_call_allowance_is_case_insensitive(monkeypatch):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    assert sport_call_allowance("MLB", 170, date(2026, 8, 15), 1) == 10
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_budget.py -v
```

Expected: FAIL — `ImportError: cannot import name 'sport_call_allowance'`

- [ ] **Step 3: Add the config constants**

Append to `config.py`:

```python
# ── Odds API credit budget (P0a) ──────────────────────────────────────────────
# The free tier allows 500 credits/month. Measured MLB burn was ~21/day = ~630
# a month, which exhausted the allowance around the 23rd. ODDS_CREDIT_GUARD_
# THRESHOLD in run_daily is a FLOOR (stop below 50); these constants pace the
# whole month so that floor is never reached in the first place.

# Empirically measured by scripts/probe_books.py. The documented formula is
# markets x regions (= 2 here), but production logs implied ~7. Set this to
# whatever the probe's x-requests-last header actually reported.
ODDS_CREDITS_PER_CALL = 7

# Share of each day's affordable calls per sport. Keys are lowercase sport
# names. A sport absent from this map gets ZERO calls — that is the mechanism
# by which a disabled or unfunded sport cannot spend credits at all.
ODDS_SPORT_ALLOCATION: dict[str, float] = {
    "mlb": 0.60,
    "nfl": 0.40,
}
```

- [ ] **Step 4: Implement the allocation split**

Append to `analysis/budget.py`:

```python
from config import ODDS_SPORT_ALLOCATION


def sport_call_allowance(
    sport: str,
    remaining_credits: int,
    today: date,
    cost_per_call: int,
) -> int:
    """Calls ``sport`` may make today under its configured allocation.

    A sport absent from ODDS_SPORT_ALLOCATION gets zero — that absence is the
    mechanism by which a disabled or unfunded sport spends nothing at all,
    rather than quietly sharing in the pool.

    A sport WITH an allocation is floored at one call whenever the day's total
    budget is non-zero. Without that floor, a small share (0.1 of 10 calls
    truncating to 0) would silently mean "never fetch", which reads as a
    broken pipeline rather than a budget decision.
    """
    share = ODDS_SPORT_ALLOCATION.get(str(sport or "").strip().lower())
    if not share or share <= 0:
        return 0
    total = daily_call_allowance(remaining_credits, today, cost_per_call)
    if total <= 0:
        return 0
    return max(1, int(total * share))
```

- [ ] **Step 5: Run to verify they pass**

```bash
python -m pytest tests/test_budget.py -v
```

Expected: PASS, 12 tests.

- [ ] **Step 6: Commit**

```bash
git add config.py analysis/budget.py tests/test_budget.py
git commit -m "feat: per-sport Odds API credit allocation

MLB 60 / NFL 40. A sport absent from the map gets zero calls, which is
how a disabled sport is prevented from spending anything. A sport with a
real allocation is floored at one call so a small share never silently
reads as a broken pipeline."
```

---

## Task 4: Persist today's call counts

**Files:**
- Create: `analysis/budget_state.py`
- Create: `tests/test_budget_state.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_budget_state.py
import json
from datetime import date

import pytest

from analysis import budget_state


@pytest.fixture
def state_path(tmp_path, monkeypatch):
    path = tmp_path / "odds_budget.json"
    monkeypatch.setattr(budget_state, "STATE_PATH", path)
    return path


def test_calls_today_is_zero_when_no_state_file_exists(state_path):
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 0


def test_record_call_then_read_it_back(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    budget_state.record_call("mlb", date(2026, 8, 15))
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 2


def test_counts_are_tracked_per_sport(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    budget_state.record_call("nfl", date(2026, 8, 15))
    budget_state.record_call("nfl", date(2026, 8, 15))
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 1
    assert budget_state.calls_today("nfl", date(2026, 8, 15)) == 2


def test_a_new_day_resets_the_counts(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    assert budget_state.calls_today("mlb", date(2026, 8, 16)) == 0


def test_recording_on_a_new_day_discards_the_previous_day(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    budget_state.record_call("mlb", date(2026, 8, 16))
    payload = json.loads(state_path.read_text())
    assert payload["date"] == "2026-08-16"
    assert payload["calls"] == {"mlb": 1}


def test_corrupt_state_file_reads_as_zero_rather_than_raising(state_path):
    state_path.write_text("{not json at all")
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 0


def test_record_call_survives_an_unwritable_path(tmp_path, monkeypatch):
    """A read-only data directory must not take the pipeline down.

    The budget degrades to unenforced rather than crashing the daily run.
    A file standing where the parent directory should be makes mkdir raise
    NotADirectoryError — a real OS failure rather than a patched one, so this
    tests the actual except branch.
    """
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file, not a directory")
    monkeypatch.setattr(budget_state, "STATE_PATH", blocker / "odds_budget.json")

    budget_state.record_call("mlb", date(2026, 8, 15))  # must not raise
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 0
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_budget_state.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.budget_state'`

- [ ] **Step 3: Implement**

```python
# analysis/budget_state.py
"""Today's per-sport Odds API call counts, persisted across processes.

picks-morning, digest-noon, and close-capture are three separate processes on
the same day. An in-memory counter would let each spend the full daily
allowance, which is exactly the over-spend this exists to prevent — so the
counts go to disk.

Every failure path degrades to "unenforced" rather than raising. This runs
inside the daily pick loop, and a budget bookkeeping problem must never be
able to stop the pipeline from producing picks.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parent.parent / "data" / "odds_budget.json"


def _load() -> dict:
    """Parse the state file, or return an empty dict on any failure."""
    try:
        payload = json.loads(STATE_PATH.read_text())
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def calls_today(sport: str, today: date) -> int:
    """Calls ``sport`` has already made today, or 0.

    A state file stamped with any other date reads as 0 — that IS the daily
    reset, so no separate rollover job is needed.
    """
    payload = _load()
    if payload.get("date") != today.isoformat():
        return 0
    calls = payload.get("calls")
    if not isinstance(calls, dict):
        return 0
    try:
        return int(calls.get(str(sport or "").strip().lower(), 0))
    except (TypeError, ValueError):
        return 0


def record_call(sport: str, today: date) -> None:
    """Increment ``sport``'s count for today, rolling the day over if needed.

    Never raises. An unwritable data directory means the budget goes
    unenforced, which is strictly better than a crashed daily run.
    """
    key = str(sport or "").strip().lower()
    payload = _load()
    if payload.get("date") != today.isoformat():
        payload = {"date": today.isoformat(), "calls": {}}
    calls = payload.setdefault("calls", {})
    if not isinstance(calls, dict):
        calls = {}
        payload["calls"] = calls
    try:
        calls[key] = int(calls.get(key, 0)) + 1
    except (TypeError, ValueError):
        calls[key] = 1
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(payload))
    except Exception:
        pass
```

- [ ] **Step 4: Run to verify they pass**

```bash
python -m pytest tests/test_budget_state.py -v
```

Expected: PASS, 7 tests.

- [ ] **Step 5: Add the state file to .gitignore**

Append to `.gitignore`:

```
data/odds_budget.json
```

- [ ] **Step 6: Commit**

```bash
git add analysis/budget_state.py tests/test_budget_state.py .gitignore
git commit -m "feat: persist per-sport Odds API call counts across processes

picks-morning, digest-noon, and close-capture are three processes on one
day; an in-memory counter would let each spend the full allowance. Every
failure path degrades to unenforced rather than raising — a bookkeeping
problem must never stop the pipeline producing picks."
```

---

## Task 5: Enforce the budget inside `OddsClient.get_odds()`

The existing floor guard lives in `run_daily._fetch_odds()`, so `scripts/capture_closing.py:50` and `monitor/line_monitor.py:85` bypass it. Moving enforcement into the client makes bypass impossible.

**Files:**
- Modify: `pipeline/odds.py:244-263` (`OddsClient.get_odds`)
- Create: `tests/test_odds_client_guard.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_odds_client_guard.py
"""The budget guard must be unbypassable.

Its predecessor lived in run_daily._fetch_odds(), which capture_closing.py and
line_monitor.py never called — so they spent credits under no guard at all.
These tests pin the guard to the client itself.
"""
from datetime import date

import pytest

from pipeline.odds import OddsClient


@pytest.fixture
def client(monkeypatch):
    c = OddsClient(api_key="test-key")
    monkeypatch.setattr(c, "get_remaining_credits", lambda: 170)
    return c


def _forbid_network(monkeypatch, client):
    """Make any real HTTP call an immediate, obvious test failure."""
    def boom(*args, **kwargs):
        raise AssertionError("get_odds hit the network despite the budget guard")
    monkeypatch.setattr(client.session, "get", boom)


def test_get_odds_returns_empty_when_the_sport_has_no_allocation(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    _forbid_network(monkeypatch, client)
    assert client.get_odds("basketball_nba") == []


def test_get_odds_returns_empty_once_the_daily_allowance_is_spent(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr(
        "pipeline.odds.budget_state.calls_today", lambda sport, today: 999
    )
    _forbid_network(monkeypatch, client)
    assert client.get_odds("baseball_mlb") == []


def test_get_odds_records_the_call_when_it_proceeds(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today: recorded.append(sport),
    )

    class FakeResponse:
        status_code = 200
        headers: dict = {}

        @staticmethod
        def json():
            return []

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    client.get_odds("baseball_mlb")
    assert recorded == ["mlb"]


def test_unknown_credit_reading_fails_open_and_still_fetches(monkeypatch, client):
    """A None reading means the header was unavailable, not that we are broke.

    Failing closed here would take the pipeline down on a transient network
    hiccup — strictly worse than one unbudgeted call.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr(client, "get_remaining_credits", lambda: None)
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t: 0)
    monkeypatch.setattr("pipeline.odds.budget_state.record_call", lambda s, t: None)

    called = []

    class FakeResponse:
        status_code = 200
        headers: dict = {}

        @staticmethod
        def json():
            return []

    monkeypatch.setattr(
        client.session, "get", lambda *a, **k: (called.append(1), FakeResponse())[1]
    )

    client.get_odds("baseball_mlb")
    assert called == [1]


def test_missing_api_key_short_circuits_before_any_budget_work(monkeypatch):
    c = OddsClient(api_key="")
    _forbid_network(monkeypatch, c)
    assert c.get_odds("baseball_mlb") == []
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_odds_client_guard.py -v
```

Expected: FAIL — the guard does not exist, so `get_odds` calls the forbidden network stub
and raises `AssertionError`.

- [ ] **Step 3: Add a sport-key reverse lookup to config**

Append to `config.py`:

```python
# Reverse of SPORT_KEYS, for turning an Odds API sport key back into our
# lowercase sport name. Needed by the credit budget, which allocates per sport
# while OddsClient.get_odds() is called with the API's key.
SPORT_KEY_TO_SPORT: dict[str, str] = {v: k for k, v in SPORT_KEYS.items()}


def sport_for_key(sport_key: str) -> str:
    """Our sport name for an Odds API sport key, or '' if unrecognised.

    An empty result means 'no allocation', so an unrecognised key spends
    nothing — the safe direction for a budget.
    """
    return SPORT_KEY_TO_SPORT.get(str(sport_key or "").strip(), "")
```

- [ ] **Step 4: Wire the guard into the client**

In `pipeline/odds.py`, add to the imports at the top of the file:

```python
from analysis import budget, budget_state
from config import ODDS_CREDITS_PER_CALL, sport_for_key
```

Then replace `OddsClient.get_odds` (currently `pipeline/odds.py:244-263`) with:

```python
    def get_odds(self, sport_key: str) -> list[OddsGame]:
        """Fetch coherent per-book odds for one sport, under the credit budget.

        The budget check lives HERE rather than in a caller-side helper because
        run_daily._fetch_odds() was previously the only guarded path, while
        scripts/capture_closing.py and monitor/line_monitor.py called this
        method directly and spent credits under no guard at all. A guard a
        caller can skip is not a guard.

        Returns [] without touching the network when the sport has no
        allocation or has already spent its allowance for today.
        """
        if not self.api_key:
            return []

        sport = sport_for_key(sport_key)
        if not self._budget_permits(sport):
            return []

        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": ODDS_REGIONS,
                    "markets": ODDS_MARKETS,
                    "bookmakers": ODDS_BOOKMAKERS,
                    "oddsFormat": "american",
                },
                timeout=15,
            )
            budget_state.record_call(sport, _date.today())
            if resp.status_code != 200:
                return []
            games = [self._parse_game(g) for g in resp.json()]
            return [g for g in games if _game_is_valid(g)]
        except requests.RequestException:
            return []

    def _budget_permits(self, sport: str) -> bool:
        """True when ``sport`` may spend a call today.

        Fails OPEN on an unreadable credit count: None means the header was
        unavailable, not that we are broke, and refusing to fetch on a
        transient network hiccup is strictly worse than one unbudgeted call.
        """
        if not sport:
            return False
        remaining = self.get_remaining_credits()
        if remaining is None or remaining < 0:
            return True
        today = _date.today()
        allowed = budget.sport_call_allowance(
            sport, remaining, today, ODDS_CREDITS_PER_CALL
        )
        return budget_state.calls_today(sport, today) < allowed
```

Also add to the imports at the top of `pipeline/odds.py`:

```python
from datetime import date as _date
```

**Note:** `record_call` is invoked immediately after the request returns, before the
status check, because the API bills for a call regardless of whether it returned 200.

- [ ] **Step 5: Run to verify they pass**

```bash
python -m pytest tests/test_odds_client_guard.py -v
```

Expected: PASS, 5 tests.

- [ ] **Step 6: Run the full suite for regressions**

```bash
python -m pytest tests/ -q 2>&1 | tail -5
```

Expected: **811 passed** = 785 baseline + 2 probe (T1) + 7 budget (T2) + 5 allocation (T3)
+ 7 state (T4) + 5 guard (T5).

If any pre-existing odds test now fails, fix the test — never weaken the guard.

If `tests/test_credit_guard.py` or `tests/test_odds_ingest.py` fail because
`get_remaining_credits` now runs on every `get_odds`, stub it in those tests with
`monkeypatch.setattr(client, "get_remaining_credits", lambda: 10_000)`. Do not remove the
budget check to make a test pass.

- [ ] **Step 7: Commit**

```bash
git add pipeline/odds.py config.py tests/test_odds_client_guard.py
git commit -m "fix: move the Odds API credit guard into the client

The floor guard lived in run_daily._fetch_odds(), so capture_closing.py:50
and line_monitor.py:85 called get_odds() directly and spent credits under
no guard at all. Enforcement now sits in OddsClient.get_odds() where no
caller can route around it.

Fails open on an unreadable credit header: None means the header was
unavailable, not that we are broke, and refusing to fetch on a transient
hiccup is worse than one unbudgeted call. Records the call before the
status check, because the API bills regardless of response code."
```

---

## Task 6: Delete the orphaned sport models

Six `analysis/*_model.py` files and `pipeline/nfl.py`, none of which is imported anywhere.
`pipeline/nfl.py` additionally calls `nflreadpy.import_schedules`, which does not exist in
0.1.5 — inside a bare `except`, so it has silently returned `[]` for its entire life.

**Files:**
- Delete: `analysis/f1_model.py`, `analysis/ufc_model.py`, `analysis/tennis_model.py`, `analysis/soccer_model.py`, `analysis/nba_model.py`, `analysis/nfl_model.py`, `pipeline/nfl.py`

- [ ] **Step 1: Confirm zero importers**

```bash
for m in f1_model ufc_model tennis_model soccer_model nba_model nfl_model; do
  echo -n "$m: "; grep -rl "$m" --include="*.py" . | grep -v ".venv" | tr '\n' ' '; echo
done
grep -rn "pipeline.nfl\|from pipeline import nfl" --include="*.py" . | grep -v ".venv"
```

Expected: each `*_model` line lists only its own file path; the `pipeline.nfl` grep
returns nothing.

**If anything else appears, stop and report it** — the deletion set is wrong.

- [ ] **Step 2: Delete**

```bash
git rm analysis/f1_model.py analysis/ufc_model.py analysis/tennis_model.py \
       analysis/soccer_model.py analysis/nba_model.py analysis/nfl_model.py \
       pipeline/nfl.py
```

- [ ] **Step 3: Run the full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: same count as after Task 5. No test imported these.

- [ ] **Step 4: Commit**

```bash
git commit -m "chore: delete six orphaned sport models and the broken NFL fetcher

Zero importers between them. pipeline/nfl.py also called
nflreadpy.import_schedules, which does not exist in 0.1.5 — wrapped in a
bare except, so it silently returned [] for its entire life.

The real NFL data layer arrives in P1 against the actual nflreadpy API."
```

---

## Task 7: Delete the unwired NBA alpha and the calibration regenerator

`analysis/nba_alpha.py` is imported only by its own test. `scripts/calibrate_models.py`
regenerates `analysis/calibration.py` from a template predating the live isotonic loader —
running it would clobber `calibrate_alpha`, `load_isotonic`, and `calibration_status`, and
silently uncalibrate MLB pricing.

**Files:**
- Delete: `analysis/nba_alpha.py`, `tests/test_nba_alpha.py`, `scripts/calibrate_models.py`
- Modify: `analysis/calibration.py:19-22` (drop the stale maintainer note)

- [ ] **Step 1: Confirm the blast radius**

```bash
grep -rn "nba_alpha" --include="*.py" . | grep -v ".venv"
grep -rn "calibrate_models" --include="*.py" --include="*.md" . | grep -v ".venv"
```

Expected: `nba_alpha` appears only in `analysis/nba_alpha.py` and `tests/test_nba_alpha.py`.
`calibrate_models` appears only in its own file, a comment in `analysis/calibration.py`,
and `CLAUDE.md`.

- [ ] **Step 2: Delete**

```bash
git rm analysis/nba_alpha.py tests/test_nba_alpha.py scripts/calibrate_models.py
```

- [ ] **Step 3: Remove the now-false maintainer note**

In `analysis/calibration.py`, delete these four lines from the module docstring:

```python
NOTE for maintainers: scripts/calibrate_models.py REGENERATES this file from a
template when it runs. If that script is ever used again, its template must
first be updated to include the isotonic AND loader functions below, or they
would be clobbered.
```

- [ ] **Step 4: Drop the command from CLAUDE.md**

In `CLAUDE.md`, delete the two-line block:

```
# Generate calibration multipliers after enough graded bets exist
python scripts/calibrate_models.py
```

- [ ] **Step 5: Run the full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: **754 passed** (811 minus the 57 cases in `test_nba_alpha.py`).

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: delete unwired NBA alpha and the calibration regenerator

nba_alpha.py was imported only by its own test. NBA has no live path; the
model returns in a future phase against real fitted evidence.

calibrate_models.py regenerated analysis/calibration.py from a template
predating the isotonic loader. Running it would have clobbered
calibrate_alpha/load_isotonic/calibration_status and silently uncalibrated
MLB pricing — a live-pricing hazard, not just dead code."
```

---

## Task 8: Delete the retired Trigger.dev API surface

`api/main.py` was the Trigger.dev webhook target. The project was retired 2026-08-15 and
nothing invokes it. One test imports it.

**Files:**
- Delete: `api/`
- Modify: `tests/test_runtime_guards.py` (remove `test_api_check_lines_uses_monitor_module`)

- [ ] **Step 1: Confirm the only importer is that one test**

```bash
grep -rn "from api\|import api" --include="*.py" . | grep -v ".venv"
```

Expected: exactly one line — `tests/test_runtime_guards.py:42`.

- [ ] **Step 2: Delete the test that pins the dead surface**

In `tests/test_runtime_guards.py`, delete the whole function starting at line 40:

```python
def test_api_check_lines_uses_monitor_module(monkeypatch):
    import monitor.line_monitor as line_monitor
    from api.main import check_lines

    monkeypatch.setattr(
        line_monitor,
        "run_line_check",
        lambda: {"alerts": [], "news": [], "message": None},
    )

    result = check_lines(None)

    assert result["status"] == "quiet"
```

- [ ] **Step 3: Delete the package**

```bash
git rm -r api/
```

- [ ] **Step 4: Remove the now-unused FastAPI dependencies**

In `requirements.txt`, delete:

```
# API server (trigger.dev webhook target, deployed to Railway)
fastapi>=0.111.0
uvicorn[standard]>=0.29.0
```

- [ ] **Step 5: Run the full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: **753 passed** (754 minus the one deleted test).

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "chore: delete the retired Trigger.dev API surface

api/main.py was the webhook target for a project retired 2026-08-15.
Nothing invokes it; its only importer was a test pinning the dead
surface in place. FastAPI and uvicorn drop out of requirements with it."
```

---

## Task 9: Delete the orphaned MLB payload builder

`run_daily.build_mlb_payload()` is unreachable — `main()` routes MLB through
`build_mlb_candidates()`. It also contains a second `_fetch_odds("baseball_mlb")` call, so
leaving it in place is an invitation to double the MLB credit spend.

**Files:**
- Modify: `run_daily.py:216-247` (delete `build_mlb_payload`)
- Modify: `tests/test_mlb_weather.py:3` (update the stale comment)

- [ ] **Step 1: Confirm it is unreachable**

```bash
grep -rn "build_mlb_payload" --include="*.py" . | grep -v ".venv"
```

Expected: exactly two lines — its `def` in `run_daily.py`, and a *comment* in
`tests/test_mlb_weather.py:3`. No call site.

- [ ] **Step 2: Delete the function**

Remove the whole `def build_mlb_payload() -> dict:` block from `run_daily.py`, from its
`def` line through the line immediately before `def _collect_mlb_weather(`.

- [ ] **Step 3: Fix the stale comment**

In `tests/test_mlb_weather.py`, the docstring reads "Weather was previously reachable only
through build_mlb_payload(), which was...". Replace that reference with
`build_mlb_candidates()`, which is the live path.

- [ ] **Step 4: Run the full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: **753 passed**, unchanged from Task 8.

- [ ] **Step 5: Commit**

```bash
git add run_daily.py tests/test_mlb_weather.py
git commit -m "chore: delete the unreachable build_mlb_payload

main() routes MLB through build_mlb_candidates(). The orphan carried a
second _fetch_odds('baseball_mlb') call, so leaving it in place was an
invitation to double the MLB credit spend on any future rewire."
```

---

## Task 10: Verify the whole thing end to end

- [ ] **Step 1: Full suite, clean**

```bash
python -m pytest tests/ -q 2>&1 | tail -5
```

Expected: **753 passed**.

- [ ] **Step 2: Dry-run the pipeline**

> ⚠️ **This spends real credits.** `--dry-run` only suppresses Telegram sends
> (`run_daily.py:644`) and database writes (`run_daily.py:791`) — it does **not** skip
> `get_odds()`. Run it **once**. If the day's MLB allowance is already spent, the guard
> will correctly return `[]` and you will see "no coherent market" rather than picks;
> that is a **pass**, not a failure.

```bash
python run_daily.py --dry-run 2>&1 | tail -30
```

Expected: no traceback, and a visible `[calibration] mlb: platt ...` line. **This proves
the launchd entrypoint still works after the deletions**, which is the whole safety
property of P0a.

- [ ] **Step 3: Confirm the budget file is written**

```bash
cat data/odds_budget.json
```

Expected: `{"date": "<today>", "calls": {"mlb": 1}}` — or a higher count if the guard had
already recorded calls from a scheduled run earlier today.

If the file is absent, the guard short-circuited before the network call. Check whether
the day's allowance was already exhausted (`calls_today >= sport_call_allowance`), which
is correct behavior, not a bug.

- [ ] **Step 4: Update MASTER_NOTES.md**

Set P0a to `complete` in the Phase status table. Move the Odds API burn entry under
Measured facts to include the post-change per-day figure. Mark open question 1 resolved
with the probe's answer.

- [ ] **Step 5: Commit and open the PR**

```bash
git add MASTER_NOTES.md
git commit -m "docs: record P0a completion and the probe findings"
git push -u origin claude/nfl-bot-setup-plan-c91bfd
gh pr create --title "P0a: Odds API credit guard and dead-code purge" --body "$(cat <<'BODY'
## Summary

Stops the Odds API credit bleed before the free tier exhausts (~Aug 23), and
deletes every module with zero importers. No model behavior changes.

**Credit guard**
- Moved enforcement from `run_daily._fetch_odds()` into `OddsClient.get_odds()`.
  `capture_closing.py:50` and `line_monitor.py:85` previously bypassed the guard
  entirely by calling the client directly.
- Added month-paced budgeting: remaining credits are divided across days left in
  the billing month, then split per sport (MLB 60 / NFL 40).
- Per-sport daily counts persist to disk, because picks-morning, digest-noon, and
  close-capture are three processes sharing one day's allowance.
- Fails open on an unreadable credit header — a transient hiccup must not stop
  the pipeline.

**Deletions** (all verified zero-importer)
- Six orphaned `analysis/*_model.py` files
- `pipeline/nfl.py` — called `nflreadpy.import_schedules`, nonexistent in 0.1.5,
  inside a bare `except`, so it silently returned `[]` for its entire life
- `analysis/nba_alpha.py` + test
- `scripts/calibrate_models.py` — would have clobbered the live isotonic loader
- `api/` — retired Trigger.dev webhook target
- `run_daily.build_mlb_payload()` — unreachable, and carried a second MLB odds
  fetch

**Probe findings**
See MASTER_NOTES.md for the measured per-call credit cost and the Pinnacle answer.

## Test plan

- [ ] Full suite green
- [ ] `python run_daily.py --dry-run` completes with no traceback — proves the
      launchd entrypoint still works after the deletions
- [ ] `data/odds_budget.json` written with today's date and MLB's count
- [ ] Verify tomorrow's `picks-morning` launchd run completes normally

🤖 Generated with [Claude Code](https://claude.com/claude-code)
BODY
)"
```

---

## Explicitly out of scope for P0a

Deferred to **P0b**, which replaces `run_daily.py` with `src/cli.py` — there is no sense doing surgery on a file about to be rewritten:

- Removing `agents/sport_agents.py` (imported at `run_daily.py:28`)
- Removing `tracker/supabase_db.py`, `supabase/`, and the `--cloud` branch
- Removing the parked-sport payload builders (`build_nfl_payload`, `build_soccer_payload`, `build_ufc_payload`, `build_tennis_payload`, `build_f1_payload`) and `pipeline/{f1,soccer,tennis,ufc}.py`
- The `src/` restructure itself
- Retiring `run_daily.ODDS_CREDIT_GUARD_THRESHOLD`, now redundant with the client-side budget but harmless and left in place until the caller is rewritten

Deferred to **P1**:

- The real NFL data layer against the actual `nflreadpy` API
- Reducing MLB's *cadence* (the digest-noon re-fetch). P0a caps the spend; changing when jobs run is a scheduling decision that wants the measured per-call cost from Task 1 in hand first.
