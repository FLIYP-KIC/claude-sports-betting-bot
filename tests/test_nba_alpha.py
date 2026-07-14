"""Tests for analysis/nba_alpha.py — NBA v1 alpha model (T4.4).

No network: ``_fetch_raw_team_rows`` (the only nba_api touchpoint, imported
lazily inside it) is monkeypatched with a fake. Everything else is pure math.
Mirrors tests/test_mlb_alpha.py section-for-section.
"""
from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest

import analysis.mlb_alpha as mlb_alpha
import analysis.nba_alpha as nba_alpha
from analysis.nba_alpha import (
    B2B_PENALTY,
    HFA_HOME_PROB,
    MIN_GAMES_PLAYED,
    NET_RATING_CLAMP,
    NET_RATING_K,
    SHRINK_PRIOR_GAMES,
    apply_hfa,
    b2b_adjustment,
    current_nba_season,
    fetch_nba_team_stats,
    lookup_team_stats,
    nba_alpha_prob,
    net_rating_delta,
    shrink_w_pct,
    team_strength_log5,
)


# ── v1 constants are load-bearing for the October wiring ────────────────────

def test_v1_constants_match_spec():
    assert HFA_HOME_PROB == 0.60
    assert SHRINK_PRIOR_GAMES == 15
    assert B2B_PENALTY == 0.035
    assert NET_RATING_K == 0.025
    assert NET_RATING_CLAMP == 0.12
    assert MIN_GAMES_PLAYED == 10


# ── shared pure math is imported from mlb_alpha, not forked ─────────────────

def test_log5_and_apply_hfa_are_the_mlb_alpha_functions():
    assert nba_alpha.team_strength_log5 is mlb_alpha.team_strength_log5
    assert nba_alpha.apply_hfa is mlb_alpha.apply_hfa


def test_log5_known_value_via_nba_namespace():
    # h=0.6, a=0.4: 0.36 / (0.36 + 0.16) = 0.6923...
    assert team_strength_log5(0.6, 0.4) == pytest.approx(0.6923, abs=1e-4)


def test_apply_hfa_with_nba_constant_on_even_game():
    assert apply_hfa(0.5, HFA_HOME_PROB) == pytest.approx(0.60, abs=1e-12)


# ── shrink_w_pct (NBA prior = 15, NOT the MLB 20) ────────────────────────────

def test_shrink_zero_games_is_exactly_half():
    assert shrink_w_pct(0.75, 0) == pytest.approx(0.5)


def test_shrink_known_value_uses_nba_prior():
    # (0.6*30 + 0.5*15) / (30 + 15) = 25.5 / 45
    assert shrink_w_pct(0.6, 30) == pytest.approx(25.5 / 45)


def test_shrink_differs_from_mlb_shrink_at_same_inputs():
    # Different priors (15 vs 20) must yield different shrinkage — this is
    # the drift-catcher proving nba_alpha did not import the MLB version.
    assert shrink_w_pct(0.6, 30) != mlb_alpha.shrink_w_pct(0.6, 30)


def test_shrink_approaches_raw_w_pct_for_large_samples():
    assert shrink_w_pct(0.6, 10_000) == pytest.approx(0.6, abs=1e-3)


def test_shrink_pulls_toward_half_from_both_sides():
    assert 0.5 < shrink_w_pct(0.7, 25) < 0.7
    assert 0.3 < shrink_w_pct(0.3, 25) < 0.5


def test_shrink_leaves_exactly_half_unchanged():
    assert shrink_w_pct(0.5, 41) == pytest.approx(0.5)


# ── net_rating_delta ─────────────────────────────────────────────────────────

def test_net_rating_delta_zero_when_ratings_equal():
    assert net_rating_delta(3.5, 3.5) == 0.0


def test_net_rating_delta_positive_when_home_rating_better():
    assert net_rating_delta(3.0, 0.0) == pytest.approx(NET_RATING_K * 3.0)


def test_net_rating_delta_negative_when_away_rating_better():
    assert net_rating_delta(0.0, 3.0) == pytest.approx(-NET_RATING_K * 3.0)


def test_net_rating_delta_uses_gap_not_absolute_levels():
    assert net_rating_delta(2.0, -2.0) == pytest.approx(NET_RATING_K * 4.0)
    assert net_rating_delta(-1.0, -5.0) == pytest.approx(net_rating_delta(9.0, 5.0))


def test_net_rating_delta_clamps_positive_side():
    assert net_rating_delta(10.0, 0.0) == NET_RATING_CLAMP  # raw 0.25


