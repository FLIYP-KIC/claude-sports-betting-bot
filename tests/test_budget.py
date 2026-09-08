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


# ── Phase reservation: the CLV close leg is held off the top ──────────────────
#
# The per-sport allowance used to be one undifferentiated pool taken by whoever
# called first. picks-morning runs at 07:00 and took it; close-capture at 15:45
# got [], found no games, and reported "0 close snapshots stored" with no
# exception and no alert — so CLV, the primary KPI, died silently.

from analysis.budget import phase_allowance

_TODAY = date(2026, 8, 15)  # 17 days left in the month


@pytest.fixture
def only_mlb_allocated(monkeypatch):
    """mlb takes the whole day's budget, so the numbers below isolate the
    phase split from the per-sport apportionment."""
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})


def _phases(remaining: int) -> tuple[int, int]:
    """(picks, close) allowances for mlb at ``remaining`` credits."""
    return (
        phase_allowance("mlb", remaining, _TODAY, 1, "picks"),
        phase_allowance("mlb", remaining, _TODAY, 1, "close"),
    )


@pytest.mark.parametrize(
    "remaining, expected_picks, expected_close",
    [
        (0, 0, 0),     # nothing affordable: no reserve to hold
        (17, 0, 1),    # 1 call/day: close takes it, picks starves — deliberate
        (34, 1, 1),    # 2 calls/day
        (170, 8, 2),   # 10 calls/day — reserve 2 since 2026-09-07 (day games)
        (510, 28, 2),  # 30 calls/day — the reserve stays flat, not proportional
    ],
)
def test_close_gets_its_reserve_and_picks_gets_the_remainder(
    only_mlb_allocated, remaining, expected_picks, expected_close
):
    assert _phases(remaining) == (expected_picks, expected_close)


def test_at_a_single_affordable_call_close_wins_and_picks_gets_zero(only_mlb_allocated):
    """The deliberate starve, called out on its own because it is the whole
    design decision: capturing the close on a bet already placed is worth more
    than adding one nobody can ever grade."""
    assert sport_call_allowance("mlb", 17, _TODAY, 1) == 1
    picks, close = _phases(17)
    assert close == 1
    assert picks == 0


@pytest.mark.parametrize("remaining", [0, 17, 34, 170, 510])
def test_the_phases_together_spend_exactly_the_sport_total(only_mlb_allocated, remaining):
    """Reserving must move calls between phases, never create or destroy them."""
    total = sport_call_allowance("mlb", remaining, _TODAY, 1)
    picks, close = _phases(remaining)
    assert picks + close == total


@pytest.mark.parametrize("phase", ["", "closing", "pick", "unknown", None])
def test_an_unrecognised_phase_gets_nothing(only_mlb_allocated, phase):
    """Zero is the safe direction: a typo must not mint a fresh allowance."""
    assert phase_allowance("mlb", 170, _TODAY, 1, phase) == 0


@pytest.mark.parametrize("phase", ["PICKS", " picks ", "Picks"])
def test_phase_matching_is_case_and_whitespace_insensitive(only_mlb_allocated, phase):
    """Must agree with budget_state's key normalisation exactly.

    If one side normalised and the other did not, a phase spelled with odd
    casing would be granted an allowance under one key and counted under
    another — an unbounded allowance that no test would notice.
    """
    # Compared against the canonical spelling, not a literal: this test is
    # about normalisation, and a hardcoded count silently breaks whenever
    # ODDS_CLOSE_RESERVE moves (it did, 1 -> 2 on 2026-09-07).
    canonical = phase_allowance("mlb", 170, _TODAY, 1, "picks")
    assert canonical > 0, "fixture must leave picks a non-trivial allowance"
    assert phase_allowance("mlb", 170, _TODAY, 1, phase) == canonical


def test_the_reserve_never_exceeds_the_total_allowance(only_mlb_allocated, monkeypatch):
    """A reserve larger than the budget cannot push the picks phase negative."""
    monkeypatch.setattr("analysis.budget.ODDS_CLOSE_RESERVE", 5)
    picks, close = _phases(17)  # only 1 call affordable
    assert close == 1
    assert picks == 0


def test_an_unallocated_sport_gets_nothing_in_either_phase(only_mlb_allocated):
    assert phase_allowance("nba", 170, _TODAY, 1, "picks") == 0
    assert phase_allowance("nba", 170, _TODAY, 1, "close") == 0


# ── The close reserve degrades gracefully above one call ────────────────────
#
# The reserve went 1 -> 2 on 2026-09-07 for the day-game capture. Taking it
# flat off the top would mean a 2-call day spends BOTH on closing lines and
# leaves picks zero — two closes for a bet that was never placed. The reserve
# yields instead, keeping the documented total==1 rule intact.

@pytest.mark.parametrize(
    "total, expected_close, expected_picks",
    [
        (0, 0, 0),   # nothing affordable
        (1, 1, 0),   # DOCUMENTED: close takes the only call, picks starves
        (2, 1, 1),   # the reserve yields rather than zero out picks
        (3, 2, 1),   # from here it can take its full share
        (10, 2, 8),
    ],
)
def test_the_close_reserve_never_takes_the_last_call_from_picks(
    monkeypatch, total, expected_close, expected_picks
):
    import analysis.budget as budget

    monkeypatch.setattr(budget, "sport_call_allowance", lambda *a, **k: total)
    monkeypatch.setattr(budget, "ODDS_CLOSE_RESERVE", 2)

    close = budget.phase_allowance("mlb", 999, _TODAY, 1, "close")
    picks = budget.phase_allowance("mlb", 999, _TODAY, 1, "picks")

    assert (close, picks) == (expected_close, expected_picks)
    assert close + picks == total, "the two phases must still sum to the allowance"
