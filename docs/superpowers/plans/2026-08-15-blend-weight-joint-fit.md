# Blend Weight Joint Fit Implementation Plan

> ## STATUS: NOT BEING EXECUTED — `w` closed as a judgement call, 2026-08-15
>
> The research below stands; the tasks are **deliberately not built**. §2
> measured the power and found a trustworthy `w` is 2-4 MLB seasons of capture
> away, while the live effective weight `w·a = 0.127` already sits inside the
> band the evidence cannot distinguish. Building a fitting pipeline whose
> answer arrives in 2030, for a number with no sign of being wrong, is not
> worth the moving parts.
>
> **What shipped instead:** the decision, recorded at
> `config.py:BLEND_WEIGHTS` and enforced by
> `tests/test_mlb_deterministic_path.py::test_effective_blend_weight_stays_in_the_defensible_band`,
> which guards the *product* `w·a` — because re-fitting the calibration map
> moves it without touching config.
>
> **Do not open a task to fit `w`.** Revisit only if a market-anchored dataset
> of several thousand graded games appears (bought historical odds, or a
> different data source entirely).
>
> **Still available as a SEPARATE decision:** Tasks 1-3 (the
> `model_evaluations` capture) were justified independently of `w` — see "Why
> build the capture anyway". They would give the first measurement of the live
> engine's own output against reality. That is a real gap, and it is not
> closed by this decision. It was simply not what was asked for here.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `BLEND_WEIGHTS["mlb"]` fittable from evidence by capturing every
evaluated game's market anchor, raw alpha, and outcome — then fit `w` and the
calibration slope `a` jointly instead of stacking two independent guesses.

**Architecture:** One logistic regression of outcome on `[logit(anchor),
logit(alpha_raw)]` recovers both parameters at once, because the blend is
already linear in log-odds. The blocker is not the math — it is that nothing
persists the inputs. Production records snapshots only for games that BECAME
PICKS, which is a sample selected on the very quantity `w` controls. Phase 1
fixes the capture; the fit is gated on sample size and does not ship with it.

**Tech Stack:** Python 3.14, SQLite (`tracker/database.py`), Supabase mirror,
pure-Python Newton-Raphson (no sklearn — matches `scripts/fit_calibration.py`).

---

## 0. The finding that reframes this task

**The current capture cannot fit `w`, and waiting longer will not help.**

`run_daily._write_pick_snapshots(final_picks)` iterates **final picks only**.
A game reaches that list only after clearing:

| gate | value |
|---|---|
| `DECISION_MIN_EV` | 0.03 |
| Kelly floor (`MIN_UNIT_PCT`) | 0.01 of bankroll |
| `MAX_PICKS_PER_SPORT` | 5 |
| `MAX_PICKS_PER_DAY` | 12 |

So `odds_snapshots` contains only games where `|p_final − anchor|` was **large**
— which is exactly what `w` determines. Fitting `w` on that sample estimates
how much to trust the model using only the cases where we already trusted it
enough to bet. That is not a small bias; it is conditioning on the outcome of
the decision under study.

Measured on the production DB, 2026-08-15:

```
odds_snapshots   pick: 17 rows (2026-08-01 .. 08-13)
                close:  6 rows (2026-07-25 .. 08-11)
events with BOTH phases: 5
picks table: 41
```

At ~1-2 picks/day, "a few hundred rows" is roughly a year away — of unusable
data. **The unblock is to capture every game we evaluate, not every game we
bet.**

`build_mlb_candidates` already computes `anchor`, `alpha_raw`, `alpha` and
`p_final` for every matched game (`run_daily.py:395-420`). Nothing persists
them unless a pick results. That is the whole gap.

## 1. Why the joint fit is the right shape

The blend is linear in log-odds:

```
logit(p_final) = (1−w)·logit(anchor) + w·logit(alpha_cal)
               = (1−w)·logit(anchor) + w·(a·logit(alpha_raw) + b)
               = (1−w)·logit(anchor) + (w·a)·logit(alpha_raw) + w·b
```

So a three-parameter logistic regression

```
outcome ~ β₀ + β₁·logit(anchor) + β₂·logit(alpha_raw)
```

recovers **both** parameters directly:

| coefficient | meaning | recover |
|---|---|---|
| β₁ | weight the market deserves | `w = 1 − β₁` |
| β₂ | **effective** weight on the model's log-odds | `a = β₂ / (1 − β₁)` |
| β₀ | model's intercept contribution | `b = β₀ / (1 − β₁)` |

Three properties worth noting:

1. **It disentangles `a` and `w`.** Today they are stacked: `a=0.5097` fitted
   standalone, `w=0.25` picked by judgement, product `0.127` chosen by nobody
   (see `2026-08-14-calibration-live-pricing.md`). The joint fit replaces both.
2. **β₂ is the number that matters.** Production only ever uses the product
   `w·a`. The decomposition is bookkeeping.
3. **It uses `alpha_raw`, never `alpha_cal`.** So rows captured under one
   calibration map stay valid after a re-fit. This is what makes the dataset
   durable — do not "simplify" it to store only the calibrated value.

It also tests something never tested: whether β₁ ≈ 1 at all. If the market
deserves weight ≠ 1, that is a finding in its own right.

## 2. Sizing — MEASURED, and it is bad news

Recovery of a **planted** effective weight of 0.15, five seeds per row, with
`anchor` and `alpha` correlated at ρ=0.85 (they estimate the same game, so
they must be — and correlated predictors are *harder* to separate, not easier):

| n | recovered β₂ across seeds | spread |
|---|---|---|
| 400 | +0.502, +0.685, +0.475, −0.167, −0.089 | **0.852** |
| 1,600 | +0.206, +0.257, +0.060, +0.272, +0.213 | 0.212 |
| 3,200 | +0.226, +0.256, +0.073, +0.125, +0.107 | 0.183 |
| 6,400 | +0.238, +0.179, +0.117, +0.125, +0.249 | 0.132 |
| 12,800 | +0.184, +0.129, +0.122, +0.151, +0.164 | **0.062** |

At n=400 the fit cannot distinguish a helpful alpha from a harmful one — the
recovered values straddle zero. The quantity being measured is ~0.15 and the
error bar does not drop below it until several thousand games.

Against the capture rate:

| quantity | measured |
|---|---|
| MLB games/day | ~15 |
| fraction with both starters (production prices only these) | 58% |
| usable rows/day | **~9** |
| rows per full season | **~1,600** |

