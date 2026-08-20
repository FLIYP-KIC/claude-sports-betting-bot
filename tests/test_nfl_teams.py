"""The league is 32 franchises; the data has 36 abbreviations for them."""
import polars as pl
import pytest

from analysis.nfl import teams


def test_there_are_exactly_thirty_two_franchises():
    assert len(teams.CURRENT_FRANCHISES) == 32


def test_no_legacy_abbreviation_is_also_a_current_one():
    assert not (set(teams.LEGACY_ABBREVIATIONS) & teams.CURRENT_FRANCHISES)


def test_every_legacy_abbreviation_maps_to_a_real_franchise():
    for legacy, current in teams.LEGACY_ABBREVIATIONS.items():
        assert current in teams.CURRENT_FRANCHISES, legacy


def test_the_raiders_map_from_oakland_not_anywhere_else():
    """The 2020 move was Oakland -> Las Vegas.

    Pinned because getting the origin wrong would send a franchise's history
    to the wrong team, and prior-season ratings would inherit from a team that
    never existed.
    """
    assert teams.canonical("OAK") == "LV"


def test_both_rams_tags_resolve_to_one_franchise():
    """load_teams() carries LA and LAR for the same team."""
    assert teams.canonical("LAR") == teams.canonical("LA") == "LA"


def test_chargers_and_rams_relocations_map_forward():
    assert teams.canonical("SD") == "LAC"
    assert teams.canonical("STL") == "LA"


def test_a_current_abbreviation_passes_through_unchanged():
    assert teams.canonical("KC") == "KC"


def test_assert_current_franchises_accepts_exactly_the_thirty_two():
    teams.assert_current_franchises(teams.CURRENT_FRANCHISES)


def test_assert_current_franchises_rejects_a_missing_team():
    with pytest.raises(ValueError, match="missing"):
        teams.assert_current_franchises(teams.CURRENT_FRANCHISES - {"KC"})


def test_assert_current_franchises_rejects_a_legacy_tag():
    """A rating table containing OAK means a join used the teams table."""
    with pytest.raises(ValueError, match="OAK"):
        teams.assert_current_franchises(set(teams.CURRENT_FRANCHISES) | {"OAK"})


def test_assert_current_franchises_rejects_a_null_masquerading_as_a_team():
    """pbp carries a null posteam; grouped naively it becomes a 33rd 'team'."""
    with pytest.raises(ValueError, match="extra"):
        teams.assert_current_franchises(set(teams.CURRENT_FRANCHISES) | {None})
