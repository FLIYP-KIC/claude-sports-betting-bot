"""The distributional metric. Every expected value here is derived by hand."""
import math

import pytest

from analysis.nfl import scoring


def _normal_pmf(mean: float, sigma: float, lo: int, hi: int) -> tuple[list[int], list[float]]:
    """A discretised Normal over the integers ``lo..hi``, renormalised.

    A helper for the tests only. The shipped construction lives in
    `distribution.margin_pmf`; this exists so the metric can be exercised
    before that module is written, which is the whole point of the ordering.
    """
    def cdf(x: float) -> float:
        return 0.5 * (1.0 + math.erf((x - mean) / (sigma * math.sqrt(2.0))))
    support = list(range(lo, hi + 1))
    raw = [cdf(m + 0.5) - cdf(m - 0.5) for m in support]
    total = math.fsum(raw)
    return support, [value / total for value in raw]


# The fixture is LOPSIDED on purpose. A symmetric PMF scored at its own centre
# would let a reversed support, a reversed cumulative sum, or a sign error in
# the interval split through every test in this file.
ASYMMETRIC_SUPPORT = [-4.0, -1.0, 0.0, 2.0, 3.0, 9.0]
ASYMMETRIC_PROBS = [0.05, 0.10, 0.15, 0.40, 0.25, 0.05]


# --- CRPS: the bridge to P2d, and the two implementations ---------------------

@pytest.mark.parametrize("mean,observed", [
    (1.8736, 3.0), (-7.25, 3.0), (0.0, 0.0), (49.4637, -14.0), (2.5, 2.5),
])
def test_a_point_mass_scores_exactly_the_absolute_error(mean, observed):
    """THE LADDER. This identity is why the headline metric is CRPS.

    P2d's held-out MAE of 10.3339 is the CRPS of the degenerate forecast, so a
    distribution scoring below it is strictly better than the point estimate it
    replaces. The mean is deliberately fractional: an implementation that only
    handled an integer support would pass a rounder test.
    """
    assert scoring.crps([mean], [1.0], observed) == pytest.approx(abs(mean - observed))


def test_the_two_implementations_agree_on_an_asymmetric_distribution():
    """They share no arithmetic, so agreement is evidence rather than a hope."""
    for observed in (-6.0, -4.0, -0.5, 0.0, 2.0, 3.5, 9.0, 15.0):
        step = scoring.crps(ASYMMETRIC_SUPPORT, ASYMMETRIC_PROBS, observed)
        energy = scoring.crps_energy(ASYMMETRIC_SUPPORT, ASYMMETRIC_PROBS, observed)
        assert step == pytest.approx(energy, abs=1e-12), f"at observed={observed}"


def test_the_two_implementations_agree_on_a_point_mass():
    assert scoring.crps([2.5], [1.0], -3.0) == pytest.approx(
        scoring.crps_energy([2.5], [1.0], -3.0), abs=1e-12)


def test_a_hand_computed_two_point_distribution():
    """Fully derivable: mass 0.25 at 0 and 0.75 at 10, observed at 4.

    The CDF is 0 below 0, 0.25 on [0, 10), 1 at and above 10. Splitting the
    single interior interval at the observation:
        [0, 4)  -> 0.25**2 * 4      = 0.25
        [4, 10) -> (0.25 - 1)**2 * 6 = 3.375
    and both tails contribute nothing because 0 <= 4 <= 10. Total 3.625.
    """
    assert scoring.crps([0.0, 10.0], [0.25, 0.75], 4.0) == pytest.approx(3.625)


def test_an_observation_below_the_support_is_charged_the_whole_distance():
    """A distribution that gave the outcome no mass pays for the gap.

    Support [0, 10] with all mass at 10, observed at -5. The CDF is 0 below 10,
    so the integrand is 1 across [-5, 10): 15. Rejecting the game instead would
    shrink the sample exactly where the model was most wrong.
    """
    assert scoring.crps([0.0, 10.0], [0.0, 1.0], -5.0) == pytest.approx(15.0)


def test_an_observation_above_the_support_is_charged_the_whole_distance():
    assert scoring.crps([0.0, 10.0], [1.0, 0.0], 25.0) == pytest.approx(25.0)


def test_a_tighter_distribution_around_the_truth_scores_better():
    """The property that makes CRPS usable as an objective at all."""
    tight = _normal_pmf(3.0, 4.0, -60, 60)
    wide = _normal_pmf(3.0, 14.0, -60, 60)
    assert scoring.crps(*tight, 3.0) < scoring.crps(*wide, 3.0)


