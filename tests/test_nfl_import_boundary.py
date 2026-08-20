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
