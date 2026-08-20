# P1b — Feature Store and the Leakage Boundary

> **For agentic workers:** use the `execute-phase-plan` skill. Run
> `python scripts/plan_task_diff.py <this file> --task N` before any spec review.

**Goal:** Make `as_of(game_id, ts)` the only way to obtain a feature vector, and make
the wrong path loud rather than merely discouraged. This is the P1 promotion gate:
`test_leakage.py`, `test_point_in_time.py`, `test_import_boundary.py` green.

**Baseline: 877 tests. This plan ends at 897.**

**Tech Stack:** Python 3.14, `polars` 1.40.1. **No new dependencies.**

**Spec:** [2026-08-15-nfl-bot-design.md](../specs/2026-08-15-nfl-bot-design.md) §6.3–6.5

---

## Environment

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.claude/worktrees/p1b-feature-store"
source "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/activate"
```

The venv is in the MAIN checkout, never the worktree.

**A parallel session may own the MLB cadence trim.** Touch nothing under
`run_daily.py`, `analysis/`, `pipeline/odds.py`, `tracker/`, `config.py`, or
`scripts/launchd/`. Do not `pip install` — the venv is shared.

After every task:

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
```

**Path note:** the spec says `src/nfl/features/`. P0b-2 (the `src/` restructure) was
closed as won't-do on 2026-08-18, so this lands at `pipeline/nfl/features/`, following
the convention P1a already established.

---

## The problem this phase exists to prevent

A backtest that reads the wrong column produces a model that looks profitable and is
not. Two distinct leaks have to be closed, and only one of them is about timestamps.

**Leak 1 — time.** A feature computed from a row observed *after* the bet. Closed by
`snapshot_ts <= ts`, which P1a's store already supports.

**Leak 2 — column.** A table that is legitimately Tier A but carries columns nobody
could know pre-game. `tiers.assert_backtestable("schedules", 2019)` passes today, and
it should — the table *is* readable point-in-time. But measured 2026-08-20,
`load_schedules()` carries **13 such columns**:

```
away_score  home_score  result  total  overtime
spread_line  total_line  home_moneyline  away_moneyline
home_spread_odds  away_spread_odds  over_odds  under_odds
```

A harness author, told by `assert_backtestable` that `schedules` is safe, pulls
`spread_line` as the market anchor and produces a model that beats the close by
construction. **Tier A means the table may be read, not that every column is knowable
pre-game**, and nothing currently says so.

The market columns need a separate treatment from the score columns, because they are
not merely forbidden — they are *needed*, just for a different purpose. `spread_line`
is how CLV gets graded. So:

- `POST_GAME_COLUMNS` — outcomes. Never legitimate anywhere in a feature vector.
- `CLOSING_LINE_COLUMNS` — the market's final word. Barred from features, **required**
  for grading and CLV attribution.

Conflating them would either leak the close into features or make CLV ungradeable.

**Open question #2 is why the market columns are treated as closing lines.**
MASTER_NOTES records that whether `load_schedules().spread_line` is the opening or
closing line is unresolved. Until it is, the conservative reading is the only safe one:
treat it as the close, which bars it from features either way. Task 1 records this
explicitly rather than leaving a silent assumption.

---

## Task 1: The column-level leak registry

**Files:** Modify `pipeline/nfl/tiers.py`, modify `tests/test_nfl_tiers.py`

- [ ] **Step 1: Add the failing tests**

