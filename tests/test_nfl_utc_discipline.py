"""RULE: NFL code may not read a naive clock.

This is a rule, not a note, because the same bug has now shipped three times:

  P1a-3  read_snapshots() compared a UTC snapshot_date against as_of.date(),
         the LOCAL date — silently dropping rows in any negative-offset zone.
         Measured: a Saturday-evening capture vanished from a Sunday-evening
         Eastern read, exactly the inactives window the store exists for.
  P1a-3  write_snapshot() derived snapshot_date from the caller's local date
         while the read path compared it as UTC.
  P2b-0  the futures cadence compared a UTC snapshot_date against
         date.today() — an evening capture stamped tomorrow, so the next
         day's run would have been skipped, halving the preseason rate.

Every one originated in a naive clock read. This machine runs MST (UTC-7), so
a negative offset is the DEFAULT here, not an exotic case — and every failure
was silent.

The rule: in NFL code, get the time in UTC or not at all.

    datetime.now(timezone.utc)      yes
    datetime.now()                  no — local
    datetime.utcnow()               no — naive despite the name, and deprecated
    date.today()                    no — local

MLB code is deliberately OUT of scope. It is live, and its launchd jobs run on
the Mac's local clock by design, so a local date is correct there.
"""
import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

# NFL surfaces this rule governs. Anything reading or writing the snapshot
# store, whose dates are UTC, belongs here.
NFL_PATHS = (
    "pipeline/nfl",
    "analysis/nfl",
    "scripts/nfl_capture.py",
    "scripts/nfl_backfill.py",
    "scripts/nfl_futures_capture.py",
    "scripts/nfl_walkforward.py",
    "scripts/fit_nfl_state.py",
    "scripts/nfl_margin_fit.py",
    "scripts/nfl_distribution_fit.py",
    "scripts/nfl_total_fit.py",
    "scripts/nfl_joint_fit.py",
    "scripts/nfl_diagnosis.py",
)

BANNED = {
    "today": "date.today() is LOCAL — use datetime.now(timezone.utc).date()",
    "utcnow": "datetime.utcnow() is naive despite the name, and deprecated",
}


def _nfl_modules() -> list[Path]:
    out: list[Path] = []
    for rel in NFL_PATHS:
        p = REPO / rel
        if p.is_dir():
            out.extend(sorted(p.rglob("*.py")))
        elif p.exists():
            out.append(p)
    return out


def naive_clock_reads(source: str) -> list[tuple[int, str]]:
    """(line, reason) for every naive clock read in ``source``."""
    hits: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name in BANNED and not node.args and not node.keywords:
            hits.append((node.lineno, BANNED[name]))
        elif name == "now" and not node.args and not node.keywords:
            hits.append((
                node.lineno,
                "datetime.now() with no tz is LOCAL — pass timezone.utc",
            ))
    return hits


def test_no_nfl_module_reads_a_naive_clock():
    offenders: list[str] = []
    for path in _nfl_modules():
        for line, reason in naive_clock_reads(path.read_text()):
            offenders.append(f"{path.relative_to(REPO)}:{line} — {reason}")
    assert offenders == [], (
        "NFL code must read the clock in UTC. The snapshot store stamps dates "
        "in UTC, so a local read compares two different calendars and drops "
        "data silently — this has shipped three times.\n  "
        + "\n  ".join(offenders)
    )


@pytest.mark.parametrize("snippet,should_flag", [
    ("from datetime import date\nx = date.today()\n", True),
    ("from datetime import datetime\nx = datetime.now()\n", True),
    ("from datetime import datetime\nx = datetime.utcnow()\n", True),
    ("import datetime as dt\nx = dt.datetime.now()\n", True),
    ("from datetime import datetime, timezone\nx = datetime.now(timezone.utc)\n", False),
    ("from datetime import datetime, timezone\n"
     "x = datetime.now(timezone.utc).date()\n", False),
    ("x = some.now(tz)\n", False),
])
def test_the_rule_can_actually_fail(snippet, should_flag):
    """A guard that cannot fail is not a guard.

    Currently zero NFL modules violate the rule, so without this the whole
    check would pass vacuously and a bug in the scanner would be invisible.
    """
    assert bool(naive_clock_reads(snippet)) is should_flag


def test_the_rule_actually_scanned_files():
    """Guards against a path typo silently governing nothing."""
    mods = _nfl_modules()
    assert len(mods) >= 10, f"only found {len(mods)} NFL modules — check NFL_PATHS"
    names = {m.name for m in mods}
    assert {"snapshot.py", "market.py", "ratings.py"} <= names
