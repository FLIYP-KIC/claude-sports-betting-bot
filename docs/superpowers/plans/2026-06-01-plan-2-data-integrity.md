# Strategy Redesign — Plan 2: Data Integrity Fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Fix the three upstream data bugs that cause zero/garbage picks: incoherent odds aggregation, ingestion of suspended/placeholder markets, and empty MLB pitcher stats.

**Architecture:** `pipeline/odds.py` is rewritten to parse each bookmaker into a *coherent* per-book market and select the lowest-vig book as the reference two-sided market (so `vig_adjusted_prob` gets a real market, not cross-book Frankenstein prices). A plausibility filter drops markets whose de-vigged probability is implausible (suspended lines like Detroit −10000). `pipeline/mlb.py::get_pitcher_stats` is rewritten to use the official MLB `statsapi` instead of the broken Baseball-Reference scraper in `pybaseball`.

**Tech Stack:** Python 3, pytest, `MLB-StatsAPI` (`statsapi`), existing `analysis/edge.py` helpers.

**Source:** Live dry-run findings 2026-06-01 (see `active_task.md`). Root causes:
- `_parse_game` took `max()` of American odds per side independently across books → `best_home_odds` and `best_away_odds` came from different books → incoherent market.
- No sanity filter → suspended markets (Detroit −10000 / +2500, total 16.5) ingested.
- `pybaseball.pitching_stats_bref` raises `IndexError` (BBRef page changed) → stats swallowed to `{}`.

---

## File Structure

- **Modify** `config.py` — add `MAX_PLAUSIBLE_IMPLIED_PROB = 0.97`.
- **Modify** `pipeline/odds.py` — coherent per-book parsing + lowest-vig reference + plausibility filter.
- **Modify** `pipeline/mlb.py` — `get_pitcher_stats` via `statsapi`.
- **Create** `tests/test_odds_parsing.py` — coherent market selection + plausibility.
- **Create** `tests/test_pitcher_stats.py` — statsapi-based stats (mocked).

---

## Task 1: Add plausibility threshold to config

**Files:**
- Modify: `config.py` (odds section, near `ODDS_BOOKMAKERS`)
- Test: covered indirectly by Task 2 tests

- [ ] **Step 1: Add the constant**

In `config.py`, directly below the `ODDS_BOOKMAKERS = ...` line, add:

```python
# Odds sanity filtering — drop markets whose de-vigged probability for either
# side exceeds this (suspended/placeholder lines like a -10000 favorite).
MAX_PLAUSIBLE_IMPLIED_PROB = 0.97
```

- [ ] **Step 2: Verify import**

Run: `source .venv/bin/activate && python -c "import config; print(config.MAX_PLAUSIBLE_IMPLIED_PROB)"`
Expected: `0.97`

- [ ] **Step 3: Commit**

```bash
git add config.py
git commit -m "feat: add MAX_PLAUSIBLE_IMPLIED_PROB odds sanity threshold"
```

---

## Task 2: Coherent per-book odds aggregation + plausibility filter

**Files:**
- Modify: `pipeline/odds.py` (`_parse_game` + new module helpers + `get_odds` filter)
- Test: `tests/test_odds_parsing.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_odds_parsing.py`:

