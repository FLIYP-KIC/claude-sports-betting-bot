"""Tests for analysis/mlb_alpha.py — MLB v1 alpha model (T2.1).

No network: the ``statsapi`` module attribute on analysis.mlb_alpha is swapped
for a fake (same pattern as tests/test_pitcher_stats.py). Everything else is
pure math.
"""
from __future__ import annotations

import math

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import analysis.mlb_alpha as mlb_alpha
from analysis.mlb_alpha import (
    HFA_HOME_PROB,
    MIN_STARTER_INNINGS,
    PITCHER_DELTA_CLAMP,
    PITCHER_K_PER_FIP_RUN,
    SHRINK_PRIOR_GAMES,
    apply_hfa,
    fetch_mlb_team_records,
    lookup_team_record,
    mlb_alpha_prob,
    pitcher_delta,
    shrink_w_pct,
    team_strength_log5,
)


# ── v1 constants are load-bearing for the coordinator's wiring ───────────────

def test_v1_constants_match_spec():
    assert HFA_HOME_PROB == 0.54
    assert SHRINK_PRIOR_GAMES == 20
    assert PITCHER_K_PER_FIP_RUN == 0.035
    assert PITCHER_DELTA_CLAMP == 0.06
    assert MIN_STARTER_INNINGS == 20.0


# ── shrink_w_pct ─────────────────────────────────────────────────────────────

def test_shrink_zero_games_is_exactly_half():
    assert shrink_w_pct(0.75, 0) == pytest.approx(0.5)


def test_shrink_known_value():
    # (0.58*90 + 0.5*20) / (90 + 20) = 62.2 / 110
    assert shrink_w_pct(0.58, 90) == pytest.approx(62.2 / 110)


def test_shrink_approaches_raw_w_pct_for_large_samples():
    assert shrink_w_pct(0.6, 10_000) == pytest.approx(0.6, abs=1e-3)


def test_shrink_pulls_toward_half_from_both_sides():
    assert 0.5 < shrink_w_pct(0.7, 30) < 0.7
    assert 0.3 < shrink_w_pct(0.3, 30) < 0.5


def test_shrink_leaves_exactly_half_unchanged():
    assert shrink_w_pct(0.5, 45) == pytest.approx(0.5)


# ── team_strength_log5 ───────────────────────────────────────────────────────

def test_log5_equal_teams_is_half():
    assert team_strength_log5(0.5, 0.5) == pytest.approx(0.5)


def test_log5_known_value():
    # h=0.6, a=0.4: 0.6*0.6 / (0.6*0.6 + 0.4*0.4) = 0.36/0.52 = 0.6923...
    assert team_strength_log5(0.6, 0.4) == pytest.approx(0.6923, abs=1e-4)


def test_log5_complement_symmetry():
    assert team_strength_log5(0.6, 0.4) == pytest.approx(
        1.0 - team_strength_log5(0.4, 0.6), abs=1e-12
    )


def test_log5_clamps_inputs_to_upper_bound():
    assert team_strength_log5(1.2, 0.5) == pytest.approx(team_strength_log5(0.95, 0.5))


def test_log5_clamps_inputs_to_lower_bound():
    assert team_strength_log5(-0.5, 0.5) == pytest.approx(team_strength_log5(0.05, 0.5))


def test_log5_extreme_but_clamped_inputs_stay_inside_unit_interval():
    p = team_strength_log5(0.95, 0.05)
    assert p == pytest.approx(0.9025 / 0.905, abs=1e-9)
    assert 0.0 < p < 1.0


# ── apply_hfa ────────────────────────────────────────────────────────────────

def test_apply_hfa_on_even_game_yields_baseline():
    assert apply_hfa(0.5) == pytest.approx(HFA_HOME_PROB, abs=1e-12)


def test_apply_hfa_neutral_site_is_identity():
    assert apply_hfa(0.6287, 0.5) == pytest.approx(0.6287, abs=1e-12)


def test_apply_hfa_shifts_up_when_hfa_favors_home():
    assert apply_hfa(0.3) > 0.3


def test_apply_hfa_shifts_down_when_hfa_below_half():
    assert apply_hfa(0.6, 0.46) < 0.6


def test_apply_hfa_known_value():
    expected = 1.0 / (
        1.0 + math.exp(-(math.log(0.6287 / 0.3713) + math.log(0.54 / 0.46)))
    )
    assert apply_hfa(0.6287) == pytest.approx(expected, abs=1e-12)


# ── pitcher_delta ────────────────────────────────────────────────────────────

def test_pitcher_delta_zero_when_fips_equal():
    assert pitcher_delta(4.0, 4.0) == 0.0


def test_pitcher_delta_positive_when_home_starter_better():
    # Lower FIP is better; away 4.60 vs home 3.10 helps the HOME side.
    assert pitcher_delta(3.10, 4.60) == pytest.approx(0.035 * 1.5)


