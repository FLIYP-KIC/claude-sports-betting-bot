# P0b-1 — Retire the Parked Sports and the LLM Pick Path Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Delete the five parked sports, their payload builders, and the LLM sport-agent pick path — so the restructure that follows has half as much to move, and so `run_daily.main()` describes only what actually runs.

**Architecture:** `ENABLED_SPORTS = {"mlb"}` already suppresses every parked sport at runtime, so all of this code is reachable but never executed. Removing it is behavior-preserving by construction: the 842-test suite is the proof, and a `--dry-run` plus one scheduled launchd cycle is the confirmation.

**Tech Stack:** Python 3.14, pytest. No new dependencies. Net effect is deletion.

**Spec:** [docs/superpowers/specs/2026-08-15-nfl-bot-design.md](../specs/2026-08-15-nfl-bot-design.md) §2.3, §3.2

**Baseline:** 842 tests passing. This plan ends at **825**; the drop is entirely
tests deleted alongside their subjects:

| After task | Count | Change |
|---|---|---|
| 1 — F1 | 842 | no tests deleted |
| 2 — Optic sports | 827 | −1 import-smoke, −14 `test_sport_keys.py` |
| 3 — sport agents | 827 | no tests deleted |
| 4 — Kaggle | 825 | −2 `test_kaggle_loader.py` |

---

## Why this before the restructure

P0a deleted eight zero-importer modules. What remains dead is *wired* — reachable from `run_daily.main()` but gated off by `ENABLED_SPORTS`. Moving that into a new package layout would mean carefully relocating code we are about to delete. Deleting first makes the restructure roughly half the size.

This plan is deliberately **not** the restructure. It creates no new directories and moves no files. It only removes.

---

## Prerequisites

Every command runs from the repo root with the venv active:

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/sports-bet-model-diagnosis-e9bc5a"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

**The virtualenv is not in the worktree** — it lives in the main checkout, at the path above.

Confirm the baseline before starting:

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `842 passed`.

### The safety property

Four absolute paths are invoked by launchd and must keep working after every task:

| Job | Invokes |
|---|---|
| `com.amilli.picks-morning`, `com.amilli.digest-noon` | `run_daily.py` |
| `com.amilli.close-capture` | `scripts/capture_closing.py` |
| `com.amilli.autograde-nightly` | `scripts/auto_grade.py` |
| `com.amilli.weekly-summary` | `scripts/weekly_summary.py` |

After **every** task:

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

A broken entrypoint takes production down silently. This repo has lost five days to exactly that.

---

## File Structure

| File | Action | Why |
|---|---|---|
| `pipeline/f1.py` | Delete | F1 dropped 2026-08-09 — no grading, no CLV, 26 permanently-pending bets |
| `pipeline/soccer.py`, `pipeline/tennis.py`, `pipeline/ufc.py` | Delete | Legacy API-Sports fallbacks; no live path |
| `pipeline/optic_odds.py` | Delete | Sole consumer was the ufc/tennis/soccer builders |
| `pipeline/kaggle_loader.py`, `tests/test_kaggle_loader.py` | Delete | Imported only by its own test |
| `agents/sport_agents.py` | Delete | LLM per-sport candidates; MLB uses the deterministic engine |
| `agents/prompts.py` | Modify | Drop `SPORT_CONTEXTS`; **keep `ORCHESTRATOR_SYSTEM`** — `agents/orchestrator.py:23` imports it and is live |
| `run_daily.py` | Modify | Remove five payload builders and their `main()` wiring |
| `config.py` | Modify | Trim `SPORT_KEYS`, `SPORT_ACTIVE_MONTHS`, `SPORT_ODDS_OVERRIDES` to live sports |
| `tests/test_runtime_guards.py` | Modify | Drop the assertion that the three legacy fetchers import |
| `pipeline/sport_keys.py`, `tests/test_sport_keys.py` | Delete | Entirely tennis-specific; docstring says "nothing imports this yet" and that is still true |
| `tracker/sheets_export.py` | Modify | Stop creating MMA/Tennis/Soccer tabs (existing tabs left intact) |
| `.env.example` | Modify | Drop `OPTIC_ODDS_API_KEY` |