```python
"""Tests for coherent odds aggregation and plausibility filtering."""
import pytest
from pipeline.odds import OddsClient, OddsGame, is_game_market_plausible


def _raw(home="Tampa Bay Rays", away="Detroit Tigers", books=None):
    return {
        "id": "g1",
        "sport_key": "baseball_mlb",
        "commence_time": "2026-06-01T23:00:00Z",
        "home_team": home,
        "away_team": away,
        "bookmakers": books or [],
    }


def _h2h(home, away, hp, ap):
    return {"key": "h2h", "outcomes": [
        {"name": home, "price": hp}, {"name": away, "price": ap},
    ]}


def _totals(point, over=-110, under=-110):
    return {"key": "totals", "outcomes": [
        {"name": "Over", "price": over, "point": point},
        {"name": "Under", "price": under, "point": point},
    ]}


def test_reference_market_is_lowest_vig_and_coherent():
    # fanduel vig: implied(-150)+implied(+130)-1 ≈ 0.0348
    # betmgm  vig: implied(-140)+implied(+120)-1 ≈ 0.0379  → fanduel wins
    raw = _raw(books=[
        {"key": "fanduel", "markets": [
            _h2h("Tampa Bay Rays", "Detroit Tigers", 130, -150),
            _totals(8.5),
        ]},
        {"key": "betmgm", "markets": [
            _h2h("Tampa Bay Rays", "Detroit Tigers", 120, -140),
        ]},
    ])
    g = OddsClient(api_key="x")._parse_game(raw)
    # both sides come from the SAME (fanduel) book → coherent
    assert g.best_home_odds == 130      # Tampa @ fanduel
    assert g.best_away_odds == -150     # Detroit @ fanduel
    assert g.sportsbook == "fanduel"
    assert g.best_total == 8.5


def test_total_falls_back_to_other_book_when_reference_lacks_it():
    raw = _raw(books=[
        {"key": "fanduel", "markets": [_h2h("Tampa Bay Rays", "Detroit Tigers", 130, -150)]},
        {"key": "betmgm", "markets": [
            _h2h("Tampa Bay Rays", "Detroit Tigers", 120, -140),
            _totals(9.0),
        ]},
    ])
    g = OddsClient(api_key="x")._parse_game(raw)
    assert g.best_total == 9.0  # taken from betmgm since fanduel had none


def test_no_h2h_leaves_best_odds_none():
    raw = _raw(books=[{"key": "fanduel", "markets": [_totals(8.5)]}])
    g = OddsClient(api_key="x")._parse_game(raw)
    assert g.best_home_odds is None
    assert g.best_away_odds is None


def test_plausible_market_passes():
    raw = _raw(books=[{"key": "fanduel", "markets": [
        _h2h("Tampa Bay Rays", "Detroit Tigers", 130, -150)]}])
    g = OddsClient(api_key="x")._parse_game(raw)
    assert is_game_market_plausible(g) is True


def test_suspended_market_is_implausible():
    # Detroit -10000 / Tampa +2500 → de-vigged favorite > 0.97
    raw = _raw(books=[{"key": "betmgm", "markets": [
        _h2h("Tampa Bay Rays", "Detroit Tigers", 2500, -10000)]}])
    g = OddsClient(api_key="x")._parse_game(raw)
    assert is_game_market_plausible(g) is False


def test_game_with_no_odds_is_treated_plausible():
    # no h2h anywhere → nothing to judge → keep (downstream skips missing odds)
    raw = _raw(books=[{"key": "fanduel", "markets": [_totals(8.5)]}])
    g = OddsClient(api_key="x")._parse_game(raw)
    assert is_game_market_plausible(g) is True
```

- [ ] **Step 2: Run to verify failure**

Run: `source .venv/bin/activate && python -m pytest tests/test_odds_parsing.py -v`
Expected: FAIL — `ImportError: cannot import name 'is_game_market_plausible'` and coherence assertions fail against the current `max()` logic.

- [ ] **Step 3: Rewrite pipeline/odds.py parsing**

Replace the import block at the top of `pipeline/odds.py`:

```python
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
from typing import Optional
import requests
from config import ODDS_API_KEY, ODDS_REGIONS, ODDS_BOOKMAKERS, MAX_PLAUSIBLE_IMPLIED_PROB
from analysis.edge import implied_prob_from_american, vig_adjusted_prob
```

Replace the entire `_parse_game` method (lines 65-98) with the following method plus module-level helpers. Put the helpers ABOVE the `OddsClient` class (after the `OddsGame` dataclass):

```python
def _parse_bookmaker(bm: dict, home_team: str, away_team: str) -> Optional[dict]:
    """Parse one bookmaker into a coherent market snapshot, or None if it has no h2h."""
    snap: dict = {"book": bm.get("key", "")}
    has_h2h = False
    for market in bm.get("markets", []):
        outcomes = {o["name"]: o for o in market.get("outcomes", [])}
        key = market.get("key")
        if key == "h2h":
            home_o = outcomes.get(home_team, {})
            away_o = outcomes.get(away_team, {})
            hp, ap = home_o.get("price"), away_o.get("price")
            if hp is not None and ap is not None:
                snap["home_ml"] = int(hp)
                snap["away_ml"] = int(ap)
                has_h2h = True
        elif key == "spreads":
            home_o = outcomes.get(home_team, {})
            if home_o:
                snap["spread"] = home_o.get("point")
                snap["spread_odds"] = int(home_o.get("price", -110))
        elif key == "totals":
            over_o = outcomes.get("Over", {})
            under_o = outcomes.get("Under", {})
            if over_o:
                snap["total"] = over_o.get("point")
                snap["over_odds"] = int(over_o["price"])
            if under_o:
                snap["under_odds"] = int(under_o["price"])
    return snap if has_h2h else None


def _market_vig(home_ml: int, away_ml: int) -> float:
    """Total overround of a two-sided h2h market. Lower = tighter = better line."""
    return implied_prob_from_american(home_ml) + implied_prob_from_american(away_ml) - 1.0


def is_game_market_plausible(game: "OddsGame") -> bool:
    """False when the de-vigged probability for either side exceeds the plausible cap
    (suspended/placeholder lines). Games with no h2h are treated as plausible so that
    downstream code can skip them for lack of odds rather than them being silently dropped."""
    if game.best_home_odds is None or game.best_away_odds is None:
        return True
    home_p, away_p = vig_adjusted_prob(game.best_home_odds, game.best_away_odds)
    return max(home_p, away_p) <= MAX_PLAUSIBLE_IMPLIED_PROB
```

