# MLB Cadence Retiming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the second daily `run_daily.py` pass from 09:00 to 11:00 local (14:00 ET) so it runs after MLB probable starters are confirmed, and lock the launchd schedule behind invariant tests.

**Architecture:** Three separable changes. A new `tests/test_launchd_plists.py` parses the committed plists with stdlib `plistlib` and asserts four invariants this repo has been burned by. One plist edits `Hour` 9 → 11 and rewrites its header. Two docs files record the change. No Python source is modified, so no runtime behavior changes beyond *when* launchd fires an unchanged entrypoint.

**Tech Stack:** Python 3, pytest, stdlib `plistlib`. No new dependencies — the venv is shared with a parallel session and **must not** be modified.

**Spec:** [docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md](../specs/2026-08-20-mlb-cadence-retiming-design.md)

---

## Environment

The venv is **not** in this worktree. Every command below uses it by absolute path:

```bash
VENV="/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/python"
```

**Baseline: 921 tests collected.** Expected after this plan: **941** (Task 1 adds 19 cases, Task 2 adds 1).

**Hard constraints:**
- Do NOT touch `pipeline/nfl/` — a parallel session owns `pipeline/nfl/snapshot.py`
- Do NOT `pip install` anything
- Do NOT call `get_odds()` or spend Odds API credits
- Commit the plist; do **NOT** install it. `launchctl` is the user's to run.

**Run after EVERY task** — a broken entrypoint takes production down silently:

```bash
"$VENV" -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('ENTRYPOINTS OK')"
```

---

## File Structure

| File | Status | Responsibility |
|---|---|---|
| `tests/test_launchd_plists.py` | Create | All launchd schedule invariants. Nothing else in the suite reads these files. |
| `scripts/launchd/com.amilli.digest-noon.plist` | Modify | `Hour` 9 → 11, header comment rewritten |
| `CLAUDE.md` | Modify | Scheduling table: the `digest-noon` row and the job count |
| `MASTER_NOTES.md` | Modify | Phase status row; new Decisions entry |
| `docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md` | Modify | Correct one line of test-count arithmetic |

---

## Task 1: Plist invariant guard tests

These lock invariants that **already hold**. That makes them guard tests, not RED-GREEN tests — so Step 3 mutation-tests each one to prove it can actually fail. This repo's house standard (see commit `e29d704`: "Both mutation-tested: disabling either turns the suite red").

**Files:**
- Create: `tests/test_launchd_plists.py`

- [ ] **Step 1: Write the test module**

Create `tests/test_launchd_plists.py`:

```python
# tests/test_launchd_plists.py
"""Invariants over the committed launchd job definitions.

These are guard tests, not behavior tests: every assertion corresponds to a way
this repo has actually taken production down, or plausibly could. launchd reads
these plists verbatim and a bad one fails SILENTLY — the job dies before it can
log anything. Nothing else in the suite looks at these files.
"""
from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
PLIST_DIR = REPO_ROOT / "scripts" / "launchd"

# The plists hardcode absolute paths into the production checkout, which do not
# exist in a worktree or on another machine. Splitting on the checkout directory
# name and re-rooting at REPO_ROOT keeps these tests portable while still
# catching a renamed or deleted entrypoint.
CHECKOUT_DIR_NAME = "Claude Sports Betting Bot/"

REQUIRED_KEYS = (
    "Label",
    "ProgramArguments",
    "StartCalendarInterval",
    "StandardOutPath",
    "StandardErrorPath",
)


def _plist_paths() -> list[Path]:
    paths = sorted(PLIST_DIR.glob("*.plist"))
    assert paths, f"no plists found under {PLIST_DIR}"
    return paths


def _load(path: Path) -> dict:
    with path.open("rb") as fh:
        return plistlib.load(fh)


def _repo_relative(hardcoded: str) -> str:
    """Path after the checkout directory name, e.g. 'scripts/auto_grade.py'.

    Returns "" when the marker is absent, which fails the caller's assertion
    loudly rather than silently resolving to REPO_ROOT.
    """
    _, _, tail = hardcoded.partition(CHECKOUT_DIR_NAME)
    return tail


@pytest.mark.parametrize("path", _plist_paths(), ids=lambda p: p.name)
def test_every_plist_parses_with_required_keys(path: Path) -> None:
    data = _load(path)
    missing = [key for key in REQUIRED_KEYS if key not in data]
    assert not missing, f"{path.name} is missing {missing}"
    assert data["Label"] == path.stem, (
        f"{path.name} declares Label={data['Label']!r}. launchd identifies a job "
        f"by Label, so a mismatch with the filename makes install and uninstall "
        f"target different jobs."
    )


@pytest.mark.parametrize("path", _plist_paths(), ids=lambda p: p.name)
def test_log_paths_are_outside_documents(path: Path) -> None:
    """~/Documents is TCC-protected.

    launchd's xpcproxy opens StandardOutPath/StandardErrorPath BEFORE exec'ing
    the program, so a protected path makes posix_spawn fail with EPERM and the
    job dies in ~20ms having produced no output anywhere. That silently killed
    every scheduled run between 2026-07-17 and 2026-07-22.
    """
    data = _load(path)
    for key in ("StandardOutPath", "StandardErrorPath"):
        assert "/Documents/" not in data[key], (
            f"{path.name} writes {key} under ~/Documents, which TCC blocks — the "
            f"job will die before producing output. Use ~/Library/Logs/amilli."
        )


@pytest.mark.parametrize("path", _plist_paths(), ids=lambda p: p.name)
def test_program_arguments_reference_existing_entrypoints(path: Path) -> None:
    data = _load(path)
    args = data["ProgramArguments"]
    assert len(args) >= 2, f"{path.name} needs an interpreter and a script"
    assert args[0].endswith(".venv/bin/python"), (
        f"{path.name} runs {args[0]!r}; it must be the project venv, since "
        f"launchd inherits no shell and no activated environment."
    )
    relative = _repo_relative(args[1])
    assert relative, (
        f"{path.name} script path {args[1]!r} does not contain "
        f"{CHECKOUT_DIR_NAME!r} — cannot verify it against this checkout."
    )
    assert (REPO_ROOT / relative).is_file(), (
        f"{path.name} invokes {relative}, which does not exist. A renamed or "
        f"deleted entrypoint takes production down silently."
    )


def test_run_daily_passes_have_distinct_hours() -> None:
    """Two passes on the same hour would race for one day's credit allowance."""
    hours: dict[int, str] = {}
    for path in _plist_paths():
        data = _load(path)
        if _repo_relative(data["ProgramArguments"][1]) != "run_daily.py":
            continue
        hour = data["StartCalendarInterval"]["Hour"]
        assert hour not in hours, (
            f"{path.name} and {hours[hour]} both run run_daily.py at "
            f"{hour:02d}:00 — they race for the same daily credit allowance."
        )
        hours[hour] = path.name
    assert len(hours) >= 2, "expected at least two scheduled run_daily.py passes"
```

- [ ] **Step 2: Run the new tests**

```bash
"$VENV" -m pytest tests/test_launchd_plists.py -v
```

Expected: **19 passed** (three parametrized tests × 6 plists, plus the distinct-hours test).

- [ ] **Step 3: Mutation-test each invariant**

Each check must be able to fail. Verify by hand, reverting after each:

```bash
# 3a. TCC log-path guard
sed -i '' 's#/Users/foleyfamily/Library/Logs/amilli/nfl-capture.out.log#/Users/foleyfamily/Documents/nfl-capture.out.log#' scripts/launchd/com.amilli.nfl-capture.plist
"$VENV" -m pytest tests/test_launchd_plists.py -k log_paths -q
git checkout scripts/launchd/com.amilli.nfl-capture.plist
```
Expected: **1 failed** naming `com.amilli.nfl-capture.plist`, then a clean revert.

