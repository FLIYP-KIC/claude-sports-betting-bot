"""Tests for analysis/walkforward.py — chronological folds + scoring (T4.1).

Pure math, no I/O, no network. Rows are plain dicts carrying a "date" key
(and optionally a "season" key) — the same shape scripts/backtest_mlb.py
feeds in, but constructed here as small synthetic fixtures so these tests
never touch statsapi.
"""
from __future__ import annotations

import math

import pytest

from analysis.walkforward import Fold, brier, log_loss, season_folds


def row(day: str, label: str, season: int | None = None) -> dict:
    """Minimal row: a date string, a payload label, and an optional season."""
    r = {"date": day, "label": label}
    if season is not None:
        r["season"] = season
    return r


# ── season_folds: basic chronological splitting ──────────────────────────────

def test_three_seasons_train_two_yields_one_fold_on_the_last_season():
    rows = (
        [row(f"2023-0{m}-01", f"2023-{m}") for m in range(1, 7)]
        + [row(f"2024-0{m}-01", f"2024-{m}") for m in range(1, 7)]
        + [row(f"2025-0{m}-01", f"2025-{m}") for m in range(1, 7)]
    )

    folds = season_folds(rows, train_seasons=2, embargo_days=0)

    assert len(folds) == 1
    fold = folds[0]
    assert isinstance(fold, Fold)
    assert fold.test_season == 2025
    assert fold.train_seasons == (2023, 2024)
    assert len(fold.test_rows) == 6
    assert len(fold.train_rows) == 12
    assert all(r["label"].startswith("2025") for r in fold.test_rows)
    assert all(r["label"].startswith(("2023", "2024")) for r in fold.train_rows)


def test_season_inferred_from_date_year_when_no_season_key():
    rows = [row("2023-04-01", "a"), row("2024-04-01", "b"), row("2025-04-01", "c")]

    folds = season_folds(rows, train_seasons=1, embargo_days=0)

    # season index >= train_seasons(1) -> seasons[1]=2024 and seasons[2]=2025
    assert [f.test_season for f in folds] == [2024, 2025]
    assert folds[0].train_seasons == (2023,)
    assert folds[1].train_seasons == (2024,)


def test_explicit_season_key_overrides_date_year():
    # NBA-style season spanning a year boundary: "2023-24" season stored as
    # season=2023 even though some games fall in January 2024.
    rows = [
        row("2023-11-01", "s2023-early", season=2023),
        row("2024-01-15", "s2023-late", season=2023),
        row("2024-11-01", "s2024-early", season=2024),
    ]

    folds = season_folds(rows, train_seasons=1, embargo_days=0)

    assert len(folds) == 1
    assert folds[0].test_season == 2024
    assert folds[0].train_seasons == (2023,)
    assert len(folds[0].train_rows) == 2  # both season=2023 rows, despite dates


def test_fewer_than_train_seasons_plus_one_yields_no_folds():
    rows = [row("2023-04-01", "a"), row("2024-04-01", "b")]
    assert season_folds(rows, train_seasons=2, embargo_days=0) == []


def test_no_rows_yields_no_folds():
    assert season_folds([], train_seasons=1, embargo_days=0) == []


def test_test_rows_sorted_ascending_by_date():
    rows = [
        row("2024-07-01", "mid"),
        row("2024-01-01", "early"),
        row("2024-12-01", "late"),
        row("2023-01-01", "train"),
    ]

    folds = season_folds(rows, train_seasons=1, embargo_days=0)

    assert [r["label"] for r in folds[0].test_rows] == ["early", "mid", "late"]


def test_train_rows_sorted_ascending_by_date():
    rows = [
        row("2023-07-01", "mid"),
        row("2023-01-01", "early"),
        row("2023-12-01", "late"),
        row("2024-01-01", "test"),
    ]

    folds = season_folds(rows, train_seasons=1, embargo_days=0)

    assert [r["label"] for r in folds[0].train_rows] == ["early", "mid", "late"]


def test_multiple_folds_walk_forward_across_seasons():
    rows = [row(f"{y}-06-01", str(y)) for y in (2021, 2022, 2023, 2024, 2025)]

    folds = season_folds(rows, train_seasons=2, embargo_days=0)

    assert [f.test_season for f in folds] == [2023, 2024, 2025]
    assert [f.train_seasons for f in folds] == [
        (2021, 2022), (2022, 2023), (2023, 2024),
    ]