Then add this `_parse_game` method inside `OddsClient` (replacing the old one):

```python
    def _parse_game(self, raw: dict) -> OddsGame:
        home_team = raw["home_team"]
        away_team = raw["away_team"]
        game = OddsGame(
            game_id=raw["id"],
            sport_key=raw["sport_key"],
            commence_time=datetime.fromisoformat(raw["commence_time"].replace("Z", "+00:00")),
            home_team=home_team,
            away_team=away_team,
        )
        snaps = []
        for bm in raw.get("bookmakers", []):
            snap = _parse_bookmaker(bm, home_team, away_team)
            if snap is not None:
                snaps.append(snap)
        if not snaps:
            return game  # no coherent h2h anywhere; best_* stay None

        # Reference market = the single book with the lowest vig (coherent two-sided price).
        ref = min(snaps, key=lambda s: _market_vig(s["home_ml"], s["away_ml"]))
        game.best_home_odds = ref["home_ml"]
        game.best_away_odds = ref["away_ml"]
        game.sportsbook = ref["book"]

        # Totals / spreads: prefer the reference book, else the first book that has them.
        for s in [ref] + snaps:
            if game.best_total is None and "total" in s:
                game.best_total = s.get("total")
                game.best_over_odds = s.get("over_odds")
                game.best_under_odds = s.get("under_odds")
            if game.best_spread is None and "spread" in s:
                game.best_spread = s.get("spread")
                game.best_spread_odds = s.get("spread_odds")
        return game
```

Finally, update `get_odds` to filter implausible games. Replace its return line
`return [self._parse_game(g) for g in resp.json()]` with:

```python
            parsed = [self._parse_game(g) for g in resp.json()]
            return [g for g in parsed if is_game_market_plausible(g)]
```

- [ ] **Step 4: Run to verify pass**

Run: `source .venv/bin/activate && python -m pytest tests/test_odds_parsing.py -v`
Expected: PASS (all 6 tests).

- [ ] **Step 5: Commit**

```bash
git add pipeline/odds.py tests/test_odds_parsing.py
git commit -m "fix: coherent lowest-vig odds market + drop suspended/placeholder lines"
```

---

## Task 3: Fix MLB pitcher stats via statsapi

**Files:**
- Modify: `pipeline/mlb.py` (`get_pitcher_stats`)
- Test: `tests/test_pitcher_stats.py`

**Context:** `pybaseball.pitching_stats_bref` raises `IndexError` (BBRef HTML changed). Replace with the official MLB `statsapi` (already used for schedules). Verified working: `statsapi.lookup_player(name)` → id → `statsapi.player_stat_data(id, group="pitching", type="season")`.

- [ ] **Step 1: Write the failing test (mocked statsapi)**

Create `tests/test_pitcher_stats.py`:

```python
"""Tests for statsapi-based pitcher stat lookup."""
import pytest
import pipeline.mlb as mlb


def test_returns_empty_for_tbd():
    assert mlb.get_pitcher_stats("TBD") == {}
    assert mlb.get_pitcher_stats("") == {}


def test_parses_statsapi_season_stats(monkeypatch):
    monkeypatch.setattr(mlb.statsapi, "lookup_player",
                        lambda name: [{"id": 643377, "fullName": "Griffin Jax"}])

    def fake_stat_data(pid, group, type):
        assert pid == 643377
        assert group == "pitching"
        assert type == "season"
        return {"stats": [{"stats": {
            "era": "4.76", "whip": "1.47",
            "strikeoutsPer9Inn": "8.47", "inningsPitched": "34.0",
        }}]}

    monkeypatch.setattr(mlb.statsapi, "player_stat_data", fake_stat_data)

    out = mlb.get_pitcher_stats("Griffin Jax")
    assert out["era"] == 4.76
    assert out["whip"] == 1.47
    assert out["k_per_9"] == 8.47
    assert out["innings"] == 34.0


def test_returns_empty_when_player_not_found(monkeypatch):
    monkeypatch.setattr(mlb.statsapi, "lookup_player", lambda name: [])
    assert mlb.get_pitcher_stats("Nobody McNoone") == {}


def test_returns_empty_when_no_season_rows(monkeypatch):
    monkeypatch.setattr(mlb.statsapi, "lookup_player",
                        lambda name: [{"id": 1, "fullName": "X"}])
    monkeypatch.setattr(mlb.statsapi, "player_stat_data",
                        lambda pid, group, type: {"stats": []})
    assert mlb.get_pitcher_stats("X") == {}
```