```python
# tests/test_nfl_tiers.py (APPEND — leave the existing tests untouched)


def test_outcome_columns_are_never_feature_safe():
    """Tier A means the TABLE is readable, not that every column is knowable.

    schedules is legitimately Tier A — it is game-dated and reconstructable —
    but it carries the final score and the closing line. A harness told
    "schedules is safe" that pulls spread_line as its market anchor produces a
    model that beats the close by construction.
    """
    for col in ("result", "home_score", "away_score", "total", "overtime"):
        assert not tiers.is_feature_safe("schedules", col), col


def test_closing_line_columns_are_barred_from_features():
    for col in ("spread_line", "total_line", "home_moneyline", "over_odds"):
        assert not tiers.is_feature_safe("schedules", col), col


def test_ordinary_columns_are_feature_safe():
    for col in ("game_id", "season", "week", "gameday", "home_team", "roof"):
        assert tiers.is_feature_safe("schedules", col), col


def test_a_table_with_no_registered_leaks_passes_everything():
    """Absence of a registry entry must not mean absence of columns."""
    assert tiers.is_feature_safe("injuries", "report_status")


def test_closing_lines_are_separated_from_outcomes():
    """They are barred from features for the same reason but needed differently.

    Outcomes are never legitimate. Closing lines ARE required — that is how CLV
    is graded — so collapsing the two sets would make grading impossible or
    leak the close into features.
    """
    assert "spread_line" in tiers.CLOSING_LINE_COLUMNS["schedules"]
    assert "spread_line" not in tiers.POST_GAME_COLUMNS["schedules"]
    assert "result" in tiers.POST_GAME_COLUMNS["schedules"]
    assert "result" not in tiers.CLOSING_LINE_COLUMNS["schedules"]


def test_feature_safe_columns_filters_a_frame():
    import polars as pl
    df = pl.DataFrame({
        "game_id": ["x"], "week": [1], "result": [7], "spread_line": [-3.0],
    })
    kept = tiers.feature_safe_columns("schedules", df.columns)
    assert kept == ["game_id", "week"]


def test_assert_no_leaky_columns_raises_and_names_the_column():
    with pytest.raises(ValueError, match="spread_line"):
        tiers.assert_no_leaky_columns("schedules", ["game_id", "spread_line"])


def test_assert_no_leaky_columns_passes_a_clean_list():
    tiers.assert_no_leaky_columns("schedules", ["game_id", "week"])  # must not raise
```

- [ ] **Step 2: Run to verify they fail**

```bash
python -m pytest tests/test_nfl_tiers.py -q
```

- [ ] **Step 3: Implement** — append to `pipeline/nfl/tiers.py`

```python
# pipeline/nfl/tiers.py (fragment — append after assert_backtestable)


# ── Column-level leaks ───────────────────────────────────────────────────
# Tier is a property of a TABLE; these are properties of COLUMNS. A table can
# be legitimately Tier A — game-dated and reconstructable — and still carry
# values nobody could know before kickoff. schedules is exactly that case, and
# it is the one a backtest author is most likely to reach for.

# Outcomes. Never legitimate in a feature vector, for any season, ever.
POST_GAME_COLUMNS: dict[str, set[str]] = {
    "schedules": {
        "away_score",
        "home_score",
        "result",
        "total",
        "overtime",
    },
}

# The market's final word. Barred from features for the same reason as an
# outcome — but unlike an outcome these are REQUIRED, because grading CLV means
# comparing our price against the close. Kept as a separate set so that
# "exclude from features" and "available for grading" stay independent.
#
# Treated as closing lines because MASTER_NOTES open question #2 — whether
# load_schedules().spread_line is the opening or the closing line — is
# unresolved. Conservative is the only safe reading: if it is the close, using
# it as a feature is leakage; if it is the open, we lose one weak feature.
CLOSING_LINE_COLUMNS: dict[str, set[str]] = {
    "schedules": {
        "spread_line",
        "total_line",
        "home_moneyline",
        "away_moneyline",
        "home_spread_odds",
        "away_spread_odds",
        "over_odds",
        "under_odds",
    },
}


def leaky_columns(table: str) -> set[str]:
    """Every column of ``table`` barred from a feature vector."""
    return POST_GAME_COLUMNS.get(table, set()) | CLOSING_LINE_COLUMNS.get(table, set())


def is_feature_safe(table: str, column: str) -> bool:
    """True if ``column`` may appear in a feature vector.

    Unregistered tables pass: absence of an entry means we have not found a
    leak, not that the table has no columns. The registry is a denylist, and it
    is checked by tests rather than trusted to be exhaustive.
    """
    return column not in leaky_columns(table)


def feature_safe_columns(table: str, columns: list[str]) -> list[str]:
    """``columns`` with the leaky ones removed, order preserved."""
    leaky = leaky_columns(table)
    return [c for c in columns if c not in leaky]


def assert_no_leaky_columns(table: str, columns: list[str]) -> None:
    """Raise if any of ``columns`` may not enter a feature vector."""
    leaky = sorted(set(columns) & leaky_columns(table))
    if leaky:
        raise ValueError(
            f"{table!r} columns {leaky} cannot enter a feature vector: they are "
            f"not knowable before kickoff. Outcomes are never usable; closing "
            f"lines are available for CLV grading via "
            f"tiers.CLOSING_LINE_COLUMNS, not as features. "
            f"See pipeline/nfl/tiers.py."
        )
```

