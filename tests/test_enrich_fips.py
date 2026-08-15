"""enrich_rows_with_fips — the chronological join used by the fit (H5)."""
import pytest, tracker.database as db
from analysis.bullpen_history import enrich_rows_with_fips

@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "e.db"); db.init_db()

def _a(gid, date, team, pid, starter=0, ip=60.0, bb=10, so=50, hr=5):
    return {"game_id": gid, "game_date": date, "season": int(date[:4]), "team": team,
            "pitcher_id": pid, "pitcher_name": "x", "is_starter": starter,
            "innings": ip, "earned_runs": 1, "walks": bb, "strikeouts": so, "home_runs": hr}

def _row(date, home="Boston Red Sox", away="New York Yankees"):
    return {"date": date, "season": int(date[:4]), "home_team": home, "away_team": away,
            "home_wins": 10, "home_losses": 10, "away_wins": 10, "away_losses": 10, "home_win": 1}

def test_same_day_appearances_do_not_leak_into_their_own_row():
    """The leakage guard: a game's own bullpen work must not price that game."""
    db.insert_appearances([
        _a(1, "2024-05-01", "Boston Red Sox", 10), _a(2, "2024-05-01", "New York Yankees", 20),
        _a(3, "2024-06-01", "Boston Red Sox", 11), _a(4, "2024-06-01", "New York Yankees", 21),
    ])
    early, late = _row("2024-05-01"), _row("2024-06-01")
    enrich_rows_with_fips([early, late], min_bp_ip=10.0)
    assert "home_bp_fip" not in early, "no prior history existed on 05-01"
    assert "home_bp_fip" in late, "06-01 should see 05-01's innings"

def test_both_sides_are_populated_when_history_exists():
    db.insert_appearances([
        _a(1, "2024-05-01", "Boston Red Sox", 10), _a(2, "2024-05-01", "New York Yankees", 20),
        _a(3, "2024-06-01", "Boston Red Sox", 30, starter=1, ip=40.0),
        _a(4, "2024-06-01", "New York Yankees", 31, starter=1, ip=40.0),
        _a(5, "2024-07-01", "Boston Red Sox", 30, starter=1, ip=40.0),
        _a(6, "2024-07-01", "New York Yankees", 31, starter=1, ip=40.0),
    ])
    r = _row("2024-07-01")
    s = enrich_rows_with_fips([r], min_bp_ip=10.0, min_sp_ip=10.0)
    assert {"home_bp_fip", "away_bp_fip", "home_sp_fip", "away_sp_fip"} <= set(r)
    assert s["with_bullpen"] == 1 and s["with_starter"] == 1

def test_thin_history_leaves_keys_absent_rather_than_guessing():
    db.insert_appearances([_a(1, "2024-05-01", "Boston Red Sox", 10, ip=5.0)])
    r = _row("2024-06-01")
    enrich_rows_with_fips([r], min_bp_ip=50.0)
    assert "home_bp_fip" not in r

def test_season_boundary_resets():
    db.insert_appearances([
        _a(1, "2023-05-01", "Boston Red Sox", 10, ip=500.0),
        _a(2, "2024-05-01", "Boston Red Sox", 11, ip=20.0),
    ])
    r = _row("2024-06-01")
    enrich_rows_with_fips([r], min_bp_ip=100.0)
    assert "home_bp_fip" not in r, "2023's 500 IP must not qualify a 2024 row"