**Explicitly NOT touched by this plan** — see §Open decisions:

- `tracker/supabase_db.py`, `supabase/`, the `--cloud` branch — `web/server.py:45` reads from Supabase, so deleting it breaks the web dashboard. Needs a decision first.
- `pipeline/nba.py`, `build_nba_payload` — NBA is parked but its season starts in October and it has a real fetcher. Retiring it is a separate call.

---

## Task 1: Delete the F1 path

F1 was dropped 2026-08-09 because `auto_grade.py` cannot grade it and the legacy path emits no odds snapshots — so its picks could never be graded or CLV-measured. It left 26 permanently-pending bets. `config.ENABLED_SPORTS` already excludes it, so `build_f1_payload()` never runs.

**Files:**
- Delete: `pipeline/f1.py`
- Modify: `run_daily.py` (remove `build_f1_payload` and its `main()` block)
- Modify: `config.py` (remove the `f1` entries)

> **Corrected 2026-08-17.** The original version of this task predicted F1 appeared
> only in `run_daily.py`, `config.py`, and `pipeline/f1.py`. That was wrong — a trial
> run measured **9 failures** across three test files. Steps 1a–1c below fix them, and
> the count table above is unchanged because those tests are *rewritten*, not deleted.

- [ ] **Step 1: Confirm the blast radius**

```bash
grep -rn "pipeline.f1\|build_f1_payload\|\"f1\"\|'f1'\|odds_band_for" --include="*.py" . | grep -v ".venv"
```

Expected hits, all of which the following steps handle:

| File | What |
|---|---|
| `pipeline/f1.py` | the fetcher |
| `run_daily.py` | `build_f1_payload` + the `main()` block |
| `config.py` | `SPORT_ACTIVE_MONTHS["f1"]`, `SPORT_ODDS_OVERRIDES["f1"]` |
| `tests/test_credit_guard.py:54` | monkeypatches `run_daily.build_f1_payload` in `_wire_common()` (5 tests depend on it) |
| `tests/test_orchestrator_filters.py` | 2 tests using F1 as the odds-override fixture |
| `tests/test_funnel_thresholds.py` | 2 tests asserting `odds_band_for("f1") == (-200, 1000)` |

- [ ] **Step 1a: Drop the `build_f1_payload` stub from `tests/test_credit_guard.py`**

In `_wire_common()` around line 54, delete the single line:

```python
    monkeypatch.setattr(run_daily, "build_f1_payload", lambda: {})
```

The function will not exist to patch. Nothing else in that file changes, and no test
count moves.

- [ ] **Step 1b: Decouple the odds-band tests from production config**

Five tests assert `odds_band_for` and `filter_odds_range` against whatever
`config.SPORT_ODDS_OVERRIDES` happens to contain in production. **That coupling is the
actual defect** — it makes a config edit break unrelated tests, which is precisely what
is happening now.

The per-sport override *mechanism* is not dead and must keep its coverage: NFL props
price well outside the default `(-200, 300)` band (anytime TD lands around +400), so
this machinery gets used again shortly.

In `tests/test_funnel_thresholds.py`, replace:

```python
def test_odds_band_for_f1_override():
    assert config.odds_band_for("f1") == (-200, 1000)


def test_odds_band_for_is_case_insensitive():
    assert config.odds_band_for("F1") == (-200, 1000)
```

with:

