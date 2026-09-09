"""The total PMF, and the leak guard that could not be copied from P3.

P3's guard asserted reflection equivariance — `margin_pmf(-mu)` mirrors
`margin_pmf(+mu)`. That is VACUOUS for a total: there is no direction to
mirror, so it holds for any implementation including one that reads the market
line straight into its mean. The tests below assert the two properties that
CAN fail: translation equivariance of the base, and invariance of the PMF to
the market line at a fixed mean.
"""
import math

import pytest

from analysis.nfl import total_distribution as td
from analysis.nfl.distribution import base_probabilities


def _flat(sigma: float = 14.0) -> td.TotalShape:
    return td.flat_shape(sigma)


def test_support_starts_at_zero_and_carries_no_negative_totals():
    """A negative total is impossible, not merely rare.

    Carrying mass below zero would put real probability on scorelines that
    cannot happen while still normalising to a tidy 1.0 — the failure mode is
    that the PMF looks perfectly well formed.
    """
    totals, probs = td.total_pmf(45.0, _flat())
    assert totals[0] == 0
    assert min(totals) == 0
    assert len(totals) == td.TOTAL_SUPPORT + 1
    assert math.fsum(probs) == pytest.approx(1.0)


def test_the_base_is_translation_equivariant_exactly():
    """THE LEAK GUARD, in the form that can actually fail.

    Shifting the mean by delta must shift the distribution by exactly delta.
    An implementation blending a market line into its location would break
    this: the shifted base would land somewhere between the two.

    Asserted on the UNNORMALISED base, where it holds to 0.0. The first draft
    of this test asserted it on the renormalised PMF at 1e-12 and failed,
    correctly: truncation at zero makes the PMF only approximately
    equivariant, because the mass falling below 0 depends on where the mean
    sits. That is a property of a one-sided support, not a bug, and the next
    test pins its size rather than pretending it away.
    """
    totals = list(range(0, td.TOTAL_SUPPORT + 1))
    base = base_probabilities(40.0, 14.0, totals)
    shifted = base_probabilities(47.0, 14.0, totals)
    worst = max(abs(shifted[t + 7] - base[t]) for t in range(0, 110))
    assert worst == 0.0


def test_truncation_at_zero_is_small_at_a_typical_total_and_large_at_a_low_one():
    """MEASURED, not assumed: the one-sided support costs mass, unevenly.

    At sigma 14 the base mass outside 0..120 is 1.4682% at a mean of 30 and
    0.0577% at 45 — a factor of 25. Renormalisation puts it back across a
    support that lies entirely ABOVE the discarded tail, so E[T] rises. A test
    asserting only the 45 case would let the low-total behaviour drift
    unnoticed, which is where it actually matters.
    """
    totals = list(range(0, td.TOTAL_SUPPORT + 1))
    lost_low = 1.0 - math.fsum(base_probabilities(30.0, 14.0, totals))
    lost_typical = 1.0 - math.fsum(base_probabilities(45.0, 14.0, totals))
    assert lost_low == pytest.approx(0.014682, abs=1e-6)
    assert lost_typical == pytest.approx(0.000577, abs=1e-6)
    assert lost_low > 20 * lost_typical


def test_the_pmf_ignores_a_market_line_it_is_never_given():
    """total_pmf takes a mean and a shape. There is no third argument.

    This is the structural half of the guard: `TotalShape` has two fields and
    neither is a location, so the only way a line could reach the location is
    through `mean`, which comes from `total.predict()`. Stated as a test so the
    claim is executable rather than only asserted in a docstring.
    """
    assert set(td.TotalShape.__dataclass_fields__) == {"sigma", "kappa"}
    first = td.total_pmf(45.0, _flat())
    second = td.total_pmf(45.0, _flat())
    assert first == second


def test_a_tilt_moves_mass_onto_the_totals_it_favours():
    """DICTATED: kappa is 1.0 everywhere except total 44, which is 2.0.

    Hand-reasoned rather than hand-arithmetic: doubling one entry and
    renormalising must RAISE P(44) and LOWER every other probability, because
    the denominator grows while their numerators do not. A tilt applied to the
    wrong index would raise a different total, and a tilt applied to none would
    leave the two PMFs identical.
    """
    kappa = [1.0] * td.KEY_SPAN
    kappa[td.key_index(44)] = 2.0
    tilted_shape = td.TotalShape(sigma=14.0, kappa=tuple(kappa))

    _, flat = td.total_pmf(45.0, _flat())
    _, tilted = td.total_pmf(45.0, tilted_shape)

    assert tilted[44] > flat[44]
    assert tilted[43] < flat[43]
    assert tilted[45] < flat[45]
    assert math.fsum(tilted) == pytest.approx(1.0)


def test_the_profile_saturates_at_both_ends_not_just_one():
    """The margin folds at ONE end; a total clamps at both.

    key_index must map every total below KEY_LOW to entry 0 and every total
    above KEY_HIGH to the last entry. A one-sided implementation copied from
    `distribution._distance_index` would leave low totals unclamped and index
    negatively, which in Python silently reads from the END of the profile —
    the tilt for a 3-point game would be the tilt for a 73-point one.
    """
    assert td.key_index(0) == 0
    assert td.key_index(td.KEY_LOW) == 0
    assert td.key_index(td.KEY_LOW - 5) == 0
    assert td.key_index(td.KEY_HIGH) == td.KEY_SPAN - 1
    assert td.key_index(td.KEY_HIGH + 40) == td.KEY_SPAN - 1
    assert td.key_index(44) == 44 - td.KEY_LOW