**So a trustworthy `w` is two to four MLB seasons of forward capture away.**
Not one season, and certainly not "by the end of 2026". Anyone reading this
plan should size their expectations to that, and the remaining 2026 season
(~400 rows) is worth capturing only because the data compounds.

Two things that help, neither of them enough on their own:

- **Fixing β₁ = 1** (assume the market is calibrated and fit only the model's
  weight, market log-odds as a regression offset) roughly halves the required
  n in places — measured spread 0.041 at n=1,600 — but the estimate was noisy
  across seeds and non-monotone in n, so treat it as a variant to test, not a
  free win. Five seeds is too few to estimate a spread; the power check in
  Task 5 should use 20.
- **Historical odds** — see the open decision at the end. This is the only
  route that answers the question this decade.

### The finding that matters most

Our live effective weight is `w·a = 0.25 × 0.5097 = 0.127`. The plausible
range for a planted 0.15 at any realistically achievable n spans roughly
0.05-0.25. **0.127 sits squarely inside it.** There is no evidence the current
setting is wrong — only an absence of evidence that it is right. That is a
meaningfully different situation from `k_starter`, where every fold pointed
the same direction. Nothing here justifies moving `w` today.

## 3. Everything `w` touches

| file | what |
|---|---|
| `config.py:124` | `BLEND_WEIGHTS: dict[str, float] = {"mlb": 0.25}` — sole definition |
| `analysis/blend.py:54` | `logit_blend()` — the math |
| `run_daily.py:415` | **only production call site** |
| `analysis/nba_alpha.py:9-12` | NBA activation waits on a `BLEND_WEIGHTS["nba"]` entry |
| `scripts/fit_calibration.py:446` | reports effective weight `w·a` |
| `scripts/backtest_mlb.py:28,706` | carries the "w is DEFERRED" limitation text |

Tests that will break or must move when `w` changes:

| file | why |
|---|---|
| `tests/test_decision.py:53` | **asserts `BLEND_WEIGHTS == {"mlb": 0.25}`** — a deliberate tripwire |
| `tests/test_planted_edge_e2e.py:50` | prices the planted edge through `BLEND_WEIGHTS["mlb"]` |
| `tests/test_blend.py` | 13 assertions, all pass `w` explicitly — unaffected by a config change |
| `tests/test_backtest_mlb.py:438` | asserts the report mentions `BLEND_WEIGHTS` |

Downstream of `p_final`: EV gate (`DECISION_MIN_EV=0.03`) → Kelly gate
(`MIN_UNIT_PCT=0.01`) → orchestrator caps → stake size. Raising `w` widens
divergence, clears the gate more often, and produces **more and larger** bets.
That is the asymmetric-risk direction, same as `k_starter`.

## 4. File structure

| file | responsibility |
|---|---|
| `supabase/migrations/20260815_model_evaluations.sql` | new table, cloud |
| `tracker/models.py` | `ModelEvaluation` pydantic model |
| `tracker/database.py` | table DDL + insert/query/grade helpers |
| `run_daily.py` | capture hook in `build_mlb_candidates` |
| `scripts/auto_grade.py` | grade captured evaluations nightly |
| `analysis/joint_fit.py` | **new** — pure math, multi-feature logistic fit |
| `scripts/fit_blend_weight.py` | **new** — report-only fit + power check |
| `tests/test_joint_fit.py`, `tests/test_model_evaluations.py` | coverage |

`analysis/joint_fit.py` is new rather than an extension of
`scripts/fit_calibration.py` because it is pure math with no I/O and belongs in
`analysis/` per the repo's split (`analysis/` = pure, `scripts/` = orchestration).

---

## Task 1: `ModelEvaluation` model and table

**Files:**
- Modify: `tracker/models.py`
- Modify: `tracker/database.py`
- Create: `supabase/migrations/20260815_model_evaluations.sql`
- Test: `tests/test_model_evaluations.py`

- [ ] **Step 1: Write the failing test**

```python
"""Per-game model evaluation capture — the dataset that makes w fittable."""
from __future__ import annotations

import pytest

from tracker import database
from tracker.models import ModelEvaluation


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()


def _eval(event="Detroit Tigers vs Kansas City Royals", **kw):
    base = dict(
        sport="mlb", event=event, game_date="2026-08-15",
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        commence_time="2026-08-15T23:00:00+00:00",
        anchor_home=0.49, alpha_raw_home=0.72, alpha_cal_home=0.64,
        p_final_home=0.528, blend_weight=0.25,
        calibration_method="platt", calibration_a=0.5097, calibration_b=0.0364,
        became_pick=0, captured_at="2026-08-15T14:00:00+00:00",
    )
    base.update(kw)
    return ModelEvaluation(**base)


def test_insert_then_read_back():
    database.insert_model_evaluation(_eval())
    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["anchor_home"] == 0.49
    assert rows[0]["alpha_raw_home"] == 0.72
    assert rows[0]["home_win"] is None


def test_same_game_same_day_is_idempotent():
    """picks-morning and digest-noon both run the pipeline; keep the first."""
    database.insert_model_evaluation(_eval(anchor_home=0.49))
    database.insert_model_evaluation(_eval(anchor_home=0.55))
    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["anchor_home"] == 0.49


def test_abstained_alpha_is_stored_as_null():
    database.insert_model_evaluation(_eval(alpha_raw_home=None, alpha_cal_home=None))
    assert database.get_model_evaluations()[0]["alpha_raw_home"] is None


def test_grading_sets_the_outcome():
    database.insert_model_evaluation(_eval())
    database.grade_model_evaluation(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", home_win=1
    )
    assert database.get_model_evaluations()[0]["home_win"] == 1


def test_ungraded_query_excludes_graded_rows():
    database.insert_model_evaluation(_eval())
    database.insert_model_evaluation(_eval(event="A vs B", home_team="A", away_team="B"))
    database.grade_model_evaluation("A vs B", "2026-08-15", home_win=0)
    ungraded = database.get_ungraded_model_evaluations()
    assert [r["event"] for r in ungraded] == ["Detroit Tigers vs Kansas City Royals"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_model_evaluations.py -q`
Expected: FAIL — `ImportError: cannot import name 'ModelEvaluation'`

- [ ] **Step 3: Add the pydantic model**

Append to `tracker/models.py`:

```python
class ModelEvaluation(BaseModel):
    """One game as the engine priced it, captured whether or not we bet it.

    This is the dataset that makes BLEND_WEIGHTS fittable. odds_snapshots
    cannot serve the purpose: it records only games that became picks, a
    sample selected on |p_final - anchor|, which is the exact quantity w
    controls.

    alpha_raw_home is stored PRE-calibration on purpose. The joint fit
    regresses on it, so rows captured under one calibration map stay valid
    after the map is re-fitted. Storing only the calibrated value would make
    the dataset expire every time scripts/fit_calibration.py runs.
    """

    sport: str
    event: str
    game_date: str                      # ET calendar date, YYYY-MM-DD
    home_team: str
    away_team: str
    commence_time: str
    anchor_home: float                  # market consensus, devigged
    alpha_raw_home: float | None        # None = model abstained
    alpha_cal_home: float | None
    p_final_home: float
    blend_weight: float                 # w in force at capture time
    calibration_method: str | None      # provenance of the map applied
    calibration_a: float | None
    calibration_b: float | None
    became_pick: int = 0
    home_win: int | None = None         # None until graded
    graded_at: str | None = None
    captured_at: str
```

- [ ] **Step 4: Add the table and helpers**

In `tracker/database.py`, add to the `init_db()` DDL block:

```python
    conn.execute("""
        CREATE TABLE IF NOT EXISTS model_evaluations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sport TEXT NOT NULL,
            event TEXT NOT NULL,
            game_date TEXT NOT NULL,
            home_team TEXT NOT NULL,
            away_team TEXT NOT NULL,
            commence_time TEXT NOT NULL,
            anchor_home REAL NOT NULL,
            alpha_raw_home REAL,
            alpha_cal_home REAL,
            p_final_home REAL NOT NULL,
            blend_weight REAL NOT NULL,
            calibration_method TEXT,
            calibration_a REAL,
            calibration_b REAL,
            became_pick INTEGER NOT NULL DEFAULT 0,
            home_win INTEGER,
            graded_at TEXT,
            captured_at TEXT NOT NULL,
            UNIQUE (event, game_date)
        )
    """)
```

Then add the helpers:

```python
def insert_model_evaluation(evaluation) -> None:
    """Store one per-game evaluation. Idempotent per (event, game_date).

    INSERT OR IGNORE keeps the FIRST capture of a game on a given day.
    picks-morning (07:00 local) and digest-noon (09:00 local) both run the
    full pipeline; the morning run is the one that actually produced picks,
    so first-write-wins records the state the decision was made under.
    """
    with get_connection() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO model_evaluations
               (sport, event, game_date, home_team, away_team, commence_time,
                anchor_home, alpha_raw_home, alpha_cal_home, p_final_home,
                blend_weight, calibration_method, calibration_a, calibration_b,
                became_pick, home_win, graded_at, captured_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (evaluation.sport, evaluation.event, evaluation.game_date,
             evaluation.home_team, evaluation.away_team, evaluation.commence_time,
             evaluation.anchor_home, evaluation.alpha_raw_home,
             evaluation.alpha_cal_home, evaluation.p_final_home,
             evaluation.blend_weight, evaluation.calibration_method,
             evaluation.calibration_a, evaluation.calibration_b,
             evaluation.became_pick, evaluation.home_win, evaluation.graded_at,
             evaluation.captured_at),
        )


def get_model_evaluations(graded_only: bool = False) -> list[dict]:
    """All captured evaluations, oldest first."""
    where = "WHERE home_win IS NOT NULL" if graded_only else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM model_evaluations {where} ORDER BY game_date, id"
        ).fetchall()
    return [dict(r) for r in rows]


def get_ungraded_model_evaluations() -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM model_evaluations WHERE home_win IS NULL "
            "ORDER BY game_date, id"
        ).fetchall()
    return [dict(r) for r in rows]


def grade_model_evaluation(event: str, game_date: str, home_win: int) -> None:
    from datetime import datetime, timezone
    with get_connection() as conn:
        conn.execute(
            "UPDATE model_evaluations SET home_win = ?, graded_at = ? "
            "WHERE event = ? AND game_date = ?",
            (int(home_win), datetime.now(timezone.utc).isoformat(), event, game_date),
        )
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_model_evaluations.py -q`
Expected: PASS, 5 passed

- [ ] **Step 6: Add the Supabase migration**

Create `supabase/migrations/20260815_model_evaluations.sql`:

```sql
-- Per-game model evaluation capture. Mirrors the SQLite table in
-- tracker/database.py so --cloud runs accumulate the same dataset.
--
-- WHY THIS EXISTS SEPARATELY FROM odds_snapshots: that table records only
-- games that became picks, a sample selected on |p_final - anchor| — the
-- exact quantity BLEND_WEIGHTS controls. Fitting w on it would estimate how
-- much to trust the model using only cases where we already trusted it.
CREATE TABLE IF NOT EXISTS model_evaluations (
    id                 BIGSERIAL PRIMARY KEY,
    sport              TEXT NOT NULL,
    event              TEXT NOT NULL,
    game_date          TEXT NOT NULL,
    home_team          TEXT NOT NULL,
    away_team          TEXT NOT NULL,
    commence_time      TEXT NOT NULL,
    anchor_home        DOUBLE PRECISION NOT NULL,
    alpha_raw_home     DOUBLE PRECISION,
    alpha_cal_home     DOUBLE PRECISION,
    p_final_home       DOUBLE PRECISION NOT NULL,
    blend_weight       DOUBLE PRECISION NOT NULL,
    calibration_method TEXT,
    calibration_a      DOUBLE PRECISION,
    calibration_b      DOUBLE PRECISION,
    became_pick        INTEGER NOT NULL DEFAULT 0,
    home_win           INTEGER,
    graded_at          TEXT,
    captured_at        TEXT NOT NULL,
    UNIQUE (event, game_date)
);

CREATE INDEX IF NOT EXISTS idx_model_evaluations_ungraded
    ON model_evaluations (game_date) WHERE home_win IS NULL;
```

- [ ] **Step 7: Commit**

```bash
git add tracker/models.py tracker/database.py tests/test_model_evaluations.py supabase/migrations/20260815_model_evaluations.sql
git commit -m "feat: model_evaluations table — per-game capture, not per-pick"
```

---

## Task 2: Capture every evaluated game in `build_mlb_candidates`

**Files:**
- Modify: `run_daily.py:395-425`
- Test: `tests/test_mlb_deterministic_path.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_mlb_deterministic_path.py`:

```python
# ── Every evaluated game is captured, not just the ones we bet ──────────────

def test_every_evaluated_game_is_captured(monkeypatch, tmp_path):
    """The dataset that makes w fittable must not be selected on the EV gate."""
    from tracker import database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    _wire(monkeypatch, RECORDS, PITCHERS)

    run_daily.build_mlb_candidates()

    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["event"] == "Detroit Tigers vs Kansas City Royals"
    assert rows[0]["anchor_home"] is not None
    assert rows[0]["alpha_raw_home"] == pytest.approx(0.7178, abs=1e-3)
    assert rows[0]["blend_weight"] == 0.25


def test_a_game_that_produces_no_pick_is_still_captured(monkeypatch, tmp_path):
    """The whole point: no-bet games carry as much fitting signal as bets."""
    from tracker import database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    _wire(monkeypatch, RECORDS, PITCHERS)
    _use_map(monkeypatch, HEAVY_MAP)          # shrinks the edge past the gate

    assert run_daily.build_mlb_candidates() == []
    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["became_pick"] == 0


def test_abstaining_alpha_is_captured_with_null(monkeypatch, tmp_path):
    from tracker import database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    _wire(monkeypatch, RECORDS, {})           # no pitcher data -> abstain

    run_daily.build_mlb_candidates()

    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["alpha_raw_home"] is None
    assert rows[0]["p_final_home"] == pytest.approx(rows[0]["anchor_home"])


def test_capture_failure_never_breaks_the_pick_run(monkeypatch, tmp_path):
    """Capture is instrumentation. It must not be able to stop picks."""
    from tracker import database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    _wire(monkeypatch, RECORDS, PITCHERS)

    def boom(_evaluation):
        raise RuntimeError("disk full")

    monkeypatch.setattr(database, "insert_model_evaluation", boom)

    assert len(run_daily.build_mlb_candidates()) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_mlb_deterministic_path.py -q -k captured`
Expected: FAIL — `no such table: model_evaluations`

- [ ] **Step 3: Add the capture helper**

Add to `run_daily.py`, just above `build_mlb_candidates`:

```python
def _capture_evaluation(game, odds, anchor, alpha_raw, alpha_cal, p_final, w) -> None:
    """Persist one evaluated game, bet or not.

    Best-effort by contract: this is instrumentation for fitting
    BLEND_WEIGHTS, and instrumentation must never be able to stop the pipeline
    that produces picks. Every failure is printed and swallowed.
    """
    try:
        from tracker import database
        from tracker.models import ModelEvaluation

        params = _calibration_params("mlb")
        database.insert_model_evaluation(ModelEvaluation(
            sport="mlb",
            event=f"{odds.home_team} vs {odds.away_team}",
            game_date=today_et().isoformat(),
            home_team=odds.home_team,
            away_team=odds.away_team,
            commence_time=str(odds.commence_time),
            anchor_home=float(anchor),
            alpha_raw_home=None if alpha_raw is None else float(alpha_raw),
            alpha_cal_home=None if alpha_cal is None else float(alpha_cal),
            p_final_home=float(p_final),
            blend_weight=float(w),
            calibration_method=params.get("method"),
            calibration_a=params.get("a"),
            calibration_b=params.get("b"),
            became_pick=0,
            captured_at=datetime.now(timezone.utc).isoformat(),
        ))
    except Exception as e:
        print(f"  [WARN] evaluation capture failed for {odds.home_team}: {e}")


def _calibration_params(sport: str) -> dict:
    """Read the live map's (method, a, b) for provenance. Never raises."""
    import json

    from analysis.calibration import CALIBRATION_MAP_DIR
    try:
        payload = json.loads((CALIBRATION_MAP_DIR / f"{sport}.json").read_text())
        params = payload.get("params") or {}
        return {
            "method": payload.get("method"),
            "a": params.get("a"),
            "b": params.get("b"),
        }
    except Exception:
        return {"method": None, "a": None, "b": None}
```

- [ ] **Step 4: Call it in the game loop**

In `run_daily.py`, inside `build_mlb_candidates`'s `for g in games:` loop,
replace the block from `p_final = logit_blend(...)` through
`candidates.extend(...)` with:

```python
        w = BLEND_WEIGHTS.get("mlb", 0.0)
        p_final = logit_blend(anchor, alpha, w)
        # Capture BEFORE the gate. A game that produces no pick carries just as
        # much information about how much the alpha deserves to move a price as
        # one that does — capturing only picks is what made odds_snapshots
        # unusable for fitting w (see the plan doc).
        _capture_evaluation(g, o, anchor, alpha_raw, alpha, p_final, w)
        candidates.extend(
            evaluate_game(
                "mlb", o, p_final,
                p_anchor_home=anchor, alpha_home=alpha, alpha_raw_home=alpha_raw,
            )
        )
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_mlb_deterministic_path.py -q`
Expected: PASS, all tests in file

- [ ] **Step 6: Run the full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS, 776+ passed

- [ ] **Step 7: Commit**

```bash
git add run_daily.py tests/test_mlb_deterministic_path.py
git commit -m "feat: capture every evaluated MLB game, not just picks"
```

---

## Task 3: Grade captured evaluations nightly

**Files:**
- Modify: `scripts/auto_grade.py`
- Test: `tests/test_autograde_evaluations.py`

- [ ] **Step 1: Write the failing test**

```python
"""Grading the per-game evaluation capture (feeds the w fit)."""
from __future__ import annotations

import pytest

from tracker import database
from tracker.models import ModelEvaluation
import scripts.auto_grade as ag


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()


FINALS = [{
    "home_name": "Detroit Tigers", "away_name": "Kansas City Royals",
    "home_score": 5, "away_score": 3, "game_date": "2026-08-15",
}]


def _row(event="Detroit Tigers vs Kansas City Royals", **kw):
    base = dict(
        sport="mlb", event=event, game_date="2026-08-15",
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        commence_time="2026-08-15T23:00:00+00:00",
        anchor_home=0.49, alpha_raw_home=0.72, alpha_cal_home=0.64,
        p_final_home=0.528, blend_weight=0.25,
        calibration_method="platt", calibration_a=0.5097, calibration_b=0.0364,
        captured_at="2026-08-15T14:00:00+00:00",
    )
    base.update(kw)
    return ModelEvaluation(**base)


def test_home_win_is_recorded(monkeypatch):
    database.insert_model_evaluation(_row())
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: FINALS)

    assert ag.grade_model_evaluations() == 1
    assert database.get_model_evaluations()[0]["home_win"] == 1


def test_away_win_is_recorded(monkeypatch):
    database.insert_model_evaluation(_row())
    away = [dict(FINALS[0], home_score=2, away_score=6)]
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: away)

    ag.grade_model_evaluations()
    assert database.get_model_evaluations()[0]["home_win"] == 0


def test_unfinished_game_is_left_ungraded(monkeypatch):
    database.insert_model_evaluation(_row())
    monkeypatch.setattr(ag, "_fetch_finals", lambda game_date: [])

    assert ag.grade_model_evaluations() == 0
    assert database.get_model_evaluations()[0]["home_win"] is None


def test_a_fetch_failure_does_not_raise(monkeypatch):
    database.insert_model_evaluation(_row())

    def boom(game_date):
        raise RuntimeError("statsapi down")

    monkeypatch.setattr(ag, "_fetch_finals", boom)
    assert ag.grade_model_evaluations() == 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_autograde_evaluations.py -q`