```python
def test_odds_band_for_override(monkeypatch):
    """A configured sport gets its own band, not the default.

    Monkeypatched rather than asserted against live config: these tests cover
    the override MECHANISM, and pinning them to whichever sports happen to be
    configured makes an unrelated config edit fail them. That is exactly what
    happened when F1 — their original fixture — was retired.
    """
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert config.odds_band_for("widesport") == (-200, 1000)


def test_odds_band_for_is_case_insensitive(monkeypatch):
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert config.odds_band_for("WIDESPORT") == (-200, 1000)
```

In `tests/test_orchestrator_filters.py`, replace:

```python
def test_f1_accepts_plus_800_via_override():
    assert len(filter_odds_range([make_pick(800, sport="f1")])) == 1


def test_f1_rejects_plus_1001():
    assert len(filter_odds_range([make_pick(1001, sport="f1")])) == 0
```

with:

```python
def test_override_sport_accepts_price_above_the_default_ceiling(monkeypatch):
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert len(filter_odds_range([make_pick(800, sport="widesport")])) == 1


def test_override_sport_still_rejects_above_its_own_ceiling(monkeypatch):
    """+1001 must be rejected BY THE OVERRIDE, not by the default.

    The original version of this test used +1001 against a sport whose
    override ceiling was 1000 — but +1001 also exceeds the default +300, so it
    passed without ever exercising the override. Pinning the band explicitly
    makes the assertion mean what its name claims.
    """
    monkeypatch.setattr(config, "SPORT_ODDS_OVERRIDES", {"widesport": (-200, 1000)})
    assert len(filter_odds_range([make_pick(1001, sport="widesport")])) == 0
```

`tests/test_orchestrator_filters.py` needs `import config` if it does not already have
it. Check before adding a duplicate.

- [ ] **Step 1c: Fix the mixed-list test**

`test_filters_mixed_list_per_sport` in the same file uses an F1 pick among others. Read
it, and swap the F1 entry for a `"widesport"` pick with the same monkeypatched override
so the test keeps asserting per-sport banding. Report exactly what you changed.

- [ ] **Step 2: Delete the fetcher**

```bash
git rm pipeline/f1.py
```

- [ ] **Step 3: Remove `build_f1_payload` from `run_daily.py`**

Delete the whole function:

```python
def build_f1_payload() -> dict:
    ...
```

through the line before the next top-level `def`.

- [ ] **Step 4: Remove the F1 block from `main()`**

Delete this block in `run_daily.main()`:

```python
    # F1 — active on race weekends only (FastF1 detects this automatically)
    if is_sport_enabled("f1"):
        try:
            f1 = build_f1_payload()
            if f1.get("event"):          # F1 payload keyed by event, not games
                data_by_sport["f1"] = f1
                report.sport("f1").note(f"race weekend: {f1.get('event')} (event payload, no games list)")
        except Exception as e:
            print(f"  [F1] skipped: {e}")
            report.sport("f1").note(f"skipped: {e}")
```

- [ ] **Step 5: Remove the F1 config entries**

In `config.py`, delete the `"f1"` line from `SPORT_ACTIVE_MONTHS`, and delete the `SPORT_ODDS_OVERRIDES` entry:

```python
SPORT_ODDS_OVERRIDES: dict[str, tuple[int, int]] = {
    "f1": (-200, 1000),                # podium props + longshot winners
}
```

Leave `SPORT_ODDS_OVERRIDES` as an empty dict — `odds_band_for()` reads it and other sports may need overrides later:

```python
# Per-sport odds band overrides — (min_american, max_american). Empty today;
# F1's entry went with the F1 path (2026-08-17).
SPORT_ODDS_OVERRIDES: dict[str, tuple[int, int]] = {}
```

- [ ] **Step 6: Drop `fastf1` from requirements**

In `requirements.txt`, delete:

```
fastf1>=3.8.3
```

- [ ] **Step 7: Verify**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

Expected: **842 passed**, entrypoints OK. If any test fails, it was asserting F1 behavior — report it rather than deleting it silently.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "chore: delete the F1 path

