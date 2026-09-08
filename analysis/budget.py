"""Month-paced Odds API credit budgeting. Pure math, no I/O beyond reading
config constants.

There used to be a FLOOR guard in run_daily that stopped fetching below 50
remaining credits. That was an emergency brake roughly two days from zero and
did nothing to make a 500/month allowance last a month — measured burn ran
several times the rate the cap affords. Worse, once this module was pacing at
~1 call/day the balance crossed 50 with most of the month still affordable, so
the floor halted picks outright; it has since been deleted.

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

from config import (
    ODDS_CLOSE_RESERVE,
    ODDS_SPORT_ALLOCATION,
    is_sport_enabled,
    is_sport_in_season,
)

# The two things a fetch can be for. picks-morning prices tomorrow's slate;
# close-capture records the closing line that makes those picks gradeable.
PHASE_PICKS = "picks"
PHASE_CLOSE = "close"

# A counter key only. phase_allowance() deliberately does NOT recognise it, so
# an unrecognised phase still gets 0 there — futures are capped by the fixed
# config.ODDS_FUTURES_DAILY_CALLS line item instead, and never draw on the
# apportioned pool that protects MLB's close capture.
PHASE_FUTURES = "futures"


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


def eligible_allocation(today: date) -> dict[str, float]:
    """Allocated sports that can actually spend a call on ``today``.

    A share is only real if the sport is BOTH enabled (config.ENABLED_SPORTS)
    and in season (config.SPORT_ACTIVE_MONTHS). Apportioning to a sport that
    is neither does not save the credits — it sequesters them, because no
    caller will ever fetch that sport to spend them.

    Measured live on 2026-08-16: NFL held a 40% reservation against a budget
    of ~1 call/day while disabled AND out of season for August, so MLB — the
    only sport that could fetch at all — went short by exactly that share.
    """
    return {
        sport: weight
        for sport, weight in ODDS_SPORT_ALLOCATION.items()
        if weight
        and weight > 0
        and is_sport_enabled(sport)
        and is_sport_in_season(sport, today)
    }


def apportion_calls(total: int, today: date) -> dict[str, int]:
    """Split ``total`` calls across eligible sports by largest remainder.

    Only sports eligible on ``today`` participate (see eligible_allocation);
    an ineligible sport's share is redistributed to those that remain rather
    than held against a budget nothing can draw on.

    Hamilton apportionment: give each sport the whole part of its exact share,
    then hand the leftover calls to the largest fractional parts. The result is
    guaranteed to sum to exactly ``total``.

    Independent per-sport rounding cannot make that guarantee, and both of its
    failure modes were measured on live numbers:

      - Flooring each sport at one call let FIVE allocated sports take one call
        each when only ONE was affordable — 5x the budget, in a guard whose
        entire purpose is preventing over-spend.
      - Plain truncation went the other way: two sports summed to 5 against a
        total of 6, quietly wasting a call from a scarce allowance.

    At very tight budgets the largest allocation wins the only affordable call
    and smaller sports get nothing that day. That is the correct outcome — you
    cannot spend what you do not have, and splitting the last call between two
    sports would spend two.

    Ties break by sport name so the split is deterministic. picks-morning and
    close-capture compute this independently in separate processes; a
    nondeterministic tie-break would let them disagree about who may fetch.
    """
    allocated = eligible_allocation(today)
    if not allocated or total <= 0:
        return {sport: 0 for sport in allocated}

    weight_sum = sum(allocated.values())
    exact = {s: total * w / weight_sum for s, w in allocated.items()}
    granted = {s: int(v) for s, v in exact.items()}

    leftover = total - sum(granted.values())
    if leftover > 0:
        by_remainder = sorted(allocated, key=lambda s: (-(exact[s] - granted[s]), s))
        for sport in by_remainder[:leftover]:
            granted[sport] += 1
    return granted


def sport_call_allowance(
    sport: str,
    remaining_credits: int,
    today: date,
    cost_per_call: int,
) -> int:
    """Calls ``sport`` may make today under its configured allocation.

    A sport absent from ODDS_SPORT_ALLOCATION gets zero — that absence is the
    mechanism by which an unfunded sport spends nothing at all, rather than
    quietly sharing in the pool. A sport that is present but disabled or out
    of season likewise gets zero, and its share goes to the sports that can
    actually use it (see eligible_allocation).

    Eligible sports split the day's budget by apportion_calls, which
    guarantees the per-sport allowances sum to exactly what the day affords.
    """
    key = str(sport or "").strip().lower()
    share = ODDS_SPORT_ALLOCATION.get(key)
    if not share or share <= 0:
        return 0
    total = daily_call_allowance(remaining_credits, today, cost_per_call)
    return apportion_calls(total, today).get(key, 0)


def phase_allowance(
    sport: str,
    remaining_credits: int,
    today: date,
    cost_per_call: int,
    phase: str,
) -> int:
    """Calls ``sport`` may make today in ``phase`` ("picks" or "close").

    The sport's whole-day allowance is split, not shared: ``close`` gets
    ODDS_CLOSE_RESERVE calls off the top (capped at the total, so the picks
    phase can never go negative) and ``picks`` gets whatever is left. The two
    phases therefore still sum to exactly the day's allowance.

    Reserving rather than first-come-first-served is the entire point. The
    allowance used to be one undifferentiated pool: picks-morning ran at 07:00
    and took it, and close-capture at 15:45 got nothing, found no games, and
    reported "0 close snapshots stored" without an exception or an alert. CLV
    is the primary KPI and the only one that converges on a single season of
    data, so losing it silently is the worst outcome available.

    WHEN total == 1 THE PICKS PHASE GETS 0. That is deliberate, not an edge
    case to smooth over: capturing the close on a bet already placed is worth
    more than adding a bet nobody can ever grade. It also means the budget is
    too tight to serve both legs, which the caller should say out loud.

    ABOVE one call the reserve YIELDS rather than starve picks. With
    ODDS_CLOSE_RESERVE raised to 2 (the day-game capture, 2026-09-07) a flat
    take would spend both calls of a 2-call day on closing lines for a bet
    that was never placed. So the reserve is capped at ``total - 1`` once
    more than one call is affordable — the second close pass is a
    nice-to-have, the first is not. At the old reserve of 1 this formula is
    the identity, so it changes nothing that was previously measured.

    An unrecognised phase gets 0 — the safe direction, so a typo starves a
    fetch rather than minting a fresh allowance.
    """
    total = sport_call_allowance(sport, remaining_credits, today, cost_per_call)
    reserve = min(ODDS_CLOSE_RESERVE, max(1, total - 1)) if total else 0
    normalized = str(phase or "").strip().lower()
    if normalized == PHASE_CLOSE:
        return reserve
    if normalized == PHASE_PICKS:
        return total - reserve
    return 0
