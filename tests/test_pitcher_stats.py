"""Tests for pipeline.mlb.get_pitcher_stats (MLB-StatsAPI backed, T1.4).

Everything is mocked — the fake ``statsapi`` module object is swapped onto
``pipeline.mlb`` so no test ever touches the network.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import pipeline.mlb as mlb


# ---------------------------------------------------------------------------
# _ip_to_float — MLB innings notation (".1"/".2" are THIRDS of an inning)
# ---------------------------------------------------------------------------

def test_ip_to_float_one_third():
    assert mlb._ip_to_float("95.1") == pytest.approx(95 + 1 / 3)


def test_ip_to_float_two_thirds():
    assert mlb._ip_to_float("0.2") == pytest.approx(2 / 3)


def test_ip_to_float_whole_number_string():
    assert mlb._ip_to_float("12") == pytest.approx(12.0)


def test_ip_to_float_dot_zero():
    assert mlb._ip_to_float("95.0") == pytest.approx(95.0)


def test_ip_to_float_full_thirds_case():
    assert mlb._ip_to_float("95.2") == pytest.approx(95 + 2 / 3)


def test_ip_to_float_empty_string():
    assert mlb._ip_to_float("") == 0.0


def test_ip_to_float_none():
    assert mlb._ip_to_float(None) == 0.0


def test_ip_to_float_garbage_returns_zero():
    assert mlb._ip_to_float("abc") == 0.0


# ---------------------------------------------------------------------------
# get_pitcher_stats — fixtures mirroring real statsapi return shapes
# ---------------------------------------------------------------------------

LOOKUP_RESULT = [
    {
        "id": 594798,
        "fullName": "Jacob deGrom",
        "firstName": "Jacob",
        "lastName": "deGrom",
        "primaryNumber": "48",
        "currentTeam": {"id": 140},
        "primaryPosition": {"code": "1", "abbreviation": "P"},
        "useName": "Jacob",
        "boxscoreName": "deGrom",
        "nameFirstLast": "Jacob deGrom",
    }
]

PITCHING_SPLIT_STATS = {
    "gamesPlayed": 16,
    "era": "2.45",
    "whip": "0.95",
    "strikeOuts": 120,
    "baseOnBalls": 20,
    "homeRuns": 8,
    "inningsPitched": "95.1",
    "strikeoutsPer9Inn": "11.33",
    "walksPer9Inn": "1.89",
}

STAT_DATA = {
    "id": 594798,
    "first_name": "Jacob",
    "last_name": "deGrom",
    "active": True,
    "current_team": "Texas Rangers",
    "position": "P",
    "nickname": None,
    "last_played": None,
    "mlb_debut": "2014-05-15",
    "bat_side": "Left",
    "pitch_hand": "Right",
    "stats": [
        {
            "type": "season",
            "group": "pitching",
            "season": "2026",
            "stats": dict(PITCHING_SPLIT_STATS),
        }
    ],
}

EXPECTED_IP = 95 + 1 / 3
EXPECTED_FIP = (13 * 8 + 3 * 20 - 2 * 120) / EXPECTED_IP + 3.15


@pytest.fixture(autouse=True)
def clear_cache():
    mlb._clear_pitcher_cache()
    yield
    mlb._clear_pitcher_cache()


@pytest.fixture
def fake_statsapi(monkeypatch):
    fake = SimpleNamespace(
        lookup_player=MagicMock(return_value=[dict(LOOKUP_RESULT[0])]),
        player_stat_data=MagicMock(return_value=STAT_DATA),
    )
    monkeypatch.setattr(mlb, "statsapi", fake)
    return fake


def test_happy_path_full_shape(fake_statsapi):
    stats = mlb.get_pitcher_stats("Jacob deGrom")

    assert stats["era"] == pytest.approx(2.45)
    assert stats["whip"] == pytest.approx(0.95)
    assert stats["k_per_9"] == pytest.approx(11.33)
    assert stats["bb_per_9"] == pytest.approx(1.89)
    assert stats["innings"] == pytest.approx(EXPECTED_IP)
    assert stats["fip"] == pytest.approx(EXPECTED_FIP)
    assert stats["xfip"] is None  # backward-compat key, statsapi has no xFIP

    fake_statsapi.player_stat_data.assert_called_once_with(
        594798, group="pitching", type="season"
    )


def test_happy_path_uses_pitching_group_not_first_entry(fake_statsapi):
    mixed = dict(STAT_DATA)
    mixed["stats"] = [
        {
            "type": "season",
            "group": "hitting",
            "season": "2026",
            "stats": {"avg": ".111", "era": "99.99"},
        },
        {
            "type": "season",
            "group": "pitching",
            "season": "2026",
            "stats": dict(PITCHING_SPLIT_STATS),
        },
    ]
    fake_statsapi.player_stat_data.return_value = mixed

    stats = mlb.get_pitcher_stats("Jacob deGrom")

    assert stats["era"] == pytest.approx(2.45)


def test_per9_computed_from_counts_when_fields_missing(fake_statsapi):
    trimmed = dict(STAT_DATA)
    raw = dict(PITCHING_SPLIT_STATS)
    del raw["strikeoutsPer9Inn"]
    del raw["walksPer9Inn"]
    trimmed["stats"] = [
        {"type": "season", "group": "pitching", "season": "2026", "stats": raw}
    ]
    fake_statsapi.player_stat_data.return_value = trimmed

    stats = mlb.get_pitcher_stats("Jacob deGrom")

    assert stats["k_per_9"] == pytest.approx(9 * 120 / EXPECTED_IP)
    assert stats["bb_per_9"] == pytest.approx(9 * 20 / EXPECTED_IP)


def test_zero_innings_yields_none_fip_and_defaults(fake_statsapi):
    zero_ip = dict(STAT_DATA)
    zero_ip["stats"] = [
        {
            "type": "season",
            "group": "pitching",
            "season": "2026",
            "stats": {"whip": "1.20", "inningsPitched": "0.0"},
        }
    ]
    fake_statsapi.player_stat_data.return_value = zero_ip

    stats = mlb.get_pitcher_stats("Jacob deGrom")

    assert stats["era"] == 0.0  # missing era coerces to 0.0
    assert stats["whip"] == pytest.approx(1.20)
    assert stats["innings"] == 0.0
    assert stats["fip"] is None
    assert stats["k_per_9"] is None
    assert stats["bb_per_9"] is None


def test_no_stat_groups_returns_empty(fake_statsapi):
    bare = dict(STAT_DATA)
    bare["stats"] = []
    fake_statsapi.player_stat_data.return_value = bare

    assert mlb.get_pitcher_stats("Jacob deGrom") == {}


def test_lookup_miss_returns_empty_and_retries_last_name(fake_statsapi):
    fake_statsapi.lookup_player.return_value = []

    assert mlb.get_pitcher_stats("Jacob deGrom") == {}
    assert fake_statsapi.lookup_player.call_count == 2
    assert fake_statsapi.lookup_player.call_args_list[1].args == ("deGrom",)
    fake_statsapi.player_stat_data.assert_not_called()


def test_lookup_retry_with_last_name_succeeds(fake_statsapi):
    fake_statsapi.lookup_player.side_effect = [[], [dict(LOOKUP_RESULT[0])]]

    stats = mlb.get_pitcher_stats("Jacob deGrom")

    assert stats["era"] == pytest.approx(2.45)
    assert fake_statsapi.lookup_player.call_count == 2


def test_single_word_name_does_not_retry_same_lookup(fake_statsapi):
    fake_statsapi.lookup_player.return_value = []

    assert mlb.get_pitcher_stats("deGrom") == {}
    assert fake_statsapi.lookup_player.call_count == 1


def test_lookup_exception_returns_empty(fake_statsapi):
    fake_statsapi.lookup_player.side_effect = RuntimeError("MLB API down")

    assert mlb.get_pitcher_stats("Jacob deGrom") == {}


def test_stat_data_exception_returns_empty(fake_statsapi):
    fake_statsapi.player_stat_data.side_effect = KeyError("people")

    assert mlb.get_pitcher_stats("Jacob deGrom") == {}


def test_tbd_returns_empty_without_api_call(fake_statsapi):
    assert mlb.get_pitcher_stats("TBD") == {}
    fake_statsapi.lookup_player.assert_not_called()


def test_falsy_names_return_empty_without_api_call(fake_statsapi):
    assert mlb.get_pitcher_stats("") == {}
    assert mlb.get_pitcher_stats(None) == {}
    fake_statsapi.lookup_player.assert_not_called()


# ---------------------------------------------------------------------------
# Memo cache behaviour
# ---------------------------------------------------------------------------

def test_cache_hit_does_not_recall_statsapi(fake_statsapi):
    first = mlb.get_pitcher_stats("Jacob deGrom")
    second = mlb.get_pitcher_stats("Jacob deGrom")

    assert first == second
    assert fake_statsapi.lookup_player.call_count == 1
    assert fake_statsapi.player_stat_data.call_count == 1


def test_cache_key_is_normalized(fake_statsapi):
    mlb.get_pitcher_stats("Jacob deGrom")
    mlb.get_pitcher_stats("  jacob   degrom ")

    assert fake_statsapi.lookup_player.call_count == 1


def test_negative_result_is_cached(fake_statsapi):
    fake_statsapi.lookup_player.return_value = []

    assert mlb.get_pitcher_stats("Jacob deGrom") == {}
    calls_after_first = fake_statsapi.lookup_player.call_count

    assert mlb.get_pitcher_stats("Jacob deGrom") == {}
    assert fake_statsapi.lookup_player.call_count == calls_after_first


def test_returned_dict_is_a_copy_not_cache_reference(fake_statsapi):
    first = mlb.get_pitcher_stats("Jacob deGrom")
    first["era"] = 999.0

    second = mlb.get_pitcher_stats("Jacob deGrom")

    assert second["era"] == pytest.approx(2.45)


def test_clear_pitcher_cache_forces_refetch(fake_statsapi):
    mlb.get_pitcher_stats("Jacob deGrom")
    mlb._clear_pitcher_cache()
    mlb.get_pitcher_stats("Jacob deGrom")

    assert fake_statsapi.lookup_player.call_count == 2