Dropped from ENABLED_SPORTS on 2026-08-09 because both feedback legs
were missing: auto_grade.py cannot grade F1, and the legacy path emits
no coherent odds context, so no pick snapshot and therefore no CLV. It
produced picks that could never be scored, graded, or learned from — 26
permanently-pending bets by the time it was cut.

fastf1 drops out of requirements with it."
```

---

## Task 2: Delete the Optic Odds sports (soccer, tennis, UFC)

These three ran through `OpticOddsClient` and are all absent from `ENABLED_SPORTS`. Two of them additionally required an `OPTIC_ODDS_API_KEY` that is not set, so they have been printing "skipped" for months.

**Files:**
- Delete: `pipeline/soccer.py`, `pipeline/tennis.py`, `pipeline/ufc.py`, `pipeline/optic_odds.py`
- Modify: `run_daily.py`, `config.py`, `tests/test_runtime_guards.py`

- [ ] **Step 1: Confirm the blast radius**

```bash
grep -rn "pipeline.soccer\|pipeline.tennis\|pipeline.ufc\|optic_odds\|OpticOdds\|OPTIC_ODDS" --include="*.py" . | grep -v ".venv"
```

Expected consumers: `run_daily.py` (the client construction, three payload builders, the `main()` block), `config.py` (`OPTIC_ODDS_API_KEY`), `tests/test_runtime_guards.py` (an import-smoke test), and the four modules themselves.

- [ ] **Step 2: Delete the modules**

```bash
git rm pipeline/soccer.py pipeline/tennis.py pipeline/ufc.py pipeline/optic_odds.py
```

- [ ] **Step 3: Remove the import-smoke test**

In `tests/test_runtime_guards.py`, delete this test — its three subjects no longer exist:

```python
def test_legacy_fallback_modules_import_without_api_sports_key():
    for module_name in ("pipeline.soccer", "pipeline.tennis", "pipeline.ufc"):
        assert importlib.import_module(module_name)
```

If `importlib` becomes unused in that file, remove the import too.

- [ ] **Step 4: Remove the three payload builders from `run_daily.py`**

Delete `build_soccer_payload()`, `build_ufc_payload()`, and `build_tennis_payload()` in full.

- [ ] **Step 5: Remove the Optic client and the `main()` wiring**

Delete the module-level client:

```python
optic_client = OpticOddsClient() if OPTIC_ODDS_API_KEY else None
```

its import, and this whole block from `main()`:

```python
    maybe_add_sport_data(data_by_sport, "soccer", build_soccer_payload, run_date, report)

    if optic_client:
        maybe_add_sport_data(data_by_sport, "ufc", build_ufc_payload, run_date, report)
        maybe_add_sport_data(data_by_sport, "tennis", build_tennis_payload, run_date, report)
    elif is_sport_enabled("ufc") or is_sport_enabled("tennis"):
        # Only surface the missing-key notice for sports we actually want to run.
        if is_sport_enabled("ufc"):
            report.sport("ufc").note("skipped: OPTIC_ODDS_API_KEY not set")
        if is_sport_enabled("tennis"):
            report.sport("tennis").note("skipped: OPTIC_ODDS_API_KEY not set")