def test_a_biased_distribution_scores_worse_than_an_unbiased_one():
    """CRPS prices location as well as spread, which MAE-on-a-mean also did."""
    centred = _normal_pmf(3.0, 13.2, -80, 80)
    shifted = _normal_pmf(10.0, 13.2, -80, 80)
    assert scoring.crps(*centred, 3.0) < scoring.crps(*shifted, 3.0)


# --- CRPS guards. Each one exists because its absence returns a NUMBER --------

def test_an_unnormalised_distribution_raises():
    with pytest.raises(ValueError, match="not 1.0"):
        scoring.crps([0.0, 1.0], [0.3, 0.3], 0.0)


def test_a_negative_probability_raises():
    with pytest.raises(ValueError, match="negative value"):
        scoring.crps([0.0, 1.0, 2.0], [-0.5, 1.0, 0.5], 0.0)


def test_a_non_finite_probability_raises():
    with pytest.raises(ValueError, match="non-finite"):
        scoring.crps([0.0, 1.0], [float("nan"), 1.0], 0.0)


def test_an_empty_distribution_raises_rather_than_scoring_zero():
    with pytest.raises(ValueError, match="empty distribution"):
        scoring.crps([], [], 0.0)


def test_a_support_that_is_not_strictly_increasing_raises():
    with pytest.raises(ValueError, match="strictly increasing"):
        scoring.crps([0.0, 2.0, 1.0], [0.3, 0.3, 0.4], 0.0)


def test_a_repeated_support_point_raises():
    """Equal points are the likelier typo, and they build a flat CDF segment."""
    with pytest.raises(ValueError, match="strictly increasing"):
        scoring.crps([0.0, 1.0, 1.0], [0.3, 0.3, 0.4], 0.0)


def test_a_length_mismatch_raises_rather_than_truncating():
    with pytest.raises(ValueError, match="probs has"):
        scoring.crps([0.0, 1.0, 2.0], [0.5, 0.5], 0.0)


def test_a_non_finite_observation_raises():
    with pytest.raises(ValueError, match="observed is"):
        scoring.crps([0.0, 1.0], [0.5, 0.5], float("nan"))


def test_the_energy_form_guards_the_observation_too():
    with pytest.raises(ValueError, match="observed is"):
        scoring.crps_energy([0.0, 1.0], [0.5, 0.5], float("inf"))


# --- log loss -----------------------------------------------------------------

def test_log_loss_on_dictated_probabilities():
    """Two markets: 0.8 called right, 0.25 called wrong.

    -(log 0.8 + log 0.75) / 2 = (0.2231436 + 0.2876821) / 2 = 0.2554128.
    """
    assert scoring.log_loss([0.8, 0.25], [1, 0]) == pytest.approx(0.25541281, abs=1e-8)


def test_a_certain_correct_call_costs_nothing():
    assert scoring.log_loss([1.0, 0.0], [1, 0]) == pytest.approx(0.0, abs=1e-12)


def test_a_confident_miss_is_large_and_FINITE():
    """An `inf` swamps the mean and reads as 'no information', not 'one bad game'."""
    loss = scoring.log_loss([1.0, 0.5], [0, 1])
    assert math.isfinite(loss)
    assert loss > 15.0


def test_a_push_reaching_log_loss_raises_rather_than_scoring_as_a_loss():
    """The caller must exclude pushes, and must not be able to forget."""
    with pytest.raises(ValueError, match="not 0 or 1"):
        scoring.log_loss([0.5, 0.5], [1, 2])


def test_a_probability_outside_the_unit_interval_raises():
    with pytest.raises(ValueError, match=r"not in \[0, 1\]"):
        scoring.log_loss([1.4], [1])


def test_log_loss_over_no_markets_raises():
    with pytest.raises(ValueError, match="0 markets"):
        scoring.log_loss([], [])


def test_log_loss_length_mismatch_raises():
    with pytest.raises(ValueError, match="outcomes"):
        scoring.log_loss([0.5, 0.5], [1])


# --- PIT. Every shape below is dictated, not sampled --------------------------

def _uniform_pit(observed: list[int], forecast_bins: int = 10):
    """CDF brackets for a forecast that is UNIFORM over 1..forecast_bins.

    Dictated: F(k-1) = (k-1)/n and F(k) = k/n. What varies between the three
    tests is only WHICH outcomes are observed, so the shape of the histogram is
    determined by the truth and not by the forecast — which is exactly the
    comparison a PIT makes.
    """
    below = [(k - 1) / forecast_bins for k in observed]
    at = [k / forecast_bins for k in observed]
    return below, at


