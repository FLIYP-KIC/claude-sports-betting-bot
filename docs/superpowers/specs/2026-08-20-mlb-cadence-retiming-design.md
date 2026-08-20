# MLB cadence retiming — design

**Date:** 2026-08-20
**Phase:** P1 (rest) — carried over from P0a
**Status:** approved, not yet implemented

---

## Summary

Move the second daily `run_daily.py` pass from **09:00 local (12:00 ET)** to
**11:00 local (14:00 ET)**, so it runs after MLB probable starters are
confirmed. Add a test module that pins the launchd schedule invariants this
repo has previously been burned by. No job is removed.

---

## Why this is a retiming, not a trim

P0a deferred this item as *"reducing MLB's cadence (the digest-noon
re-fetch)"* — the working assumption being that the 09:00 pass was duplicated
work that credit scarcity could no longer justify. **Both halves of that
premise are false as of 2026-08-20.**

### The cost premise is false

| Fact | Value | Source |
|---|---|---|
| Cost of one `get_odds()` call | 2 credits | `scripts/probe_books.py`, measured 2026-08-16 |
| Monthly free-tier cap | 500 credits | The Odds API free tier |
| Second pass cost | 2 credits/day ≈ 60/month | 1 call × 2 credits × 30 days |
| Share of budget | ~12% | 60 / 500 |
| MLB picks allowance, 2026-08-20 | **18 calls/day** | production log, see below |

The ~21 credits/day figure that motivated the original trim came from a
shared API key. The second MLB bot has since moved to its own key, and this
project now reads a fresh 500-credit account (MASTER_NOTES, 2026-08-18).
Today's production logs:

```
picks-morning  baseball_mlb phase=picks | spent 0/18 today | 496 credits left | fetching
digest-noon    baseball_mlb phase=picks | spent 1/18 today | 494 credits left | fetching
```

Two calls spent against an allowance of eighteen. The second pass is not
competing for a scarce resource.

`orchestrate_daily_picks` is deterministic by default — the Opus path is
gated behind the `ORCHESTRATOR_LLM` env var — so the second pass's marginal
Anthropic cost is the Haiku veto sweep and the explainer, and only when
candidates exist.

### The redundancy premise is false

Across 12 logged `digest-noon` runs that reached the save step, **6 produced
net-new picks** the 07:00 run had not found — 9 incremental picks in total.
In **3** of those runs the guard skipped nothing at all, meaning every pick
saved by the second pass was new:

```
✓ 1 picks saved to tracker database (2 already saved earlier today).
✓ 3 picks saved to tracker database.          <- no duplicates: all 3 new
✓ 1 picks saved to tracker database (4 already saved earlier today).
✓ 1 picks saved to tracker database (1 already saved earlier today).
✓ 2 picks saved to tracker database.          <- no duplicates: both new
✓ 1 picks saved to tracker database.          <- no duplicates: new
```

(A run with no skips proves every pick it saved was new. It does not by
itself prove the morning pass found nothing — the morning pass could have
saved different picks that the second pass did not re-surface. The
load-bearing claim is the 9 incremental picks, which is read directly off the
saved counts.)

The idempotency guard in `run_daily.save_picks` (per `sport`, `event`,
`selection`, `game_date`) means the overlap is already handled correctly —
duplicates are skipped, not re-saved. The second pass adds picks; it does not
double-count them.

### The mechanism

`analysis/mlb_alpha.py` honors the abstention contract: it returns `None`
rather than guessing when inputs are missing. `analysis/blend.py` reads `None`
as `w=0`, giving a pure market anchor — which by construction cannot diverge
from the books, so it produces no pick.

Missing starter data is therefore not a degraded pick, it is *no pick*. And
the logs show exactly that, at 09:00 local:

```
- alpha abstained: Washington Nationals vs Chicago Cubs (missing records/starter data)
- alpha abstained: Los Angeles Angels vs Texas Rangers (missing records/starter data)
- alpha abstained: San Francisco Giants vs Houston Astros (missing records/starter data)
- alpha abstained: Los Angeles Dodgers vs Kansas City Royals (missing records/starter data)
```

MLB confirms probable starters through the morning. The 07:00 pass (09:00 ET)
runs on the thinnest inputs of the day; the 09:00 pass (12:00 ET) is better
but, as above, still abstaining on four games. **The second pass finds picks
precisely because it runs later — so the fix is to run it later still, not to
delete it.**

---

## Decisions

| # | Decision | Rationale |
|---|---|---|
| 1 | Retime the second pass; keep both runs | The second pass is load-bearing (evidence above) |
| 2 | 11:00 local / 14:00 ET | Starters broadly confirmed by late morning ET |
| 3 | Keep the `com.amilli.digest-noon` label | Avoids the double-run hazard of a rename |
| 4 | Add a plist-invariants test module | Guards this change and three past production failures |

### On decision 2 — the eligibility trade-off

`pipeline/odds.py::_game_is_valid` excludes any game that has already
started, inside `get_odds()` itself:

```python
def _game_is_valid(game: OddsGame) -> bool:
    """...must not have already started."""
    return commence > datetime.now(timezone.utc)
```

This is an unbypassable client-side gate, the same architectural pattern as
the credit guard, so a later pass **cannot** price live in-game odds. What a
later pass does cost is eligibility: at 14:00 ET the 13:05 ET day-game cohort
has already started and drops out.