```

- [ ] **Step 6: Trim the config**

In `config.py`:
- Remove `"soccer"`, `"tennis"`, and `"ufc"` from `SPORT_KEYS` and from `SPORT_ACTIVE_MONTHS`.
- Remove `OPTIC_ODDS_API_KEY`.

**Note:** `SPORT_KEY_TO_SPORT` and `sport_for_key()` derive from `SPORT_KEYS`, so they follow automatically. `ODDS_SPORT_ALLOCATION` contains only `mlb` and `nfl` — leave it.

- [ ] **Step 7: Delete `pipeline/sport_keys.py` entirely**

Not a trim — the whole module dies with tennis. Its purpose is resolving The Odds
API's per-tournament tennis keys at runtime, because a static key like
`tennis_atp_french_open` goes dead when that tournament ends.

**Accuracy note:** `get_active_tennis_keys`, `_tour_rank`, and `resolve_sport_keys`
are tennis-specific, but `get_active_sports()` is a *generic* `/v4/sports` index
fetcher. It goes anyway because it has no importer either — but the honest reason
is "unused", not "tennis-specific". If a later phase wants a free sports-index
read, it is 20 lines and `GET /v4/sports` costs 0 credits (measured).

Its docstring says *"nothing imports this yet"* and that is still true — verify:

```bash
grep -rn "sport_keys\|resolve_sport_keys\|get_active_tennis_keys" --include="*.py" . | grep -v ".venv"
```

Expected: `pipeline/sport_keys.py` itself, `tests/test_sport_keys.py`, and a
single **docstring mention** (not an import) in `tests/test_auto_grade.py:5`.

```bash
git rm pipeline/sport_keys.py tests/test_sport_keys.py
```

Then fix the stale docstring reference in `tests/test_auto_grade.py:5`, which
currently reads "(pipeline/sport_keys.py's tests)" — remove that parenthetical.

**Bonus:** this closes a latent bug flagged in the P0a review.
`config.SPORT_KEY_TO_SPORT` is built from the static single-key `SPORT_KEYS`,
but `resolve_sport_keys()` returns a **list** for tennis. Had it ever been
wired in, `sport_for_key("tennis_atp_us_open")` would have returned `""` → zero
allocation → a permanent silent `[]` with no warning.

- [ ] **Step 8: Trim the Google Sheets tabs**

`tracker/sheets_export.py:32` creates a tab per sport:

```python
SPORT_TABS = ["NBA", "MLB", "NFL", "MMA", "Tennis", "Soccer"]
```

and line 29 maps `ufc → ("MMA", "UFC")`, `tennis → ("Tennis", "ATP")`,
`soccer → ("Soccer", "MLS")`.

Remove the three deleted sports from both, leaving:

```python
SPORT_TABS = ["NBA", "MLB", "NFL"]
```

**Do not delete the existing tabs in the live Google Sheet** — `setup_sheet_tabs()`
only creates missing tabs and never removes them, so historical data stays put.
This just stops recreating them. Update the module docstring at line 4, which
lists the old tab set.

- [ ] **Step 9: Remove the API key from the env template and docs**

In `.env.example`, delete line 8:

```
OPTIC_ODDS_API_KEY=your_key_here
```

`CLAUDE.md` and `AGENTS.md` are handled in Task 5.

- [ ] **Step 9a: Clear the stale string from `tests/test_run_report.py`**

Lines 176, 180, and 185 use the literal `"OPTIC_ODDS_API_KEY not set"` as sample
note text for digest-formatting assertions. It is arbitrary test data, not an
import, so nothing breaks — but it leaves a reference to a key that no longer
exists. Replace those three occurrences with a neutral string such as
`"skipped: off-season"`, which is a note the pipeline actually emits.

- [ ] **Step 10: Verify**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

Expected: **827 passed** — 842 minus 1 (the `test_runtime_guards.py`
import-smoke test) minus 14 (`tests/test_sport_keys.py`).

If `tests/test_integration.py` or any sheets test fails, it was asserting a
deleted sport. Report which before changing it.

- [ ] **Step 10: Commit**

```bash
git add -A
git commit -m "chore: delete the Optic Odds sports (soccer, tennis, UFC)

None is in ENABLED_SPORTS, and UFC and tennis additionally required an
OPTIC_ODDS_API_KEY that was never set — they have been printing
'skipped' for months. The Optic client goes with its only consumers.

pipeline/sport_keys.py goes too: it existed solely to resolve The Odds
API's per-tournament tennis keys at runtime, and nothing ever imported
it. That also closes a latent bug — it returns a LIST for tennis, while
config.SPORT_KEY_TO_SPORT is built from the single-key SPORT_KEYS, so
wiring it in would have produced zero allocation and a permanent silent
[] with no warning.