```bash
# 3b. Entrypoint-exists guard
sed -i '' 's#/run_daily.py#/run_daily_MISSING.py#' scripts/launchd/com.amilli.digest-noon.plist
"$VENV" -m pytest tests/test_launchd_plists.py -k program_arguments -q
git checkout scripts/launchd/com.amilli.digest-noon.plist
```
Expected: **1 failed** reporting `run_daily_MISSING.py` does not exist.

```bash
# 3c. Hour-collision guard
sed -i '' 's#<integer>9</integer>#<integer>7</integer>#' scripts/launchd/com.amilli.digest-noon.plist
"$VENV" -m pytest tests/test_launchd_plists.py -k distinct_hours -q
git checkout scripts/launchd/com.amilli.digest-noon.plist
```
Expected: **1 failed** reporting both plists at `07:00`.

```bash
# 3d. Required-keys / Label guard
sed -i '' 's#<string>com.amilli.close-capture</string>#<string>com.amilli.WRONG</string>#' scripts/launchd/com.amilli.close-capture.plist
"$VENV" -m pytest tests/test_launchd_plists.py -k parses -q
git checkout scripts/launchd/com.amilli.close-capture.plist
```
Expected: **1 failed** on the Label/filename mismatch.

- [ ] **Step 4: Confirm the tree is clean and the suite is green**

```bash
git status --short scripts/launchd/
"$VENV" -m pytest tests/ -q 2>&1 | tail -3
```

Expected: `git status` prints **nothing** (all four mutations reverted), and the suite reports **940 passed**.

- [ ] **Step 5: Verify entrypoints**

```bash
"$VENV" -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('ENTRYPOINTS OK')"
```

Expected: `ENTRYPOINTS OK`

- [ ] **Step 6: Correct the spec's test-count arithmetic**

In `docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md`, replace:

```
figure carried in older notes, which predates P1a-3 and P1b). Expected after:
921 + 5.
```

with:

```
figure carried in older notes, which predates P1a-3 and P1b). Expected after:
941 — the five invariants are parametrized across six plists, yielding 20 test
cases rather than 5.
```

- [ ] **Step 7: Commit**

```bash
git add tests/test_launchd_plists.py docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md
git commit -F - <<'EOF'
test: lock the launchd schedule invariants

Nothing in the suite read scripts/launchd/ before this. Every assertion here
is a way this repo has taken production down, or plausibly could: a log path
under ~/Documents (the TCC outage that silently killed every scheduled run
from 2026-07-17 to 07-22), an entrypoint that no longer exists, a Label that
disagrees with its filename so install and uninstall target different jobs,
and two run_daily.py passes on the same hour racing for one credit allowance.

The plists hardcode absolute paths into the production checkout, which do not
exist in a worktree. The tests split on the checkout directory name and
re-root at REPO_ROOT, so they stay portable while still failing if an
entrypoint is renamed or deleted.

All four mutation-tested: breaking each invariant turns the suite red.
EOF
```

---

## Task 2: Retime the second pass to 11:00 local

This one is genuine RED-GREEN: the test fails against the committed `Hour` of 9.

**Files:**
- Modify: `tests/test_launchd_plists.py` (append one test)
- Modify: `scripts/launchd/com.amilli.digest-noon.plist`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_launchd_plists.py`:

```python
# tests/test_launchd_plists.py (fragment — append, leave the existing tests alone)
def test_digest_noon_runs_at_eleven_local() -> None:
    """14:00 ET during EDT, on a Mac whose clock is fixed MST (UTC-7).

    The second daily pass exists because analysis/mlb_alpha.py abstains without
    confirmed starters, and MLB confirms probables through the morning. 09:00
    local (12:00 ET) was still logging abstentions on missing starter data, so
    the pass was retimed rather than removed. See
    docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md.
    """
    data = _load(PLIST_DIR / "com.amilli.digest-noon.plist")
    schedule = data["StartCalendarInterval"]
    assert schedule["Hour"] == 11
    assert schedule["Minute"] == 0
