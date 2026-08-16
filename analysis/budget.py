"""Month-paced Odds API credit budgeting. Pure math, no I/O beyond reading
config constants.

The pre-existing guard (run_daily.ODDS_CREDIT_GUARD_THRESHOLD) is a FLOOR: it
stops fetching below 50 remaining credits. That is an emergency brake roughly
two days from zero and does nothing to make a 500/month allowance last a month
— measured burn ran several times the rate the cap affords.

This module answers a different question: how many calls may be made TODAY so
the remaining credits last until the billing month rolls over. The quota is
confirmed to reset on the calendar month, which is why month arithmetic is
correct here rather than a rolling window.

Persistence of today's counts lives in analysis/budget_state.py so this stays
pure.
"""
from __future__ import annotations

import calendar
from datetime import date

from config import ODDS_SPORT_ALLOCATION


def days_left_in_month(today: date) -> int:
    """Days remaining in ``today``'s month, counting today itself.

    Counting today as remaining is what makes the allowance spendable now
    rather than tomorrow; on the last day of the month this returns 1, never 0,
    so the division in daily_call_allowance can never hit a zero denominator.
    """
    last_day = calendar.monthrange(today.year, today.month)[1]
    return last_day - today.day + 1


def daily_call_allowance(
    remaining_credits: int,
    today: date,
    cost_per_call: int,
) -> int:
    """How many calls today, so ``remaining_credits`` survive the month.

    Floors rather than rounds: spending 1.43 calls' worth of credits a day
    exhausts the month early, and an allowance that overshoots is the exact
    failure this module exists to prevent.

    Returns 0 for exhausted or negative credit readings.

    Raises:
        ValueError: cost_per_call < 1. A zero or negative cost would imply
            calls are free, yielding an infinite allowance — always a
            configuration bug, never a real reading.
    """
    if cost_per_call < 1:
        raise ValueError(f"cost_per_call must be >= 1, got {cost_per_call}")
    if remaining_credits <= 0:
        return 0
    credits_today = remaining_credits // days_left_in_month(today)
    return credits_today // cost_per_call


def sport_call_allowance(
    sport: str,
    remaining_credits: int,
    today: date,
    cost_per_call: int,
) -> int:
    """Calls ``sport`` may make today under its configured allocation.

    A sport absent from ODDS_SPORT_ALLOCATION gets zero — that absence is the
    mechanism by which a disabled or unfunded sport spends nothing at all,
    rather than quietly sharing in the pool.

    A sport WITH an allocation is floored at one call whenever the day's total
    budget is non-zero. Without that floor, a small share (0.1 of 10 calls
    truncating to 0) would silently mean "never fetch", which reads as a
    broken pipeline rather than a budget decision.
    """
    share = ODDS_SPORT_ALLOCATION.get(str(sport or "").strip().lower())
    if not share or share <= 0:
        return 0
    total = daily_call_allowance(remaining_credits, today, cost_per_call)
    if total <= 0:
        return 0
    return max(1, int(total * share))
