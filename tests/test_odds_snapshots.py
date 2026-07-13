"""Tests for odds_snapshots (T3.3): schema, insert/query helpers, and the
probability-space CLV computation that consumes them.

No network — everything is direct SQLite via a tmp_path DB (monkeypatched
tracker.database.DB_PATH), matching the pattern in tests/test_tracker.py and
tests/test_clv.py.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

import tracker.database as db_module
from notifications.sender import format_weekly_summary
from tracker.database import (
    compute_novig_clv,
    get_all_bets,
    init_db,
    insert_bet,
    insert_odds_snapshot,
    insert_pick,
    latest_snapshot,
    update_bet_clv_from_snapshots,
)
from tracker.models import Bet, OddsSnapshot, Pick


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "odds_snapshots.db")
    init_db()


def make_pick(**kwargs) -> Pick:
    defaults = dict(
        sport="mlb",
        event="Los Angeles Dodgers vs San Diego Padres",
        bet_type="moneyline",
        selection="Los Angeles Dodgers ML",
        american_odds=-150,
        model_win_prob=0.61,
        ev=0.05,
        recommended_unit_pct=0.02,
        recommended_dollars=10.0,
        sportsbook="fanduel",
        game_date=date.today(),
    )
    defaults.update(kwargs)
    return Pick(**defaults)


def make_snapshot(**kwargs) -> OddsSnapshot:
    defaults = dict(
        sport="mlb",
        event="Los Angeles Dodgers vs San Diego Padres",
        market="moneyline",
        selection="Los Angeles Dodgers ML",
        sportsbook="fanduel",
        american_odds=-150,
        consensus_prob=0.58,
        commence_time=datetime(2026, 7, 12, 23, 5),
        fetched_at=datetime(2026, 7, 12, 18, 0),
        phase="pick",
    )
    defaults.update(kwargs)
    return OddsSnapshot(**defaults)


# ---------------------------------------------------------------------------
# schema
# ---------------------------------------------------------------------------

def test_init_db_creates_odds_snapshots_table_with_expected_columns():
    with db_module.get_connection() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(odds_snapshots)")}
    expected = {
        "id", "sport", "event", "market", "selection", "sportsbook",
        "american_odds", "consensus_prob", "commence_time", "fetched_at", "phase",
    }
    assert expected <= cols


def test_init_db_is_idempotent_and_migrate_on_init_safe():
    # Calling init_db() again must not raise or drop data.
    snap_id = insert_odds_snapshot(make_snapshot())
    init_db()
    init_db()
    row = latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "pick"
    )
    assert row is not None
    assert row["id"] == snap_id


def test_bets_table_still_has_clv_columns_from_prior_phase_d_migration():
    # These columns pre-date T3.3 (Phase D). T3.3 must not remove/rename them.
    with db_module.get_connection() as conn:
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(bets)")}
    assert {"closing_odds", "clv_points", "closing_fetched"} <= cols


# ---------------------------------------------------------------------------
# insert_odds_snapshot / latest_snapshot
# ---------------------------------------------------------------------------

def test_insert_and_fetch_snapshot_round_trip():
    snap_id = insert_odds_snapshot(make_snapshot(consensus_prob=0.573))
    assert snap_id == 1

    row = latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "pick"
    )
    assert row["sport"] == "mlb"
    assert row["market"] == "moneyline"
    assert row["sportsbook"] == "fanduel"
    assert row["american_odds"] == -150
    assert row["consensus_prob"] == pytest.approx(0.573)
    assert row["phase"] == "pick"


def test_latest_snapshot_returns_none_when_no_match():
    insert_odds_snapshot(make_snapshot())
    assert latest_snapshot("No Such Game", "No Such Selection", "pick") is None
    assert latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "close"
    ) is None  # only a "pick" snapshot was inserted


def test_latest_snapshot_picks_most_recent_by_fetched_at():
    insert_odds_snapshot(make_snapshot(
        consensus_prob=0.50, fetched_at=datetime(2026, 7, 12, 10, 0),
    ))
    insert_odds_snapshot(make_snapshot(
        consensus_prob=0.55, fetched_at=datetime(2026, 7, 12, 17, 0),
    ))
    row = latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "pick"
    )
    assert row["consensus_prob"] == pytest.approx(0.55)


def test_pick_and_close_phases_do_not_cross_contaminate():
    insert_odds_snapshot(make_snapshot(phase="pick", consensus_prob=0.50))
    insert_odds_snapshot(make_snapshot(phase="close", consensus_prob=0.60))

    pick_row = latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "pick"
    )
    close_row = latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "close"
    )
    assert pick_row["consensus_prob"] == pytest.approx(0.50)
    assert close_row["consensus_prob"] == pytest.approx(0.60)


def test_snapshot_allows_null_consensus_prob():
    insert_odds_snapshot(make_snapshot(consensus_prob=None))
    row = latest_snapshot(
        "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML", "pick"
    )
    assert row["consensus_prob"] is None


# ---------------------------------------------------------------------------
# compute_novig_clv
# ---------------------------------------------------------------------------

def test_compute_novig_clv_positive_when_market_moves_toward_pick():
    # Market thought we were 45% to win when we bet; by close it agreed 52%.
    assert compute_novig_clv(0.45, 0.52) == 0.07


def test_compute_novig_clv_negative_when_market_moves_away_from_pick():
    assert compute_novig_clv(0.55, 0.48) == -0.07


def test_compute_novig_clv_zero_when_unchanged():
    assert compute_novig_clv(0.50, 0.50) == 0.0


def test_compute_novig_clv_rounds_to_four_decimals():
    assert compute_novig_clv(0.111111, 0.222222) == round(0.222222 - 0.111111, 4)


# ---------------------------------------------------------------------------
# update_bet_clv_from_snapshots
# ---------------------------------------------------------------------------

def _seed_bet(event="Los Angeles Dodgers vs San Diego Padres",
              selection="Los Angeles Dodgers ML", american_odds=-150) -> int:
    pick_id = insert_pick(make_pick(event=event, selection=selection, american_odds=american_odds))
    return insert_bet(Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=american_odds))


def test_update_bet_clv_from_snapshots_persists_when_both_snapshots_exist():
    bet_id = _seed_bet()
    insert_odds_snapshot(make_snapshot(phase="pick", consensus_prob=0.55, american_odds=-140))
    insert_odds_snapshot(make_snapshot(phase="close", consensus_prob=0.61, american_odds=-165))

    clv = update_bet_clv_from_snapshots(
        bet_id, "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML"
    )

    assert clv == pytest.approx(0.06)
    bet = get_all_bets()[0]
    assert bet["clv_points"] == pytest.approx(0.06)
    assert bet["closing_odds"] == -165
    assert bet["closing_fetched"] == 1


def test_update_bet_clv_from_snapshots_returns_none_when_close_missing():
    bet_id = _seed_bet()
    insert_odds_snapshot(make_snapshot(phase="pick", consensus_prob=0.55))

    clv = update_bet_clv_from_snapshots(
        bet_id, "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML"
    )

    assert clv is None
    bet = get_all_bets()[0]
    assert bet["closing_fetched"] == 0
    assert bet["clv_points"] is None


def test_update_bet_clv_from_snapshots_returns_none_when_pick_missing():
    bet_id = _seed_bet()
    insert_odds_snapshot(make_snapshot(phase="close", consensus_prob=0.61))

    clv = update_bet_clv_from_snapshots(
        bet_id, "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML"
    )

    assert clv is None


def test_update_bet_clv_from_snapshots_returns_none_when_consensus_prob_null():
    bet_id = _seed_bet()
    insert_odds_snapshot(make_snapshot(phase="pick", consensus_prob=None))
    insert_odds_snapshot(make_snapshot(phase="close", consensus_prob=0.61))

    clv = update_bet_clv_from_snapshots(
        bet_id, "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML"
    )

    assert clv is None
    bet = get_all_bets()[0]
    assert bet["closing_fetched"] == 0


def test_update_bet_clv_from_snapshots_does_not_affect_unrelated_bets():
    other_bet_id = _seed_bet(
        event="New York Yankees vs Boston Red Sox", selection="New York Yankees ML"
    )
    insert_odds_snapshot(make_snapshot(phase="pick", consensus_prob=0.55))
    insert_odds_snapshot(make_snapshot(phase="close", consensus_prob=0.61))

    update_bet_clv_from_snapshots(
        _seed_bet(), "Los Angeles Dodgers vs San Diego Padres", "Los Angeles Dodgers ML"
    )

    other = [b for b in get_all_bets() if b["id"] == other_bet_id][0]
    assert other["clv_points"] is None
    assert other["closing_fetched"] == 0


# ---------------------------------------------------------------------------
# format_weekly_summary (notifications/sender.py)
# ---------------------------------------------------------------------------

def _perf(**kwargs) -> dict:
    defaults = dict(
        total_bets=0, wins=0, losses=0, total_wagered=0.0, total_pl=0.0,
        roi_pct=0.0, win_rate=0.0,
    )
    defaults.update(kwargs)
    return defaults


def test_format_weekly_summary_handles_no_data_gracefully():
    text = format_weekly_summary(_perf(), [])
    assert "Graded: 0 (0W-0L)" in text
    assert "ROI: +0.0%" in text
    assert "n/a" in text.lower()


def test_format_weekly_summary_reports_graded_count_and_roi():
    perf = _perf(total_bets=12, wins=7, losses=5, roi_pct=8.25)
    text = format_weekly_summary(perf, [])
    assert "Graded: 12 (7W-5L)" in text
    assert "ROI: +8.2%" in text or "ROI: +8.3%" in text


def test_format_weekly_summary_computes_avg_best_worst_clv():
    perf = _perf(total_bets=3, wins=2, losses=1, roi_pct=5.0)
    clv_rows = [
        {"clv_points": 0.10},
        {"clv_points": -0.04},
        {"clv_points": 0.02},
    ]
    text = format_weekly_summary(perf, clv_rows)
    avg = round((0.10 - 0.04 + 0.02) / 3, 3)
    assert f"{avg:+.3f}" in text
    assert "+0.100" in text  # best
    assert "-0.040" in text  # worst


def test_format_weekly_summary_ignores_null_clv_rows():
    perf = _perf(total_bets=2, wins=1, losses=1, roi_pct=0.0)
    clv_rows = [{"clv_points": None}, {"clv_points": 0.05}, {"selection": "no clv key at all"}]
    text = format_weekly_summary(perf, clv_rows)
    assert "+0.050" in text  # only real value → also the avg/best/worst


def test_format_weekly_summary_caps_at_last_30_rows():
    # 40 rows of clv=+1.0 (would dominate) followed by 30 of 0.0 — only the
    # most-recent 30 (the leading slice, matching get_all_bets()'s
    # already-DESC-by-placed_at ordering) should count.
    clv_rows = [{"clv_points": 1.0}] * 5 + [{"clv_points": 0.0}] * 30
    perf = _perf(total_bets=35, wins=20, losses=15, roi_pct=1.0)
    text = format_weekly_summary(perf, clv_rows)
    # avg should reflect 5*1.0 + 25*0.0 (only first 30 of the 35 rows) = 5/30
    avg = round(5 / 30, 3)
    assert f"{avg:+.3f}" in text