Expected: FAIL — `AttributeError: module 'scripts.auto_grade' has no attribute 'grade_model_evaluations'`

- [ ] **Step 3: Implement grading**

Add to `scripts/auto_grade.py`:

```python
def grade_model_evaluations() -> int:
    """Attach realized outcomes to captured per-game evaluations.

    Separate from bet grading because the evaluation capture covers every game
    the engine priced, most of which were never bet. Returns rows graded.
    Best-effort: a statsapi failure leaves rows ungraded for the next run
    rather than raising — the dataset is cumulative, so a missed night costs
    nothing.
    """
    from tracker.database import (
        get_ungraded_model_evaluations,
        grade_model_evaluation,
    )

    pending = get_ungraded_model_evaluations()
    if not pending:
        return 0

    by_date: dict[str, list[dict]] = {}
    for row in pending:
        by_date.setdefault(row["game_date"], []).append(row)

    graded = 0
    for game_date, rows in sorted(by_date.items()):
        try:
            finals = _fetch_finals(game_date)
        except Exception as e:
            print(f"  [eval-grade] {game_date}: fetch failed ({e})")
            continue
        for row in rows:
            match = _match_game(row["event"], finals)
            if not match:
                continue
            home_score = match.get("home_score")
            away_score = match.get("away_score")
            if home_score is None or away_score is None or home_score == away_score:
                continue
            grade_model_evaluation(
                row["event"], row["game_date"],
                home_win=1 if home_score > away_score else 0,
            )
            graded += 1
    if graded:
        print(f"  [eval-grade] graded {graded} evaluation(s)")
    return graded
```

If `_fetch_finals(game_date)` does not already exist in `auto_grade.py`,
extract it from the existing grading flow so both paths share one fetch:

```python
def _fetch_finals(game_date: str) -> list[dict]:
    """Completed games for an ET calendar date, via statsapi. NETWORK CALL."""
    import statsapi

    iso = str(game_date)[:10]
    mm, dd, yyyy = iso[5:7], iso[8:10], iso[:4]
    games = statsapi.schedule(start_date=f"{mm}/{dd}/{yyyy}",
                              end_date=f"{mm}/{dd}/{yyyy}") or []
    return [
        g for g in games
        if str(g.get("status", "")).startswith(("Final", "Game Over", "Completed Early"))
    ]
```

- [ ] **Step 4: Call it from `main()`**

In `scripts/auto_grade.py`'s `main()`, after the existing bet grading call:

```python
    # Independent of bet grading: covers every priced game, not just bets.
    grade_model_evaluations()
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_autograde_evaluations.py -q`
Expected: PASS, 4 passed

- [ ] **Step 6: Commit**

```bash
git add scripts/auto_grade.py tests/test_autograde_evaluations.py
git commit -m "feat: grade captured evaluations in the nightly autograde job"
```

---

## Task 4: The joint logistic fit (pure math)

**Files:**
- Create: `analysis/joint_fit.py`
- Test: `tests/test_joint_fit.py`

- [ ] **Step 1: Write the failing test**

```python
"""Joint fit of market weight and model weight — the math behind w.

Recovery against planted coefficients is the whole point: the claim
"beta2 is the model's earned weight" only holds if the fit is unbiased.
"""
from __future__ import annotations

import math

import pytest

from analysis.blend import logit, sigmoid
from analysis.joint_fit import fit_logistic, recover_blend_params


def _planted(b0, b1, b2, n=8000, seed=7):
    """Deterministic (anchor, alpha, outcome) triples with known coefficients."""
    rng = __import__("random").Random(seed)
    rows = []
    for _ in range(n):
        anchor = rng.uniform(0.30, 0.70)
        alpha = rng.uniform(0.25, 0.75)
        p = sigmoid(b0 + b1 * logit(anchor) + b2 * logit(alpha))
        rows.append((anchor, alpha, 1 if rng.random() < p else 0))
    return rows


def test_recovers_planted_coefficients():
    rows = _planted(0.0, 1.0, 0.15)
    xs = [[logit(a), logit(m)] for a, m, _y in rows]
    ys = [y for _a, _m, y in rows]

    beta = fit_logistic(xs, ys)

    assert beta[0] == pytest.approx(0.0, abs=0.12)      # intercept
    assert beta[1] == pytest.approx(1.0, abs=0.12)      # anchor
    assert beta[2] == pytest.approx(0.15, abs=0.12)     # model


def test_recovers_a_zero_model_weight():
    """A worthless alpha must fit to ~0, not to something flattering."""
    rows = _planted(0.0, 1.0, 0.0)
    xs = [[logit(a), logit(m)] for a, m, _y in rows]
    ys = [y for _a, _m, y in rows]

    assert fit_logistic(xs, ys)[2] == pytest.approx(0.0, abs=0.12)


def test_all_one_way_outcomes_do_not_blow_up():
    xs = [[0.1, 0.2]] * 50
    assert all(math.isfinite(v) for v in fit_logistic(xs, [1] * 50))


def test_length_mismatch_raises():
    with pytest.raises(ValueError):
        fit_logistic([[0.1, 0.2]], [1, 0])


# ── recover_blend_params: coefficients -> the two knobs production has ──────

def test_recovers_w_and_a_from_coefficients():
    # beta1 = 1 - w  ->  w = 0.2 ; beta2 = w*a -> a = 0.6
    params = recover_blend_params([0.0, 0.8, 0.12])
    assert params["w"] == pytest.approx(0.2, abs=1e-9)
    assert params["a"] == pytest.approx(0.6, abs=1e-9)
    assert params["effective_weight"] == pytest.approx(0.12, abs=1e-9)


def test_market_weight_at_or_above_one_means_no_room_for_the_model():
    """beta1 >= 1 implies w <= 0: the fit says don't move off the market."""
    params = recover_blend_params([0.0, 1.05, 0.02])
    assert params["w"] <= 0.0
    assert params["degenerate"] is True


def test_effective_weight_is_always_beta2():
    params = recover_blend_params([0.03, 0.77, 0.09])
    assert params["effective_weight"] == pytest.approx(0.09, abs=1e-12)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_joint_fit.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'analysis.joint_fit'`

