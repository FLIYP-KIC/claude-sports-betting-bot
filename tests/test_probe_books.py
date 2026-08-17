from datetime import date

import pytest

import scripts.probe_books as probe_books
from analysis import budget_state
from scripts.probe_books import summarize_books


def test_summarize_books_counts_each_book_once_per_game():
    raw = [
        {"bookmakers": [{"key": "fanduel"}, {"key": "pinnacle"}]},
        {"bookmakers": [{"key": "fanduel"}]},
    ]
    assert summarize_books(raw) == {"fanduel": 2, "pinnacle": 1}


def test_summarize_books_handles_empty_and_malformed_entries():
    raw = [{}, {"bookmakers": None}, {"bookmakers": [{"nokey": 1}]}]
    assert summarize_books(raw) == {}


# ── The probe's own credit spend must be accounted for ───────────────────────
#
# It builds its own session to read the raw x-requests-last header and the
# per-book game counts that get_odds() parses away, so it cannot route through
# the client. That is not a licence to spend invisibly: an unaccounted caller
# in a credit-guard codebase is a hole in the guard.


class _FakeResponse:
    status_code = 200
    headers = {"x-requests-remaining": "58", "x-requests-used": "442",
               "x-requests-last": "2"}
    text = ""

    @staticmethod
    def json():
        return []


@pytest.fixture
def probe_without_network(monkeypatch):
    """Run main() with a stubbed session — no credits, no network."""
    monkeypatch.setattr(probe_books, "ODDS_API_KEY", "test-key")

    class FakeSession:
        def get(self, *args, **kwargs):
            return _FakeResponse()

    monkeypatch.setattr(probe_books.requests, "Session", FakeSession)


def test_the_probe_records_its_credit_spend(probe_without_network):
    """conftest's isolate_budget_state already redirects STATE_PATH to
    tmp_path, so this counts against a throwaway file."""
    today = date.today()
    before = budget_state.calls_today("mlb", today, "picks")

    assert probe_books.main() == 0

    assert budget_state.calls_today("mlb", today, "picks") == before + 1


def test_the_probe_records_even_when_the_api_errors(monkeypatch, probe_without_network):
    """The API bills for the call whatever it answers back."""
    class Failing(_FakeResponse):
        status_code = 429
        text = "quota exceeded"

    class FailingSession:
        def get(self, *args, **kwargs):
            return Failing()

    monkeypatch.setattr(probe_books.requests, "Session", FailingSession)
    today = date.today()

    assert probe_books.main() == 1  # non-zero exit, but the credit was spent

    assert budget_state.calls_today("mlb", today, "picks") == 1


def test_the_probe_spends_nothing_without_an_api_key(monkeypatch):
    monkeypatch.setattr(probe_books, "ODDS_API_KEY", "")
    today = date.today()

    assert probe_books.main() == 1

    assert budget_state.calls_today("mlb", today, "picks") == 0