def test_the_multiplier_reads_the_same_index_the_fitter_would():
    """One implementation of the index, read by both paths.

    distribution.py records what it cost when they diverged: one entry was
    fitted as "28 or more" and priced as "exactly 28", worth 3.4% of the mass
    and found only by mutation.
    """
    kappa = [1.0] * td.KEY_SPAN
    kappa[td.key_index(td.KEY_HIGH)] = 5.0
    shape = td.TotalShape(sigma=14.0, kappa=tuple(kappa))
    assert shape.multiplier(td.KEY_HIGH) == pytest.approx(5.0)
    assert shape.multiplier(td.KEY_HIGH + 25) == pytest.approx(5.0)
    assert shape.multiplier(44) == pytest.approx(1.0)


def test_shape_rejects_a_profile_of_the_wrong_length():
    """A short profile leaves the tilt at 1.0 where most of the mass is."""
    with pytest.raises(ValueError, match="needs"):
        td.TotalShape(sigma=14.0, kappa=(1.0,) * (td.KEY_SPAN - 1))


def test_shape_rejects_a_non_positive_sigma():
    """At zero the base is a point mass; negative, the masses go negative."""
    with pytest.raises(ValueError, match="must be positive"):
        td.TotalShape(sigma=0.0, kappa=(1.0,) * td.KEY_SPAN)
    with pytest.raises(ValueError, match="must be positive"):
        td.TotalShape(sigma=-14.0, kappa=(1.0,) * td.KEY_SPAN)


def test_shape_rejects_a_negative_multiplier():
    """A negative entry makes one probability negative and still sums to 1."""
    kappa = [1.0] * td.KEY_SPAN
    kappa[td.key_index(44)] = -1.0
    with pytest.raises(ValueError, match="negative multiplier"):
        td.TotalShape(sigma=14.0, kappa=tuple(kappa))


def test_shape_rejects_an_all_zero_profile():
    """The tilt would annihilate the body and leave 2% of games as the PMF."""
    with pytest.raises(ValueError, match="annihilates"):
        td.TotalShape(sigma=14.0, kappa=(0.0,) * td.KEY_SPAN)


def test_pmf_rejects_a_mean_outside_the_support():
    """A truncated tail normalises tidily and reads like a distribution."""
    with pytest.raises(ValueError, match="outside the"):
        td.total_pmf(-1.0, _flat())
    with pytest.raises(ValueError, match="outside the"):
        td.total_pmf(td.TOTAL_SUPPORT + 1.0, _flat())


def test_pmf_rejects_a_non_finite_mean():
    """A PMF of NaNs scores to NaN, which passes a gate by enumeration order."""
    with pytest.raises(ValueError, match="mean is"):
        td.total_pmf(float("nan"), _flat())


def test_expected_total_is_not_the_mean_it_was_given_under_a_tilt():
    """A tilt on an asymmetric base MOVES the expectation, and it must be measurable.

    Dictated: put a 3x multiplier on totals at and above KEY_HIGH, which sits
    well above a mean of 45, and E[T] must rise above 45. A flat shape must
    leave it at 45 to within the truncation error. Asserting both is what
    distinguishes "the tilt moves it" from "the function returns its argument".
    """
    support, flat_probs = td.total_pmf(45.0, _flat())
    # NOT exactly 45: truncation at zero discards mass below the support and
    # renormalisation redistributes it upward. Measured 2026-09-09: +0.0284.
    flat_expectation = td.expected_total(support, flat_probs)
    assert flat_expectation == pytest.approx(45.0284, abs=1e-3)
    assert flat_expectation > 45.0

    kappa = [1.0] * td.KEY_SPAN
    kappa[td.key_index(td.KEY_HIGH)] = 3.0
    heavy = td.TotalShape(sigma=14.0, kappa=tuple(kappa))
    _, tilted = td.total_pmf(45.0, heavy)
    assert td.expected_total(support, tilted) > 45.0


def test_expected_total_computes_a_dictated_expectation():
    """TWO hand-computed answers, because one lets a constant pass.

    A mutation on 2026-09-09 replaced the whole body with a hardcoded 45.0284
    and the suite stayed green: the flat case asserted approx(45.0284) and the
    tilted case only asserted `> 45.0`, and a constant satisfies both. That is
    the decorative-guard failure this repo keeps re-learning, caught here by
    the sweep rather than in review.

    Hand-derived: 0*0.5 + 10*0.5 = 5.0, and 0*0.25 + 10*0.75 = 7.5. Two
    different answers over the same support, so no constant passes both, and
    a body that averaged the SUPPORT while ignoring the probabilities would
    return 5.0 for each.
    """
    assert td.expected_total([0, 10], [0.5, 0.5]) == pytest.approx(5.0)
    assert td.expected_total([0, 10], [0.25, 0.75]) == pytest.approx(7.5)
    assert td.expected_total([3, 7, 11], [0.2, 0.3, 0.5]) == pytest.approx(8.2)


def test_expected_total_rejects_mismatched_lengths():
    """Zipping would truncate and average over part of the distribution."""
    with pytest.raises(ValueError, match="support points against"):
        td.expected_total([0, 1, 2], [0.5, 0.5])


def test_flat_shape_is_no_tilt_at_all():
    """Every multiplier equal means renormalisation absorbs the scale."""
    shape = td.flat_shape(13.7)
    assert shape.sigma == pytest.approx(13.7)
    assert set(shape.kappa) == {1.0}
    assert len(shape.kappa) == td.KEY_SPAN
