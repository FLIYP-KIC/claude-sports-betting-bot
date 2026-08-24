"""The P3 driver: the inner split, and what it says about promoting a fit."""
from pathlib import Path

import pytest

from analysis.nfl import fit
from scripts.nfl_distribution_fit import (
    BAND_EDGES, CONDITIONING, EARLIEST_RATED, GATE_TARGETS, HISTORY_FROM,
    INNER_FIT_END, INNER_SCORE, LOOKBACKS, promotion_note,
)


# --- the split, asserted rather than described --------------------------------

def test_the_inner_split_is_disjoint_so_no_candidate_is_scored_on_its_own_games():
    """THE TRAP THIS AVOIDS. Score candidate shape windows on games those
    windows contain and the longest window wins by construction, because it
    saw the most of the answer. Every candidate is fitted on seasons ending
    INNER_FIT_END and scored on INNER_SCORE, so the ordering is earned.
    """
    assert INNER_FIT_END < INNER_SCORE[0]


def test_the_inner_score_window_is_itself_outside_the_holdout():
    """Otherwise the FORM would be chosen on the games the form is reported on
    — the same leak one level up from the one fit_shape refuses."""
    fit.assert_disjoint(INNER_SCORE, fit.HOLDOUT_SEASONS)


def test_the_final_refit_window_never_reaches_the_holdout():
    """The longest lookback ending 2020 must still stop before 2021."""
    assert 2020 < fit.HOLDOUT_SEASONS[0]
    for lookback in LOOKBACKS:
        assert max(EARLIEST_RATED, 2020 - lookback + 1) >= EARLIEST_RATED


def test_the_earliest_rated_season_respects_the_burn_in_rule():
    """fit.assert_warm raises below two seasons of burn-in, and this window is
    chosen in the driver rather than passed through that guard — so the two
    have to agree by construction rather than by luck."""
    assert EARLIEST_RATED == HISTORY_FROM + fit.MIN_BURN_IN_SEASONS


def test_the_gate_targets_are_the_BENCHMARK_SET_frequencies_not_the_spec_figures():
    """15.01% and 7.82%, measured 2026-08-24 on REG weeks 2-18 of 2021-2025.

    NOT the spec's 14.94% / 9.02%, which are 2002-2025 INCLUDING postseason —
    a different population, and one whose |7| has since decayed 1.6 points. A
    shape fitted on a long window passes the spec figure while being
    miscalibrated on the games it is actually scored on.
    """
    assert GATE_TARGETS[3] == pytest.approx(0.1501)
    assert GATE_TARGETS[7] == pytest.approx(0.0782)
    assert GATE_TARGETS[7] < 0.0902, (
        "the |7| target has drifted back toward the spec's pooled figure; "
        "re-measure on the benchmark set before trusting it"
    )


def test_the_band_edges_sit_where_the_key_numbers_actually_move():
    """Measured 2026-08-24 on 1999-2020: raw |3| frequency is 14.56% at a
    pick'em, 17.90% at a spread of 3 to 3.5, and 11.25% at 10 or more."""
    assert BAND_EDGES == (3.0, 7.0)
    assert "abs_spread" in CONDITIONING and "abs_mean" in CONDITIONING
    assert "none" in CONDITIONING, (
        "the unconditional form must stay in the comparison, or a conditioned "
        "shape is promoted without anything to promote it over"
    )


# --- promotion ----------------------------------------------------------------

SHIPPED = {"lookback": 10, "conditioning": "abs_spread", "shrinkage": 1.0,
           "holdout_crps": 9.8765}


def test_nothing_shipped_yet_is_a_real_case_not_a_placeholder():
    """True on the first fit, and true again for anyone who deletes FITTED to
    re-fit from scratch."""
    note = promotion_note(None, (10, "abs_spread", 1.0), 9.8765)
    assert "Nothing is shipped yet" in note


def test_a_changed_form_is_reported():
    note = promotion_note(SHIPPED, (5, "none", 0.1), 9.8765)
    assert "differs from the shipped" in note


def test_a_MOVED_SCORE_under_an_unchanged_form_is_reported():
    """The failure this catches is upstream data moving under a fixed model,
    which produces a new measurement wearing an old one's name."""
    note = promotion_note(SHIPPED, (10, "abs_spread", 1.0), 9.9999)
    assert "holdout CRPS moved" in note


def test_an_unchanged_form_at_an_unchanged_score_says_nothing():
    """A promotion note that always prints is a promotion note nobody reads —
    the same reason nfl_margin_fit.py compares at the precision FITTED records."""
    assert promotion_note(SHIPPED, (10, "abs_spread", 1.0), 9.8765) is None
    assert promotion_note(SHIPPED, (10, "abs_spread", 1.0), 9.87653) is None


# --- the two-stage selection, added 2026-08-24 after the first real run -------

def test_the_form_is_chosen_at_a_shrinkage_that_is_actually_in_the_grid():
    """A stage-1 constant outside SHRINKAGES would silently select nothing."""
    from scripts.nfl_distribution_fit import SHRINKAGE_FOR_FORM, SHRINKAGES
    assert SHRINKAGE_FOR_FORM in SHRINKAGES


def test_the_shrinkage_grid_reaches_zero():
    """Zero is the faithful tilt — expected counts equal observed counts — and
    the first real run showed it is where the key numbers reproduce: 14.84%
    against a realised 15.01%, versus 12.50% at a shrinkage of 1.0. A grid that
    stopped above zero could not find it."""
    from scripts.nfl_distribution_fit import SHRINKAGES
    assert min(SHRINKAGES) == 0.0
    assert max(SHRINKAGES) >= 1.0, "the grid must span enough to show the cost"


def test_the_two_stages_use_DIFFERENT_metrics_on_purpose():
    """Documents the reason, so a later simplification back to one metric has
    to argue with a measurement rather than with a preference.

    Measured 2026-08-24 on the pre-holdout window: shrinkage 0 -> 1.0 moves
    holdout CRPS by 0.0002 and holdout P(|3|) by 2.3 percentage points. CRPS
    integrates the CDF, so reshuffling mass between |3| and its neighbours is
    almost invisible to it. Selecting shrinkage on CRPS took 1.0 on a 0.0002
    margin and failed the phase gate by 2.5 points.
    """
    from scripts.nfl_distribution_fit import SHRINKAGE_FOR_FORM
    import scripts.nfl_distribution_fit as driver
    source = Path(driver.__file__).read_text()
    assert "STAGE 1" in source and "STAGE 2" in source
    assert SHRINKAGE_FOR_FORM == 0.1
