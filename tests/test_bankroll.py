import pytest
from analysis.bankroll import kelly_fraction, size_bet, BankrollState, is_drawdown_halted


def test_kelly_positive_ev():
    assert kelly_fraction(win_prob=0.55, american_odds=-110) > 0


def test_kelly_no_edge():
    assert kelly_fraction(win_prob=0.48, american_odds=-110) <= 0


def test_size_bet_respects_max():
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.70, american_odds=-110, state=state)
    assert bet <= 500.0 * 0.03


def test_size_bet_minimum_floor():
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.53, american_odds=-110, state=state)
    assert bet >= 500.0 * 0.01


def test_drawdown_halted_triggers():
    state = BankrollState(current=395.0, starting=500.0)
    assert is_drawdown_halted(state, threshold=0.20) is True


def test_drawdown_ok():
    state = BankrollState(current=420.0, starting=500.0)
    assert is_drawdown_halted(state, threshold=0.20) is False
