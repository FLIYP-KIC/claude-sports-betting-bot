from datetime import date

import pytest

from analysis.budget import days_left_in_month, daily_call_allowance


def test_days_left_in_month_counts_today_as_remaining():
    # Aug 15 through Aug 31 inclusive = 17 days.
    assert days_left_in_month(date(2026, 8, 15)) == 17


def test_days_left_in_month_on_last_day_is_one():
    assert days_left_in_month(date(2026, 8, 31)) == 1


def test_days_left_in_month_handles_february_in_a_leap_year():
    assert days_left_in_month(date(2024, 2, 27)) == 3


def test_daily_call_allowance_paces_credits_across_remaining_days():
    # 170 credits, 17 days left, 10 credits a call => 1 call a day.
    assert daily_call_allowance(170, date(2026, 8, 15), cost_per_call=10) == 1


def test_daily_call_allowance_floors_rather_than_rounds_up():
    # 170/17 = 10 credits a day; at 7 a call that is 1 call, not 1.43.
    assert daily_call_allowance(170, date(2026, 8, 15), cost_per_call=7) == 1


def test_daily_call_allowance_is_zero_when_credits_are_exhausted():
    assert daily_call_allowance(0, date(2026, 8, 15), cost_per_call=7) == 0


def test_daily_call_allowance_is_zero_for_negative_credits():
    assert daily_call_allowance(-5, date(2026, 8, 15), cost_per_call=7) == 0


def test_daily_call_allowance_rejects_non_positive_cost():
    with pytest.raises(ValueError):
        daily_call_allowance(100, date(2026, 8, 15), cost_per_call=0)


from analysis.budget import sport_call_allowance


def test_sport_call_allowance_splits_by_configured_share(monkeypatch):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.5, "nfl": 0.5}
    )
    # 170 credits / 17 days = 10/day; at 1 credit a call that is 10 calls,
    # split evenly => 5 each.
    assert sport_call_allowance("mlb", 170, date(2026, 8, 15), 1) == 5
    assert sport_call_allowance("nfl", 170, date(2026, 8, 15), 1) == 5


def test_sport_call_allowance_gives_at_least_one_call_to_an_allocated_sport(monkeypatch):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.9, "nfl": 0.1}
    )
    # 10 calls a day * 0.1 = 1.0 -> 1. A sport with a real allocation and a
    # non-zero total budget always gets at least one call.
    assert sport_call_allowance("nfl", 170, date(2026, 8, 15), 1) == 1


def test_sport_call_allowance_is_zero_for_an_unallocated_sport(monkeypatch):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    assert sport_call_allowance("nba", 170, date(2026, 8, 15), 1) == 0


def test_sport_call_allowance_is_zero_when_the_day_budget_is_zero(monkeypatch):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.5, "nfl": 0.5}
    )
    assert sport_call_allowance("mlb", 0, date(2026, 8, 15), 1) == 0


def test_sport_call_allowance_is_case_insensitive(monkeypatch):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    assert sport_call_allowance("MLB", 170, date(2026, 8, 15), 1) == 10


# ── Apportionment invariant: allowances must sum to the daily budget ──────────
#
# Independent per-sport rounding does not respect the total. Measured before the
# fix: at 63 credits (1 affordable call/day) five allocated sports were each
# granted 1 call — 5x the affordable spend — while at 200 credits two sports
# summed to 5 against a total of 6, wasting a call. Largest-remainder
# apportionment fixes both directions at once.

_ALLOCATIONS = [
    {"mlb": 0.6, "nfl": 0.4},
    {"mlb": 0.4, "nfl": 0.3, "nba": 0.2, "ufc": 0.1},
    {"mlb": 0.25, "nfl": 0.25, "nba": 0.2, "ufc": 0.15, "tennis": 0.15},
]


@pytest.mark.parametrize("allocation", _ALLOCATIONS)
@pytest.mark.parametrize("credits", [0, 1, 4, 63, 200, 500])
def test_per_sport_allowances_never_exceed_the_daily_total(
    monkeypatch, allocation, credits
):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", allocation)
    today = date(2026, 8, 16)
    total = daily_call_allowance(credits, today, 2)
    granted = sum(sport_call_allowance(s, credits, today, 2) for s in allocation)
    assert granted <= total


@pytest.mark.parametrize("allocation", _ALLOCATIONS)
@pytest.mark.parametrize("credits", [4, 63, 200, 500])
def test_apportionment_spends_the_whole_daily_budget(monkeypatch, allocation, credits):
    """No call is left unallocated — under-spending wastes a scarce budget."""
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", allocation)
    today = date(2026, 8, 16)
    total = daily_call_allowance(credits, today, 2)
    granted = sum(sport_call_allowance(s, credits, today, 2) for s in allocation)
    assert granted == total


def test_the_largest_share_wins_the_only_affordable_call(monkeypatch):
    """At one affordable call, the biggest allocation takes it.

    Starving the smaller sport is correct here: you cannot spend what you do
    not have, and splitting the last call between two sports would spend two.
    """
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.6, "nfl": 0.4}
    )
    today = date(2026, 8, 16)
    assert daily_call_allowance(63, today, 2) == 1
    assert sport_call_allowance("mlb", 63, today, 2) == 1
    assert sport_call_allowance("nfl", 63, today, 2) == 0


def test_apportionment_is_deterministic_across_calls(monkeypatch):
    """Ties break by sport name, so two processes agree on the same day.

    picks-morning and close-capture each compute the allowance independently;
    a nondeterministic tie-break would let them disagree about who may fetch.
    """
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.5, "nfl": 0.5}
    )
    today = date(2026, 8, 16)
    first = [sport_call_allowance(s, 130, today, 2) for s in ("mlb", "nfl")]
    for _ in range(5):
        assert [sport_call_allowance(s, 130, today, 2) for s in ("mlb", "nfl")] == first
