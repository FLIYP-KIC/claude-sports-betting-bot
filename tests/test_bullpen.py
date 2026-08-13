"""pipeline/bullpen.py — as-of-date team bullpen quality.

Source is pybaseball.pitching_stats_range (Baseball Reference) over an
arbitrary date range, which makes the feature as-of-date by construction.
GS == 0 isolates pure relievers.

Three data hazards drive most of these tests, all found by probing the real
feed (see docs/superpowers/plans/2026-08-09-mlb-park-bullpen-totals.md §B1):

  1. BR identifies teams by CITY, so "Chicago", "Los Angeles" and "New York"
     each collapse two franchises — 27 names for 30 teams. Merging the Yankees
     and Mets bullpens would silently corrupt every downstream number. The
     league column ('Maj-AL'/'Maj-NL') disambiguates, giving exactly 30.
  2. Traded players emit multi-team rows ("Minnesota,New York") that cannot be
     split back apart, so they are dropped WITH a counter — a silent drop
     hides a bias that grows past the trade deadline.
  3. Tiny samples produce nonsense (1.2 IP -> FIP 39.8), so a team below the
     innings floor abstains rather than emitting noise, mirroring
     mlb_alpha_prob's sub-20-IP starter abstention.
"""
from __future__ import annotations

import pandas as pd
import pytest

import pipeline.bullpen as bp


def _frame(rows: list[dict]) -> pd.DataFrame:
    base = {"Name": "X", "Tm": "Boston", "Lev": "Maj-AL", "GS": 0,
            "IP": 60.0, "ER": 20.0, "BB": 20.0, "SO": 60.0, "HR": 5.0}
    return pd.DataFrame([{**base, **r} for r in rows])


@pytest.fixture(autouse=True)
def no_disk_cache(monkeypatch):
    """Exercise the real fetch path, not a cached value."""
    monkeypatch.setattr(bp.cache, "cached_call", lambda key, ttl, producer: producer())


def test_starters_are_excluded():
    df = _frame([
        {"Name": "Reliever", "GS": 0, "IP": 60.0},
        {"Name": "Starter", "GS": 12, "IP": 80.0},
    ])

    out = bp.compute_bullpen_from_frame(df, min_ip=10.0)

    assert out["Boston Red Sox"]["innings"] == pytest.approx(60.0)


def test_same_city_teams_are_never_merged():
    """The single most dangerous failure: Yankees + Mets summed into one row."""
    df = _frame([
        {"Tm": "New York", "Lev": "Maj-AL", "IP": 60.0, "SO": 80.0},   # Yankees
        {"Tm": "New York", "Lev": "Maj-NL", "IP": 55.0, "SO": 40.0},   # Mets
    ])

    out = bp.compute_bullpen_from_frame(df, min_ip=10.0)

    assert "New York Yankees" in out and "New York Mets" in out
    assert out["New York Yankees"]["innings"] == pytest.approx(60.0)
    assert out["New York Mets"]["innings"] == pytest.approx(55.0)
    # Different strikeout rates must survive as different FIPs.
    assert out["New York Yankees"]["fip"] != out["New York Mets"]["fip"]


@pytest.mark.parametrize("city,al,nl", [
    ("Chicago", "Chicago White Sox", "Chicago Cubs"),
    ("Los Angeles", "Los Angeles Angels", "Los Angeles Dodgers"),
    ("New York", "New York Yankees", "New York Mets"),
])
def test_every_ambiguous_city_resolves_by_league(city, al, nl):
    df = _frame([
        {"Tm": city, "Lev": "Maj-AL"},
        {"Tm": city, "Lev": "Maj-NL"},
    ])

    out = bp.compute_bullpen_from_frame(df, min_ip=10.0)

    assert set(out) == {al, nl}


def test_multi_team_rows_are_dropped_and_counted():
    df = _frame([
        {"Name": "Stayed", "Tm": "Boston", "IP": 60.0},
        {"Name": "Traded", "Tm": "Minnesota,New York", "Lev": "Maj-AL,Maj-NL", "IP": 30.0},
    ])

    out = bp.compute_bullpen_from_frame(df, min_ip=10.0)

    assert out["Boston Red Sox"]["innings"] == pytest.approx(60.0)
    assert bp.LAST_DROP_STATS["multi_team_rows"] == 1
    assert bp.LAST_DROP_STATS["multi_team_innings"] == pytest.approx(30.0)


def test_team_below_innings_floor_abstains():
    df = _frame([{"Tm": "Colorado", "Lev": "Maj-NL", "IP": 1.2, "HR": 3.0}])

    out = bp.compute_bullpen_from_frame(df, min_ip=50.0)

    assert "Colorado Rockies" not in out, "tiny samples must abstain, not emit FIP 39.8"


def test_fip_matches_the_pipeline_formula():
    # FIP = (13*HR + 3*BB - 2*K)/IP + 3.15, same constant as pipeline/mlb.py
    df = _frame([{"Tm": "Boston", "IP": 100.0, "HR": 10.0, "BB": 30.0, "SO": 110.0}])

    out = bp.compute_bullpen_from_frame(df, min_ip=10.0)

    expected = (13 * 10 + 3 * 30 - 2 * 110) / 100.0 + 3.15
    assert out["Boston Red Sox"]["fip"] == pytest.approx(expected)


def test_unknown_team_name_is_skipped_not_guessed():
    df = _frame([{"Tm": "Montreal", "Lev": "Maj-NL"}])

    out = bp.compute_bullpen_from_frame(df, min_ip=10.0)

    assert out == {}, "an unmapped team must be dropped, never guessed onto a real one"


def test_zero_innings_never_divides_by_zero():
    df = _frame([{"Tm": "Boston", "IP": 0.0}])

    out = bp.compute_bullpen_from_frame(df, min_ip=0.0)

    assert out == {}


def test_fetch_returns_empty_on_upstream_failure(monkeypatch):
    """Bullpen data must never be able to break a pick run."""
    def boom(*a, **k):
        raise RuntimeError("Baseball Reference down")

    monkeypatch.setattr(bp, "pitching_stats_range", boom)

    assert bp.fetch_bullpen_stats("2024-04-01", "2024-06-01") == {}


def test_all_thirty_teams_are_mappable():
    """The map must cover the league; a gap silently drops a team's bullpen."""
    assert len(bp.BR_TEAM_TO_FULL) == 30
    assert len(set(bp.BR_TEAM_TO_FULL.values())) == 30


def test_rate_limit_indexerror_is_explained_not_echoed(monkeypatch, capsys):
    """BR answers 429 with an error page; pybaseball parses it as a stats table
    and raises IndexError. Echoing 'list index out of range' sends the reader
    hunting a parsing bug that does not exist."""
    def rate_limited(*a, **k):
        raise IndexError("list index out of range")

    monkeypatch.setattr(bp, "pitching_stats_range", rate_limited)

    assert bp.fetch_bullpen_stats("2026-03-01", "2026-08-11") == {}
    assert "rate limiting" in capsys.readouterr().out