That trade is accepted. Day games are a minority of the MLB slate, and they
are the games with the least starter-confirmation time — the cohort we have
the worst information on. Trading them for materially better starter coverage
across the large night slate is the correct direction.

### On decision 3 — why not rename

A launchd `Label` is the job's identity. Renaming requires booting out the old
label and bootstrapping the new one; if only half of that happens, **both**
jobs run, each spending credits on its own schedule. This repo lost five days
of scheduled runs to a silent launchd failure (the TCC log-path outage), and
the cost of that class of bug is high enough to outweigh a slightly stale
name. `digest-noon` stays.

---

## Components

### 1. `scripts/launchd/com.amilli.digest-noon.plist`

- `StartCalendarInterval` → `Hour` **9 → 11**. `Minute` stays `0`.
- `Label`, `ProgramArguments`, `WorkingDirectory`, log paths, `RunAtLoad`:
  all unchanged.
- Header comment rewritten:
  - the stated ET target moves from 12:00 ET to 14:00 ET
  - the rationale becomes starter-confirmation, replacing "catch slates that
    weren't available yet"; the heartbeat rationale (T3.5) is retained
  - the seasonal mapping follows the existing house convention, with the
    Mac's clock assumed fixed MST (UTC-7):
    - EDT months, offset 3h → `14:00 ET = 11:00 local` **[ACTIVE]**
    - EST months, offset 2h → `14:00 ET = 12:00 local` **[set Hour to 12
      around the Nov switch]**
  - the TCC log-path warning block is retained **verbatim** — it documents a
    real five-day outage and must not be lost to an edit

### 2. `tests/test_launchd_plists.py` (new)

Parses every plist in `scripts/launchd/` with stdlib `plistlib` — no new
dependency, honoring the shared-venv constraint. All six committed plists use
a `StartCalendarInterval` **dict** (`weekly-summary` adds a `Weekday` key);
the tests assume the dict shape and tolerate the extra key.

| Test | Invariant | Failure it catches |
|---|---|---|
| `test_every_plist_parses_with_required_keys` | Parses; has `Label`, `ProgramArguments`, `StartCalendarInterval`, `StandardOutPath`, `StandardErrorPath` | Malformed or half-written plist |
| `test_log_paths_are_outside_documents` | Neither log path contains `/Documents/` | The TCC outage that silently killed all runs 2026-07-17 → 07-22 |
| `test_program_arguments_reference_existing_entrypoints` | `ProgramArguments[1]` resolves to a file present in the repo | A renamed or deleted entrypoint taking production down silently |
| `test_run_daily_passes_have_distinct_hours` | The plists invoking `run_daily.py` hold different hours | Two picks passes colliding on one hour |
| `test_digest_noon_runs_at_eleven_local` | `digest-noon` `Hour == 11` | Regression of this change |

**Path resolution.** The plists hardcode absolute paths into the production
checkout, which do not exist in a worktree or on another machine. The test
splits each path on the repo directory name (`Claude Sports Betting Bot/`)
and resolves the remainder against the test file's own repo root. This keeps
the test machine-independent while still failing if an entrypoint is renamed
or deleted. Verified to resolve for all six: `run_daily.py`,
`scripts/auto_grade.py`, `scripts/capture_closing.py`,
`scripts/weekly_summary.py`, `scripts/nfl_capture.py`.

`ProgramArguments[0]` is asserted to end with `.venv/bin/python` rather than
to exist on disk, for the same machine-independence reason.

### 3. Documentation

**`CLAUDE.md`**, §Scheduling table:
- `digest-noon` row: `09:00` → `11:00`, and its action text corrected. It
  currently reads "second pass, idempotency-guarded", which describes the
  guard rather than the purpose; it becomes a second pass timed for confirmed
  starters.
- The section says "five launchd jobs" and lists five. There are **six** —
  `com.amilli.nfl-capture` landed with P1a. Corrected in the same edit, since
  it is the table being changed.

**`MASTER_NOTES.md`**:
- Phase status: the `P1 (rest)` row closes, linking the implementation plan.
  Its scope text changes from "MLB cadence trim" to the retiming, because the
  original label now describes the opposite of what was done.
- A new Decisions entry dated 2026-08-20 recording the evidence, the reversed
  premise, and the four decisions above.

---

## Out of scope

- Renaming the job or its log files (decision 3)
- Changes to `scripts/install_launchd.sh`, including any stale-label guard
- `pipeline/nfl/` — a parallel session owns `pipeline/nfl/snapshot.py`
- Installing any dependency; the venv is shared with that session
- Any live `get_odds()` call. Verification is `--dry-run` and offline only
- **Installing the plist.** It is committed only; loading it into launchd is
  a production action left to the user

---

## Verification

After **every** task:

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary"
```

A broken entrypoint takes production down silently, and this repo has already
paid that cost once.

Full suite before the PR. **Baseline: 921 tests collected** (not the 862
figure carried in older notes, which predates P1a-3 and P1b). Expected after:
**941** — three of the five invariants are parametrized across six plists, so
they yield 20 test cases rather than 5.

## Delivery

Atomic commit per task, then a PR into `main`. The plist change is committed
but not installed.