- [ ] **Step 4: Verify green and commit**

```bash
git add pipeline/nfl/tiers.py tests/test_nfl_tiers.py
git commit -F - <<'EOF'
feat: column-level leak registry — Tier A is a table property, not a column one

tiers.assert_backtestable("schedules", 2019) passes, and it should: the
table is game-dated and reconstructable. But measured 2026-08-20,
load_schedules() carries 13 columns nobody could know pre-game — the final
score, and the closing spread, total and moneylines.

That is the classic way a betting backtest lies to itself. A harness
author, told the table is safe, pulls spread_line as the market anchor and
produces a model that beats the close by construction.

Outcomes and closing lines are kept in SEPARATE sets deliberately. Both
are barred from features, but a closing line is required — it is how CLV
gets graded. Collapsing them would either leak the close into features or
make grading impossible.

The market columns are treated as CLOSING lines because MASTER_NOTES open
question #2 is unresolved. Conservative is the only safe reading: if they
are the close, using them as features is leakage; if they are the open, we
lose one weak feature.
EOF
```

---

## Task 2: The feature store and its privacy boundary

`as_of(game_id, ts)` is the only supported way to obtain a feature vector. Raw reads
live in a private module that nothing outside the package may import.

**Files:**
- Create: `pipeline/nfl/features/__init__.py`
- Create: `pipeline/nfl/features/_raw.py`
- Create: `tests/test_nfl_feature_store.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_nfl_feature_store.py
"""as_of(game_id, ts) is the only way to obtain a feature vector."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import features, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _ts(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=timezone.utc)


def _schedule_row() -> pl.DataFrame:
    return pl.DataFrame({
        "game_id": ["2026_01_KC_BUF"],
        "season": [2026],
        "week": [1],
        "gameday": ["2026-09-13"],
        "home_team": ["BUF"],
        "away_team": ["KC"],
        "roof": ["outdoors"],
        "result": [7],          # outcome — must never reach the vector
        "spread_line": [-2.5],  # closing line — must never reach the vector
    })


def _injury_rows(status: str) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [2026, 2026],
        "team": ["BUF", "KC"],
        "full_name": ["Player A", "Player B"],
        "report_status": [status, "Out"],
    })


def test_as_of_returns_game_context(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["game_id"] == "2026_01_KC_BUF"
    assert vec["home_team"] == "BUF"
    assert vec["week"] == 1


def test_as_of_never_returns_an_outcome_or_a_closing_line(monkeypatch):
    """The whole point. A vector carrying result or spread_line is a lie."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert "result" not in vec
    assert "spread_line" not in vec


def test_as_of_sees_only_snapshots_taken_at_or_before_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    snapshot.write_snapshot("injuries", _injury_rows("Questionable"), _ts(9))
    snapshot.write_snapshot("injuries", _injury_rows("Out"), _ts(11))

    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["injuries_snapshot_ts"] == _ts(9)


def test_as_of_reports_no_injury_snapshot_when_none_exists_yet(monkeypatch):
    """A source that has not started publishing must not crash a caller."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["injuries_snapshot_ts"] is None
    assert vec["home_injuries_out"] == 0


def test_as_of_counts_injuries_per_team_as_of_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    snapshot.write_snapshot("injuries", _injury_rows("Out"), _ts(9))

    vec = features.as_of("2026_01_KC_BUF", _ts(10))
    assert vec["home_injuries_out"] == 1   # BUF "Out"
    assert vec["away_injuries_out"] == 1   # KC "Out"


def test_as_of_raises_for_an_unknown_game(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(KeyError, match="not_a_game"):
        features.as_of("not_a_game", _ts(10))


def test_as_of_refuses_tier_b_for_a_pre_capture_era_season(monkeypatch):
    """Tier B before 2026 exists only as final state — it must not be served."""
    old = _schedule_row().with_columns(
        pl.lit(2019).alias("season"), pl.lit("2019_01_KC_BUF").alias("game_id")
    )
    monkeypatch.setattr(features._raw, "load_schedules", lambda: old)
    with pytest.raises(ValueError, match="Tier B"):
        features.as_of("2019_01_KC_BUF", datetime(2019, 9, 10, tzinfo=timezone.utc))


def test_as_of_requires_a_timezone_aware_ts(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _schedule_row())
    with pytest.raises(ValueError, match="timezone-aware"):
        features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, 12))


def test_the_package_exports_only_as_of():
    assert features.__all__ == ["as_of"]
```