- [ ] **Step 3: Implement**

Create `analysis/joint_fit.py`:

```python
"""Joint fit of the market/model blend — recovers w and the calibration slope.

The blend is linear in log-odds:

    logit(p_final) = (1-w)*logit(anchor) + w*(a*logit(alpha_raw) + b)
                   = (1-w)*logit(anchor) + (w*a)*logit(alpha_raw) + w*b

so a single logistic regression of the outcome on [logit(anchor),
logit(alpha_raw)] recovers BOTH parameters at once:

    beta1 = 1 - w        -> w = 1 - beta1
    beta2 = w * a        -> a = beta2 / w
    beta0 = w * b        -> b = beta0 / w

This replaces the current arrangement, where `a` is fitted standalone
(scripts/fit_calibration.py) and `w` is a judgement call, and their product —
the number that actually prices bets — is chosen by nobody.

Regress on alpha_raw, never the calibrated value: rows captured under one
calibration map then stay valid after the map is re-fitted.

Pure math, no I/O, no sklearn — same posture as analysis/calibration.py.
"""
from __future__ import annotations

from typing import Sequence

from analysis.blend import sigmoid

_MAX_ITERS = 100
_TOL = 1e-10
# Ridge term on the Newton step. Binary outcomes with a separable or
# collinear design make the Hessian singular; a small penalty keeps the solve
# finite instead of raising, matching fit_platt's degenerate-input contract.
_RIDGE = 1e-6


def fit_logistic(xs: Sequence[Sequence[float]], ys: Sequence[float]) -> list[float]:
    """Newton-Raphson logistic regression. Returns [intercept, *coefficients].

    ``xs`` is one feature row per observation, ``ys`` the 0/1 outcomes.
    Never raises on degenerate data — a singular Hessian stops the iteration
    and returns the best estimate reached so far.
    """
    if len(xs) != len(ys):
        raise ValueError(
            f"xs and ys must be the same length, got {len(xs)} and {len(ys)}"
        )
    if not xs:
        raise ValueError("cannot fit on empty data")

    n_features = len(xs[0]) + 1                      # +1 for the intercept
    design = [[1.0, *(float(v) for v in row)] for row in xs]
    targets = [float(y) for y in ys]
    beta = [0.0] * n_features

    for _ in range(_MAX_ITERS):
        gradient = [0.0] * n_features
        hessian = [[0.0] * n_features for _ in range(n_features)]
        for row, y in zip(design, targets):
            q = sigmoid(sum(b * x for b, x in zip(beta, row)))
            residual = q - y
            weight = max(q * (1.0 - q), 1e-12)
            for i in range(n_features):
                gradient[i] += residual * row[i]
                for j in range(n_features):
                    hessian[i][j] += weight * row[i] * row[j]
        for i in range(n_features):
            hessian[i][i] += _RIDGE

        step = _solve(hessian, gradient)
        if step is None:
            break
        beta = [b - s for b, s in zip(beta, step)]
        if all(abs(s) < _TOL for s in step):
            break
    return beta


def _solve(matrix: list[list[float]], vector: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting. None when singular."""
    n = len(vector)
    aug = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-14:
            return None
        aug[col], aug[pivot] = aug[pivot], aug[col]
        for r in range(n):
            if r == col:
                continue
            factor = aug[r][col] / aug[col][col]
            for c in range(col, n + 1):
                aug[r][c] -= factor * aug[col][c]
    return [aug[i][n] / aug[i][i] for i in range(n)]


def recover_blend_params(beta: Sequence[float]) -> dict:
    """Turn [beta0, beta1, beta2] into the knobs production actually has.

    ``effective_weight`` is beta2 itself — the total multiplier on the model's
    log-odds, and the only quantity that changes a price. The w/a split is
    bookkeeping for two config values that are always used as a product.

    ``degenerate`` marks beta1 >= 1, i.e. the fit wants the market to carry
    full weight or more and leaves no room for the model. w and a are then
    meaningless and must not be promoted.
    """
    beta0, beta1, beta2 = float(beta[0]), float(beta[1]), float(beta[2])
    w = 1.0 - beta1
    degenerate = w <= 0.0
    return {
        "w": w,
        "a": (beta2 / w) if not degenerate else float("nan"),
        "b": (beta0 / w) if not degenerate else float("nan"),
        "effective_weight": beta2,
        "market_weight": beta1,
        "degenerate": degenerate,
    }
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_joint_fit.py -q`
Expected: PASS, 7 passed

- [ ] **Step 5: Commit**

```bash
git add analysis/joint_fit.py tests/test_joint_fit.py
git commit -m "feat: joint logistic fit recovering w and the calibration slope"
```

---

## Task 5: Power analysis — how many games before the fit means anything

**Files:**
- Create: `scripts/fit_blend_weight.py`
- Test: `tests/test_fit_blend_weight.py`

This is the gate. `scripts/backtest_mlb.py`'s header carries a measured
recovery table for `k_starter` precisely because a fitted number from too few
games looks identical to a fitted number from signal. The same discipline
applies here, and it runs BEFORE any `w` is promoted.

- [ ] **Step 1: Write the failing test**

