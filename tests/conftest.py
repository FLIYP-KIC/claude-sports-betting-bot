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

import tracker.database as database

import pipeline.cache as cache


@pytest.fixture(autouse=True)
def isolate_disk_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "pipeline-cache")


@pytest.fixture(autouse=True)
def isolate_calibration_maps(tmp_path, monkeypatch):
    """Run the suite against an EMPTY calibration-map directory by default.

    Same hazard as the disk cache above, one layer over: the shipped map in
    analysis/calibration_maps/ is committed production data that the live
    pricing path reads off disk. Without this, every test that reaches
    calibrate_alpha() silently depends on it, so re-fitting the map — which
    scripts/fit_calibration.py is meant to do at every season end — would move
    the numbers in engine tests that are not about calibration at all. That is
    exactly what happened when the first map was installed: two tests that had
    never opted into calibration started failing.

    CALIBRATION_MAP_DIR is redirected rather than load_isotonic being stubbed,
    so the real load-and-validate path still runs; it just finds nothing.
    Tests that want a map install one explicitly, and
    test_mlb_deterministic_path.py::test_shipped_map_is_loadable_and_shrinking
    points this back at the repo to check the committed artifact.
    """
    import analysis.calibration as calibration

    calibration._clear_isotonic_cache()
    monkeypatch.setattr(
        calibration, "CALIBRATION_MAP_DIR", tmp_path / "calibration-maps"
    )
    yield
    calibration._clear_isotonic_cache()


@pytest.fixture(autouse=True)
def isolate_database(tmp_path, monkeypatch):
    """Point tracker.database.DB_PATH at tmp_path for EVERY test.

    Same hazard as the calibration maps and the budget state below, and it
    bit us on 2026-09-09. `run_daily.build_mlb_candidates` gained a per-game
    capture write (model_evaluations). Nineteen pre-existing tests call that
    function and most never redirected DB_PATH — they had no reason to,
    because the function did not write before. Running the suite from the
    production checkout therefore inserted a fixture row straight into the
    live data/bets.db, where the model report counted it.

    It hid because insert_model_evaluation is INSERT OR IGNORE on
    (event, game_date): the row landed once and every later run was a silent
    no-op. Tests that redirect DB_PATH themselves still do, and win — this is
    the floor, not a replacement. A rule that must be remembered at nineteen
    call sites is not a rule.
    """
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "isolated-bets.db")


@pytest.fixture(autouse=True)
def isolate_budget_state(tmp_path, monkeypatch):
    """Keep the suite from spending the real Odds API allowance.

    Third instance of the hazard the two fixtures above describe, and the one
    with teeth: analysis/budget_state.py counts API calls to
    data/odds_budget.json, and OddsClient.get_odds() refuses to fetch once
    today's count reaches the sport's allowance. tests/test_odds_ingest.py
    drives the REAL get_odds() with only the HTTP session stubbed, so every
    suite run increments that counter — a single run took it to 8 MLB calls
    against a live allowance of 1/day.

    Unisolated, running pytest in the production checkout would convince the
    07:00 launchd job that MLB had already spent its budget, and it would skip
    the fetch and produce no picks. The test suite must not be able to halt
    production.
    """
    import analysis.budget_state as budget_state

    monkeypatch.setattr(
        budget_state, "STATE_PATH", tmp_path / "budget" / "odds_budget.json"
    )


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