Sheets stops creating MMA/Tennis/Soccer tabs. Existing tabs are left
alone; setup_sheet_tabs only ever creates, so history stays put.

These return, if they return, through the same Anchor + Alpha + Gate
path MLB uses, with the grading and snapshot legs that F1 lacked."
```

---

## Task 3: Delete the LLM sport-agent pick path

`agents/sport_agents.py` asks a Haiku model for candidate picks per sport. MLB does not use it — `build_mlb_candidates()` is a deterministic anchor→alpha→blend→gate pipeline, and D3 of the rebuild plan put no LLM in the probability path. With every other sport now deleted, `run_all_sport_agents()` is called with an empty dict on every run.

**Files:**
- Delete: `agents/sport_agents.py`
- Modify: `agents/prompts.py` (drop `SPORT_CONTEXTS`, keep `ORCHESTRATOR_SYSTEM`)
- Modify: `run_daily.py`

- [ ] **Step 1: Confirm what still needs `prompts.py`**

```bash
grep -rn "from agents.prompts import\|prompts\." --include="*.py" . | grep -v ".venv"
grep -rn "SPORT_CONTEXTS" --include="*.py" . | grep -v ".venv"
```

Expected: `agents/orchestrator.py:23` imports `ORCHESTRATOR_SYSTEM` and **must keep working** — the orchestrator is live. `SPORT_CONTEXTS` should appear only in `agents/prompts.py` and `agents/sport_agents.py`.

**If `SPORT_CONTEXTS` has another consumer, stop and report it.**

- [ ] **Step 2: Delete the sport agents**

```bash
git rm agents/sport_agents.py
```

- [ ] **Step 3: Remove `SPORT_CONTEXTS` from `agents/prompts.py`**

Delete the `SPORT_CONTEXTS` dict entirely. Leave `ORCHESTRATOR_SYSTEM` and anything else the orchestrator imports untouched.

- [ ] **Step 4: Remove the call from `run_daily.py`**

Delete the import:

```python
from agents.sport_agents import run_all_sport_agents
```

Then find this in `main()`:

```python
    candidates = run_all_sport_agents(data_by_sport)
    if is_sport_enabled("mlb"):
        candidates["mlb"] = mlb_candidates
```

and replace it with:

```python
    # Every sport prices deterministically now (anchor -> alpha -> blend ->
    # gate). The LLM sport-agent path was deleted 2026-08-17; no LLM has been
    # in the probability path since rebuild decision D3.
    candidates: dict[str, list[dict]] = {}
    if is_sport_enabled("mlb"):
        candidates["mlb"] = mlb_candidates
```

- [ ] **Step 5: Handle `data_by_sport`**

With every non-MLB payload builder gone, `data_by_sport` is populated only by `build_nba_payload` (NBA is parked but retained — see §Open decisions). Read `main()` and confirm `data_by_sport` is still referenced coherently, in particular this guard:

```python
    if not data_by_sport and not mlb_candidates:
```

Leave the variable in place. Do **not** delete the NBA builder in this task.

- [ ] **Step 6: Verify**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

Expected: **827 passed**, unchanged. No test file imports `agents.sport_agents`
— verified by `grep -rln "sport_agents" tests/`, whose only hit is a *comment*
in `tests/test_credit_guard.py`. If a test does fail, name it before changing it.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "chore: delete the LLM sport-agent pick path

sport_agents.py asked a Haiku model for candidate picks per sport. MLB
never used it — build_mlb_candidates() is deterministic anchor -> alpha
-> blend -> gate, and rebuild decision D3 put no LLM in the probability
path. With the other sports gone, run_all_sport_agents() was being
called with an empty dict on every run.

prompts.py keeps ORCHESTRATOR_SYSTEM, which agents/orchestrator.py still
imports and which is live."
```

---

## Task 4: Delete the Kaggle loader

