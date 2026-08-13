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


@pytest.fixture(autouse=True)
def no_network_side_collections(monkeypatch):
    """Stub the unconditional per-run data collections.

    build_mlb_candidates() captures bullpen stats and weather on every run for
    provenance. Those are real network calls (Baseball Reference, statsapi,
    Open-Meteo), so without this the suite is non-hermetic and slow — adding
    them took it from ~2s to ~50s, roughly 6s per test that touches the MLB
    path, and it would fail outright offline.

    Tests that specifically exercise collection monkeypatch these back; see
    tests/test_bullpen.py and tests/test_mlb_weather.py, which target the
    modules directly rather than going through run_daily.
    """
    import run_daily

    monkeypatch.setattr(run_daily, "_collect_bullpen_stats", lambda *a, **k: {})
    monkeypatch.setattr(run_daily, "_collect_mlb_weather", lambda *a, **k: 0)
