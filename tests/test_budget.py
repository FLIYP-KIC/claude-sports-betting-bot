from datetime import date

import pytest

from analysis.budget import days_left_in_month, daily_call_allowance


@pytest.fixture(autouse=True)
def all_sports_eligible(monkeypatch):
    """Neutralize the eligibility filter for the pure-math tests.

    apportion_calls() only apportions to sports that are enabled AND in
    season. That filter is real behavior with its own tests below, but it
    would otherwise silently zero out most of the allocations these
    apportionment tests use (only mlb is enabled, and nfl/nba are out of
    season in August), turning tests about rounding into tests about
    configuration. Tests that care about the filter opt back in by
    monkeypatching these names themselves.
    """
    monkeypatch.setattr("analysis.budget.is_sport_enabled", lambda sport: True)
    monkeypatch.setattr("analysis.budget.is_sport_in_season", lambda sport, on: True)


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


# ── Eligibility: only sports that can actually spend get a share ──────────────
#
# apportion_calls() used to split the budget across every configured sport
# regardless of whether it was enabled or in season. Live that meant NFL held a
# 40% reservation against a critical budget while disabled AND out of season for
# August — nothing could spend it, and MLB went short by exactly that much.

from analysis.budget import apportion_calls, eligible_allocation


@pytest.fixture
def real_eligibility(monkeypatch):
    """Undo the autouse neutralizer — these tests are about the filter."""
    import config

    from analysis import budget

    monkeypatch.setattr(budget, "is_sport_enabled", config.is_sport_enabled)
    monkeypatch.setattr(budget, "is_sport_in_season", config.is_sport_in_season)
    return config


def test_a_disabled_sport_gets_nothing_and_its_share_redistributes(
    monkeypatch, real_eligibility
):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.6, "nfl": 0.4}
    )
    # Both in season in October; only mlb is enabled.
    monkeypatch.setattr(real_eligibility, "ENABLED_SPORTS", {"mlb"})
    today = date(2026, 10, 10)

    granted = apportion_calls(10, today)

    assert granted == {"mlb": 10}, "nfl's 40% must not be sequestered"


def test_an_out_of_season_sport_gets_nothing_and_its_share_redistributes(
    monkeypatch, real_eligibility
):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.6, "nfl": 0.4}
    )
    # Both enabled; August is out of season for nfl and in season for mlb.
    monkeypatch.setattr(real_eligibility, "ENABLED_SPORTS", {"mlb", "nfl"})
    today = date(2026, 8, 16)

    granted = apportion_calls(10, today)

    assert granted == {"mlb": 10}


def test_everything_is_zero_when_no_sport_is_eligible(monkeypatch, real_eligibility):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.6, "nfl": 0.4}
    )
    monkeypatch.setattr(real_eligibility, "ENABLED_SPORTS", set())
    today = date(2026, 8, 16)

    assert apportion_calls(10, today) == {}
    assert sport_call_allowance("mlb", 500, today, 2) == 0
    assert sport_call_allowance("nfl", 500, today, 2) == 0


def test_eligible_allocation_requires_both_enabled_and_in_season(
    monkeypatch, real_eligibility
):
    monkeypatch.setattr(
        "analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 0.6, "nfl": 0.4}
    )
    monkeypatch.setattr(real_eligibility, "ENABLED_SPORTS", {"nfl"})

    # nfl enabled but out of season in August -> nothing eligible.
    assert eligible_allocation(date(2026, 8, 16)) == {}
    # nfl enabled and in season in October -> eligible.
    assert eligible_allocation(date(2026, 10, 10)) == {"nfl": 0.4}


@pytest.mark.parametrize("credits", [0, 1, 4, 63, 200, 500])
def test_the_sum_invariant_still_holds_under_filtering(
    monkeypatch, real_eligibility, credits
):
    """Filtering must not create or destroy calls, only move them.

    The eligible sports together must still spend exactly the day's total —
    the whole point of the fix is that a filtered-out sport's share is
    redistributed rather than sequestered or lost.
    """
    allocation = {"mlb": 0.4, "nfl": 0.3, "nba": 0.2, "ufc": 0.1}
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", allocation)
    monkeypatch.setattr(real_eligibility, "ENABLED_SPORTS", {"mlb", "ufc"})
    today = date(2026, 8, 16)  # mlb + ufc in season, nfl + nba are not

    total = daily_call_allowance(credits, today, 2)
    granted = sum(sport_call_allowance(s, credits, today, 2) for s in allocation)
    assert granted == total


def test_todays_real_configuration_gives_mlb_the_whole_budget(real_eligibility):
    """Production sanity check against the shipped config, not a stub.

    Only mlb is enabled and it is the only allocated sport in season in
    August, so the entire day's budget is spendable by it.
    """
    today = date(2026, 8, 16)
    assert eligible_allocation(today) == {"mlb": 0.60}
    total = daily_call_allowance(60, today, 2)
    assert sport_call_allowance("mlb", 60, today, 2) == total
    assert sport_call_allowance("nfl", 60, today, 2) == 0