def test_a_correct_forecast_gives_a_flat_histogram():
    """Each outcome once, so each observation paints exactly one bin. Flat = 1.0.

    A NAIVE (non-integrated) PIT fails this: taking F(y) alone would put every
    observation at a bin edge and pile them up.
    """
    bars = scoring.pit_histogram(*_uniform_pit(list(range(1, 11))), bins=10)
    assert bars == [pytest.approx(1.0, abs=1e-12)] * 10


def test_an_over_dispersed_forecast_gives_a_middle_heavy_histogram():
    """Observations land nearer the centre than the forecast's spread predicts."""
    bars = scoring.pit_histogram(*_uniform_pit([5, 6, 5, 6]), bins=10)
    assert bars[4] == pytest.approx(5.0)
    assert bars[5] == pytest.approx(5.0)
    assert bars[0] == pytest.approx(0.0)
    assert bars[9] == pytest.approx(0.0)


def test_an_under_dispersed_forecast_gives_an_edge_heavy_histogram():
    bars = scoring.pit_histogram(*_uniform_pit([1, 10, 1, 10]), bins=10)
    assert bars[0] == pytest.approx(5.0)
    assert bars[9] == pytest.approx(5.0)
    assert bars[4] == pytest.approx(0.0)


def test_a_location_bias_tilts_the_histogram():
    """Outcomes only in the low half: mass piles into the low bins, not the high."""
    bars = scoring.pit_histogram(*_uniform_pit([1, 2, 3, 4]), bins=10)
    assert sum(bars[:5]) > sum(bars[5:])


def test_the_bars_always_average_to_one():
    """A histogram of J bars normalised this way sums to J, calibrated or not.

    Worth pinning: it is what makes "1.0" the reading, and a bar that does not
    obey it means the interval arithmetic dropped or double-counted mass.
    """
    bars = scoring.pit_histogram(*_uniform_pit([2, 2, 7, 9, 1]), bins=10)
    assert sum(bars) == pytest.approx(10.0)


def test_an_observation_the_forecast_gave_no_mass_raises():
    """Dividing by an empty interval yields an infinite or negative bar."""
    with pytest.raises(ValueError, match="zero probability"):
        scoring.pit_histogram([0.4], [0.4], bins=10)


def test_an_inverted_cdf_bracket_raises():
    with pytest.raises(ValueError, match="zero probability"):
        scoring.pit_histogram([0.6], [0.4], bins=10)


def test_a_cdf_value_outside_the_unit_interval_raises():
    with pytest.raises(ValueError, match=r"leave \[0, 1\]"):
        scoring.pit_histogram([-0.1], [0.4], bins=10)


def test_one_bin_raises_because_it_cannot_show_a_shape():
    with pytest.raises(ValueError, match="cannot show a shape"):
        scoring.pit_histogram([0.1], [0.2], bins=1)


def test_a_pit_over_no_games_raises():
    with pytest.raises(ValueError, match="0 games"):
        scoring.pit_histogram([], [], bins=10)


def test_a_non_finite_support_point_raises():
    """NaN slips past the monotonicity check, because NaN compares False.

    `nan <= 0.0` is False, so the strictly-increasing guard does not fire, and
    the interval width `hi - lo` then poisons the whole score with a NaN that
    compares False against every threshold.
    """
    with pytest.raises(ValueError, match="non-finite point"):
        scoring.crps([0.0, float("nan"), 2.0], [0.3, 0.3, 0.4], 0.0)


def test_an_infinite_support_point_raises():
    """Infinity passes monotonicity honestly, and then makes one interval
    infinitely wide — the score comes back `inf` rather than as an error."""
    with pytest.raises(ValueError, match="non-finite point"):
        scoring.crps([0.0, 1.0, float("inf")], [0.3, 0.3, 0.4], 0.0)


def test_a_pit_length_mismatch_raises_rather_than_truncating():
    """zip() would score the shorter prefix and report it as the sample."""
    with pytest.raises(ValueError, match="lower CDF values"):
        scoring.pit_histogram([0.1, 0.3], [0.2], bins=10)


def test_a_nan_cdf_value_is_rejected_by_the_unit_interval_check():
    """Pins WHICH guard catches it, so the redundant finiteness check that was
    deleted on 2026-08-24 cannot be reintroduced as though it did work."""
    with pytest.raises(ValueError, match=r"leave \[0, 1\]"):
        scoring.pit_histogram([float("nan")], [0.4], bins=10)
