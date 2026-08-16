"""Tests for scripts/backtest_mlb.py — walk-forward harness + T4.2 fit.

NO NETWORK: every test feeds synthetic statsapi-schedule-shaped fixtures to
the same internal functions the runtime path uses; run_backtest gets an
injected fake fetch function. statsapi itself is never called (the module
import alone performs no I/O).
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

import scripts.backtest_mlb as bt
from analysis.mlb_alpha import (
    HFA_HOME_PROB,
    SHRINK_PRIOR_GAMES,
    apply_hfa,
    team_strength_log5,
)
from analysis.walkforward import log_loss


def sched_game(
    game_date: str,
    home: str,
    away: str,
    home_score,
    away_score,
    *,
    status: str = "Final",
    game_type: str = "R",
    game_id=None,
    time: str = "19:00",
) -> dict:
    """Minimal statsapi.schedule()-shaped game dict."""
    return {
        "game_id": game_id if game_id is not None else f"{game_date}-{time}-{home}-{away}",
        "game_datetime": f"{game_date}T{time}:00Z",
        "game_date": game_date,
        "game_type": game_type,
        "status": status,
        "home_name": home,
        "away_name": away,
        "home_score": home_score,
        "away_score": away_score,
    }


def record_row(home_w, home_l, away_w, away_l, home_win=1) -> dict:
    return {
        "home_wins": home_w, "home_losses": home_l,
        "away_wins": away_w, "away_losses": away_l,
        "home_win": home_win,
    }


# ── T4.2 spec constants are load-bearing for the plan ────────────────────────

def test_grid_and_promotion_spec():
    assert bt.HFA_GRID[0] == 0.50 and bt.HFA_GRID[-1] == 0.60
    assert len(bt.HFA_GRID) == 11
    assert bt.SHRINK_GRID == [10, 20, 40]
    assert bt.PROMOTION_MIN_REL_IMPROVEMENT == 0.005
    assert bt.DEFAULT_SEASONS == [2023, 2024, 2025]


# ── build_season_rows: pre-game record reconstruction ────────────────────────

def test_rows_use_pregame_records_not_postgame():
    games = [
        sched_game("2024-04-01", "Tigers", "Royals", 5, 3),
        sched_game("2024-04-02", "Tigers", "Yankees", 2, 4),
        sched_game("2024-04-03", "Royals", "Yankees", 7, 6),
    ]

    rows = bt.build_season_rows(games, 2024)

    assert len(rows) == 3
    # Game 1: both teams 0-0 BEFORE the game, even though Tigers win it.
    assert rows[0]["home_wins"] == 0 and rows[0]["home_losses"] == 0
    assert rows[0]["away_wins"] == 0 and rows[0]["away_losses"] == 0
    assert rows[0]["home_win"] == 1
    # Game 2: Tigers enter 1-0; Yankees enter 0-0; Tigers lose.
    assert rows[1]["home_wins"] == 1 and rows[1]["home_losses"] == 0
    assert rows[1]["away_wins"] == 0 and rows[1]["away_losses"] == 0
    assert rows[1]["home_win"] == 0
    # Game 3: Royals enter 0-1; Yankees enter 1-0.
    assert rows[2]["home_wins"] == 0 and rows[2]["home_losses"] == 1
    assert rows[2]["away_wins"] == 1 and rows[2]["away_losses"] == 0
    assert rows[2]["home_win"] == 1


def test_rows_carry_walkforward_keys():
    rows = bt.build_season_rows([sched_game("2024-04-01", "A", "B", 1, 0)], 2024)

    assert rows[0]["date"] == "2024-04-01"
    assert rows[0]["season"] == 2024
    assert rows[0]["home_team"] == "A" and rows[0]["away_team"] == "B"


def test_rows_sorted_chronologically_even_from_shuffled_input():
    games = [
        sched_game("2024-06-03", "A", "B", 1, 0),
        sched_game("2024-04-01", "A", "B", 1, 0),
        sched_game("2024-05-02", "B", "A", 0, 2),
    ]

    rows = bt.build_season_rows(games, 2024)

    assert [r["date"] for r in rows] == ["2024-04-01", "2024-05-02", "2024-06-03"]
    # Cumulative records must follow the SORTED order: A enters game 3 at 2-0.
    assert rows[2]["home_wins"] == 2 and rows[2]["home_losses"] == 0


def test_doubleheader_ordered_by_game_datetime_within_a_day():
    games = [
        sched_game("2024-07-04", "A", "B", 0, 3, time="19:10", game_id="g2"),
        sched_game("2024-07-04", "A", "B", 2, 1, time="13:10", game_id="g1"),
    ]

    rows = bt.build_season_rows(games, 2024)

    assert rows[0]["home_win"] == 1          # 13:10 game first
    assert rows[1]["home_wins"] == 1         # A enters the nightcap 1-0


def test_filters_non_regular_non_final_ties_and_garbage():
    games = [
        sched_game("2024-03-10", "A", "B", 9, 0, game_type="S"),        # spring
        sched_game("2024-10-20", "A", "B", 3, 1, game_type="D"),        # playoffs
        sched_game("2024-04-02", "A", "B", 0, 0, status="Scheduled"),   # not final
        sched_game("2024-04-03", "A", "B", 2, 2),                       # tie
        sched_game("2024-04-04", "", "B", 5, 1),                        # no name
        sched_game("2024-04-05", "A", "B", "x", 1),                     # bad score
        sched_game("2024-04-06", "A", "B", 4, 2),                       # KEEP
    ]

    rows = bt.build_season_rows(games, 2024)

    assert len(rows) == 1
    assert rows[0]["date"] == "2024-04-06"


def test_final_status_variants_accepted():
    games = [
        sched_game("2024-04-01", "A", "B", 2, 1, status="Final"),
        sched_game("2024-04-02", "A", "B", 3, 1, status="Game Over"),
        sched_game("2024-04-03", "A", "B", 4, 1, status="Completed Early: Rain"),
    ]

    assert len(bt.build_season_rows(games, 2024)) == 3


def test_duplicate_game_ids_counted_once():
    # Suspended games can appear on both original and resume dates with the
    # same gamePk — only the first chronological occurrence may count.
    games = [
        sched_game("2024-04-01", "A", "B", 5, 4, game_id="pk1"),
        sched_game("2024-04-03", "A", "B", 5, 4, game_id="pk1"),
        sched_game("2024-04-05", "A", "B", 1, 2, game_id="pk2"),
    ]

    rows = bt.build_season_rows(games, 2024)

    assert len(rows) == 2
    assert rows[1]["home_wins"] == 1 and rows[1]["home_losses"] == 0


# ── team-only alpha ──────────────────────────────────────────────────────────

def test_alpha_opening_day_zero_records_equals_hfa_exactly():
    row = record_row(0, 0, 0, 0)
    assert bt.alpha_prob_team_only(row, hfa=0.54, shrink_prior=20) == pytest.approx(0.54)
    assert bt.alpha_prob_team_only(row, hfa=0.58, shrink_prior=10) == pytest.approx(0.58)


def test_alpha_defaults_are_the_live_constants():
    row = record_row(37, 23, 30, 30)
    assert bt.alpha_prob_team_only(row) == bt.alpha_prob_team_only(
        row, hfa=HFA_HOME_PROB, shrink_prior=SHRINK_PRIOR_GAMES
    )


def test_alpha_matches_production_component_chain():
    row = record_row(60, 40, 40, 60)
    expected = apply_hfa(
        team_strength_log5((60 + 10) / 120, (40 + 10) / 120), HFA_HOME_PROB
    )

    result = bt.alpha_prob_team_only(row, hfa=HFA_HOME_PROB, shrink_prior=20)

    assert result == pytest.approx(expected, abs=1e-12)
    assert 0.60 < result < 0.70  # absolute anchor against silent drift


def test_alpha_shrink_pulls_toward_hfa_baseline():
    row = record_row(60, 40, 40, 60)
    lightly = bt.alpha_prob_team_only(row, hfa=0.54, shrink_prior=10)
    heavily = bt.alpha_prob_team_only(row, hfa=0.54, shrink_prior=40)
    assert 0.54 < heavily < lightly


def test_alpha_clamps_extremes():
    assert bt.alpha_prob_team_only(record_row(1000, 0, 0, 1000), shrink_prior=10) == 0.98
    assert bt.alpha_prob_team_only(record_row(0, 1000, 1000, 0), shrink_prior=10) == 0.02


def test_shrunk_strength_guards_zero_denominator():
    assert bt.shrunk_strength(0, 0, 0) == 0.5


# ── scoring helpers ──────────────────────────────────────────────────────────

def test_score_constant_half_is_coin_flip_scores():
    rows = [record_row(0, 0, 0, 0, home_win=1), record_row(0, 0, 0, 0, home_win=0)]

    scores = bt.score_constant(rows, 0.5)

    assert scores["n"] == 2
    assert scores["log_loss"] == pytest.approx(0.6931, abs=1e-4)
    assert scores["brier"] == pytest.approx(0.25)


def test_score_alpha_equals_direct_metric_on_known_probs():
    # Zero records -> every prob is exactly hfa; cross-check with log_loss().
    rows = [
        record_row(0, 0, 0, 0, home_win=1),
        record_row(0, 0, 0, 0, home_win=1),
        record_row(0, 0, 0, 0, home_win=0),
    ]

    scores = bt.score_alpha(rows, hfa=0.54, shrink_prior=20)

    assert scores["log_loss"] == pytest.approx(log_loss([0.54] * 3, [1, 1, 0]))


def test_home_win_rate():
    rows = [record_row(0, 0, 0, 0, home_win=w) for w in (1, 0, 1, 1)]
    assert bt.home_win_rate(rows) == pytest.approx(0.75)
    assert bt.home_win_rate([]) == 0.5


# ── grid_search (T4.2) ───────────────────────────────────────────────────────

def test_grid_recovers_true_home_rate_when_records_carry_no_signal():
    # All records 0-0 -> alpha == hfa for ANY shrink, so the grid reduces to
    # picking the constant closest to the empirical home rate: 58/100.
    rows = [record_row(0, 0, 0, 0, home_win=1) for _ in range(58)]
    rows += [record_row(0, 0, 0, 0, home_win=0) for _ in range(42)]

    best = bt.grid_search(rows)

    assert best["hfa"] == pytest.approx(0.58)


def test_grid_prefers_heavy_shrink_when_records_are_noise():
    # Extreme records (90-10 vs 10-90) but outcomes only mildly favor home
    # (55%): every shrink overshoots, but 40 overshoots least.
    rows = [record_row(90, 10, 10, 90, home_win=1) for _ in range(55)]
    rows += [record_row(90, 10, 10, 90, home_win=0) for _ in range(45)]

    best = bt.grid_search(rows)

    assert best["shrink_prior"] == 40


def test_grid_search_result_carries_train_log_loss():
    rows = [record_row(0, 0, 0, 0, home_win=1), record_row(0, 0, 0, 0, home_win=0)]
    best = bt.grid_search(rows)
    assert best["train_log_loss"] == pytest.approx(
        bt.score_alpha(rows, best["hfa"], best["shrink_prior"])["log_loss"]
    )


# ── should_promote (the T4.2 rule) ───────────────────────────────────────────

def test_promote_when_improvement_clears_half_percent():
    assert bt.should_promote(0.700, 0.6960) is True      # +0.571%


def test_no_promote_when_improvement_is_below_threshold():
    assert bt.should_promote(0.700, 0.6975) is False     # +0.357%


def test_no_promote_on_equal_or_worse_candidate():
    assert bt.should_promote(0.700, 0.700) is False
    assert bt.should_promote(0.700, 0.710) is False


def test_no_promote_on_degenerate_current_loss():
    assert bt.should_promote(0.0, -0.1) is False


# ── calibration_table ────────────────────────────────────────────────────────

def test_calibration_table_quantile_bins_partition_everything():
    probs = [0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75]
    outcomes = [0, 0, 0, 1, 0, 1, 1, 0, 1, 1]

    table = bt.calibration_table(probs, outcomes, n_bins=5)

    assert len(table) == 5
    assert all(entry["n"] == 2 for entry in table)
    assert sum(entry["n"] for entry in table) == 10
    assert table[0]["p_lo"] == 0.30 and table[0]["p_hi"] == 0.35
    assert table[0]["obs_rate"] == 0.0
    assert table[-1]["obs_rate"] == 1.0
    assert [entry["mean_pred"] for entry in table] == sorted(
        entry["mean_pred"] for entry in table
    )


def test_calibration_table_skips_empty_bins_for_tiny_samples():
    table = bt.calibration_table([0.4, 0.5, 0.6], [0, 1, 1], n_bins=5)

    assert sum(entry["n"] for entry in table) == 3
    assert all(entry["n"] >= 1 for entry in table)


def test_calibration_table_length_mismatch_raises():
    with pytest.raises(ValueError):
        bt.calibration_table([0.5], [1, 0])


# ── run_backtest with an injected fetch (the no-network guarantee) ───────────

TEAMS = ["Aardvarks", "Bisons", "Cranes", "Dingos"]


def synth_season(season: int) -> list[dict]:
    """Eight deterministic regular-season finals across four teams."""
    games = []
    outcomes = [1, 1, 0, 1, 0, 1, 1, 0]  # home wins 5/8
    day = 1
    for i, home_win in enumerate(outcomes):
        home = TEAMS[i % 4]
        away = TEAMS[(i + 1) % 4]
        home_score, away_score = (4, 2) if home_win else (1, 6)
        games.append(sched_game(
            f"{season}-05-{day:02d}", home, away, home_score, away_score,
        ))
        day += 3
    return games


@pytest.fixture
def fake_fetch():
    calls: list[int] = []

    def fetch(season: int) -> list[dict]:
        calls.append(season)
        return synth_season(season)

    fetch.calls = calls
    return fetch


def test_run_backtest_uses_injected_fetch_once_per_season(fake_fetch):
    results = bt.run_backtest(seasons=[2023, 2024, 2025], fetch_fn=fake_fetch)

    assert fake_fetch.calls == [2023, 2024, 2025]
    assert results["seasons"] == [2023, 2024, 2025]


def test_run_backtest_structure_and_fold_layout(fake_fetch):
    results = bt.run_backtest(seasons=[2023, 2024, 2025], fetch_fn=fake_fetch)

    assert [entry["season"] for entry in results["per_season"]] == [2023, 2024, 2025]
    assert all(entry["n"] == 8 for entry in results["per_season"])
    assert results["overall"]["n"] == 24

    assert len(results["folds"]) == 1
    fold = results["folds"][0]
    assert fold["test_season"] == 2025
    assert fold["train_seasons"] == [2023, 2024]
    assert fold["n_train"] == 16 and fold["n_test"] == 8
    assert fold["best"]["hfa"] in bt.HFA_GRID
    assert fold["best"]["shrink_prior"] in bt.SHRINK_GRID
    assert fold["isotonic"]["breakpoints"] >= 1
    assert fold["calibration_bins"]
    assert isinstance(results["promote"], bool)
    assert results["current_constants"] == {
        "hfa": HFA_HOME_PROB, "shrink_prior": SHRINK_PRIOR_GAMES,
    }


def test_run_backtest_scores_are_finite_and_sane(fake_fetch):
    results = bt.run_backtest(seasons=[2023, 2024, 2025], fetch_fn=fake_fetch)

    fold = results["folds"][0]
    for key in ("baseline_half", "baseline_train_home_rate", "alpha_current", "alpha_best"):
        assert 0.0 < fold[key]["log_loss"] < 5.0
        assert 0.0 <= fold[key]["brier"] <= 1.0
    assert fold["baseline_half"]["log_loss"] == pytest.approx(0.6931, abs=1e-4)
    # Grid-best was selected on train, so it can never beat every grid point
    # and still lose to the current constants ON TRAIN. Rebuild the train set
    # (seasons 2023+2024 of the synthetic fixture) to check that property.
    train_rows = [
        row
        for season in (2023, 2024)
        for row in bt.build_season_rows(synth_season(season), season)
    ]
    current_train_ll = bt.score_alpha(
        train_rows, HFA_HOME_PROB, SHRINK_PRIOR_GAMES
    )["log_loss"]
    assert fold["best"]["train_log_loss"] <= current_train_ll + 1e-12


def test_run_backtest_raises_without_enough_seasons(fake_fetch):
    with pytest.raises(ValueError, match="walk-forward fold"):
        bt.run_backtest(seasons=[2024, 2025], train_seasons=2, fetch_fn=fake_fetch)


# ── report rendering + writing ───────────────────────────────────────────────

@pytest.fixture
def synth_results(fake_fetch):
    return bt.run_backtest(seasons=[2023, 2024, 2025], fetch_fn=fake_fetch)


def test_report_states_team_only_limitation_prominently(synth_results):
    report = bt.build_report(synth_results)

    assert "TEAM-ONLY" in report
    assert "starter-FIP" in report


def test_report_states_blend_weight_is_closed_not_deferred(synth_results):
    """w is a documented judgement call, and the report must not imply otherwise.

    This assertion used to be `"DEFERRED" in report`, which kept passing after
    the text was changed to "NOT DEFERRED" — a substring check that survives
    its own meaning being reversed. Assert the claim, not a fragment of it.
    """
    report = bt.build_report(synth_results)

    assert "BLEND_WEIGHTS" in report
    assert "NOT DEFERRED" in report
    assert "judgement call" in report
    # The old promise — that odds_snapshots would eventually answer this —
    # must not reappear; that table is structurally incapable of it.
    assert "few hundred" not in report or "used to promise" in report


def test_report_has_per_season_heldout_and_verdict_sections(synth_results):
    report = bt.build_report(synth_results)

    assert "| Season | Games |" in report
    assert "Held-out evaluation" in report
    assert "## Verdict" in report
    assert ("PROMOTE" in report) or ("KEEP current constants" in report)
    assert "Isotonic" in report
    assert "Calibration" in report


def test_report_promotion_is_recommendation_only(synth_results):
    report = bt.build_report(synth_results)
    # Whichever verdict fires, the report must say the script edits nothing.
    assert ("never edits" in report) or ("No change recommended" in report)


def test_write_report_creates_dated_file_in_out_dir(tmp_path, synth_results):
    report = bt.build_report(synth_results)

    path = bt.write_report(report, out_dir=tmp_path / "backtests")

    assert path.exists()
    assert path.name == f"mlb-{date.today().strftime('%Y%m%d')}.md"
    assert path.read_text() == report
