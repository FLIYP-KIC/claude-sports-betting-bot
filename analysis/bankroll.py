from __future__ import annotations
from dataclasses import dataclass
from analysis.edge import american_to_decimal
from config import MAX_UNIT_PCT, MIN_UNIT_PCT, STOP_LOSS_PCT


@dataclass
class BankrollState:
    current: float
    starting: float

    @property
    def drawdown(self) -> float:
        return (self.starting - self.current) / self.starting


def kelly_fraction(win_prob: float, american_odds: int | float) -> float:
    """Full Kelly fraction. Returns ≤0 when no edge exists."""
    b = american_to_decimal(american_odds) - 1.0
    q = 1.0 - win_prob
    return (b * win_prob - q) / b


def size_bet(
    win_prob: float,
    american_odds: int | float,
    state: BankrollState,
    kelly_fraction_cap: float = 0.25,
) -> float:
    """Dollar amount to wager using fractional Kelly.

    Edges whose fractional Kelly is below MIN_UNIT_PCT are dropped (return 0.0)
    rather than floored up — this keeps weak edges from being over-sized.
    Edges between MIN_UNIT_PCT and MAX_UNIT_PCT are sized as-is; anything above
    MAX_UNIT_PCT is capped.
    """
    kf = kelly_fraction(win_prob, american_odds)
    if kf <= 0:
        return 0.0
    fractional = kf * kelly_fraction_cap
    if fractional < MIN_UNIT_PCT:
        return 0.0
    pct = min(MAX_UNIT_PCT, fractional)
    return round(state.current * pct, 2)


def is_drawdown_halted(state: BankrollState, threshold: float = STOP_LOSS_PCT) -> bool:
    return state.drawdown >= threshold
