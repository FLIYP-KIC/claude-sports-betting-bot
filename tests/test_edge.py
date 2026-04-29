import pytest
from analysis.edge import (
    american_to_decimal,
    implied_prob_from_american,
    calculate_ev,
    has_edge,
    vig_adjusted_prob,
)


def test_american_to_decimal_positive():
    assert american_to_decimal(200) == pytest.approx(3.0)


def test_american_to_decimal_negative():
    assert american_to_decimal(-110) == pytest.approx(1.909, rel=1e-3)


def test_implied_prob_favorite():
    assert implied_prob_from_american(-110) == pytest.approx(0.5238, rel=1e-3)


def test_implied_prob_underdog():
    assert implied_prob_from_american(200) == pytest.approx(0.3333, rel=1e-3)


def test_ev_positive():
    ev = calculate_ev(win_prob=0.55, american_odds=-110)
    assert ev > 0


def test_ev_negative():
    ev = calculate_ev(win_prob=0.40, american_odds=-110)
    assert ev < 0


def test_has_edge_true():
    assert has_edge(win_prob=0.58, american_odds=-110, min_ev=0.04) is True


def test_has_edge_false():
    assert has_edge(win_prob=0.50, american_odds=-110, min_ev=0.04) is False


def test_vig_adjusted_prob_sums_to_one():
    home_prob, away_prob = vig_adjusted_prob(-110, -110)
    assert home_prob == pytest.approx(0.50, abs=0.01)
    assert home_prob + away_prob == pytest.approx(1.0, abs=0.001)