```python
"""The w fit script: power check, then fit, then promotion rule."""
from __future__ import annotations

import pytest

from scripts.fit_blend_weight import (
    load_fit_rows,
    recovery_at_sample_size,
    should_promote_w,
)


def test_recovery_widens_as_the_sample_shrinks():
    """Fewer games -> a wider spread of recovered effective weights."""
    small = recovery_at_sample_size(200, true_beta2=0.15, seeds=8)
    large = recovery_at_sample_size(4000, true_beta2=0.15, seeds=8)

    assert max(large) - min(large) < max(small) - min(small)


def test_recovery_is_centred_on_the_planted_value_when_n_is_large():
    got = recovery_at_sample_size(8000, true_beta2=0.15, seeds=8)
    assert sum(got) / len(got) == pytest.approx(0.15, abs=0.05)


def test_load_fit_rows_drops_abstentions_and_ungraded():
    rows = [
        {"anchor_home": 0.5, "alpha_raw_home": 0.7, "home_win": 1},
        {"anchor_home": 0.5, "alpha_raw_home": None, "home_win": 1},  # abstained
        {"anchor_home": 0.5, "alpha_raw_home": 0.7, "home_win": None},  # ungraded
    ]
    assert len(load_fit_rows(rows)) == 1


def test_promotion_needs_both_a_precise_fit_and_a_real_move():
    # tight interval, meaningful move away from the incumbent -> promote
    assert should_promote_w(fitted=0.40, incumbent=0.25, spread=0.05) is True


def test_promotion_refused_when_the_interval_is_wide():
    assert should_promote_w(fitted=0.40, incumbent=0.25, spread=0.30) is False


def test_promotion_refused_when_the_move_is_inside_the_noise():
    assert should_promote_w(fitted=0.26, incumbent=0.25, spread=0.05) is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/test_fit_blend_weight.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.fit_blend_weight'`

- [ ] **Step 3: Implement**

Create `scripts/fit_blend_weight.py`:

```python
"""Fit BLEND_WEIGHTS['mlb'] and the calibration slope jointly. REPORT-ONLY.

    .venv/bin/python scripts/fit_blend_weight.py

Runs against the model_evaluations capture (every game the engine priced, bet
or not). odds_snapshots cannot be used: it records only games that became
picks, a sample selected on |p_final - anchor| — the exact quantity w
controls.

DO NOT PROMOTE A w WITHOUT THE POWER CHECK. This script prints a recovery
table first: planted effective weights re-fitted at the sample size actually
available. If the spread at that n straddles the incumbent, the fit cannot
tell them apart and the correct action is to keep waiting, exactly as the
k_bullpen refusal was the guard working rather than a failure.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.blend import logit, sigmoid                     # noqa: E402
from analysis.joint_fit import fit_logistic, recover_blend_params  # noqa: E402
from config import BLEND_WEIGHTS                              # noqa: E402

# A promoted w must move the effective weight by more than this, in absolute
# terms, AND come from a fit whose recovery spread is tighter than the move.
MIN_ABS_MOVE = 0.05
MAX_RECOVERY_SPREAD = 0.10


def _live_calibration_slope(sport: str) -> float:
    """Platt slope from the shipped map, or 1.0 (identity) if none.

    Read rather than hardcoded: the incumbent effective weight is w*a, and
    a moves every time scripts/fit_calibration.py runs. A literal here
    would silently compare against a slope that is no longer live.
    """
    import json

    from analysis.calibration import CALIBRATION_MAP_DIR
    try:
        payload = json.loads((CALIBRATION_MAP_DIR / f"{sport}.json").read_text())
        return float((payload.get("params") or {}).get("a", 1.0))
    except Exception:
        return 1.0


def load_fit_rows(rows: list[dict]) -> list[dict]:
    """Graded, non-abstaining rows only.

    An abstention carries no model opinion (logit_blend returned the anchor
    untouched), so it cannot inform how much a model opinion is worth.
    """
    return [
        r for r in rows
        if r.get("alpha_raw_home") is not None and r.get("home_win") is not None
    ]


def recovery_at_sample_size(n: int, true_beta2: float, seeds: int = 20) -> list[float]:
    """Re-fit a PLANTED effective weight from n synthetic games, once per seed.

    The spread across seeds is the honest error bar at that sample size.
    """
    recovered = []
    for seed in range(seeds):
        rng = random.Random(1000 + seed)
        xs, ys = [], []
        for _ in range(n):
            anchor = rng.uniform(0.30, 0.70)
            alpha = rng.uniform(0.25, 0.75)
            p = sigmoid(1.0 * logit(anchor) + true_beta2 * logit(alpha))
            xs.append([logit(anchor), logit(alpha)])
            ys.append(1 if rng.random() < p else 0)
        recovered.append(fit_logistic(xs, ys)[2])
    return recovered


def should_promote_w(fitted: float, incumbent: float, spread: float) -> bool:
    """Promote only when the move is real AND the fit can see it.

    Two independent conditions, both required:
      - the move exceeds MIN_ABS_MOVE (it is worth making at all)
      - the recovery spread at this sample size is below MAX_RECOVERY_SPREAD
        and smaller than the move itself (the fit can actually resolve it)
    """
    move = abs(fitted - incumbent)
    if move <= MIN_ABS_MOVE:
        return False
    if spread >= MAX_RECOVERY_SPREAD:
        return False
    return spread < move


def main() -> int:
    from tracker.database import get_model_evaluations

    rows = load_fit_rows(get_model_evaluations())
    incumbent_w = BLEND_WEIGHTS.get("mlb", 0.0)
    incumbent_a = _live_calibration_slope("mlb")
    incumbent_effective = incumbent_w * incumbent_a
    print("=" * 70)
    print("  Joint fit: BLEND_WEIGHTS['mlb'] + calibration slope")
    print("=" * 70)
    print(f"  usable rows (graded, alpha did not abstain): {len(rows):,}")

    if len(rows) < 200:
        print(f"\n  TOO FEW ROWS to fit anything. Keep capturing.")
        print(f"  At ~9 usable games/day that is "
              f"{max(0, (200 - len(rows))) // 9} more day(s) to the floor.")
        return 0

    print("\n  POWER CHECK — recovering a planted effective weight of 0.15")
    print(f"  {'n':>8}  {'recovered':<44}{'spread':>8}")
    spread_at_n = None
    for n in (200, 400, 800, 1600, 3200):
        got = recovery_at_sample_size(n, true_beta2=0.15)
        spread = max(got) - min(got)
        label = ", ".join(f"{v:.3f}" for v in got)
        marker = "  <- our n" if n <= len(rows) < n * 2 else ""
        if marker:
            spread_at_n = spread
        print(f"  {n:>8}  {label:<44}{spread:>8.3f}{marker}")
    if spread_at_n is None:
        spread_at_n = max(got) - min(got)

    xs = [[logit(r["anchor_home"]), logit(r["alpha_raw_home"])] for r in rows]
    ys = [int(r["home_win"]) for r in rows]
    beta = fit_logistic(xs, ys)
    params = recover_blend_params(beta)

    print(f"\n  FIT over {len(rows):,} games")
    print(f"    beta0 (intercept)        {beta[0]:+.4f}")
    print(f"    beta1 (market weight)    {beta[1]:+.4f}"
          f"   -> w = {params['w']:.4f}")
    print(f"    beta2 (model weight)     {beta[2]:+.4f}"
          f"   -> a = {params['a']:.4f}")
    print(f"\n  effective weight (w*a): fitted {params['effective_weight']:.4f} "
          f"vs live {incumbent_effective:.4f} "
          f"(w={incumbent_w:.3f} * a={incumbent_a:.4f})")

    print("\n  VERDICT")
    if params["degenerate"]:
        print("    NO PROMOTION — beta1 >= 1: the fit wants the market to carry "
              "full weight, leaving no room for the model. w and a are "
              "meaningless here.")
    elif should_promote_w(params["effective_weight"], incumbent_effective,
                          spread_at_n):
        print(f"    PROMOTE — set BLEND_WEIGHTS['mlb'] = {params['w']:.3f} and "
              f"re-fit the calibration map with a = {params['a']:.4f}.")
        print("    Update BOTH together; they are one number in production.")
    else:
        print(f"    NO PROMOTION — the move is inside what a {len(rows):,}-row "
              f"sample can resolve (spread {spread_at_n:.3f}).")
        print("    Keep capturing. This refusal is the guard working.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/test_fit_blend_weight.py -q`
