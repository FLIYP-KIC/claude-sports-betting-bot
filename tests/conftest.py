"""Suite-wide fixtures.

The disk TTL cache (pipeline/cache.py) is process-external state: without
isolation a value written by one test is served to the next, and — worse — a
value written by a *real* pipeline run on this machine would be served to the
suite, making tests pass or fail depending on whether someone ran
run_daily.py recently.

Redirecting CACHE_DIR at session scope keeps every test hermetic and keeps the
suite from ever touching the real data/cache directory.
"""
from __future__ import annotations

import pytest

import pipeline.cache as cache


@pytest.fixture(autouse=True)
def isolate_disk_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "pipeline-cache")
