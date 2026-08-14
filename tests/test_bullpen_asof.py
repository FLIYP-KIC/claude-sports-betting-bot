"""As-of-date bullpen FIP derived from harvested appearances (plan H3).

Pure local aggregation over reliever_appearances — no network. The whole point
of storing raw appearances is that the window, the innings floor, and any
future weighting are re-derivable without re-harvesting.

The invariant that matters most is STRICT as-of-date: a game on date D must see
only appearances from before D. Including D itself leaks the outcome being
predicted into the feature, which is the failure mode §2 of the parent plan
exists to prevent — and it would look like a beautiful backtest.
"""
from __future__ import annotations

import pytest

import tracker.database as db
from analysis.bullpen_history import bullpen_fip_as_of, starter_fip_as_of


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "asof.db")
    db.init_db()


def _appear(game_id, date, team, pid, *, starter=0, ip=1.0, bb=1, so=3, hr=0, er=1):
    return {
        "game_id": game_id, "game_date": date, "season": int(date[:4]),
        "team": team, "pitcher_id": pid, "pitcher_name": f"P{pid}",
        "is_starter": starter, "innings": ip, "earned_runs": er,
        "walks": bb, "strikeouts": so, "home_runs": hr,
    }


def test_only_counts_games_strictly_before_the_date():
    """The leakage guard. A game ON the as-of date must not contribute."""
    db.insert_appearances([
        _appear(1, "2024-06-01", "Boston Red Sox", 10, ip=50.0, so=60),
        _appear(2, "2024-06-02", "Boston Red Sox", 11, ip=50.0, so=0, hr=20),
    ])

    before = bullpen_fip_as_of("Boston Red Sox", "2024-06-02", min_ip=10.0)
    after = bullpen_fip_as_of("Boston Red Sox", "2024-06-03", min_ip=10.0)

    assert before is not None and after is not None
    assert after > before, "the 2024-06-02 blowup must only appear from 06-03 on"


def test_excludes_starters():
    db.insert_appearances([
        _appear(1, "2024-05-01", "Boston Red Sox", 10, starter=1, ip=100.0, hr=30),
        _appear(1, "2024-05-01", "Boston Red Sox", 11, starter=0, ip=60.0, so=70),
    ])

    fip = bullpen_fip_as_of("Boston Red Sox", "2024-06-01", min_ip=10.0)

    expected = (13 * 0 + 3 * 1 - 2 * 70) / 60.0 + 3.15
    assert fip == pytest.approx(expected)


def test_starter_fip_reads_only_starters():
    db.insert_appearances([
        _appear(1, "2024-05-01", "Boston Red Sox", 10, starter=1, ip=100.0, so=90),
        _appear(1, "2024-05-01", "Boston Red Sox", 11, starter=0, ip=60.0, so=10),
    ])

    fip = starter_fip_as_of(10, "2024-06-01", min_ip=10.0)

    expected = (13 * 0 + 3 * 1 - 2 * 90) / 100.0 + 3.15
    assert fip == pytest.approx(expected)


def test_team_is_scoped_correctly():
    db.insert_appearances([
        _appear(1, "2024-05-01", "Boston Red Sox", 10, ip=60.0, so=80),
        _appear(1, "2024-05-01", "New York Yankees", 20, ip=60.0, so=10),
    ])

    bos = bullpen_fip_as_of("Boston Red Sox", "2024-06-01", min_ip=10.0)
    nyy = bullpen_fip_as_of("New York Yankees", "2024-06-01", min_ip=10.0)

    assert bos != nyy


def test_below_innings_floor_abstains():
    db.insert_appearances([_appear(1, "2024-04-02", "Boston Red Sox", 10, ip=3.0)])

    assert bullpen_fip_as_of("Boston Red Sox", "2024-04-10", min_ip=50.0) is None


def test_no_history_returns_none():
    assert bullpen_fip_as_of("Boston Red Sox", "2024-04-01", min_ip=10.0) is None


def test_traded_pitcher_counts_for_each_team_separately():
    """The entire reason this harvest exists. Baseball Reference collapses a
    traded reliever into one unsplittable "Minnesota,New York" row and drops
    him — 18.6% of 2025 relief innings. Boxscores attribute each appearance."""
    db.insert_appearances([
        _appear(1, "2024-05-01", "Minnesota Twins", 99, ip=30.0, so=40),
        _appear(2, "2024-08-01", "New York Yankees", 99, ip=30.0, so=40),
    ])

    mn = bullpen_fip_as_of("Minnesota Twins", "2024-09-01", min_ip=10.0)
    ny = bullpen_fip_as_of("New York Yankees", "2024-09-01", min_ip=10.0)

    assert mn is not None and ny is not None, \
        "both teams must get credit for the innings he actually threw for them"


def test_bulk_loader_returns_every_team():
    db.insert_appearances([
        _appear(1, "2024-05-01", "Boston Red Sox", 10, ip=60.0),
        _appear(2, "2024-05-01", "New York Yankees", 20, ip=60.0),
    ])

    from analysis.bullpen_history import all_bullpen_fip_as_of

    out = all_bullpen_fip_as_of("2024-06-01", min_ip=10.0)

    assert set(out) == {"Boston Red Sox", "New York Yankees"}


# ── H4 validation finding ───────────────────────────────────────────────────

def test_only_counts_the_current_season():
    """Bullpen quality is a WITHIN-season concept — rosters turn over between
    years, so 2023 innings say little about a 2026 bullpen.

    The first H3 implementation had no season filter, so it summed every prior
    season: 1,911.7 IP instead of 65.3 IP for one team in April 2026. The H4
    comparison caught it as a 0.323-run pre-deadline disagreement with the
    Baseball Reference path, which is season-scoped.
    """
    db.insert_appearances([
        _appear(1, "2023-05-01", "Boston Red Sox", 10, ip=200.0, so=300),
        _appear(2, "2024-04-05", "Boston Red Sox", 11, ip=60.0, so=10, hr=15),
    ])

    fip = bullpen_fip_as_of("Boston Red Sox", "2024-05-01", min_ip=10.0)

    expected = (13 * 15 + 3 * 1 - 2 * 10) / 60.0 + 3.15
    assert fip == pytest.approx(expected), "2023 innings must not leak into 2024"


def test_starter_fip_is_also_season_scoped():
    db.insert_appearances([
        _appear(1, "2023-05-01", "Boston Red Sox", 10, starter=1, ip=200.0, so=300),
        _appear(2, "2024-04-05", "Boston Red Sox", 10, starter=1, ip=40.0, so=10, hr=8),
    ])

    fip = starter_fip_as_of(10, "2024-05-01", min_ip=10.0)

    expected = (13 * 8 + 3 * 1 - 2 * 10) / 40.0 + 3.15
    assert fip == pytest.approx(expected)


def test_bulk_loader_is_also_season_scoped():
    from analysis.bullpen_history import all_bullpen_fip_as_of

    db.insert_appearances([
        _appear(1, "2023-05-01", "Boston Red Sox", 10, ip=200.0),
        _appear(2, "2024-04-05", "Boston Red Sox", 11, ip=60.0),
    ])

    out = all_bullpen_fip_as_of("2024-05-01", min_ip=100.0)

    assert out == {}, "only 60 IP exist in 2024; the 2023 innings must not count"
