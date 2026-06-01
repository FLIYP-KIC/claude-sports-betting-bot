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


def test_size_bet_floors_genuine_edge_to_one_pct():
    # A real but small edge whose fractional Kelly lands between 1% and 3%
    # should be sized at no less than the 1% floor.
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.55, american_odds=-110, state=state)
    assert bet >= 500.0 * 0.01
    assert bet <= 500.0 * 0.03


def test_size_bet_drops_subfloor_edge():
    # Fractional Kelly below the 1% floor must return 0.0 (drop), not floor up.
    # win_prob 0.53 @ -110 → positive Kelly ~0.013, *0.25 cap → ~0.33%, under 1%.
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.53, american_odds=-110, state=state)
    assert bet == 0.0


def test_size_bet_zero_when_no_edge():
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.45, american_odds=-110, state=state)
    assert bet == 0.0


def test_size_bet_caps_at_three_pct():
    state = BankrollState(current=500.0, starting=500.0)
    bet = size_bet(win_prob=0.90, american_odds=+150, state=state)
    assert bet == round(500.0 * 0.03, 2)


def test_drawdown_halted_triggers():
    state = BankrollState(current=395.0, starting=500.0)
    assert is_drawdown_halted(state, threshold=0.20) is True


def test_drawdown_ok():
    state = BankrollState(current=420.0, starting=500.0)
    assert is_drawdown_halted(state, threshold=0.20) is False
