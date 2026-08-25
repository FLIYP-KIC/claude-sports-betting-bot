"""The P3 driver: the inner split, and what it says about promoting a fit."""
from pathlib import Path

import pytest

import polars as pl

from analysis.nfl import distribution, fit, shape_fit
from scripts.nfl_distribution_fit import (
    BAND_EDGES, CONDITIONING, EARLIEST_RATED, GATE_TARGETS, HISTORY_FROM,
    INNER_FIT_END, INNER_SCORE, LOOKBACKS, _point_mass_crps, _score,
    benchmark_rows, choose_shrinkage, promotion_note,
    spike_error_by_shrinkage,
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


def test_stage_two_picks_the_shrinkage_with_the_SMALLEST_key_number_error():
    """Replaces a test that grepped the source for the strings "STAGE 1" and
    "STAGE 2". That version asserted nothing about behaviour: mutating stage 2
    to pick the WORST shrinkage, or to select on CRPS like stage 1, left the
    whole suite green. Measured 2026-08-24.
    """
    assert choose_shrinkage({0.0: 0.008, 0.1: 0.003, 1.0: 0.019}) == 0.1
    assert choose_shrinkage({0.0: 0.019, 1.0: 0.004}) == 1.0


def test_a_tie_breaks_toward_the_more_faithful_tilt():
    """Not hypothetical: measured at full precision on the inner split, the top
    two candidates were separated by 4.6e-05 (0.0076426199 at shrinkage 0.0
    against 0.0075964268 at 0.1). A minimax over two key numbers is
    discontinuous at the crossing, so the rule has to be stated."""
    assert choose_shrinkage({0.0: 0.005, 0.1: 0.005, 1.0: 0.009}) == 0.0


def test_an_empty_shrinkage_set_raises_rather_than_defaulting():
    with pytest.raises(ValueError, match="nothing to select from"):
        choose_shrinkage({})


def test_the_worst_key_number_error_is_taken_over_BOTH_key_numbers():
    """A max over one of them would let a form that wrecks |7| win on |3|."""
    results = {
        (15, "abs_spread", 0.0): {"spike": {3: 0.150, 7: 0.030}},
        (15, "abs_spread", 1.0): {"spike": {3: 0.140, 7: 0.079}},
        (5, "none", 0.0): {"spike": {3: 0.999, 7: 0.999}},   # wrong form
    }
    realised = {3: 0.1501, 7: 0.0782}
    errors = spike_error_by_shrinkage(results, realised, 15, "abs_spread")
    assert set(errors) == {0.0, 1.0}, "the other form leaked into the selection"
    assert errors[0.0] == pytest.approx(0.0482, abs=1e-4)   # driven by |7|
    assert errors[1.0] == pytest.approx(0.0101, abs=1e-4)   # driven by |3|
    assert choose_shrinkage(errors) == 1.0


def test_the_point_mass_crps_scores_the_COLUMN_IT_IS_ASKED_FOR():
    """Mutating it to always score the market column left the suite green.

    Dictated: two games, predictions off by 3 and 5, market off by 1 and 1.
    CRPS of a point mass is exactly the absolute error, so the model's mean is
    4.0 and the market's is 1.0.
    """
    frame = pl.DataFrame({
        "predicted": [3.0, -5.0], "spread_line": [1.0, -1.0], "result": [0, 0],
    })
    assert _point_mass_crps(frame, "predicted") == pytest.approx(4.0)
    assert _point_mass_crps(frame, "spread_line") == pytest.approx(1.0)


def test_score_computes_the_spike_over_BOTH_signs_and_the_right_market():
    """An end-to-end check of the function that produces every gate number.

    DICTATED: a shape with kappa 1.0 everywhere at a known sigma, four games
    with hand-chosen means and results. Mutating _score to count only the
    POSITIVE margin halved every gate figure and left the suite green;
    mutating it to score the market with our shape did too.
    """
    shape = distribution.flat_shape(13.2)
    banded = shape_fit.BandedShape(edges=(), shapes=(shape,))
    frame = pl.DataFrame({
        "predicted": [0.0, 0.0, 7.0, -7.0],
        "spread_line": [0.0, -3.0, 7.0, -7.0],
        "result": [3, -3, 10, 1],
        "abs_spread": [0.0, 3.0, 7.0, 7.0],
        "abs_mean": [0.0, 0.0, 7.0, 7.0],
    })
    scored = _score(frame, banded, "none")

    # The spike must be P(+d) + P(-d), summed over games and divided by n.
    expected3 = 0.0
    for mean in frame["predicted"]:
        support, probs = distribution.margin_pmf(float(mean), shape)
        expected3 += probs[support.index(3)] + probs[support.index(-3)]
    assert scored["spike"][3] == pytest.approx(expected3 / 4, abs=1e-12)

    # Game 3 pushes on the spread (result 7, line 7) and must be excluded.
    assert scored["ats_pushes"] == 1
    assert scored["n"] == 4
    # No game is a tie, so none is excluded from the moneyline.
    assert scored["ml_ties"] == 0
    assert scored["crps"] > 0.0


def test_score_reads_the_MEAN_COLUMN_it_is_given():
    """The 'fair comparison' row wraps the market's mean in the market's shape.
    Mutating that to use our mean, or our shape, is invisible without this."""
    shape = distribution.flat_shape(13.2)
    banded = shape_fit.BandedShape(edges=(), shapes=(shape,))
    # Half-point lines and non-zero results, so nothing pushes or ties and
    # the log-loss calls inside _score have something to average.
    frame = pl.DataFrame({
        "predicted": [20.0, 20.0], "spread_line": [0.5, -0.5],
        "result": [1, -1], "abs_spread": [0.5, 0.5], "abs_mean": [20.0, 20.0],
    })
    ours = _score(frame, banded, "none")
    theirs = _score(frame, banded, "none", mean_column="spread_line")
    assert theirs["crps"] < ours["crps"] - 5.0, (
        "scoring with spread_line produced the same answer as scoring with "
        "predicted, so the mean column is not being read"
    )


def test_the_fair_comparison_wraps_the_MARKET_mean_in_the_MARKET_shape():
    """The wiring IS the claim, and mutating it left the suite green.

    The two shapes are given wildly different sigmas so that using the wrong
    one is unmistakable rather than a rounding difference.
    """
    ours = shape_fit.BandedShape(
        edges=(), shapes=(distribution.flat_shape(13.2),))
    theirs = shape_fit.BandedShape(
        edges=(), shapes=(distribution.flat_shape(19.5),))
    frame = pl.DataFrame({
        "predicted": [8.0, -8.0], "spread_line": [0.5, -0.5],
        "result": [1, -1], "abs_spread": [0.5, 0.5], "abs_mean": [8.0, 8.0],
    })
    model, market_own, market_ours = benchmark_rows(frame, ours, theirs, "none")

    # Every row must differ: same mean + different shape, and same shape +
    # different mean, are both detectable here by construction.
    assert model["crps"] != market_own["crps"] != market_ours["crps"]
    # The market's own row must match scoring its mean with ITS shape.
    assert market_own["crps"] == pytest.approx(
        _score(frame, theirs, "none", mean_column="spread_line")["crps"])
    # ...and must NOT match the row that deliberately wears ours.
    assert market_own["crps"] != pytest.approx(market_ours["crps"])
    assert market_ours["crps"] == pytest.approx(
        _score(frame, ours, "none", mean_column="spread_line")["crps"])
