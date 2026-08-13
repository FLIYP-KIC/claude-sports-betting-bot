"""4-D fitting of (hfa, shrink_prior, k_starter, k_bullpen) — plan §B3.

The existing harness fits team strength only and hard-codes the starter k at a
hand-set 0.035 that has never been walk-forward validated. Once rows carry
starter and bullpen FIPs, both k values become fittable.

The danger this file mostly guards against is overfit, not correctness. A 4-D
grid over three seasons of folds WILL find something; the plan's rule is that a
k only moves off its current value if the candidate beats the incumbent on
EVERY held-out fold, not on the average — a mean can be carried by one lucky
fold while the model is worse in the others.
"""
from __future__ import annotations

import pytest

import scripts.backtest_mlb as bt


def _row(home_w, home_l, away_w, away_l, *, home_win,
         home_sp=None, away_sp=None, home_bp=None, away_bp=None) -> dict:
    row = {
        "home_wins": home_w, "home_losses": home_l,
        "away_wins": away_w, "away_losses": away_l,
        "home_win": home_win,
    }
    if home_sp is not None:
        row.update({"home_sp_fip": home_sp, "away_sp_fip": away_sp})
    if home_bp is not None:
        row.update({"home_bp_fip": home_bp, "away_bp_fip": away_bp})
    return row


# ── alpha_prob_full ─────────────────────────────────────────────────────────

def test_falls_back_to_team_only_when_row_has_no_pitcher_data():
    """Existing 2023-2025 rows carry no FIPs; the fitter must still run on them
    rather than crashing or silently scoring them as neutral-everything."""
    row = _row(60, 40, 50, 50, home_win=1)

    full = bt.alpha_prob_full(row, hfa=0.54, shrink_prior=20,
                              k_starter=0.035, k_bullpen=0.02)
    team_only = bt.alpha_prob_team_only(row, hfa=0.54, shrink_prior=20)

    assert full == pytest.approx(team_only)


def test_starter_fips_shift_the_probability():
    base = _row(50, 50, 50, 50, home_win=1)
    edge = _row(50, 50, 50, 50, home_win=1, home_sp=3.0, away_sp=4.5)

    p_base = bt.alpha_prob_full(base, 0.54, 20, 0.035, 0.02)
    p_edge = bt.alpha_prob_full(edge, 0.54, 20, 0.035, 0.02)

    assert p_edge > p_base


def test_bullpen_fips_shift_the_probability():
    base = _row(50, 50, 50, 50, home_win=1, home_sp=3.8, away_sp=3.8)
    edge = _row(50, 50, 50, 50, home_win=1, home_sp=3.8, away_sp=3.8,
                home_bp=3.0, away_bp=4.5)

    assert bt.alpha_prob_full(edge, 0.54, 20, 0.035, 0.02) > \
           bt.alpha_prob_full(base, 0.54, 20, 0.035, 0.02)


def test_k_of_zero_disables_its_term():
    """k=0 must be a true no-op — that is the control the fit compares against."""
    row = _row(50, 50, 50, 50, home_win=1, home_sp=3.0, away_sp=4.5,
               home_bp=3.0, away_bp=4.5)
    neutral = _row(50, 50, 50, 50, home_win=1)

    assert bt.alpha_prob_full(row, 0.54, 20, 0.0, 0.0) == \
           pytest.approx(bt.alpha_prob_full(neutral, 0.54, 20, 0.0, 0.0))


def test_probability_stays_clamped():
    row = _row(160, 2, 2, 160, home_win=1, home_sp=1.0, away_sp=9.0,
               home_bp=1.0, away_bp=9.0)

    p = bt.alpha_prob_full(row, 0.70, 1, 0.20, 0.20)

    assert bt.ALPHA_CLAMP_LO <= p <= bt.ALPHA_CLAMP_HI


# ── grid_search_full ────────────────────────────────────────────────────────

def test_grid_search_returns_all_four_parameters():
    rows = [_row(60, 40, 40, 60, home_win=1, home_sp=3.0, away_sp=4.5,
                 home_bp=3.2, away_bp=4.0) for _ in range(30)]

    best = bt.grid_search_full(rows, hfa_grid=[0.52, 0.54], shrink_grid=[20],
                               k_starter_grid=[0.0, 0.035],
                               k_bullpen_grid=[0.0, 0.02])

    assert set(best) >= {"hfa", "shrink_prior", "k_starter", "k_bullpen",
                         "train_log_loss"}


def test_grid_search_is_deterministic_on_ties():
    rows = [_row(50, 50, 50, 50, home_win=1) for _ in range(20)]
    kwargs = dict(hfa_grid=[0.54], shrink_grid=[20],
                  k_starter_grid=[0.0, 0.035], k_bullpen_grid=[0.0, 0.02])

    # No FIPs in the rows, so every k scores identically — first-found must win.
    a = bt.grid_search_full(rows, **kwargs)
    b = bt.grid_search_full(rows, **kwargs)

    assert a == b
    assert a["k_starter"] == 0.0 and a["k_bullpen"] == 0.0


def test_grid_search_rejects_empty_grids():
    with pytest.raises(ValueError):
        bt.grid_search_full([_row(50, 50, 50, 50, home_win=1)],
                            hfa_grid=[], shrink_grid=[20],
                            k_starter_grid=[0.0], k_bullpen_grid=[0.0])


# ── promotion rule ──────────────────────────────────────────────────────────

def test_promotion_requires_improvement_on_every_fold():
    """A mean can be carried by one lucky fold — the plan requires all of them."""
    per_fold = [
        {"current_ll": 0.690, "candidate_ll": 0.680},   # better
        {"current_ll": 0.690, "candidate_ll": 0.695},   # WORSE
        {"current_ll": 0.690, "candidate_ll": 0.660},   # much better
    ]

    assert bt.should_promote_all_folds(per_fold) is False


def test_promotion_succeeds_when_every_fold_improves():
    per_fold = [
        {"current_ll": 0.690, "candidate_ll": 0.670},
        {"current_ll": 0.700, "candidate_ll": 0.680},
        {"current_ll": 0.680, "candidate_ll": 0.660},
    ]

    assert bt.should_promote_all_folds(per_fold) is True


def test_promotion_rejects_improvement_below_the_threshold():
    """A 0.01% gain on every fold is noise, not signal."""
    per_fold = [
        {"current_ll": 0.690, "candidate_ll": 0.68993},
        {"current_ll": 0.700, "candidate_ll": 0.69993},
    ]

    assert bt.should_promote_all_folds(per_fold) is False


def test_promotion_on_no_folds_is_refused():
    """Vacuous truth must not read as a promotion."""
    assert bt.should_promote_all_folds([]) is False