def test_net_rating_delta_clamps_negative_side():
    assert net_rating_delta(-6.0, 6.0) == -NET_RATING_CLAMP  # raw -0.30


def test_net_rating_delta_saturates_at_4_8_point_gap():
    assert net_rating_delta(4.8, 0.0) == pytest.approx(NET_RATING_CLAMP)


# ── b2b_adjustment ───────────────────────────────────────────────────────────

def test_b2b_home_only_penalizes_home():
    assert b2b_adjustment(True, False) == -B2B_PENALTY


def test_b2b_away_only_helps_home():
    assert b2b_adjustment(False, True) == B2B_PENALTY


def test_b2b_both_tired_nets_to_zero():
    assert b2b_adjustment(True, True) == 0.0


def test_b2b_neither_is_zero():
    assert b2b_adjustment(False, False) == 0.0


# ── nba_alpha_prob ───────────────────────────────────────────────────────────

REC_STRONG = {"w_pct": 0.70, "gp": 40}
REC_WEAK = {"w_pct": 0.35, "gp": 40}
REC_EVEN = {"w_pct": 0.50, "gp": 30}


def test_alpha_happy_path_matches_component_chain():
    h = shrink_w_pct(0.70, 40)
    a = shrink_w_pct(0.35, 40)
    expected = (
        apply_hfa(team_strength_log5(h, a), HFA_HOME_PROB)
        + net_rating_delta(6.0, -4.0)     # 10-pt gap -> clamped +0.12
        + b2b_adjustment(False, True)     # away tired -> +0.035
    )

    result = nba_alpha_prob(REC_STRONG, REC_WEAK, 6.0, -4.0, False, True)

    assert result == pytest.approx(expected, abs=1e-12)
    # Absolute anchor so the component chain itself can't silently drift.
    assert 0.93 < result < 0.98


def test_alpha_directionality_better_team_with_rest_edge_clears_half_by_margin():
    result = nba_alpha_prob(
        {"w_pct": 0.60, "gp": 40}, {"w_pct": 0.45, "gp": 40}, 2.5, -1.5, False, False
    )
    assert result is not None
    assert result > 0.65
    assert 0.75 < result < 0.85  # ≈0.80 at v1 constants


def test_alpha_neutral_inputs_land_on_hfa_baseline():
    result = nba_alpha_prob(REC_EVEN, dict(REC_EVEN), 0.0, 0.0, False, False)
    assert result == pytest.approx(HFA_HOME_PROB, abs=1e-12)


def test_alpha_home_b2b_shifts_neutral_game_down_by_exactly_the_penalty():
    result = nba_alpha_prob(REC_EVEN, dict(REC_EVEN), 0.0, 0.0, True, False)
    assert result == pytest.approx(HFA_HOME_PROB - B2B_PENALTY, abs=1e-12)


def test_alpha_both_b2b_cancels_back_to_baseline():
    result = nba_alpha_prob(REC_EVEN, dict(REC_EVEN), 0.0, 0.0, True, True)
    assert result == pytest.approx(HFA_HOME_PROB, abs=1e-12)


def test_alpha_abstains_when_home_record_missing():
    assert nba_alpha_prob(None, REC_WEAK, 5.0, -2.0, False, False) is None


def test_alpha_abstains_when_away_record_missing():
    assert nba_alpha_prob(REC_STRONG, None, 5.0, -2.0, False, False) is None


def test_alpha_abstains_when_record_lacks_required_fields():
    assert nba_alpha_prob({"gp": 40}, REC_WEAK, 5.0, -2.0, False, False) is None
    assert nba_alpha_prob(REC_STRONG, {"w_pct": 0.35}, 5.0, -2.0, False, False) is None


def test_alpha_abstains_when_either_team_below_min_games():
    thin = {"w_pct": 0.80, "gp": MIN_GAMES_PLAYED - 1}
    assert nba_alpha_prob(thin, REC_WEAK, 5.0, -2.0, False, False) is None
    assert nba_alpha_prob(REC_STRONG, dict(thin), 5.0, -2.0, False, False) is None


def test_alpha_accepts_records_at_exactly_min_games():
    boundary = {"w_pct": 0.60, "gp": MIN_GAMES_PLAYED}
    result = nba_alpha_prob(boundary, dict(boundary), 1.0, -1.0, False, False)
    assert result is not None


def test_alpha_abstains_when_home_net_rating_is_none():
    assert nba_alpha_prob(REC_STRONG, REC_WEAK, None, -2.0, False, False) is None