Expected: PASS, 6 passed

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add scripts/fit_blend_weight.py tests/test_fit_blend_weight.py
git commit -m "feat: report-only joint w fit, gated on a measured power check"
```

---

## Task 6: Documentation and cross-references

**Files:**
- Modify: `CLAUDE.md`
- Modify: `scripts/backtest_mlb.py:28,706`
- Modify: `docs/superpowers/plans/2026-08-14-calibration-live-pricing.md`

- [ ] **Step 1: Add the command to CLAUDE.md**

Under "Common Commands":

```bash
# Joint fit of blend weight + calibration slope (report-only, needs capture)
python scripts/fit_blend_weight.py
```

Under the `analysis/` section:

```
- `joint_fit.py` — pure logistic regression recovering `w` and the calibration slope together from `model_evaluations`. See `docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md`.
```

- [ ] **Step 2: Update the stale deferral text in backtest_mlb.py**

Replace the `w` deferral note (line ~28 and ~706) with:

```python
# Also NOT evaluated here: the market blend weight w. Historical closing odds
# are unavailable, so the anchor cannot be reconstructed for 2023-2025 and w
# cannot be fitted from this backtest. It is now fitted forward instead, from
# the model_evaluations capture — see scripts/fit_blend_weight.py and
# docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md.
```

- [ ] **Step 3: Close the open question in the calibration plan**

In `2026-08-14-calibration-live-pricing.md`, under "The open question this
creates, stated plainly", append:

```markdown
**Being answered:** see
[2026-08-15-blend-weight-joint-fit.md](2026-08-15-blend-weight-joint-fit.md).
The blocker turned out not to be the fitting method but the capture:
`odds_snapshots` records only games that became picks, a sample selected on
`|p_final − anchor|`. The `model_evaluations` table captures every priced
game, and one logistic regression on `[logit(anchor), logit(alpha_raw)]`
recovers `w` and `a` together.
```

- [ ] **Step 4: Commit**

```bash
git add CLAUDE.md scripts/backtest_mlb.py docs/superpowers/plans/
git commit -m "docs: cross-reference the joint w fit; retire the stale deferral"
```

---

## Task 7 (GATED — do not start until the power check passes)

Applying a fitted `w`. Left unwritten deliberately: the numbers do not exist
yet, and a plan that pre-commits to changing a live pricing constant before
seeing them would be exactly the hand-tuning this repo refuses.

When `scripts/fit_blend_weight.py` prints PROMOTE, that task must:

1. Change `config.py:124` **and** re-fit the calibration map in the same
   commit — they are one number in production (`w·a`), and moving one alone
   double-corrects or under-corrects.
2. Update `tests/test_decision.py:53`, which pins
   `BLEND_WEIGHTS == {"mlb": 0.25}` as a deliberate tripwire.
3. Re-check `tests/test_planted_edge_e2e.py`, which prices its planted edge
   through the live `w`.
4. Record the before/after pick-volume effect, since raising `w` widens
   divergence and produces **more and larger** bets — the asymmetric direction.

---

## Why build the capture anyway

Given §2, it would be fair to ask whether Tasks 1-3 are worth doing if the
`w` payoff is years out. They are, but **not primarily for `w`**:

1. **It is the only measurement of the model as production actually runs it.**
   Every existing number — the calibration map, `k_starter`, the whole
   walk-forward — comes from *reconstructed* history: statsapi rows rebuilt
   after the fact. Nothing has ever scored the live engine's own output
   against reality. A reliability diagram of `p_final` vs outcomes is the
   first honest answer to "is this thing calibrated in production".
2. **It re-fits the calibration map on live data.** The current map is fitted
   on reconstructed alpha. Captured `alpha_raw` is the real thing, and `a` is
   estimable from far fewer rows than `w` (one parameter against a strong
   signal, versus one marginal parameter against a correlated one).
3. **It measures the abstention rate in production**, which is currently
   assumed to be the historical 58% and has never been checked live.
4. **It costs nothing per day** and the data compounds. Not starting is the
   only choice that cannot be reversed.

The honest framing: this is instrumentation with a long payoff, and `w` is the
last of its uses to mature, not the first.

## Open decision: buy the wait down?

| path | cost | what it gets |
|---|---|---|
| Forward capture (this plan) | free | ~1,600 rows/season; trustworthy `w` in 2-4 seasons |
| Historical odds (paid API or free dataset) | money or vetting effort | ~5,240 priceable games **immediately** |
| Accept `w` as a judgement call | free | stop spending effort on a number the data cannot resolve |

The third row is a legitimate answer, not a cop-out. §2 shows `0.127` is inside
the plausible band; precision here may simply not be worth four seasons.

If historical odds are pursued, one caveat dominates the price question. Our
anchor is a **~10:00 ET morning** line: the median power-devigged probability
across sharp books, Pinnacle-led (`config.SHARP_BOOKS`). Historical datasets
publish **opening and closing** lines. Closing lines are sharper than our
morning anchor, so fitting `w` against them credits the market with accuracy
our actual anchor does not have and biases `w` **downward** — systematically
under-weighting the model. Opening lines are the closer proxy. Any `w` fitted
from historical closing odds must carry that bias stated alongside it.
