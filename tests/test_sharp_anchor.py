"""Sharp-book anchor vs executable price (2026-08-09).

The anchor must be the sharpest available estimate of true probability, while
the price we quote must be one that can actually be taken. Those are different
books: Pinnacle prices the anchor, US retail books provide the executable
number. Conflating them either measures our edge against a soft line or quotes
a price the bettor cannot get.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipeline.odds import BookQuote, OddsGame


def _game(quotes: list[BookQuote]) -> OddsGame:
    return OddsGame(
        game_id="g1",
        sport_key="baseball_mlb",
        commence_time=datetime.now(timezone.utc) + timedelta(hours=6),
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        h2h=quotes,
    )


# Retail books shading the home side; Pinnacle materially sharper on it.
RETAIL = [
    BookQuote(book="draftkings", home_odds=-150, away_odds=+130),
    BookQuote(book="fanduel", home_odds=-155, away_odds=+135),
    BookQuote(book="betmgm", home_odds=-145, away_odds=+125),
]
PINNACLE = BookQuote(book="pinnacle", home_odds=-120, away_odds=+110)


def test_anchor_uses_sharp_book_alone_when_present():
    retail_only = _game(RETAIL).consensus_home_prob
    with_sharp = _game(RETAIL + [PINNACLE]).consensus_home_prob

    assert retail_only is not None and with_sharp is not None
    # Pinnacle prices the home side far lower than retail; the anchor must
    # follow the sharp book, not sit at the retail median.
    assert with_sharp < retail_only - 0.04, (
        f"anchor {with_sharp:.3f} should track sharp book, not retail {retail_only:.3f}"
    )


def test_anchor_falls_back_to_all_books_when_no_sharp_quote():
    g = _game(RETAIL)

    assert g.consensus_home_prob is not None, "must still price without a sharp book"


def test_consensus_probabilities_still_sum_to_one():
    g = _game(RETAIL + [PINNACLE])

    assert g.consensus_home_prob + g.consensus_away_prob == pytest.approx(1.0)


def test_executable_price_never_comes_from_a_sharp_book():
    """Pinnacle does not serve US retail — quoting it would be unplaceable."""
    # Make Pinnacle the numerically best price on both sides.
    best_sharp = BookQuote(book="pinnacle", home_odds=+500, away_odds=+500)
    g = _game(RETAIL + [best_sharp])

    home_book, _ = g.best_home
    away_book, _ = g.best_away

    assert home_book != "pinnacle", "executable price must exclude sharp books"
    assert away_book != "pinnacle"
    assert home_book in {"draftkings", "fanduel", "betmgm"}


def test_executable_price_is_best_among_executable_books():
    g = _game(RETAIL + [PINNACLE])

    # -145 (betmgm) is the best home price among retail books.
    assert g.best_home == ("betmgm", -145)
    # +135 (fanduel) is the best away price among retail books.
    assert g.best_away == ("fanduel", 135)


def test_sharp_only_game_has_anchor_but_no_executable_price():
    """A game only Pinnacle prices is informative but unbettable — the pipeline
    must not invent an executable number for it."""
    g = _game([PINNACLE])

    assert g.consensus_home_prob is not None
    assert g.best_home is None
    assert g.best_away is None
