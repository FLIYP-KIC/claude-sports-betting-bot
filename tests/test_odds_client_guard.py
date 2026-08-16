"""The budget guard must be unbypassable.

Its predecessor lived in run_daily._fetch_odds(), which capture_closing.py and
line_monitor.py never called — so they spent credits under no guard at all.
These tests pin the guard to the client itself.
"""
from datetime import date

import pytest

from pipeline.odds import OddsClient


@pytest.fixture
def client(monkeypatch):
    c = OddsClient(api_key="test-key")
    monkeypatch.setattr(c, "get_remaining_credits", lambda: 170)
    return c


def _forbid_network(monkeypatch, client):
    """Make any real HTTP call an immediate, obvious test failure."""
    def boom(*args, **kwargs):
        raise AssertionError("get_odds hit the network despite the budget guard")
    monkeypatch.setattr(client.session, "get", boom)


def test_get_odds_returns_empty_when_the_sport_has_no_allocation(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    _forbid_network(monkeypatch, client)
    assert client.get_odds("basketball_nba") == []


def test_get_odds_returns_empty_once_the_daily_allowance_is_spent(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr(
        "pipeline.odds.budget_state.calls_today", lambda sport, today: 999
    )
    _forbid_network(monkeypatch, client)
    assert client.get_odds("baseball_mlb") == []


def test_get_odds_records_the_call_when_it_proceeds(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today: recorded.append(sport),
    )

    class FakeResponse:
        status_code = 200
        headers: dict = {}

        @staticmethod
        def json():
            return []

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    client.get_odds("baseball_mlb")
    assert recorded == ["mlb"]


def test_a_non_200_response_still_records_the_call(monkeypatch, client):
    """The API bills for a call regardless of status code.

    Recording only on success would let a run of 500s silently drain the
    month while our own accounting insisted nothing had been spent.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today: recorded.append(sport),
    )

    class FakeResponse:
        status_code = 429
        headers: dict = {}
        text = "quota exceeded"

        @staticmethod
        def json():
            return []

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    assert client.get_odds("baseball_mlb") == []
    assert recorded == ["mlb"]


def test_unknown_credit_reading_fails_open_and_still_fetches(monkeypatch, client):
    """A None reading means the header was unavailable, not that we are broke.

    Failing closed here would take the pipeline down on a transient network
    hiccup — strictly worse than one unbudgeted call.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr(client, "get_remaining_credits", lambda: None)
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t: 0)
    monkeypatch.setattr("pipeline.odds.budget_state.record_call", lambda s, t: None)

    called = []

    class FakeResponse:
        status_code = 200
        headers: dict = {}

        @staticmethod
        def json():
            return []

    monkeypatch.setattr(
        client.session, "get", lambda *a, **k: (called.append(1), FakeResponse())[1]
    )

    client.get_odds("baseball_mlb")
    assert called == [1]


def test_missing_api_key_short_circuits_before_any_budget_work(monkeypatch):
    c = OddsClient(api_key="")
    _forbid_network(monkeypatch, c)
    assert c.get_odds("baseball_mlb") == []


def test_caller_attribution_names_a_real_file_and_line():
    """The log line must identify who called, to explain the credit burn."""
    from pipeline.odds import _caller
    result = _caller()
    assert ":" in result
    assert result != "unknown"