def test_pitcher_delta_negative_when_away_starter_better():
    assert pitcher_delta(4.60, 3.10) == pytest.approx(-0.035 * 1.5)


def test_pitcher_delta_clamps_positive_side():
    assert pitcher_delta(2.00, 6.00) == PITCHER_DELTA_CLAMP  # raw 0.14


def test_pitcher_delta_clamps_negative_side():
    assert pitcher_delta(6.00, 2.00) == -PITCHER_DELTA_CLAMP


# ── mlb_alpha_prob ───────────────────────────────────────────────────────────

REC_STRONG = {"w_pct": 0.58, "gp": 90}
REC_WEAK = {"w_pct": 0.42, "gp": 90}
ACE = {"fip": 3.10, "innings": 100.0}
BACKEND = {"fip": 4.60, "innings": 95.0}


def test_alpha_happy_path_matches_component_chain():
    h = shrink_w_pct(0.58, 90)
    a = shrink_w_pct(0.42, 90)
    expected = apply_hfa(team_strength_log5(h, a)) + pitcher_delta(3.10, 4.60)

    result = mlb_alpha_prob(REC_STRONG, REC_WEAK, ACE, BACKEND)

    assert result == pytest.approx(expected, abs=1e-12)
    # Absolute anchor so the component chain itself can't silently drift.
    assert 0.70 < result < 0.74


def test_alpha_neutral_inputs_land_on_hfa_baseline():
    even = {"w_pct": 0.5, "gp": 90}
    league_avg = {"fip": 4.00, "innings": 80.0}
    assert mlb_alpha_prob(even, dict(even), league_avg, dict(league_avg)) == pytest.approx(
        HFA_HOME_PROB, abs=1e-12
    )


def test_alpha_abstains_when_home_record_missing():
    assert mlb_alpha_prob(None, REC_WEAK, ACE, BACKEND) is None


def test_alpha_abstains_when_away_record_missing():
    assert mlb_alpha_prob(REC_STRONG, None, ACE, BACKEND) is None


def test_alpha_abstains_when_record_lacks_required_fields():
    assert mlb_alpha_prob({"gp": 90}, REC_WEAK, ACE, BACKEND) is None
    assert mlb_alpha_prob(REC_STRONG, {"w_pct": 0.42}, ACE, BACKEND) is None


def test_alpha_abstains_when_pitcher_missing_or_falsy():
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, None, BACKEND) is None
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, ACE, {}) is None


def test_alpha_abstains_when_fip_key_missing():
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, {"innings": 100.0}, BACKEND) is None


def test_alpha_abstains_when_fip_is_none():
    no_fip = {"fip": None, "innings": 100.0}
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, no_fip, BACKEND) is None


def test_alpha_abstains_when_starter_below_min_innings():
    thin = {"fip": 3.50, "innings": 19.9}
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, thin, BACKEND) is None
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, ACE, dict(thin)) is None


def test_alpha_accepts_starter_at_exactly_min_innings():
    boundary = {"fip": 3.50, "innings": MIN_STARTER_INNINGS}
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, boundary, BACKEND) is not None


def test_alpha_abstains_when_innings_key_missing():
    assert mlb_alpha_prob(REC_STRONG, REC_WEAK, {"fip": 3.50}, BACKEND) is None


def test_alpha_clamps_to_upper_bound():
    juggernaut = {"w_pct": 0.95, "gp": 1000}
    doormat = {"w_pct": 0.05, "gp": 1000}
    result = mlb_alpha_prob(juggernaut, doormat, {"fip": 1.50, "innings": 200.0},
                            {"fip": 6.50, "innings": 180.0})
    assert result == 0.98


def test_alpha_clamps_to_lower_bound():
    juggernaut = {"w_pct": 0.95, "gp": 1000}
    doormat = {"w_pct": 0.05, "gp": 1000}
    result = mlb_alpha_prob(doormat, juggernaut, {"fip": 6.50, "innings": 180.0},
                            {"fip": 1.50, "innings": 200.0})
    assert result == 0.02


# ── fetch_mlb_team_records (mocked statsapi) ─────────────────────────────────

STANDINGS_DATA = {
    201: {
        "div_name": "American League East",
        "teams": [
            {"name": "New York Yankees", "w": 55, "l": 35, "div_rank": "1"},
            {"name": "Boston Red Sox", "w": 48, "l": 42, "div_rank": "2"},
        ],
    },
    202: {
        "div_name": "American League Central",
        "teams": [
            {"name": "Detroit Tigers", "w": 52, "l": 38, "div_rank": "1"},
            {"name": "Chicago White Sox", "w": 30, "l": 60, "div_rank": "5"},
        ],
    },
}


@pytest.fixture(autouse=True)
def clear_records_cache():
    mlb_alpha._clear_records_cache()
    yield
    mlb_alpha._clear_records_cache()


