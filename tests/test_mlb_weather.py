"""MLB venue weather (2026-08-09).

Weather was previously reachable only through build_mlb_payload() (deleted
2026-08-16), which was dead code — never called in production — and resolved
venues against weather.STADIUMS, a dict of NFL stadiums. On a typical 15-game
slate 10 parks were unmapped, so even the dead path would have returned None
for two thirds of games. The live path is build_mlb_candidates().

Coordinates now come from statsapi by venue_id, which is authoritative, covers
every park, and never needs hand-maintenance. Collection is unconditional: the
moneyline model does not consume weather yet, but a totals model will, and
history cannot be backfilled from Open-Meteo cheaply — so we start banking it
now.
"""
from __future__ import annotations

import pytest

import pipeline.weather as weather


VENUE_PAYLOAD = {
    "venues": [{
        "id": 3289,
        "name": "Citi Field",
        "location": {
            "defaultCoordinates": {"latitude": 40.75753012, "longitude": -73.84559155},
            "elevation": 10,
            "azimuthAngle": 13.0,
        },
    }]
}


@pytest.fixture(autouse=True)
def clear_venue_memo():
    weather._VENUE_COORD_CACHE.clear()
    yield
    weather._VENUE_COORD_CACHE.clear()


def test_resolves_coordinates_from_statsapi(monkeypatch):
    monkeypatch.setattr(weather.statsapi, "get", lambda *a, **k: VENUE_PAYLOAD)

    coords = weather.get_venue_coordinates(3289)

    assert coords is not None
    assert coords["lat"] == pytest.approx(40.7575, abs=1e-3)
    assert coords["lon"] == pytest.approx(-73.8456, abs=1e-3)
    assert coords["elevation"] == 10
    # Azimuth is home-plate-to-center-field bearing — needed to turn a wind
    # direction into "blowing out to left" for a future totals model.
    assert coords["azimuth"] == pytest.approx(13.0)


def test_venue_lookup_is_memoized(monkeypatch):
    calls = {"n": 0}

    def fake_get(*a, **k):
        calls["n"] += 1
        return VENUE_PAYLOAD

    monkeypatch.setattr(weather.statsapi, "get", fake_get)

    weather.get_venue_coordinates(3289)
    weather.get_venue_coordinates(3289)

    assert calls["n"] == 1, "venue coordinates are static — fetch once per process"


def test_unknown_venue_returns_none_and_does_not_raise(monkeypatch):
    monkeypatch.setattr(weather.statsapi, "get", lambda *a, **k: {"venues": []})

    assert weather.get_venue_coordinates(999999) is None


def test_statsapi_failure_returns_none_and_does_not_raise(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("statsapi down")

    monkeypatch.setattr(weather.statsapi, "get", boom)

    assert weather.get_venue_coordinates(3289) is None


def test_missing_coordinates_block_returns_none(monkeypatch):
    monkeypatch.setattr(
        weather.statsapi, "get",
        lambda *a, **k: {"venues": [{"id": 1, "location": {}}]},
    )

    assert weather.get_venue_coordinates(1) is None


def test_get_weather_by_venue_id_uses_resolved_coordinates(monkeypatch):
    monkeypatch.setattr(weather.statsapi, "get", lambda *a, **k: VENUE_PAYLOAD)
    seen: dict = {}

    def fake_fetch(lat, lon):
        seen["lat"], seen["lon"] = lat, lon
        return weather.GameWeather(
            venue="", temperature_f=72.0, wind_speed_mph=8.0,
            wind_direction_deg=180.0, precipitation_mm=0.0, description="clear",
        )

    monkeypatch.setattr(weather, "_fetch_open_meteo", fake_fetch)

    w = weather.get_weather_by_venue_id(3289)

    assert w is not None and w.temperature_f == 72.0
    assert seen["lat"] == pytest.approx(40.7575, abs=1e-3)


def test_get_weather_by_venue_id_returns_none_for_unknown_venue(monkeypatch):
    monkeypatch.setattr(weather.statsapi, "get", lambda *a, **k: {"venues": []})

    assert weather.get_weather_by_venue_id(999999) is None
