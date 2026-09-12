"""`analysis/nfl/registration.py` — the forward commitment, pinned.

A pre-registration that can be edited after the games are played is not one.
These tests exist so that changing it is a visible act rather than a quiet one.
"""
from __future__ import annotations

import pytest

from analysis.nfl import market_scoring, registration


def test_the_registration_is_exactly_these_three_hypotheses():
    """Pinned by segment and level. Adding a fourth after 2026 is scored, or
    quietly dropping one that went badly, must break a test.
    """
    assert [(r.segment, r.level) for r in registration.REGISTERED] == [
        ("week phase", "early (2-4)"),
        ("favourite size", "big (>7)"),
        ("wind (outdoor only)", "windy (>=15)"),
    ]
    assert registration.REGISTERED_ON == "2026-09-12"
    assert registration.FIRST_SCORED_SEASON == 2026


def test_the_reversed_candidate_is_recorded_as_NOT_registered():
    """`away rested` was the strongest tuning candidate and reversed on the
    holdout, 58.59% -> 43.54%. Recording the exclusion with its numbers is what
    stops a future session rediscovering it and thinking it is new.
    """
    assert len(registration.NOT_REGISTERED) == 1
    segment, level, tune, holdout = registration.NOT_REGISTERED[0]
    assert (segment, level) == ("rest edge", "away rested")
    assert tune > market_scoring.BREAKEVEN_AT_MINUS_110
    assert holdout < market_scoring.BREAKEVEN_AT_MINUS_110


def test_no_registered_hypothesis_resolves_inside_a_decade_at_its_observed_rate():
    """THE ARITHMETIC THAT KEEPS THIS HONEST.

    At the rates actually observed, every candidate needs decades. If this test
    ever starts failing it means someone raised a stored rate without new data,
    which is the one edit that would make the registration look promising
    without anything having happened.
    """
    for entry in registration.REGISTERED:
        need = market_scoring.games_needed(entry.holdout_rate)
        seasons = need / entry.games_per_season
        assert seasons > 10, f"{entry.level} claims to resolve in {seasons:.0f}"


def test_every_registered_rate_is_above_breakeven_but_none_was_significant():
    """They are registered BECAUSE they cleared breakeven and NOT because any
    of them was demonstrated — Task 4 reported p = 0.28, 0.41 and 0.23.
    """
    for entry in registration.REGISTERED:
        assert entry.holdout_rate > market_scoring.BREAKEVEN_AT_MINUS_110
        p = market_scoring.binomial_tail_p(
            round(entry.holdout_rate * entry.holdout_n), entry.holdout_n)
        assert p > registration.DECISION_ALPHA


def test_the_wind_hypothesis_is_marked_evaluation_only():
    """`wind` was populated for 0 of 168 outdoor 2026 games, so it cannot select
    a bet before kickoff. Marking it prospective would licence a strategy the
    data cannot support.
    """
    by_level = {r.level: r for r in registration.REGISTERED}
    assert by_level["windy (>=15)"].prospective is False
    assert all(r.prospective for r in registration.REGISTERED
               if r.level != "windy (>=15)")


def test_the_decision_rule_cannot_fire_on_a_single_season():
    """48 to 62 games is noise at this effect size. A rule that could fire on
    one season would be the search this phase spent its budget avoiding.
    """
    assert registration.MINIMUM_SEASONS >= 3
    assert registration.DECISION_ALPHA == pytest.approx(0.05 / 3, rel=1e-12)