@pytest.fixture
def fake_statsapi(monkeypatch):
    fake = SimpleNamespace(standings_data=MagicMock(return_value=STANDINGS_DATA))
    monkeypatch.setattr(mlb_alpha, "statsapi", fake)
    return fake


def test_fetch_records_parses_names_to_w_pct_and_gp(fake_statsapi):
    records = fetch_mlb_team_records()

    assert records["Detroit Tigers"] == {"w_pct": pytest.approx(52 / 90), "gp": 90}
    assert records["Chicago White Sox"] == {"w_pct": pytest.approx(30 / 90), "gp": 90}
    assert set(records) == {
        "New York Yankees", "Boston Red Sox", "Detroit Tigers", "Chicago White Sox",
    }


def test_fetch_records_is_cached_per_process(fake_statsapi):
    fetch_mlb_team_records()
    fetch_mlb_team_records()
    assert fake_statsapi.standings_data.call_count == 1


def test_clear_records_cache_forces_refetch(fake_statsapi):
    fetch_mlb_team_records()
    mlb_alpha._clear_records_cache()
    fetch_mlb_team_records()
    assert fake_statsapi.standings_data.call_count == 2


def test_fetch_records_returns_empty_on_exception(fake_statsapi):
    fake_statsapi.standings_data.side_effect = RuntimeError("MLB API down")
    assert fetch_mlb_team_records() == {}


def test_fetch_records_failure_is_not_cached_so_next_call_retries(fake_statsapi):
    fake_statsapi.standings_data.side_effect = [RuntimeError("boom"), STANDINGS_DATA]

    assert fetch_mlb_team_records() == {}
    records = fetch_mlb_team_records()

    assert records["Detroit Tigers"]["gp"] == 90
    assert fake_statsapi.standings_data.call_count == 2


def test_fetch_records_defensive_against_malformed_shapes(fake_statsapi):
    fake_statsapi.standings_data.return_value = {
        201: {
            "teams": [
                {"name": "Good Team", "w": 10, "l": 5},
                {"w": 1, "l": 1},                     # no name -> skipped
                {"name": "Bad W", "w": "x", "l": 3},  # unparseable -> skipped
                {"name": "Zero GP", "w": 0, "l": 0},  # 0 games -> skipped
                "not-a-dict",                          # skipped
            ]
        },
        202: "not-a-dict",                             # skipped
        203: {"no_teams_key": True},                   # skipped
    }

    records = fetch_mlb_team_records()

    assert records == {"Good Team": {"w_pct": pytest.approx(10 / 15), "gp": 15}}


def test_fetch_records_returns_empty_for_non_dict_payload(fake_statsapi):
    fake_statsapi.standings_data.return_value = ["not", "a", "dict"]
    assert fetch_mlb_team_records() == {}


def test_fetch_records_returns_copies_not_cache_references(fake_statsapi):
    first = fetch_mlb_team_records()
    first["New York Yankees"]["w_pct"] = 999.0
    first["Detroit Tigers"] = "clobbered"

    second = fetch_mlb_team_records()

    assert second["New York Yankees"]["w_pct"] == pytest.approx(55 / 90)
    assert second["Detroit Tigers"] == {"w_pct": pytest.approx(52 / 90), "gp": 90}


# ── lookup_team_record ───────────────────────────────────────────────────────

RECORDS = {
    "Detroit Tigers": {"w_pct": 0.578, "gp": 90},
    "Boston Red Sox": {"w_pct": 0.533, "gp": 90},
    "Chicago White Sox": {"w_pct": 0.333, "gp": 90},
}


def test_lookup_exact_match():
    assert lookup_team_record(RECORDS, "Detroit Tigers") == RECORDS["Detroit Tigers"]


def test_lookup_case_insensitive_match():
    assert lookup_team_record(RECORDS, "detroit tigers") == RECORDS["Detroit Tigers"]


def test_lookup_unique_substring_match():
    assert lookup_team_record(RECORDS, "Tigers") == RECORDS["Detroit Tigers"]


def test_lookup_matches_when_query_contains_full_name():
    # Defensive: an odds feed decorating the name must still resolve.
    assert (
        lookup_team_record(RECORDS, "Detroit Tigers Baseball Club")
        == RECORDS["Detroit Tigers"]
    )


def test_lookup_ambiguous_substring_returns_none():
    # "Sox" matches both Boston Red Sox and Chicago White Sox.
    assert lookup_team_record(RECORDS, "Sox") is None


def test_lookup_miss_returns_none():
    assert lookup_team_record(RECORDS, "Arsenal") is None


def test_lookup_empty_records_returns_none():
    assert lookup_team_record({}, "Detroit Tigers") is None


def test_lookup_empty_name_returns_none():
    assert lookup_team_record(RECORDS, "") is None
    assert lookup_team_record(RECORDS, "   ") is None