**Files:**
- Delete: `pipeline/kaggle_loader.py`, `tests/test_kaggle_loader.py`
- Modify: `requirements.txt`

- [ ] **Step 1: Confirm the only importer is its own test**

```bash
grep -rn "kaggle" --include="*.py" --include="*.txt" . | grep -v ".venv"
```

Expected: `pipeline/kaggle_loader.py`, `tests/test_kaggle_loader.py`, and the `kaggle>=1.6.0` line in `requirements.txt`.

- [ ] **Step 2: Delete**

```bash
git rm pipeline/kaggle_loader.py tests/test_kaggle_loader.py
```

- [ ] **Step 3: Drop the dependency**

Remove `kaggle>=1.6.0` from `requirements.txt`.

- [ ] **Step 4: Verify**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

Expected: **825 passed** (827 minus the 2 cases in `test_kaggle_loader.py`).

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "chore: delete the unused Kaggle loader

Imported only by its own test; no pipeline path reaches it. The kaggle
dependency drops out with it."
```

---

## Task 5: Update the docs to match

**Files:**
- Modify: `CLAUDE.md`, `AGENTS.md`

Both files describe the pipeline module by module. After four tasks of deletions they describe a repo that no longer exists — and `CLAUDE.md` is re-read every session, so stale content actively misleads the next agent. P0a already had to fix exactly this failure.

- [ ] **Step 1: Find every stale reference**

```bash
grep -n "optic_odds\|Optic Odds\|f1\.py\|F1 \|soccer\|tennis\|ufc\|UFC\|MMA\|sport_agents\|kaggle\|Kaggle\|OPTIC_ODDS" CLAUDE.md AGENTS.md
```

- [ ] **Step 2: Rewrite the affected sections in both files**

Specifically:
- The `pipeline/` module list — remove `optic_odds.py` and the four sport fetchers.
- The `agents/` list — remove `sport_agents.py`; the two-tier description is now one tier.
- The API-keys table — remove `OPTIC_ODDS_API_KEY`.
- The folder reference block — correct the descriptions.
- The `sheets_export.py` line claiming 8 tabs including MMA/Tennis/Soccer — verify against `tracker/sheets_export.py` and correct it if the tabs changed; if the code still creates them, say so and flag it as a follow-up rather than editing code in a docs task.

Keep both files consistent with each other — they are near-duplicates.

- [ ] **Step 3: Verify no stale references remain**

```bash
grep -n "optic_odds\|sport_agents\|kaggle\|OPTIC_ODDS" CLAUDE.md AGENTS.md
```

Expected: no output, except any deliberate "this was deleted" note.

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md AGENTS.md
git commit -m "docs: describe the pipeline that exists

Four tasks of deletions left CLAUDE.md and AGENTS.md describing modules
that are gone. CLAUDE.md is re-read every session, so stale content
actively misleads — P0a already had to fix an instruction telling the
next agent to recreate a file that had just been deleted as dead."
```

---

## Task 6: End-to-end verification

- [ ] **Step 1: Full suite**

```bash
python -m pytest tests/ -q 2>&1 | tail -3
```

Record the final count.

- [ ] **Step 2: Every entrypoint imports**

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary, monitor.line_monitor, web.server, dashboard.app; print('all entrypoints OK')"
```

- [ ] **Step 3: Dry-run**

```bash
python run_daily.py --dry-run 2>&1 | tail -25
```

Expected: exit 0, no traceback, a `[calibration] mlb: platt ...` line, and a digest.

> ⚠️ **This may spend 2 credits.** `--dry-run` suppresses Telegram sends and DB writes but does **not** skip `get_odds()`. If MLB's daily allowance is already spent the guard returns `[]` and the digest says `odds fetch skipped: mlb picks budget spent (...)` — that is a **pass**, not a failure.

- [ ] **Step 4: Confirm no dangling references anywhere**

```bash
grep -rn "optic_odds\|sport_agents\|kaggle_loader\|pipeline.f1\|pipeline.soccer\|pipeline.tennis\|pipeline.ufc" \
  --include="*.py" --include="*.sh" --include="*.plist" --include="*.json" . | grep -v ".venv"