```

- [ ] **Step 2: Run it to confirm it fails**

```bash
"$VENV" -m pytest tests/test_launchd_plists.py::test_digest_noon_runs_at_eleven_local -v
```

Expected: **FAIL** — `assert 9 == 11`

- [ ] **Step 3: Change the hour**

In `scripts/launchd/com.amilli.digest-noon.plist`, inside `StartCalendarInterval`, replace:

```xml
		<key>Hour</key>
		<integer>9</integer>
```

with:

```xml
		<key>Hour</key>
		<integer>11</integer>
```

Leave `Minute`, `Label`, `ProgramArguments`, `WorkingDirectory`, both log paths, and `RunAtLoad` untouched.

- [ ] **Step 4: Run it to confirm it passes**

```bash
"$VENV" -m pytest tests/test_launchd_plists.py -v
```

Expected: **20 passed**

- [ ] **Step 5: Rewrite the header comment**

The file now contradicts itself — the comment still states a 12:00 ET target. In `scripts/launchd/com.amilli.digest-noon.plist`, replace the block from `com.amilli.digest-noon (T3.1)` through the line ending `────` immediately above `── Why the logs live in`, with:

```
  com.amilli.digest-noon (T3.1)

  Second daily pass. Same entry point as picks-morning (run_daily.py handles
  every in-season sport internally). Two reasons it exists:

  (a) STARTER CONFIRMATION — the reason it is timed the way it is.
      analysis/mlb_alpha.py honors the abstention contract: missing starter
      data returns None, analysis/blend.py reads None as w=0, and a pure
      market anchor cannot diverge from the books. A game with no confirmed
      starter therefore yields NO pick, not a weak one. MLB confirms probable
      starters through the morning, which is why this pass finds picks the
      07:00 run cannot — across 12 logged runs it produced 9 net-new picks,
      and the save-time idempotency guard makes those additions, not
      double-counts. Retimed 09:00 -> 11:00 local on 2026-08-20 because the
      09:00 run was STILL logging abstentions on missing starter data. See
      docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md.

  (b) HEARTBEAT — guarantees a digest is emitted at least twice a day
      regardless of picks found, since a missing digest is itself the
      incident signal (T3.5 — "digest doubles as heartbeat").

  Running later costs eligibility: pipeline/odds.py::_game_is_valid drops any
  game already underway, so at 14:00 ET the 13:05 ET day-game cohort falls
  out. Deliberate — day games have the least starter-confirmation time, so
  they are the games we know least about.

  ── ET-vs-local caveat (see com.amilli.picks-morning.plist for full
  derivation) ───────────────────────────────────────────────────────────
  TARGET: 2:00 PM US Eastern Time (retimed 2026-08-20; was 12:00 PM ET).
  Mapping chosen (2026-07-12), Mac clock assumed FIXED MST (UTC-7, no DST):
    EDT months (~mid-Mar .. early-Nov, i.e. NOW):  offset 3h -> 14:00 ET = 11:00 local  [ACTIVE BELOW]
    EST months (~early-Nov .. mid-Mar):            offset 2h -> 14:00 ET = 12:00 local  [set Hour to 12 around the Nov DST switch]
  If the Mac's clock actually observes DST (America/Denver, not fixed
  MST), the true offset is a constant 2h year-round -> Hour should be 12
  always. Verify with `date` and adjust, then re-run install_launchd.sh.
  ────────────────────────────────────────────────────────────────────────
```

**Do not touch the `── Why the logs live in ~/Library/Logs/amilli ──` block that follows.** It documents a real five-day outage.

- [ ] **Step 6: Re-run and verify entrypoints**

```bash
"$VENV" -m pytest tests/test_launchd_plists.py -q && "$VENV" -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('ENTRYPOINTS OK')"
```

Expected: **20 passed**, then `ENTRYPOINTS OK`. (The comment edit must not have broken XML parsing — Step 1's parse test covers that.)

- [ ] **Step 7: Commit**

```bash
git add tests/test_launchd_plists.py scripts/launchd/com.amilli.digest-noon.plist
git commit -F - <<'EOF'
feat: retime the second daily pass to 11:00 local (14:00 ET)

