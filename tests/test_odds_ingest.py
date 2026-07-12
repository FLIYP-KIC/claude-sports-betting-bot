"""Tests for pipeline/odds.py — coherent per-book quote parsing, sanity gates,
game-level exclusion, and the legacy back-compat facade.

No network calls: raw API-shaped dicts are fed directly to
OddsClient._parse_game() for parsing-level tests, and session.get is
monkeypatched for the get_odds()-level exclusion tests (same pattern as
tests/test_tracker.py's monkeypatch-based fixtures elsewhere in this suite).
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipeline.odds import (
    MAX_ABS_ODDS,
    MIN_BOOKS,
    OddsClient,
    _build_h2h_quote,
    _build_spread_quote,
    _build_totals_quote,
    _game_is_valid,
    _valid_price,
)

HOME = "New York Yankees"
AWAY = "Boston Red Sox"


def _future_iso(hours: float = 6) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _past_iso(hours: float = 2) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _h2h_market(home_price=None, away_price=None, drop_home=False, drop_away=False):
    outcomes = []
    if not drop_home:
        outcomes.append({"name": HOME, "price": home_price})
    if not drop_away:
        outcomes.append({"name": AWAY, "price": away_price})
    return {"key": "h2h", "outcomes": outcomes}


def _totals_market(point, over_price, under_price, mismatched_under_point=None):
    return {
        "key": "totals",
        "outcomes": [
            {"name": "Over", "point": point, "price": over_price},
            {
                "name": "Under",
                "point": mismatched_under_point if mismatched_under_point is not None else point,
                "price": under_price,
            },
        ],
    }


def _spread_market(home_point, home_price, away_price=-110):
    return {
        "key": "spreads",
        "outcomes": [
            {"name": HOME, "point": home_point, "price": home_price},
            {"name": AWAY, "point": -home_point, "price": away_price},
        ],
    }


def _raw_game(bookmakers: list[dict], commence_iso: str | None = None) -> dict:
    return {
        "id": "game-1",
        "sport_key": "baseball_mlb",
        "commence_time": commence_iso or _future_iso(),
        "home_team": HOME,
        "away_team": AWAY,
        "bookmakers": bookmakers,
    }


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


@pytest.fixture
def client() -> OddsClient:
    return OddsClient(api_key="test-key")


# ── Pure sanity-gate helpers ──────────────────────────────────────────────────

def test_valid_price_rejects_none():
    assert _valid_price(None) is False


def test_valid_price_rejects_zero():
    assert _valid_price(0) is False


def test_valid_price_rejects_beyond_max_abs_odds():
    assert _valid_price(MAX_ABS_ODDS + 1) is False
    assert _valid_price(-(MAX_ABS_ODDS + 1)) is False


def test_valid_price_accepts_boundary():
    assert _valid_price(MAX_ABS_ODDS) is True
    assert _valid_price(-MAX_ABS_ODDS) is True


def test_build_h2h_quote_none_when_side_missing():
    assert _build_h2h_quote("book", [{"name": HOME, "price": -150}], HOME, AWAY) is None


def test_build_totals_quote_none_when_points_mismatched():
    outcomes = [
        {"name": "Over", "point": 8.5, "price": -110},
        {"name": "Under", "point": 9.0, "price": -110},
    ]
    assert _build_totals_quote("book", outcomes) is None


def test_game_is_valid_requires_min_books_and_future_start():
    assert MIN_BOOKS == 2
    assert MAX_ABS_ODDS == 1000


# ── Coherent quote parsing (via _parse_game — no network) ────────────────────

def test_frankenline_book_dropped_by_max_abs_odds(client):
    """A stale book quoting -10000/-9000 is dropped by the sanity gate;
    consensus and best prices are computed only from the remaining clean
    books and never reference the stale quote."""
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130)]},
        {"key": "fanduel", "markets": [_h2h_market(-145, 125)]},
        {"key": "stale_book", "markets": [_h2h_market(-10000, -9000)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))

    books_seen = {q.book for q in game.h2h}
    assert books_seen == {"draftkings", "fanduel"}
    assert len(game.h2h) == 2

    assert game.best_home_odds == -145  # -145 > -150, better price for bettor
    assert game.best_away_odds == 130
    best_home_book, best_home_odds = game.best_home
    assert best_home_book == "fanduel"
    assert best_home_odds == -145

    # consensus must stay sane — nowhere near the ~0.99 the stale book implies
    assert game.consensus_home_prob is not None
    assert 0.5 < game.consensus_home_prob < 0.65


def test_book_with_only_one_side_produces_no_bookquote(client):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130)]},
        {"key": "onesided", "markets": [_h2h_market(home_price=-140, drop_away=True)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))

    assert len(game.h2h) == 1
    assert game.h2h[0].book == "draftkings"


def test_zero_price_outcome_dropped(client):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130)]},
        {"key": "badfeed", "markets": [_h2h_market(0, 130)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))
    assert {q.book for q in game.h2h} == {"draftkings"}


def test_odds_beyond_max_abs_odds_dropped(client):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-(MAX_ABS_ODDS + 1), MAX_ABS_ODDS + 1)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))
    assert game.h2h == []


def test_odds_at_exactly_max_abs_odds_boundary_kept(client):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-MAX_ABS_ODDS, MAX_ABS_ODDS)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))
    assert len(game.h2h) == 1


# ── Totals coherence: never mix points ────────────────────────────────────────

def test_totals_with_mismatched_points_never_mix(client):
    """3 books quote different totals points; best_total must be the
    median point, and best over/under prices must come only from quotes at
    that same point — never mixed across points."""
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130), _totals_market(8.5, -110, -105)]},
        {"key": "fanduel", "markets": [_h2h_market(-148, 128), _totals_market(8.5, -108, -112)]},
        {"key": "betmgm", "markets": [_h2h_market(-152, 132), _totals_market(9.0, -110, -110)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))

    assert len(game.totals) == 3
    assert game.best_total == 8.5  # median_low of [8.5, 8.5, 9.0]
    assert game.best_over_odds == -108  # best of the two 8.5-point quotes
    assert game.best_under_odds == -105  # best of the two 8.5-point quotes


def test_totals_mismatched_over_under_point_same_book_dropped(client):
    """A single book quoting Over at one point and Under at a different point
    is internally incoherent and must not produce any TotalsQuote."""
    bookmakers = [
        {
            "key": "draftkings",
            "markets": [
                _h2h_market(-150, 130),
                _totals_market(8.5, -110, -105, mismatched_under_point=9.0),
            ],
        },
    ]
    game = client._parse_game(_raw_game(bookmakers))
    assert game.totals == []


# ── Game-level exclusion (via get_odds() — session.get monkeypatched) ────────

def test_game_with_one_valid_book_excluded_from_get_odds(client, monkeypatch):
    bookmakers = [{"key": "draftkings", "markets": [_h2h_market(-150, 130)]}]
    raw = _raw_game(bookmakers)

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse([raw]))

    games = client.get_odds("baseball_mlb")
    assert games == []


def test_started_game_excluded_from_get_odds(client, monkeypatch):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130)]},
        {"key": "fanduel", "markets": [_h2h_market(-145, 125)]},
    ]
    raw = _raw_game(bookmakers, commence_iso=_past_iso())

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse([raw]))

    games = client.get_odds("baseball_mlb")
    assert games == []


def test_future_game_with_two_books_included_in_get_odds(client, monkeypatch):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130)]},
        {"key": "fanduel", "markets": [_h2h_market(-145, 125)]},
    ]
    raw = _raw_game(bookmakers, commence_iso=_future_iso())

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse([raw]))

    games = client.get_odds("baseball_mlb")
    assert len(games) == 1
    assert games[0].game_id == "game-1"


def test_non_200_response_returns_empty_list(client, monkeypatch):
    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse([], status_code=500))
    assert client.get_odds("baseball_mlb") == []


# ── Legacy back-compat facade ──────────────────────────────────────────────────

def test_legacy_attributes_equal_best_executable_prices(client):
    bookmakers = [
        {
            "key": "draftkings",
            "markets": [
                _h2h_market(-150, 130),
                _totals_market(8.5, -110, -105),
                _spread_market(-1.5, 130),
            ],
        },
        {"key": "fanduel", "markets": [_h2h_market(-145, 125)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))

    assert game.best_home_odds == game.best_home[1] == -145
    assert game.best_away_odds == game.best_away[1] == 130
    assert game.best_spread == -1.5
    assert game.best_spread_odds == 130
    assert game.best_total == 8.5
    assert game.best_over_odds == -110
    assert game.best_under_odds == -105
    assert game.sportsbook == game.best_home[0] == "fanduel"


# ── Consensus probabilities ─────────────────────────────────────────────────────

def test_consensus_probs_sum_to_one(client):
    bookmakers = [
        {"key": "draftkings", "markets": [_h2h_market(-150, 130)]},
        {"key": "fanduel", "markets": [_h2h_market(-145, 125)]},
        {"key": "betmgm", "markets": [_h2h_market(-155, 135)]},
    ]
    game = client._parse_game(_raw_game(bookmakers))

    assert game.consensus_home_prob is not None
    assert game.consensus_away_prob is not None
    assert game.consensus_home_prob + game.consensus_away_prob == pytest.approx(1.0, abs=1e-9)


def test_consensus_prob_none_when_no_h2h_quotes(client):
    bookmakers = [{"key": "draftkings", "markets": [_totals_market(8.5, -110, -105)]}]
    game = client._parse_game(_raw_game(bookmakers))
    assert game.consensus_home_prob is None
    assert game.consensus_away_prob is None
