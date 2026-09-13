"""`analysis/nfl/segments.py` — the eight P3c pre-registered, and the leak guard.

The list being FROZEN is the phase's methodological content, so the first test
here pins its size and names. A ninth segment added after results are visible is
not a discovery; it is a p-value being shopped for, and this is what makes that
show up as a failing test rather than as a paragraph nobody re-reads.
"""
from __future__ import annotations

import polars as pl
import pytest

from analysis.nfl import segments


def _schedules() -> pl.DataFrame:
    """Two seasons of a four-team league, with every segment input present.

    LOPSIDED ON PURPOSE. Week 1 exists so week 2 has a predecessor; BUF sits out
    week 2 so its week-3 game tests that a BYE is not read as a quarterback
    change; and the week-4 row changes NE's starter so a real change registers.
    """
    return pl.DataFrame({
        "game_id":    ["w1a", "w1b", "w2a", "w3a", "w4a", "w5a"],
        "season":     [2016, 2016, 2016, 2016, 2016, 2016],
        "week":       [1, 1, 2, 3, 4, 5],
        "home_team":  ["NE", "BUF", "NE", "BUF", "NE", "NE"],
        "away_team":  ["MIA", "NYJ", "NYJ", "MIA", "MIA", "BUF"],
        "home_qb_id": ["qb_ne", "qb_buf", "qb_ne", "qb_buf", "qb_ne2", "qb_ne2"],
        "away_qb_id": ["qb_mia", "qb_nyj", "qb_nyj", "qb_mia", "qb_mia", "qb_buf"],
        "div_game":   [0, 1, 1, 0, 0, 1],
        "roof":       ["outdoors", "dome", "outdoors", "outdoors", "closed", "outdoors"],
        "wind":       [4, None, 18, 9, None, 21],
        "weekday":    ["Sunday", "Sunday", "Thursday", "Sunday", "Sunday", "Monday"],
        "gametime":   ["13:00", "20:20", "20:15", "09:30", "16:25", "20:15"],
        "home_rest":  [7, 7, 7, 10, 7, 7],
        "away_rest":  [7, 7, 4, 7, 7, 11],
        "spread_line": [1.5, -6.0, 9.0, 2.0, -3.0, 7.0],
    })


def _priced() -> pl.DataFrame:
    """The evaluation-shaped frame: weeks 2+, carrying an outcome column."""
    return pl.DataFrame({
        "game_id":   ["w2a", "w3a", "w4a", "w5a"],
        "season":    [2016, 2016, 2016, 2016],
        "week":      [2, 3, 4, 5],
        "home_team": ["NE", "BUF", "NE", "NE"],
        "away_team": ["NYJ", "MIA", "MIA", "BUF"],
        "result":    [7, -3, 10, 1],
        "spread_line": [9.0, 2.0, -3.0, 7.0],
    })


def _attached() -> pl.DataFrame:
    return segments.attach(_priced(), _schedules())


def test_the_registered_list_is_exactly_eight_and_these_eight():
    """Pinned by name. Adding a ninth after results are visible must break a
    test, not merely contradict a paragraph in a plan.
    """
    assert len(segments.SEGMENTS) == 8
    assert [s.name for s in segments.SEGMENTS] == [
        "week phase", "divisional", "rest edge", "roof",
        "wind (outdoor only)", "primetime", "favourite size", "qb change",
    ]


def test_no_segment_can_read_an_outcome_column():
    """THE LEAK GUARD, and it is structural rather than asserted.

    A segment that reaches for `result` raises KeyError on the first row
    because `assign` deletes every outcome column before iterating. Proven by
    constructing exactly such a segment rather than by reading the code.
    """
    cheating = segments.Segment(
        "cheating", ("won", "lost"),
        lambda row: "won" if row["result"] > 0 else "lost",
    )
    with pytest.raises(KeyError):
        segments.assign(_attached(), cheating)


def test_a_segment_returning_an_undeclared_level_raises():
    """A level that is not declared cannot have been pre-registered."""
    sloppy = segments.Segment("sloppy", ("a", "b"), lambda row: "c")
    with pytest.raises(ValueError, match="not in its declared levels"):
        segments.assign(_attached(), sloppy)


