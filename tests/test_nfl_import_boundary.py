"""Nothing outside pipeline/nfl/features/ may TOUCH _raw.

Python cannot make the wrong access impossible, only loud. This AST scan IS
the enforcement mechanism — module privacy by leading underscore is a
convention that nothing checks.

It covers attribute access as well as imports, because `features/__init__.py`
does `from . import _raw` and so publishes `_raw` as a package attribute:
`features._raw.load_schedules()` is a fully unfiltered read that no import
statement announces. That is the EASIER wrong path, not an exotic one — this
suite's own fixtures reach for it to monkeypatch.

tests/ is exempt for exactly that reason: a test that patches _raw is
substituting a stub, not reading raw data. Production code has no such excuse.
"""
import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
FEATURES_PKG = REPO / "pipeline" / "nfl" / "features"
SKIP_DIRS = {".venv", ".git", "__pycache__", "node_modules", ".claude", "data"}
# Tests legitimately reference _raw to monkeypatch it — that substitutes a
# stub rather than reading unfiltered data. Kept narrow and explicit so the
# exemption cannot quietly widen.
EXEMPT_DIRS = {"tests"}


def _modules():
    for path in REPO.rglob("*.py"):
        # Parts relative to REPO, not the absolute path. This repo runs its
        # development sessions from parallel worktrees under
        # .claude/worktrees/<branch> (measured: 10 checked out at once while
        # writing this test), so REPO itself sits inside an ancestor
        # literally named ".claude". Filtering on the absolute path's parts
        # then matches SKIP_DIRS' ".claude" entry for every single file,
        # silently scanning nothing — exactly the failure
        # test_the_scan_actually_visited_files exists to catch, and it does.
        # Relative parts only see directories that are actually inside the
        # repo (a real .claude/ subdirectory, .venv/, etc.), which is what
        # SKIP_DIRS means, and is unaffected when run from the main checkout.
        if any(part in SKIP_DIRS for part in path.relative_to(REPO).parts):
            continue
        if FEATURES_PKG in path.parents:
            continue  # the package may import its own private module
        yield path


def _production_modules():
    """Modules held to the full rule, including attribute access."""
    for path in _modules():
        if set(path.relative_to(REPO).parts) & EXEMPT_DIRS:
            continue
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


def _touches_raw(path: Path) -> bool:
    """Imports OR attribute access — `features._raw.anything`."""
    if _imports_raw(path):
        return True
    try:
        tree = ast.parse(path.read_text(), filename=str(path))
    except SyntaxError:
        return False
    return any(
        isinstance(n, ast.Attribute) and n.attr == "_raw" for n in ast.walk(tree)
    )


def test_no_production_module_touches_raw_even_without_importing_it():
    """features._raw.load_schedules() is an unfiltered read with no import.

    The import-only scan cannot see it, and it is the easier wrong path — the
    package publishes _raw as an attribute via `from . import _raw`.
    """
    offenders = [
        str(p.relative_to(REPO)) for p in _production_modules() if _touches_raw(p)
    ]
    assert offenders == [], (
        f"these modules reach into the private raw layer: {offenders}. "
        "Use features.as_of(game_id, ts)."
    )


def test_the_attribute_scan_catches_what_the_import_scan_misses(tmp_path):
    sneaky = tmp_path / "sneaky.py"
    sneaky.write_text(
        "from pipeline.nfl import features\n"
        "df = features._raw.load_schedules()\n"
    )
    assert not _imports_raw(sneaky), "import scan should miss this"
    assert _touches_raw(sneaky), "attribute scan must catch it"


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