```

Expected: no output.

- [ ] **Step 5: Update MASTER_NOTES.md**

Set P0b-1 to `complete` in the Phase status table, and add a Decisions entry recording what was retired and why, with the final test count.

- [ ] **Step 6: Commit, push, open the PR**

```bash
git add MASTER_NOTES.md
git commit -m "docs: record P0b-1 completion"
git push -u origin claude/p0b-restructure
gh pr create --title "P0b-1: retire the parked sports and the LLM pick path" --body "$(cat <<'BODY'
## Summary

Deletes the five parked sports, their payload builders, and the LLM sport-agent
pick path. Every one was reachable from `run_daily.main()` but suppressed at
runtime by `ENABLED_SPORTS = {"mlb"}`, so this is behavior-preserving by
construction.

Done before the `src/` restructure so there is roughly half as much to move.

**Deleted**
- F1 — no grading, no CLV, 26 permanently-pending bets when it was cut
- Soccer / tennis / UFC and the Optic Odds client — none enabled, two needed an
  API key that was never set
- `agents/sport_agents.py` — the LLM per-sport candidate path. MLB prices
  deterministically; no LLM has been in the probability path since D3.
- `pipeline/kaggle_loader.py` — imported only by its own test
- Dependencies: `fastf1`, `kaggle`

**Kept deliberately**
- `agents/prompts.py` — `ORCHESTRATOR_SYSTEM` is still imported by the live
  orchestrator; only `SPORT_CONTEXTS` was removed
- NBA, and the Supabase/`--cloud` path — both need a decision, not a deletion.
  See the plan's Open decisions section.

## Test plan

- [ ] Full suite green
- [ ] All seven entrypoints import
- [ ] `run_daily.py --dry-run` exits 0 with a coherent digest
- [ ] No dangling references in `.py`, `.sh`, `.plist`, or `.json`
- [ ] **Post-merge:** pull into the production checkout and verify the next
      07:00 `picks-morning` run

🤖 Generated with [Claude Code](https://claude.com/claude-code)
BODY
)"
```

---

## Open decisions — do NOT act on these without a ruling

### 1. Supabase and the `--cloud` path

`tracker/supabase_db.py` is imported by `run_daily.py`, `monitor/line_monitor.py`, **and `web/server.py:45`**, which serves a `/api/data` endpoint reading live data from Supabase.

Nothing schedules `--cloud` since Trigger.dev was retired, so the *writer* is dead. But the web dashboard is a *reader*, and deleting the module breaks it.

The question is whether `web/` is still wanted. If it is, Supabase stays and the `--cloud` write path can still go. If it is not, `web/`, `scripts/start_web.sh`, `fastapi`, `uvicorn`, and Supabase all go together.

### 2. NBA

`pipeline/nba.py` and `build_nba_payload` are retained. NBA is out of `ENABLED_SPORTS`, but unlike the sports deleted here it has a real fetcher, its season starts in October, and it holds a share in `SPORT_ACTIVE_MONTHS`. Retiring it is a different decision from retiring a path that never worked.

Note that `analysis/nba_alpha.py` was already deleted in P0a as unwired, so NBA has no model — only a fetcher.

---

## What comes next

**P0b-2 — the `src/` restructure.** With this plan complete the move is roughly half the size. Target layout is in spec §3.1. That plan is written after this one lands, so it can be written against the actual post-deletion module list rather than a predicted one.

**P1 — the NFL data spine.** nflverse ingest, the point-in-time feature store, feature tiering, and — the item with a deadline attached — **beginning Tier B snapshot capture**, since every uncaptured week is backtest history permanently lost (spec §6.4.1).