def test_attach_refuses_schedules_missing_a_segment_input():
    """Silently dropping a segment would shrink the pre-registered list."""
    with pytest.raises(ValueError, match="missing"):
        segments.attach(_priced(), _schedules().drop("wind"))


def test_attach_refuses_to_change_the_row_count():
    """A duplicated game_id shrinks or inflates the analysis without saying so."""
    duped = pl.concat([_schedules(), _schedules().filter(pl.col("game_id") == "w2a")])
    with pytest.raises(ValueError, match="turned 4 games into"):
        segments.attach(_priced(), duped)


def test_a_bye_is_not_a_quarterback_change():
    """BUF plays week 1, sits week 2, returns week 3 with the SAME starter.

    Comparing against 'week minus one' would find no week-2 appearance and
    either drop the game or call it a change. Comparing against the team's
    PREVIOUS APPEARANCE gets it right, and this is the fixture that tells the
    two implementations apart.
    """
    attached = _attached()
    week3 = attached.filter(pl.col("week") == 3)
    assert week3["qb_changed"].to_list() == [False]


def test_a_real_starter_change_registers():
    """NE goes qb_ne -> qb_ne2 in week 4, against MIA who does not change."""
    attached = _attached()
    week4 = attached.filter(pl.col("week") == 4)
    assert week4["qb_changed"].to_list() == [True]
    levels = segments.assign(attached, segments.SEGMENTS[7])
    assert levels == ["same qbs", "same qbs", "qb change", "same qbs"]


def test_wind_drops_indoor_games_rather_than_calling_them_calm():
    """Week 4 is under a closed roof with a null wind reading.

    Folding it into 'calm' would load that level with every dome in the league
    and measure the roof a second time.
    """
    levels = segments.assign(_attached(), segments.SEGMENTS[4])
    assert levels == ["windy (>=15)", "calm (<15)", None, "windy (>=15)"]


def test_roof_splits_closed_and_dome_together_as_indoors():
    levels = segments.assign(_attached(), segments.SEGMENTS[3])
    assert levels == ["outdoors", "outdoors", "indoors", "outdoors"]


def test_primetime_drops_the_london_window_rather_than_mislabelling_it():
    """Week 3 kicks at 09:30 Sunday — neither primetime nor an afternoon game."""
    levels = segments.assign(_attached(), segments.SEGMENTS[5])
    assert levels == ["primetime", None, "sunday afternoon", "primetime"]


def test_rest_edge_brackets_are_the_registered_ones():
    """week2 home 7 away 4 -> +3 -> home rested; week3 10 vs 7 -> +3 -> home
    rested; week4 7 vs 7 -> even; week5 7 vs 11 -> -4 -> away rested.
    """
    levels = segments.assign(_attached(), segments.SEGMENTS[2])
    assert levels == ["home rested", "home rested", "even", "away rested"]


def test_favourite_size_uses_the_absolute_line_so_a_road_favourite_is_not_negative():
    """|9.0| big, |2.0| close, |-3.0| moderate, |7.0| moderate.

    A signed split would file every road favourite in the smallest bucket,
    which is the sign trap `markets.py` records for the spread convention.
    """
    levels = segments.assign(_attached(), segments.SEGMENTS[6])
    assert levels == ["big (>7)", "close (<3)", "moderate (3-7)", "moderate (3-7)"]


def test_week_phase_and_divisional_split_as_registered():
    weeks = segments.assign(_attached(), segments.SEGMENTS[0])
    assert weeks == ["early (2-4)", "early (2-4)", "early (2-4)", "mid (5-13)"]
    div = segments.assign(_attached(), segments.SEGMENTS[1])
    assert div == ["divisional", "non-divisional", "non-divisional", "divisional"]


def test_every_segment_returns_only_declared_levels_on_the_fixture():
    """Sweeps all eight at once, so a new one cannot skip the level check."""
    attached = _attached()
    for segment in segments.SEGMENTS:
        for level in segments.assign(attached, segment):
            assert level is None or level in segment.levels