def test_alpha_abstains_when_away_net_rating_is_none():
    assert nba_alpha_prob(REC_STRONG, REC_WEAK, 5.0, None, False, False) is None


def test_alpha_clamps_to_upper_bound():
    juggernaut = {"w_pct": 0.95, "gp": 1000}
    doormat = {"w_pct": 0.05, "gp": 1000}
    result = nba_alpha_prob(juggernaut, doormat, 15.0, -15.0, False, True)
    assert result == 0.98


def test_alpha_clamps_to_lower_bound():
    juggernaut = {"w_pct": 0.95, "gp": 1000}
    doormat = {"w_pct": 0.05, "gp": 1000}
    result = nba_alpha_prob(doormat, juggernaut, -15.0, 15.0, True, False)
    assert result == 0.02


# ── current_nba_season ───────────────────────────────────────────────────────

def test_season_before_october_belongs_to_prior_start_year():
    assert current_nba_season(date(2026, 7, 14)) == "2025-26"
    assert current_nba_season(date(2026, 9, 30)) == "2025-26"


def test_season_from_october_uses_current_start_year():
    assert current_nba_season(date(2026, 10, 20)) == "2026-27"
    assert current_nba_season(date(2026, 12, 25)) == "2026-27"


def test_season_january_through_june_belongs_to_prior_start_year():
    assert current_nba_season(date(2027, 2, 1)) == "2026-27"
    assert current_nba_season(date(2027, 6, 15)) == "2026-27"


# ── fetch_nba_team_stats (mocked nba_api boundary) ───────────────────────────

ADVANCED_ROWS = [
    {"TEAM_ID": 1, "TEAM_NAME": "Boston Celtics", "GP": 20, "W": 16, "L": 4,
     "W_PCT": 0.800, "NET_RATING": 8.5, "PACE": 98.0},
    {"TEAM_ID": 2, "TEAM_NAME": "Los Angeles Lakers", "GP": 20, "W": 11, "L": 9,
     "W_PCT": 0.550, "NET_RATING": 1.2, "PACE": 101.3},
    {"TEAM_ID": 3, "TEAM_NAME": "Los Angeles Clippers", "GP": 19, "W": 10, "L": 9,
     "W_PCT": 0.526, "NET_RATING": 0.4, "PACE": 99.8},
    {"TEAM_ID": 4, "TEAM_NAME": "Detroit Pistons", "GP": 21, "W": 5, "L": 16,
     "W_PCT": 0.238, "NET_RATING": -7.9, "PACE": 100.1},
]


@pytest.fixture(autouse=True)
def clear_stats_cache():
    nba_alpha._clear_stats_cache()
    yield
    nba_alpha._clear_stats_cache()


@pytest.fixture
def fake_fetch_rows(monkeypatch):
    fake = MagicMock(return_value=[dict(r) for r in ADVANCED_ROWS])
    monkeypatch.setattr(nba_alpha, "_fetch_raw_team_rows", fake)
    return fake


def test_fetch_stats_parses_names_to_w_pct_gp_and_net_rating(fake_fetch_rows):
    stats = fetch_nba_team_stats()

    assert stats["Boston Celtics"] == {
        "w_pct": pytest.approx(0.800), "gp": 20, "net_rating": pytest.approx(8.5),
    }
    assert stats["Detroit Pistons"] == {
        "w_pct": pytest.approx(0.238), "gp": 21, "net_rating": pytest.approx(-7.9),
    }
    assert set(stats) == {
        "Boston Celtics", "Los Angeles Lakers", "Los Angeles Clippers",
        "Detroit Pistons",
    }


def test_fetch_stats_defaults_season_to_current_nba_season(fake_fetch_rows):
    fetch_nba_team_stats()
    fake_fetch_rows.assert_called_once_with(current_nba_season())


def test_fetch_stats_is_cached_per_process(fake_fetch_rows):
    fetch_nba_team_stats()
    fetch_nba_team_stats()
    assert fake_fetch_rows.call_count == 1


def test_fetch_stats_caches_seasons_independently(fake_fetch_rows):
    fetch_nba_team_stats("2025-26")
    fetch_nba_team_stats("2026-27")
    fetch_nba_team_stats("2025-26")
    assert fake_fetch_rows.call_count == 2


def test_clear_stats_cache_forces_refetch(fake_fetch_rows):
    fetch_nba_team_stats()
    nba_alpha._clear_stats_cache()
    fetch_nba_team_stats()
    assert fake_fetch_rows.call_count == 2