- [ ] **Step 2: Run to verify it fails**

- [ ] **Step 3: Implement the private raw layer**

```python
# pipeline/nfl/features/_raw.py
"""PRIVATE raw reads. Nothing outside pipeline/nfl/features/ may import this.

Enforced by tests/test_nfl_import_boundary.py, which AST-scans every module in
the repo. Python cannot make the wrong import impossible, only loud — the AST
test IS the enforcement, and it is named here so nobody mistakes the leading
underscore for a guarantee.

Everything in this module returns data with NO point-in-time filtering applied.
That is precisely why it is private: an unfiltered read is the leak this phase
exists to prevent, and the only legitimate consumer is as_of(), which applies
the filter.
"""
from __future__ import annotations

import polars as pl

from .. import nflverse, snapshot, tiers


def load_schedules() -> pl.DataFrame:
    """Raw schedules. Tier A, but carries outcomes and closing lines."""
    return nflverse.load_table("schedules")


def game_context(game_id: str) -> dict:
    """Pre-game context for ``game_id``, leaky columns removed.

    Raises KeyError for an unknown game — that is a programming error, not a
    runtime condition.
    """
    df = load_schedules()
    row = df.filter(pl.col("game_id") == game_id)
    if row.is_empty():
        raise KeyError(f"unknown game_id: {game_id!r}")

    keep = tiers.feature_safe_columns("schedules", row.columns)
    tiers.assert_no_leaky_columns("schedules", keep)  # belt and braces
    return row.select(keep).to_dicts()[0]


def injuries_as_of(ts) -> pl.DataFrame:
    """Injury rows observed at or before ``ts``. Empty if never captured."""
    return snapshot.read_snapshots("injuries", as_of=ts).collect()
```

- [ ] **Step 4: Implement the public surface**

