"""Invariants over the committed launchd job definitions.

These are guard tests, not behavior tests: every assertion corresponds to a way
this repo has actually taken production down, or plausibly could. launchd reads
these plists verbatim and a bad one fails SILENTLY — the job dies before it can
log anything. Nothing else in the suite looks at these files.
"""
from __future__ import annotations

import os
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
    schedule = data["StartCalendarInterval"]
    for key in ("Hour", "Minute"):
        assert isinstance(schedule.get(key), int), (
            f"{path.name} declares {key}={schedule.get(key)!r}. launchd wants an "
            f"integer; plistlib and `plutil -lint` both accept <string> without "
            f"complaint, so a quoted number schedules nothing and reports nothing."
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
    """Two passes on the same hour would race for one day's credit allowance.

    The path is normalized before comparison. An exact string compare let any
    other spelling of the same file — "./run_daily.py", "scripts/../run_daily.py",
    or a case variant on case-insensitive APFS — skip its plist silently, which
    exempted a real collision while the suite stayed green.
    """
    hours: dict[int, str] = {}
    for path in _plist_paths():
        data = _load(path)
        args = data["ProgramArguments"]
        assert len(args) >= 2, f"{path.name} needs an interpreter and a script"
        relative = _repo_relative(args[1])
        assert relative, (
            f"{path.name} script path {args[1]!r} does not contain "
            f"{CHECKOUT_DIR_NAME!r} — cannot tell which entrypoint it runs."
        )
        if os.path.normpath(relative).casefold() != "run_daily.py":
            continue
        hour = data["StartCalendarInterval"]["Hour"]
        assert hour not in hours, (
            f"{path.name} and {hours[hour]} both run run_daily.py at "
            f"{hour:02d}:00 — they race for the same daily credit allowance."
        )
        hours[hour] = path.name
    assert len(hours) >= 2, "expected at least two scheduled run_daily.py passes"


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


def test_the_installer_derives_its_labels_instead_of_hardcoding_them():
    """A hand-maintained label list silently orphans jobs on uninstall.

    That is what happened to close-capture before 2026-07-17, and by
    2026-08-21 the same list had drifted again — it omitted both
    com.amilli.nfl-capture and com.amilli.nfl-futures, so an --uninstall would
    have left two NFL jobs running with no plist behind them.
    """
    src = (Path(__file__).resolve().parents[1] / "scripts" / "install_launchd.sh").read_text()
    assert 'LABELS+=("$(basename "$_p" .plist)")' in src, (
        "install_launchd.sh must derive LABELS from the plist files"
    )
    # And must not carry a hardcoded list alongside it.
    assert "LABELS=(\n    com.amilli." not in src


def test_the_installer_refuses_to_run_from_a_worktree():
    """Installing from a worktree installs whatever THAT branch holds.

    Measured 2026-08-21: a copy run from a stale worktree reinstalled a
    superseded 09:00 schedule and silently skipped a plist the branch predated.
    """
    src = (Path(__file__).resolve().parents[1] / "scripts" / "install_launchd.sh").read_text()
    assert '[ "$SCRIPT_DIR" != "$PROJECT_ROOT/scripts" ]' in src


# ── Close capture must be able to reach day games ───────────────────────────
#
# Measured 2026-09-07: of the 10 MLB bets ever placed, the 4 with NO closing
# line are exactly the 4 day games (first pitch 13:36-14:11 ET); all 6 with a
# closing line are night games (19:16-21:41 ET). The single close-capture pass
# fires 15:45 local = 18:45 ET, by which time a day game is over and the book
# has pulled the market. CLV was therefore missing on 40% of bets, and the
# missing 40% was a SELECTED subset, not a random one.

def _close_capture_plists() -> list[Path]:
    return [
        p for p in _plist_paths()
        if "capture_closing.py" in " ".join(_load(p)["ProgramArguments"])
    ]


def test_a_close_capture_pass_runs_early_enough_for_day_games():
    """At least one pass must fire before the earliest MLB first pitch.

    Local clock is MST; in EDT months ET = local + 3h. The earliest MLB start
    is ~12:05 ET = 09:05 local, so a qualifying pass must run before 09:00.
    """
    hours = [
        _load(p)["StartCalendarInterval"]["Hour"] for p in _close_capture_plists()
    ]
    assert hours, "no close-capture job is installed at all"
    assert min(hours) < 9, (
        f"earliest close capture is {min(hours)}:xx local "
        f"(= {min(hours) + 3}:xx ET) — a 12:05 ET day game is already underway"
    )


def test_a_close_capture_pass_still_runs_late_enough_for_night_games():
    hours = [
        _load(p)["StartCalendarInterval"]["Hour"] for p in _close_capture_plists()
    ]
    assert max(hours) >= 15, "no pass covers night games (first pitch ~19:00 ET+)"


def test_the_close_reserve_covers_every_close_capture_pass():
    """The coupling that would silently starve the new pass.

    ODDS_CLOSE_RESERVE is per sport per DAY, and each capture pass spends one
    call. A reserve smaller than the number of passes means the last pass
    finds nothing left, stores nothing, and raises nothing — which is exactly
    how close-capture was starved once before (MASTER_NOTES 2026-08-16).
    """
    from config import ODDS_CLOSE_RESERVE

    assert ODDS_CLOSE_RESERVE >= len(_close_capture_plists()), (
        f"{len(_close_capture_plists())} close passes but reserve is "
        f"{ODDS_CLOSE_RESERVE} — the later pass gets no allowance"
    )