- [ ] **Step 2: Run to verify failure**

Run: `source .venv/bin/activate && python -m pytest tests/test_pitcher_stats.py -v`
Expected: FAIL — current implementation calls pybaseball, not statsapi; the monkeypatched attrs aren't used and parsing differs.

- [ ] **Step 3: Rewrite get_pitcher_stats**

In `pipeline/mlb.py`, replace the entire `get_pitcher_stats` function with:

```python
def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_pitcher_stats(pitcher_name: str) -> dict:
    """Season pitching stats via the official MLB statsapi. Returns {} if unavailable.

    Replaces the pybaseball Baseball-Reference scraper, which broke when BBRef
    changed its page layout (IndexError on missing table).
    """
    if not pitcher_name or pitcher_name == "TBD":
        return {}
    try:
        matches = statsapi.lookup_player(pitcher_name)
        if not matches:
            print(f"[MLB] pitcher not found: {pitcher_name}")
            return {}
        pid = matches[0]["id"]
        data = statsapi.player_stat_data(pid, group="pitching", type="season")
        rows = data.get("stats", [])
        if not rows:
            print(f"[MLB] no season pitching stats for {pitcher_name}")
            return {}
        s = rows[0].get("stats", {})
        return {
            "era": _to_float(s.get("era")),
            "whip": _to_float(s.get("whip")),
            "k_per_9": _to_float(s.get("strikeoutsPer9Inn")),
            "innings": _to_float(s.get("inningsPitched")),
        }
    except Exception as e:
        print(f"[MLB] pitcher stats lookup failed for {pitcher_name}: {e}")
        return {}
```

- [ ] **Step 4: Run to verify pass**

Run: `source .venv/bin/activate && python -m pytest tests/test_pitcher_stats.py -v`
Expected: PASS (all 4 tests).

- [ ] **Step 5: Commit**

```bash
git add pipeline/mlb.py tests/test_pitcher_stats.py
git commit -m "fix: MLB pitcher stats via statsapi (replaces broken pybaseball BBRef scrape)"
```

---

## Task 4: Verify end-to-end + full regression

**Files:** none (verification + docs)

- [ ] **Step 1: Run full suite**

Run: `source .venv/bin/activate && python -m pytest tests/ -q`
Expected: PASS (all prior + new tests). If `tests/test_date_filter.py` or `test_integration.py` rely on the old `_parse_game` shape, update only the affected assertions to the coherent-market behavior.

- [ ] **Step 2: Live dry-run (uses ~2 Odds API credits)**

Run: `source .venv/bin/activate && python run_daily.py --dry-run 2>&1 | tail -40`
Expected: MLB payload now shows coherent odds (e.g. a realistic ML like −150/+130 and a real total ~8.5) and populated `home_pitcher_stats`/`away_pitcher_stats`. The Rays/Tigers-style suspended game should be absent from odds. Candidate count may now be > 0; record the result.

- [ ] **Step 3: Update active_task.md**

Add to the Session Log: `Plan 2 (Data Integrity) implemented — coherent odds + sanity filter + statsapi pitcher stats; dry-run now shows clean odds. Candidates: <N>.`

- [ ] **Step 4: Commit**

```bash
git add active_task.md
git commit -m "docs: Plan 2 data integrity verified via live dry-run"
```

---

## Self-Review

**Coverage:** odds coherence (Task 2) ✓, plausibility filter (Tasks 1+2) ✓, pitcher stats (Task 3) ✓, end-to-end verify (Task 4) ✓.

**Placeholder scan:** none — full code in every step.

**Type consistency:** `is_game_market_plausible(game: OddsGame) -> bool`, `_parse_bookmaker(...) -> Optional[dict]`, `_market_vig(int,int) -> float` defined in Task 2 and used in `get_odds`/`_parse_game`. `_to_float` defined and used in Task 3. `MAX_PLAUSIBLE_IMPLIED_PROB` defined Task 1, consumed Task 2.

**Note for executor:** Task 4 Step 2 spends Odds API credits — only run once. If candidate count is still 0 after clean odds, that's an agent-judgment/heuristic matter for Plan 5 (Projection Overhaul), not a data bug — record and move on.