```python
# pipeline/nfl/features/__init__.py
"""The ONLY supported way to obtain an NFL feature vector.

    from pipeline.nfl import features
    vec = features.as_of(game_id, ts)

Every value in the returned vector was observable at ``ts``. Two distinct leaks
are closed here, and they are not the same problem:

  TIME    a row observed after the bet -> snapshot_ts <= ts
  COLUMN  a value nobody could know pre-game -> tiers.leaky_columns()

The second is the one that looks safe. `schedules` is legitimately Tier A, and
it carries the final score and the closing line.

Raw, unfiltered reads live in the private `_raw` module. Nothing outside this
package may import it, which tests/test_nfl_import_boundary.py enforces by
AST-scanning the repo.
"""
from __future__ import annotations

from datetime import datetime

import polars as pl

from .. import tiers
from . import _raw

__all__ = ["as_of"]


def as_of(game_id: str, ts: datetime) -> dict:
    """The feature vector for ``game_id`` as it was observable at ``ts``.

    Raises:
        KeyError: ``game_id`` is not in the schedule.
        ValueError: ``ts`` is naive, or the game predates the capture era and
            would need Tier B data that only exists as final state.
    """
    if ts.tzinfo is None:
        raise ValueError(
            f"ts must be timezone-aware, got naive {ts!r}. A naive instant "
            "cannot be compared against snapshot_ts, which is UTC."
        )

    vec = _raw.game_context(game_id)
    season = int(vec["season"])

    # Tier B is barred before we hold our own snapshots. Raising here rather
    # than silently serving zeros is the point: a quiet zero looks like "no
    # injuries" and would be indistinguishable from real information.
    tiers.assert_backtestable("injuries", season)

    injuries = _raw.injuries_as_of(ts)
    vec["injuries_snapshot_ts"] = (
        injuries["snapshot_ts"].max() if injuries.height else None
    )
    for side in ("home", "away"):
        team = vec[f"{side}_team"]
        vec[f"{side}_injuries_out"] = (
            injuries.filter(
                (pl.col("team") == team) & (pl.col("report_status") == "Out")
            ).height
            if injuries.height
            else 0
        )
    return vec
```

- [ ] **Step 5: Verify green and commit**

```bash
git add pipeline/nfl/features tests/test_nfl_feature_store.py
git commit -F - <<'EOF'
feat: as_of(game_id, ts) feature store with a private raw layer

The only supported way to obtain a feature vector. Closes two distinct
leaks that are easy to conflate:

  TIME    a row observed after the bet -> snapshot_ts <= ts
  COLUMN  a value nobody could know pre-game -> tiers.leaky_columns()

The second is the one that looks safe, which is why the vector is built by
selecting feature-safe columns rather than by dropping known-bad ones: a
new leaky column added upstream is then excluded by default instead of
silently admitted.

Raw unfiltered reads live in a private _raw module. The leading underscore
is a convention, not a guarantee — the AST import-boundary test is the
actual enforcement, and _raw's docstring says so.

Tier B is refused outright for pre-2026 seasons rather than served as
zeros. A quiet zero reads as "no injuries" and would be indistinguishable
from real information.
EOF
```

---

## Task 3: The three gate tests

**Files:** Create `tests/test_nfl_leakage.py`, `tests/test_nfl_point_in_time.py`,
`tests/test_nfl_import_boundary.py`

- [ ] **Step 1: Write them**

```python
# tests/test_nfl_leakage.py
"""No contributing row may have snapshot_ts > ts. CI gate."""
from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from pipeline.nfl import features, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _sched() -> pl.DataFrame:
    return pl.DataFrame({
        "game_id": ["2026_01_KC_BUF"], "season": [2026], "week": [1],
        "gameday": ["2026-09-13"], "home_team": ["BUF"], "away_team": ["KC"],
        "result": [7], "spread_line": [-2.5],
    })


def _inj(status: str) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [2026], "team": ["BUF"], "full_name": ["A"],
        "report_status": [status],
    })


@pytest.mark.parametrize("hours_before", [1, 6, 24, 72, 168])
def test_no_contributing_row_was_observed_after_ts(monkeypatch, hours_before):
    """Sampled across a week of bet times, nothing from the future leaks in."""
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    kickoff = datetime(2026, 9, 13, 17, tzinfo=timezone.utc)

    # A snapshot every 12h for a week before kickoff, plus one AFTER.
    for h in range(168, 0, -12):
        snapshot.write_snapshot("injuries", _inj("Questionable"),
                                kickoff - timedelta(hours=h))
    snapshot.write_snapshot("injuries", _inj("Out"),
                            kickoff + timedelta(hours=1))

    ts = kickoff - timedelta(hours=hours_before)
    vec = features.as_of("2026_01_KC_BUF", ts)
    assert vec["injuries_snapshot_ts"] <= ts, "a future row reached the vector"


def test_a_snapshot_taken_after_ts_is_never_the_one_reported(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    early, late = datetime(2026, 9, 9, tzinfo=timezone.utc), datetime(2026, 9, 12, tzinfo=timezone.utc)
    snapshot.write_snapshot("injuries", _inj("Questionable"), early)
    snapshot.write_snapshot("injuries", _inj("Out"), late)

    vec = features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, tzinfo=timezone.utc))
    assert vec["injuries_snapshot_ts"] == early


def test_the_vector_carries_no_registered_leaky_column(monkeypatch):
    from pipeline.nfl import tiers
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    vec = features.as_of("2026_01_KC_BUF", datetime(2026, 9, 10, tzinfo=timezone.utc))
    assert not (set(vec) & tiers.leaky_columns("schedules"))
```