# ── season_folds: embargo ─────────────────────────────────────────────────────

def test_embargo_excludes_train_rows_near_the_test_boundary():
    rows = [
        row("2023-01-01", "far-train"),
        row("2023-12-29", "near-boundary"),  # 3 days before 2024-01-01
        row("2024-01-01", "test-start"),
    ]

    folds = season_folds(rows, train_seasons=1, embargo_days=5)

    assert [r["label"] for r in folds[0].train_rows] == ["far-train"]


def test_embargo_zero_keeps_all_rows_strictly_before_test_start():
    rows = [
        row("2023-12-31", "last-train-day"),
        row("2024-01-01", "test-start"),
    ]

    folds = season_folds(rows, train_seasons=1, embargo_days=0)

    assert [r["label"] for r in folds[0].train_rows] == ["last-train-day"]


def test_embargo_boundary_is_exclusive_of_the_cutoff_date():
    # cutoff = test_start(2024-01-10) - embargo(5) = 2024-01-05.
    # A train row dated exactly on the cutoff is excluded (row.date < cutoff).
    rows = [
        row("2024-01-05", "on-cutoff"),
        row("2024-01-04", "one-day-clear"),
        row("2024-01-10", "test-start", season=2024),
    ]
    rows[0]["season"] = 2023
    rows[1]["season"] = 2023

    folds = season_folds(rows, train_seasons=1, embargo_days=5)

    assert [r["label"] for r in folds[0].train_rows] == ["one-day-clear"]


# ── season_folds: validation ──────────────────────────────────────────────────

def test_train_seasons_below_one_raises():
    with pytest.raises(ValueError):
        season_folds([row("2024-01-01", "a")], train_seasons=0, embargo_days=0)


def test_negative_embargo_raises():
    with pytest.raises(ValueError):
        season_folds([row("2024-01-01", "a")], train_seasons=1, embargo_days=-1)


def test_missing_date_key_raises():
    with pytest.raises(ValueError):
        season_folds([{"label": "no-date"}], train_seasons=1, embargo_days=0)


# ── log_loss ──────────────────────────────────────────────────────────────────

def test_log_loss_constant_half_matches_log_two():
    assert log_loss([0.5, 0.5, 0.5, 0.5], [1, 0, 1, 0]) == pytest.approx(math.log(2))


def test_log_loss_perfect_predictions_near_zero():
    result = log_loss([0.999999999, 0.000000001], [1, 0])
    assert result < 1e-6


def test_log_loss_known_value():
    # -[ln(0.9) + ln(1-0.2)] / 2 for probs=[0.9,0.2], outcomes=[1,0]
    expected = -(math.log(0.9) + math.log(0.8)) / 2
    assert log_loss([0.9, 0.2], [1, 0]) == pytest.approx(expected)


def test_log_loss_clips_zero_probability_instead_of_raising():
    # p=0.0 predicting a win (y=1) would be -log(0) = inf without clipping.
    result = log_loss([0.0], [1])
    assert math.isfinite(result)
    assert result > 15  # heavily penalized, but finite (eps=1e-9 -> ~20.7)


def test_log_loss_clips_one_probability_instead_of_raising():
    result = log_loss([1.0], [0])
    assert math.isfinite(result)
    assert result > 15


def test_log_loss_mismatched_lengths_raises():
    with pytest.raises(ValueError):
        log_loss([0.5, 0.5], [1])


def test_log_loss_empty_raises():
    with pytest.raises(ValueError):
        log_loss([], [])


# ── brier ─────────────────────────────────────────────────────────────────────

def test_brier_constant_half():
    assert brier([0.5, 0.5], [1, 0]) == pytest.approx(0.25)


def test_brier_perfect_predictions_is_zero():
    assert brier([1.0, 0.0], [1, 0]) == pytest.approx(0.0)


def test_brier_known_value():
    # ((0.9-1)^2 + (0.2-0)^2) / 2 = (0.01 + 0.04) / 2 = 0.025
    assert brier([0.9, 0.2], [1, 0]) == pytest.approx(0.025)


def test_brier_worst_case_is_one():
    assert brier([0.0, 1.0], [1, 0]) == pytest.approx(1.0)


def test_brier_mismatched_lengths_raises():
    with pytest.raises(ValueError):
        brier([0.5], [1, 0])


def test_brier_empty_raises():
    with pytest.raises(ValueError):
        brier([], [])