def test_fetch_stats_returns_empty_on_exception(fake_fetch_rows):
    fake_fetch_rows.side_effect = RuntimeError("stats.nba.com down")
    assert fetch_nba_team_stats() == {}


def test_fetch_stats_failure_is_not_cached_so_next_call_retries(fake_fetch_rows):
    fake_fetch_rows.side_effect = [
        RuntimeError("boom"), [dict(r) for r in ADVANCED_ROWS],
    ]

    assert fetch_nba_team_stats() == {}
    stats = fetch_nba_team_stats()

    assert stats["Boston Celtics"]["gp"] == 20
    assert fake_fetch_rows.call_count == 2


def test_fetch_stats_defensive_against_malformed_rows(fake_fetch_rows):
    fake_fetch_rows.return_value = [
        {"TEAM_NAME": "Good Team", "GP": 10, "W": 6, "W_PCT": 0.600,
         "NET_RATING": 2.0},
        {"GP": 10, "W_PCT": 0.5, "NET_RATING": 1.0},                # no name
        {"TEAM_NAME": "Bad GP", "GP": "x", "W_PCT": 0.5, "NET_RATING": 1.0},
        {"TEAM_NAME": "Zero GP", "GP": 0, "W_PCT": 0.5, "NET_RATING": 1.0},
        {"TEAM_NAME": "No Net", "GP": 10, "W_PCT": 0.5},            # net missing
        {"TEAM_NAME": "Bad Net", "GP": 10, "W_PCT": 0.5, "NET_RATING": "n/a"},
        {"TEAM_NAME": "No W Signal", "GP": 10, "NET_RATING": 1.0},  # no W_PCT, no W
        "not-a-dict",
    ]

    stats = fetch_nba_team_stats()

    assert stats == {
        "Good Team": {"w_pct": pytest.approx(0.6), "gp": 10,
                      "net_rating": pytest.approx(2.0)},
    }


def test_fetch_stats_computes_w_pct_from_w_and_gp_when_w_pct_missing(fake_fetch_rows):
    fake_fetch_rows.return_value = [
        {"TEAM_NAME": "Fallback Team", "GP": 20, "W": 13, "NET_RATING": 3.3},
    ]

    stats = fetch_nba_team_stats()

    assert stats["Fallback Team"]["w_pct"] == pytest.approx(13 / 20)


def test_fetch_stats_returns_empty_for_non_list_payload(fake_fetch_rows):
    fake_fetch_rows.return_value = {"not": "a list"}
    assert fetch_nba_team_stats() == {}


def test_fetch_stats_returns_copies_not_cache_references(fake_fetch_rows):
    first = fetch_nba_team_stats()
    first["Boston Celtics"]["w_pct"] = 999.0
    first["Detroit Pistons"] = "clobbered"

    second = fetch_nba_team_stats()

    assert second["Boston Celtics"]["w_pct"] == pytest.approx(0.800)
    assert second["Detroit Pistons"]["gp"] == 21


# ── lookup_team_stats ────────────────────────────────────────────────────────

STATS = {
    "Boston Celtics": {"w_pct": 0.800, "gp": 20, "net_rating": 8.5},
    "Los Angeles Lakers": {"w_pct": 0.550, "gp": 20, "net_rating": 1.2},
    "Los Angeles Clippers": {"w_pct": 0.526, "gp": 19, "net_rating": 0.4},
}


def test_lookup_exact_match():
    assert lookup_team_stats(STATS, "Boston Celtics") == STATS["Boston Celtics"]


def test_lookup_case_insensitive_match():
    assert lookup_team_stats(STATS, "boston celtics") == STATS["Boston Celtics"]


def test_lookup_unique_substring_match():
    assert lookup_team_stats(STATS, "Celtics") == STATS["Boston Celtics"]


def test_lookup_matches_when_query_contains_full_name():
    # Defensive: an odds feed decorating the name must still resolve.
    assert (
        lookup_team_stats(STATS, "Boston Celtics Basketball Club")
        == STATS["Boston Celtics"]
    )


def test_lookup_ambiguous_substring_returns_none():
    # "Los Angeles" matches both the Lakers and the Clippers.
    assert lookup_team_stats(STATS, "Los Angeles") is None


def test_lookup_miss_returns_none():
    assert lookup_team_stats(STATS, "Seattle SuperSonics") is None


def test_lookup_empty_stats_returns_none():
    assert lookup_team_stats({}, "Boston Celtics") is None


def test_lookup_empty_name_returns_none():
    assert lookup_team_stats(STATS, "") is None
    assert lookup_team_stats(STATS, "   ") is None
