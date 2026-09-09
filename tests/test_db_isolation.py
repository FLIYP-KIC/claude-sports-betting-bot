"""The suite must never be able to touch the real betting database.

Found 2026-09-09, after the fact. `run_daily.build_mlb_candidates` gained a
per-game capture write (model_evaluations). Nineteen pre-existing tests call
that function, and most of them never redirected `tracker.database.DB_PATH` —
they had no reason to, because before the capture the function did not write.
So running the suite from the production checkout inserted a synthetic row
("Detroit Tigers vs Kansas City Royals", game_date 2026-08-09, the fixture
values) straight into the live `data/bets.db`, where the model report then
counted it and flagged the dataset as spanning MIXED calibration states.

It was invisible because `insert_model_evaluation` is INSERT OR IGNORE and
unique on (event, game_date): the row appeared once and every later run was a
silent no-op. A pollution bug that only fires on the first run is worse than
one that fires every time.

The fix is a conftest autouse fixture, not per-file patches — the repo already
isolates calibration maps and the credit budget that way, and a rule that has
to be remembered at nineteen call sites is not a rule.
"""
from __future__ import annotations

from pathlib import Path

from tracker import database

REAL_DB = Path(__file__).resolve().parent.parent / "data" / "bets.db"


def test_db_path_is_redirected_away_from_the_real_database():
    assert database.DB_PATH != REAL_DB
    assert "data/bets.db" not in str(database.DB_PATH)


def test_db_path_points_somewhere_disposable(tmp_path):
    # pytest's tmp_path root is the only place a test may write.
    assert str(tmp_path.parent.parent) in str(database.DB_PATH) or \
        "pytest" in str(database.DB_PATH).lower()


def test_the_real_database_is_not_even_readable_by_accident():
    """If a test does reach for the DB, it must find the isolated one — not
    silently succeed against production because the file happens to exist."""
    assert not str(database.DB_PATH).startswith(str(REAL_DB.parent) + "/bets")


def test_a_capture_write_lands_in_the_isolated_database(monkeypatch):
    """The behavioural end of it: the write that caused this must be contained.

    Deliberately does NOT redirect DB_PATH itself — that is the whole point.
    It relies on the autouse fixture, exactly as the nineteen call sites do.
    """
    from tracker.models import ModelEvaluation

    database.init_db()
    database.insert_model_evaluation(ModelEvaluation(
        sport="mlb", event="Isolation Probe vs Nowhere", game_date="2026-01-01",
        home_team="Isolation Probe", away_team="Nowhere",
        commence_time="2026-01-01T00:00:00Z",
        anchor_home=0.5, alpha_raw_home=None, alpha_cal_home=None,
        p_final_home=0.5, blend_weight=0.25, captured_at="2026-01-01T00:00:00Z",
    ))
    events = [r["event"] for r in database.get_model_evaluations()]
    assert "Isolation Probe vs Nowhere" in events

    # And it must NOT be in the real database.
    if REAL_DB.exists():
        import sqlite3
        con = sqlite3.connect(REAL_DB)
        try:
            rows = con.execute(
                "SELECT COUNT(*) FROM model_evaluations WHERE event = ?",
                ("Isolation Probe vs Nowhere",),
            ).fetchone()[0]
        except sqlite3.OperationalError:
            rows = 0  # table absent in the real DB is also fine
        finally:
            con.close()
        assert rows == 0, "the probe reached the production database"
