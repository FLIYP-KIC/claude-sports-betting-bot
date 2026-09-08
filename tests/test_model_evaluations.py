"""Per-game model evaluation capture — the dataset that makes w fittable.

odds_snapshots cannot serve this purpose: it records only games that BECAME
PICKS, a sample selected on |p_final - anchor|, which is the exact quantity
BLEND_WEIGHTS controls. Fitting w on it would estimate how much to trust the
model using only the cases where we already trusted it.
"""
from __future__ import annotations

import pytest

from tracker import database
from tracker.models import ModelEvaluation


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()


def _eval(event="Detroit Tigers vs Kansas City Royals", **kw):
    base = dict(
        sport="mlb", event=event, game_date="2026-08-15",
        home_team="Detroit Tigers", away_team="Kansas City Royals",
        commence_time="2026-08-15T23:00:00+00:00",
        anchor_home=0.49, alpha_raw_home=0.72, alpha_cal_home=0.64,
        p_final_home=0.528, blend_weight=0.25,
        calibration_method="platt", calibration_a=0.5097, calibration_b=0.0364,
        became_pick=0, captured_at="2026-08-15T14:00:00+00:00",
    )
    base.update(kw)
    return ModelEvaluation(**base)


def test_insert_then_read_back():
    database.insert_model_evaluation(_eval())
    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["anchor_home"] == 0.49
    assert rows[0]["alpha_raw_home"] == 0.72
    assert rows[0]["home_win"] is None


def test_same_game_same_day_is_idempotent():
    """picks-morning and digest-noon both run the pipeline; keep the first.

    First-write-wins records the state the morning decision was made under.
    """
    database.insert_model_evaluation(_eval(anchor_home=0.49))
    database.insert_model_evaluation(_eval(anchor_home=0.55))
    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["anchor_home"] == 0.49


def test_the_same_game_on_a_later_date_is_a_separate_row():
    """Uniqueness is per (event, game_date) — teams meet again in a series."""
    database.insert_model_evaluation(_eval(game_date="2026-08-15"))
    database.insert_model_evaluation(_eval(game_date="2026-08-16"))
    assert len(database.get_model_evaluations()) == 2


def test_abstained_alpha_is_stored_as_null():
    database.insert_model_evaluation(_eval(alpha_raw_home=None, alpha_cal_home=None))
    assert database.get_model_evaluations()[0]["alpha_raw_home"] is None


def test_raw_alpha_is_stored_alongside_the_calibrated_one():
    """The fit regresses on alpha_raw, so rows captured under one calibration
    map stay valid after the map is re-fitted. Storing only the calibrated
    value would expire the dataset every time fit_calibration.py runs."""
    database.insert_model_evaluation(_eval(alpha_raw_home=0.72, alpha_cal_home=0.64))
    row = database.get_model_evaluations()[0]
    assert row["alpha_raw_home"] == 0.72 and row["alpha_cal_home"] == 0.64
    assert row["calibration_a"] == 0.5097  # provenance of the map applied


def test_grading_sets_the_outcome():
    database.insert_model_evaluation(_eval())
    database.grade_model_evaluation(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", home_win=1
    )
    row = database.get_model_evaluations()[0]
    assert row["home_win"] == 1
    assert row["graded_at"] is not None


def test_grading_is_scoped_to_one_date():
    """A team's next meeting must not be graded by the previous one's result."""
    database.insert_model_evaluation(_eval(game_date="2026-08-15"))
    database.insert_model_evaluation(_eval(game_date="2026-08-16"))
    database.grade_model_evaluation(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", home_win=1
    )
    by_date = {r["game_date"]: r["home_win"] for r in database.get_model_evaluations()}
    assert by_date == {"2026-08-15": 1, "2026-08-16": None}


def test_ungraded_query_excludes_graded_rows():
    database.insert_model_evaluation(_eval())
    database.insert_model_evaluation(_eval(event="A vs B", home_team="A", away_team="B"))
    database.grade_model_evaluation("A vs B", "2026-08-15", home_win=0)
    ungraded = database.get_ungraded_model_evaluations()
    assert [r["event"] for r in ungraded] == ["Detroit Tigers vs Kansas City Royals"]


def test_graded_only_query_excludes_ungraded_rows():
    database.insert_model_evaluation(_eval())
    database.insert_model_evaluation(_eval(event="A vs B", home_team="A", away_team="B"))
    database.grade_model_evaluation("A vs B", "2026-08-15", home_win=0)
    assert [r["event"] for r in database.get_model_evaluations(graded_only=True)] == ["A vs B"]


# ── Closing anchor: the sample-efficient half of the measurement ────────────
#
# Outcomes fit w, but slowly — the power analysis needs thousands of graded
# games. The CLOSING line is the far more efficient comparison: it asks
# whether our morning divergence predicts where the market ended up, and it
# is measurable per game rather than per season. It lives here, beside the
# morning anchor it must be compared against, rather than in odds_snapshots —
# that table's rows are keyed by bet selection and exist only for games we
# bet, which is the selection bias this whole table was created to escape.

def test_closing_anchor_defaults_to_null():
    database.insert_model_evaluation(_eval())
    row = database.get_model_evaluations()[0]
    assert row["closing_anchor_home"] is None
    assert row["closing_captured_at"] is None


def test_setting_the_closing_anchor():
    database.insert_model_evaluation(_eval())
    database.set_evaluation_closing_anchor(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", 0.61
    )
    row = database.get_model_evaluations()[0]
    assert row["closing_anchor_home"] == 0.61
    assert row["closing_captured_at"] is not None


def test_the_closing_anchor_is_scoped_to_one_date():
    """A later meeting in the series must not inherit tonight's close."""
    database.insert_model_evaluation(_eval(game_date="2026-08-15"))
    database.insert_model_evaluation(_eval(game_date="2026-08-16"))
    database.set_evaluation_closing_anchor(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", 0.61
    )
    by_date = {
        r["game_date"]: r["closing_anchor_home"]
        for r in database.get_model_evaluations()
    }
    assert by_date == {"2026-08-15": 0.61, "2026-08-16": None}


def test_the_first_close_captured_wins():
    """Two close passes run daily (08:45 and 15:45 local). A day game is
    captured by the early pass and is GONE from the late one; a night game is
    absent from the early pass. But if both ever see one game, the earlier
    write must not be overwritten by a later, worse one — the first capture
    before first pitch is the closest thing to a true close we get."""
    database.insert_model_evaluation(_eval())
    database.set_evaluation_closing_anchor(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", 0.61
    )
    database.set_evaluation_closing_anchor(
        "Detroit Tigers vs Kansas City Royals", "2026-08-15", 0.99
    )
    assert database.get_model_evaluations()[0]["closing_anchor_home"] == 0.61


def test_evaluations_needing_a_close_exclude_those_that_have_one():
    database.insert_model_evaluation(_eval())
    database.insert_model_evaluation(_eval(event="A vs B", home_team="A", away_team="B"))
    database.set_evaluation_closing_anchor("A vs B", "2026-08-15", 0.5)
    pending = database.get_evaluations_without_close("2026-08-15")
    assert [r["event"] for r in pending] == ["Detroit Tigers vs Kansas City Royals"]