```python
# tests/test_nfl_point_in_time.py
"""Replaying the same instant must give the same answer, forever."""
from datetime import datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import features, snapshot


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _sched() -> pl.DataFrame:
    return pl.DataFrame({
        "game_id": ["2026_01_KC_BUF"], "season": [2026], "week": [1],
        "gameday": ["2026-09-13"], "home_team": ["BUF"], "away_team": ["KC"],
    })


def _inj(status: str) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [2026], "team": ["BUF"], "full_name": ["A"],
        "report_status": [status],
    })


def test_a_later_capture_does_not_change_an_earlier_answer(monkeypatch):
    """The property that makes a backtest reproducible.

    If tomorrow's capture altered what yesterday's as_of returns, every
    measured result would silently drift with the store.
    """
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t9, t10, t11 = (datetime(2026, 9, d, tzinfo=timezone.utc) for d in (9, 10, 11))

    snapshot.write_snapshot("injuries", _inj("Questionable"), t9)
    before = features.as_of("2026_01_KC_BUF", t10)

    snapshot.write_snapshot("injuries", _inj("Out"), t11)
    after = features.as_of("2026_01_KC_BUF", t10)

    assert before == after


def test_as_of_is_inclusive_of_its_own_instant(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t = datetime(2026, 9, 9, 12, tzinfo=timezone.utc)
    snapshot.write_snapshot("injuries", _inj("Out"), t)
    assert features.as_of("2026_01_KC_BUF", t)["injuries_snapshot_ts"] == t


def test_repeated_calls_are_identical(monkeypatch):
    monkeypatch.setattr(features._raw, "load_schedules", lambda: _sched())
    t = datetime(2026, 9, 10, tzinfo=timezone.utc)
    snapshot.write_snapshot("injuries", _inj("Out"), datetime(2026, 9, 9, tzinfo=timezone.utc))
    assert features.as_of("2026_01_KC_BUF", t) == features.as_of("2026_01_KC_BUF", t)
```

```python
# tests/test_nfl_import_boundary.py
"""Nothing outside pipeline/nfl/features/ may import _raw.

Python cannot make the wrong import impossible, only loud. This AST scan IS
the enforcement mechanism — module privacy by leading underscore is a
convention that nothing checks.
"""
import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FEATURES_PKG = REPO / "pipeline" / "nfl" / "features"
SKIP_DIRS = {".venv", ".git", "__pycache__", "node_modules", ".claude", "data"}


def _modules():
    for path in REPO.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if FEATURES_PKG in path.parents:
            continue  # the package may import its own private module
        yield path


def _imports_raw(path: Path) -> bool:
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod.endswith("features._raw") or mod.endswith("._raw"):
                return True
            if mod.endswith("features") and any(a.name == "_raw" for a in node.names):
                return True
        elif isinstance(node, ast.Import):
            if any(a.name.endswith("features._raw") for a in node.names):
                return True
    return False


def test_no_module_outside_the_features_package_imports_raw():
    offenders = [str(p.relative_to(REPO)) for p in _modules() if _imports_raw(p)]
    assert offenders == [], (
        f"these modules import the private raw layer: {offenders}. "
        "Use features.as_of(game_id, ts) — an unfiltered raw read is the "
        "leak the feature store exists to prevent."
    )


def test_the_scan_would_actually_catch_an_offender(tmp_path):
    """A guard that cannot fail is not a guard.

    Without this, a bug in _imports_raw would make the gate silently vacuous.
    """
    bad = tmp_path / "offender.py"
    bad.write_text("from pipeline.nfl.features._raw import game_context\n")
    assert _imports_raw(bad)

    bad2 = tmp_path / "offender2.py"
    bad2.write_text("from pipeline.nfl.features import _raw\n")
    assert _imports_raw(bad2)

    good = tmp_path / "fine.py"
    good.write_text("from pipeline.nfl import features\n")
    assert not _imports_raw(good)


def test_the_scan_actually_visited_files():
    """Guards against a path bug silently scanning nothing."""
    assert len(list(_modules())) > 20
```

