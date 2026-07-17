"""Tests for pipeline.sport_keys (dynamic Odds API sport-key resolution, T1.5).

All HTTP is faked via injected session objects — no network calls.
"""
from __future__ import annotations

import requests

import config
from pipeline import sport_keys


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, response=None, exc=None):
        self.calls = []
        self._response = response
        self._exc = exc

    def get(self, url, params=None, timeout=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        if self._exc is not None:
            raise self._exc
        return self._response


def _sport(key, group="Tennis", active=True, title=""):
    return {
        "key": key,
        "group": group,
        "title": title or key,
        "description": title or key,
        "active": active,
        "has_outrights": False,
    }


# WTA deliberately listed BEFORE ATP to prove re-ordering.
SPORTS_FIXTURE = [
    _sport("basketball_nba", group="Basketball"),
    _sport("tennis_wta_wimbledon"),
    _sport("tennis_wta_french_open"),
    _sport("tennis_atp_wimbledon"),
    _sport("tennis_atp_toronto"),
    _sport("tennis_atp_challenger_bogota"),          # excluded: challenger
    _sport("tennis_ITF_w75_rome"),                   # excluded: itf (case-insensitive)
    _sport("tennis_atp_us_open", active=False),      # excluded: inactive
    _sport("baseball_mlb", group="Baseball"),
]


# ---------------------------------------------------------------------------
# get_active_sports
# ---------------------------------------------------------------------------

def test_get_active_sports_returns_parsed_list():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))

    sports = sport_keys.get_active_sports(api_key="test-key", session=session)

    assert sports == SPORTS_FIXTURE
    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["url"] == "https://api.the-odds-api.com/v4/sports/"
    assert call["params"] == {"apiKey": "test-key"}
    assert call["timeout"] == 10


def test_get_active_sports_docstring_notes_zero_credit_cost():
    assert "0 credits" in sport_keys.get_active_sports.__doc__


def test_get_active_sports_missing_default_key_returns_empty(monkeypatch):
    monkeypatch.setattr(config, "ODDS_API_KEY", "")
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))

    assert sport_keys.get_active_sports(session=session) == []
    assert session.calls == []  # no request without a key


def test_get_active_sports_explicit_empty_key_returns_empty():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))

    assert sport_keys.get_active_sports(api_key="", session=session) == []
    assert session.calls == []


def test_get_active_sports_request_exception_returns_empty():
    session = FakeSession(exc=requests.exceptions.ConnectionError("dns fail"))

    assert sport_keys.get_active_sports(api_key="test-key", session=session) == []


def test_get_active_sports_non_200_returns_empty():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE, status_code=401))

    assert sport_keys.get_active_sports(api_key="bad-key", session=session) == []


def test_get_active_sports_non_list_payload_returns_empty():
    session = FakeSession(response=FakeResponse({"message": "Unauthorized"}))

    assert sport_keys.get_active_sports(api_key="test-key", session=session) == []


# ---------------------------------------------------------------------------
# get_active_tennis_keys
# ---------------------------------------------------------------------------

def test_tennis_keys_filter_exclusions_and_atp_first_ordering():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))

    keys = sport_keys.get_active_tennis_keys(api_key="test-key", session=session)

    assert keys == [
        "tennis_atp_wimbledon",
        "tennis_atp_toronto",
        "tennis_wta_wimbledon",
        "tennis_wta_french_open",
    ]
    # exclusions spelled out
    assert "tennis_atp_challenger_bogota" not in keys
    assert "tennis_ITF_w75_rome" not in keys
    assert "tennis_atp_us_open" not in keys
    assert "basketball_nba" not in keys


def test_tennis_keys_fetch_failure_returns_empty():
    session = FakeSession(exc=requests.exceptions.Timeout("slow"))

    assert sport_keys.get_active_tennis_keys(api_key="test-key", session=session) == []


# ---------------------------------------------------------------------------
# resolve_sport_keys
# ---------------------------------------------------------------------------

def test_resolve_replaces_tennis_with_dynamic_list():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))

    resolved = sport_keys.resolve_sport_keys(api_key="test-key", session=session)

    assert resolved["tennis"] == [
        "tennis_atp_wimbledon",
        "tennis_atp_toronto",
        "tennis_wta_wimbledon",
        "tennis_wta_french_open",
    ]


def test_resolve_preserves_all_other_sports():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))

    resolved = sport_keys.resolve_sport_keys(api_key="test-key", session=session)

    for sport, key in config.SPORT_KEYS.items():
        if sport == "tennis":
            continue
        assert resolved[sport] == key


def test_resolve_does_not_mutate_config():
    session = FakeSession(response=FakeResponse(SPORTS_FIXTURE))
    static_tennis = config.SPORT_KEYS["tennis"]

    sport_keys.resolve_sport_keys(api_key="test-key", session=session)

    assert config.SPORT_KEYS["tennis"] == static_tennis
    assert isinstance(config.SPORT_KEYS["tennis"], str)


def test_resolve_falls_back_to_static_value_on_fetch_failure():
    session = FakeSession(exc=requests.exceptions.ConnectionError("offline"))

    resolved = sport_keys.resolve_sport_keys(api_key="test-key", session=session)

    assert resolved["tennis"] == config.SPORT_KEYS["tennis"]


def test_resolve_falls_back_when_no_active_tennis():
    no_tennis = [_sport("basketball_nba", group="Basketball")]
    session = FakeSession(response=FakeResponse(no_tennis))

    resolved = sport_keys.resolve_sport_keys(api_key="test-key", session=session)

    assert resolved["tennis"] == config.SPORT_KEYS["tennis"]
