"""Bullpen term in the MLB alpha (Phase B, plan §B2).

Mirrors pitcher_delta's shape — a clamped, k-scaled logit-space shift — so one
fitting procedure covers both terms (§B3).

The load-bearing design decision here is the ASYMMETRY with the starter term:

  * a missing STARTER abstains, because not knowing who is pitching means not
    knowing the matchup at all;
  * a missing BULLPEN contributes ZERO, because bullpen is a refinement on top
    of a model that was already shipping without it.

Abstaining on a missing bullpen would silently gut pick volume the first time
Baseball Reference rate-limits — turning a data-source hiccup into a betting
outage. Graceful degradation is the whole point of adding it as a separate
term rather than folding it into the starter.
"""
from __future__ import annotations

import pytest

import analysis.mlb_alpha as alpha
from analysis.mlb_alpha import bullpen_delta, mlb_alpha_prob


GOOD_RECORD = {"w_pct": 0.55, "gp": 100}
EVEN_RECORD = {"w_pct": 0.50, "gp": 100}
STARTER = {"fip": 3.80, "innings": 100.0}


def test_better_home_bullpen_helps_the_home_side():
    # Lower FIP is better, so a worse AWAY bullpen is a positive home shift.
    assert bullpen_delta(home_fip=3.0, away_fip=4.5) > 0


def test_better_away_bullpen_helps_the_away_side():
    assert bullpen_delta(home_fip=4.5, away_fip=3.0) < 0


def test_equal_bullpens_are_neutral():
    assert bullpen_delta(home_fip=3.9, away_fip=3.9) == 0.0


def test_delta_is_clamped_against_outliers():
    """An early-season blowup FIP must not be allowed to dominate the model."""
    huge = bullpen_delta(home_fip=1.0, away_fip=25.0)

    assert huge == pytest.approx(alpha.BULLPEN_DELTA_CLAMP)
    assert huge <= alpha.BULLPEN_DELTA_CLAMP


def test_bullpen_shifts_the_final_probability():
    base = mlb_alpha_prob(EVEN_RECORD, EVEN_RECORD, STARTER, STARTER)
    better = mlb_alpha_prob(
        EVEN_RECORD, EVEN_RECORD, STARTER, STARTER,
        home_bullpen={"fip": 3.0}, away_bullpen={"fip": 4.5},
    )

    assert base is not None and better is not None
    assert better > base, "a better home bullpen must raise the home probability"


def test_missing_bullpen_degrades_to_zero_not_abstain():
    """A BR outage must not stop picks — this is the resilience contract."""
    with_none = mlb_alpha_prob(EVEN_RECORD, EVEN_RECORD, STARTER, STARTER,
                               home_bullpen=None, away_bullpen=None)
    omitted = mlb_alpha_prob(EVEN_RECORD, EVEN_RECORD, STARTER, STARTER)

    assert with_none is not None, "missing bullpen must NOT abstain"
    assert with_none == omitted


def test_one_sided_bullpen_data_is_also_neutral():
    """Half the information is not usable for a DIFFERENCE term — using it
    would silently treat the unknown side as league-average without saying so."""
    one_sided = mlb_alpha_prob(EVEN_RECORD, EVEN_RECORD, STARTER, STARTER,
                               home_bullpen={"fip": 2.5}, away_bullpen=None)
    neither = mlb_alpha_prob(EVEN_RECORD, EVEN_RECORD, STARTER, STARTER)

    assert one_sided == neither


def test_missing_starter_still_abstains_even_with_bullpen_present():
    """The starter rule is unchanged: bullpen data cannot rescue an unknown
    starting matchup."""
    out = mlb_alpha_prob(
        EVEN_RECORD, EVEN_RECORD, {}, STARTER,
        home_bullpen={"fip": 3.0}, away_bullpen={"fip": 4.5},
    )

    assert out is None


def test_bullpen_malformed_values_do_not_raise():
    for bad in ({"fip": None}, {}, {"fip": "n/a"}):
        out = mlb_alpha_prob(EVEN_RECORD, EVEN_RECORD, STARTER, STARTER,
                             home_bullpen=bad, away_bullpen={"fip": 3.5})
        assert out is not None, f"{bad!r} must degrade, not crash or abstain"


def test_result_stays_inside_the_probability_clamp():
    extreme = mlb_alpha_prob(
        {"w_pct": 0.99, "gp": 162}, {"w_pct": 0.01, "gp": 162},
        {"fip": 1.0, "innings": 200.0}, {"fip": 9.0, "innings": 200.0},
        home_bullpen={"fip": 1.0}, away_bullpen={"fip": 9.0},
    )

    assert alpha._ALPHA_LO <= extreme <= alpha._ALPHA_HI