mlb_alpha abstains without confirmed starter data, blend reads that as w=0,
and a pure market anchor cannot diverge from the books — so a game with no
confirmed starter produces no pick at all. MLB confirms probables through the
morning, which is why the second pass finds picks the 07:00 run cannot: 9
net-new picks across 12 logged runs.

At 09:00 local the run was still logging abstentions on missing starter data
for four games, so the pass was mistimed rather than redundant. 11:00 local is
14:00 ET during EDT; the header carries the EST mapping for the Nov switch.

Costs the 13:05 ET day-game cohort, which _game_is_valid drops as already
underway. Deliberate: those games have the least confirmation time.

Label deliberately unchanged. A launchd Label is the job's identity, and a
rename that is only half-applied leaves two jobs running, each spending
credits. Committed, NOT installed.
EOF
```

---

## Task 3: Update the CLAUDE.md scheduling table

**Files:**
- Modify: `CLAUDE.md`, §"8. Scheduling — LOCAL ONLY (launchd)"

- [ ] **Step 1: Correct the job count sentence**

Replace:

```
Production runs entirely from this checkout on the Mac via five launchd jobs
(`scripts/launchd/*.plist`, installed by `scripts/install_launchd.sh`). Times
are the Mac's LOCAL clock — launchd has no timezone field:
```

with:

```
Production runs entirely from this checkout on the Mac via launchd
(`scripts/launchd/*.plist`, installed by `scripts/install_launchd.sh`). Six
plists are committed; five are installed — `nfl-capture` is committed but not
yet loaded (P1a). Times are the Mac's LOCAL clock — launchd has no timezone
field, so the ET targets are hand-converted in each plist's header:
```

- [ ] **Step 2: Correct the table**

Replace the `digest-noon` row:

```
| `com.amilli.digest-noon` | 09:00 daily | `run_daily.py` — second pass, idempotency-guarded |
```

with the retimed row plus the committed-not-installed job:

```
| `com.amilli.digest-noon` | 11:00 daily | `run_daily.py` — second pass, timed for confirmed MLB starters |
| `com.amilli.nfl-capture` | 08:00 daily | `nfl_capture.py` — Tier B snapshots (committed, **not installed**) |
```

- [ ] **Step 3: Verify the table matches the plists**

```bash
"$VENV" -c "
import plistlib, pathlib
for p in sorted(pathlib.Path('scripts/launchd').glob('*.plist')):
    d = plistlib.load(open(p,'rb')); s = d['StartCalendarInterval']
    print(f\"{d['Label']:32} {s.get('Hour'):02d}:{s.get('Minute'):02d}\")
"
```

Expected: `digest-noon` prints `11:00`, and every label/time pair matches a row in the CLAUDE.md table.

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md
git commit -F - <<'EOF'
docs: the scheduling table said five jobs and the wrong hour

digest-noon moved to 11:00 local, and its description named the idempotency
guard rather than the reason the pass exists. The section also claimed five
launchd jobs while six plists are committed — nfl-capture landed with P1a and
has never been installed, so the count and the install state are now stated
separately instead of conflated.
EOF
```

---

## Task 4: Close the phase and record the decision

**Files:**
- Modify: `MASTER_NOTES.md` — §"Phase status" table and §"Decisions"

- [ ] **Step 1: Close the phase status row**

Replace:

```
| P1 (rest) | MLB cadence trim — carried over from P0a, still owed | not written | not started |
```

with:

```
| P1 (rest) | MLB cadence **retiming** (not a trim — see Decisions) — second pass 09:00 → 11:00 local, launchd invariant tests | [spec](docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md) · [plan](docs/superpowers/plans/2026-08-20-mlb-cadence-retiming.md) | **complete** 2026-08-20 (921 → 941 tests); plist committed, **not installed** |
```

- [ ] **Step 2: Add the Decisions entry**

Insert immediately below the `## Decisions` heading, above the existing `### 2026-08-20 — P1b:` entry (this section is newest-first):

```markdown
### 2026-08-20 — the MLB cadence item was a RETIMING, not a trim

P0a deferred this as "reducing MLB's cadence (the digest-noon re-fetch)",
pending a measured per-call cost. With the measurement in hand, both halves of
the premise turned out to be false, and the change went the other way.

**Cost.** One `get_odds()` call is 2 credits, and the second MLB bot has moved
off this key. Today's log: `spent 1/18 today | 494 credits left` — two calls
against an allowance of eighteen. The second pass is ~12% of the monthly
budget, not a scarcity problem. `orchestrate_daily_picks` is deterministic
unless `ORCHESTRATOR_LLM=1`, so its marginal LLM cost is the Haiku veto sweep
and the explainer only.

**Redundancy.** Across 12 logged `digest-noon` runs reaching the save step, 6
produced net-new picks — 9 in total. `save_picks` already dedupes on
(sport, event, selection, game_date), so those are additions, not
double-counts.

**Mechanism.** `mlb_alpha` abstains on missing starter data, `blend` reads
`None` as `w=0`, and a pure market anchor cannot diverge from the books. No
confirmed starter means no pick, not a weak pick. MLB confirms probables
through the morning — so the second pass finds picks *because* it runs later.
The 09:00 run was still abstaining on four games for missing starter data.

**Decision.** Retime 09:00 → 11:00 local (14:00 ET) rather than delete. Keep
the `digest-noon` Label: a launchd Label is the job's identity, and a
half-applied rename leaves two jobs running, each spending credits. Accept
losing the 13:05 ET day-game cohort, which `_game_is_valid` drops as already
underway — those games have the least starter-confirmation time.

**Also added:** `tests/test_launchd_plists.py`, the first tests to read
`scripts/launchd/` at all. Guards the TCC log-path outage, dead entrypoints,
Label/filename mismatch, and hour collisions between the two `run_daily.py`
passes.

**Not installed.** The plist is committed only. Loading it is the user's:

```bash
launchctl bootout gui/$(id -u)/com.amilli.digest-noon
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amilli.digest-noon.plist
```
```

- [ ] **Step 3: Full suite and entrypoint check**

```bash
"$VENV" -m pytest tests/ -q 2>&1 | tail -3 && "$VENV" -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('ENTRYPOINTS OK')"
```

Expected: **941 passed**, then `ENTRYPOINTS OK`.

- [ ] **Step 4: Commit**

```bash
git add MASTER_NOTES.md
git commit -F - <<'EOF'
docs: close P1 (rest) and record why the trim became a retiming

The phase table carried this as "MLB cadence trim" from P0a. The measurement
P0a was waiting for inverted the conclusion: the second pass is ~12% of budget
and produced 9 net-new picks across 12 logged runs, because mlb_alpha abstains
without confirmed starters and MLB confirms probables through the morning. It
was mistimed, not redundant. Recorded in full so the next reader does not
re-derive it from the phase label, which said the opposite.
EOF
```

---

## Definition of Done

- [ ] `"$VENV" -m pytest tests/ -q` reports **941 passed**
- [ ] Entrypoint import check prints `ENTRYPOINTS OK`
- [ ] `git status --short` is clean
- [ ] `scripts/launchd/com.amilli.digest-noon.plist` has `Hour` 11 and a header stating a 14:00 ET target
- [ ] No file under `pipeline/nfl/` is modified — verify: `git diff main...HEAD --name-only | grep '^pipeline/nfl/' || echo "clean"`
- [ ] No dependency added — verify: `git diff main...HEAD --name-only | grep -E 'requirements|pyproject' || echo "clean"`
- [ ] Four commits, then a PR into `main`
- [ ] The plist is **not** installed; the PR body tells the user the two `launchctl` commands