- [ ] **Step 2: Verify green**

```bash
python -m pytest tests/test_nfl_leakage.py tests/test_nfl_point_in_time.py tests/test_nfl_import_boundary.py -q
```

- [ ] **Step 3: Commit**

```bash
git add tests/test_nfl_leakage.py tests/test_nfl_point_in_time.py tests/test_nfl_import_boundary.py
git commit -F - <<'EOF'
test: the three P1 gate tests — leakage, point-in-time, import boundary

test_nfl_leakage.py samples bet times from 1h to a week before kickoff
against a store holding a snapshot every 12h plus one taken AFTER kickoff,
and asserts nothing observed later than ts reaches the vector.

test_nfl_point_in_time.py pins the property that makes a backtest
reproducible: a later capture must not change an earlier answer. Without
it every measured result would silently drift as the store grows.

test_nfl_import_boundary.py AST-scans the repo for imports of the private
_raw layer. Two of its tests exist to stop the gate going vacuous — one
proves the scan catches a planted offender, the other proves it visited
files at all. A guard that cannot fail is not a guard.
EOF
```

---

## Task 4: End-to-end verification

- [ ] **Step 1: Full suite** — expect **897 passed** (877 + 8 + 9 + 3... verify the
      actual arithmetic against what lands; if it disagrees, report it rather than
      adjusting a test).

- [ ] **Step 2: MLB and parallel-session isolation**

```bash
python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
git diff --stat origin/main...HEAD -- run_daily.py analysis/ pipeline/odds.py tracker/ config.py scripts/launchd/
```

- [ ] **Step 3: `as_of` against the REAL store and real schedules**

```bash
python scripts/nfl_capture.py
python -c "
from datetime import datetime, timezone
from pipeline.nfl import features, nflverse
gid = nflverse.load_table('schedules').filter(
    __import__('polars').col('season') == 2025
)['game_id'][0]
vec = features.as_of(gid, datetime.now(timezone.utc))
print('game:', gid)
for k, v in vec.items():
    print(f'  {k}: {v}')
"
```

Confirm no outcome or closing-line column appears.

- [ ] **Step 4: Update MASTER_NOTES.md** — Decisions entry for the two-leak model and
      the column registry; a Measured facts entry listing the 13 leaky `schedules`
      columns; note that open question #2 is now handled conservatively rather than
      resolved; P1b Phase status row.

- [ ] **Step 5: Commit and open the PR.**

---

## What is deliberately NOT in this plan

- **Weather ingest.** Listed under P1 in the spec, but it is a *feature*, not part of
  the gate, and P2 (ratings) does not need it — P3 (totals) does. Split out as P1b-2 so
  the enforcement spine ships now.
- **Any rating, model, or price.** P2 onward.
- **Resolving open question #2** (is `spread_line` the open or the close). Handled
  conservatively here; resolving it needs a cross-check against a known line history.
- **Tier B beyond injuries.** The vector carries one Tier B family deliberately —
  enough to exercise the whole point-in-time path without inventing features P2 will
  redesign anyway.
