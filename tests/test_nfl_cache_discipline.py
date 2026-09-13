"""RULE: an NFL entry point that loads nflverse must use the SHARED disk cache.

nflreadpy defaults to `cache_mode="memory"`, which keeps every loaded frame in
a module-level dict for 24 hours — resident long after the caller drops it.
Measured 2026-08-21 on eight seasons of pbp: 0.80 GB still pinned after
`del df`, against 0.00 GB on filesystem. Full history is 2.59 GB, and this
repo runs several loaders at once, which is how a 16 GB machine reached
"your system has run out of application memory".

The larger everyday effect is that a memory cache is per-process, so every run
re-downloads: 40.2 s then 35.7 s across two processes, against 36.4 s then
0.5 s on disk.

This is a rule and not a note for the same reason the UTC rule is: it is one
line, it is invisible when missing, and the failure is silent — a script that
forgets it simply runs slower and eats more RAM, and nothing says so.
"""
import ast
from pathlib import Path

import pytest

from pipeline.nfl import nflverse

REPO = Path(__file__).resolve().parents[1]

# Entry points that load nflverse data and therefore must opt in. A script that
# only reads our own store (backup_nfl_store) or a different API entirely
# (nfl_futures_capture, which talks to The Odds API) is not listed.
MUST_USE_SHARED_CACHE = (
    "scripts/nfl_capture.py",
    "scripts/nfl_backfill.py",
    "scripts/nfl_walkforward.py",
    "scripts/fit_nfl_state.py",
    "scripts/nfl_margin_fit.py",
    "scripts/nfl_distribution_fit.py",
    "scripts/nfl_total_fit.py",
    "scripts/nfl_joint_fit.py",
    "scripts/nfl_diagnosis.py",
)


def calls_use_shared_cache(source: str) -> bool:
    """True if ``source`` calls use_shared_cache() anywhere."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
            if name == "use_shared_cache":
                return True
    return False


@pytest.mark.parametrize("script", MUST_USE_SHARED_CACHE)
def test_every_nflverse_entry_point_opts_into_the_shared_cache(script):
    path = REPO / script
    assert path.exists(), f"{script} is listed in the rule but does not exist"
    assert calls_use_shared_cache(path.read_text()), (
        f"{script} loads nflverse data but never calls "
        "nflverse.use_shared_cache(). Without it the process pins every frame "
        "it loads in RAM for 24 hours and re-downloads them next run."
    )


@pytest.mark.parametrize("snippet,should_flag", [
    ("nflverse.use_shared_cache()\n", True),
    ("from pipeline.nfl.nflverse import use_shared_cache\nuse_shared_cache()\n", True),
    ("import nflreadpy as nfl\nnfl.load_pbp()\n", False),
    ("# nflverse.use_shared_cache()\n", False),
])
def test_the_rule_can_actually_fail(snippet, should_flag):
    """A guard that cannot fail is not a guard.

    Every listed script satisfies the rule today, so without this the check
    would pass vacuously and a bug in the scanner would be invisible.
    """
    assert calls_use_shared_cache(snippet) is should_flag


def test_the_rule_actually_scanned_files():
    """Guards against a path typo silently governing nothing."""
    assert len(MUST_USE_SHARED_CACHE) >= 4
    for script in MUST_USE_SHARED_CACHE:
        assert (REPO / script).exists(), script


def test_use_shared_cache_selects_the_filesystem(monkeypatch):
    nflverse.use_shared_cache()
    assert nflverse.cache_mode() == "filesystem"


def test_use_shared_cache_is_idempotent():
    nflverse.use_shared_cache()
    nflverse.use_shared_cache()
    assert nflverse.cache_mode() == "filesystem"
