"""The margin PMF, and the structural separation of location from shape."""
import math

import pytest

from analysis.nfl import distribution


def _kappa(boosts: dict[int, float]) -> tuple[float, ...]:
    """A key profile that is 1.0 except where ``boosts`` says otherwise."""
    profile = [1.0] * (distribution.KEY_MAX + 1)
    for distance, value in boosts.items():
        profile[distance] = value
    return tuple(profile)


# Roughly what a fit is expected to produce: a strong 3, a real 7, a suppressed
# tie. Used where a test needs a plausible shape rather than an extreme one.
REALISTIC = _kappa({0: 0.05, 3: 1.9, 4: 1.1, 6: 1.15, 7: 1.5, 10: 1.15, 14: 1.1})

# Far stronger than any fit will produce. Used where a bound is being measured,
# so the bound is an upper one.
EXTREME = _kappa({0: 0.01, 3: 4.0, 7: 3.0})


def _at(support, probs, margin: int) -> float:
    return probs[support.index(margin)]


# --- normal_cdf, anchored OUTSIDE this module ------------------------------

@pytest.mark.parametrize("z,expected", [
    (0.0, 0.5),
    (1.0, 0.8413447460685429),
    (-1.0, 0.15865525393145707),
    (1.959963984540054, 0.975),
    (2.0, 0.9772498680518208),
    (-3.0, 0.0013498980316300933),
])
def test_normal_cdf_matches_published_values(z, expected):
    """SELF-REFERENCE IS THE FAILURE THIS AVOIDS.

    Every other test in this file compares `base_probabilities` against
    `normal_cdf`, so a wrong `normal_cdf` propagates consistently and none of
    them can see it. Measured by mutation 2026-08-24: dropping the sqrt(2) —
    which rescales every distribution by a factor of 1.41 — left the full suite
    green. MASTER_NOTES already records this class under P2a: "two leaks that a
    self-referential check could not see."

    The values below are the standard normal CDF, from outside this repo.
    """
    assert distribution.normal_cdf(z) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize("sigma", [8.0, 13.2])
def test_the_pmf_actually_has_the_sigma_it_was_given(sigma):
    """A second anchor outside the module: Sheppard's correction.

    A Normal binned onto unit-width integers has variance ``sigma**2 + 1/12``,
    which is arithmetic about binning and owes nothing to `normal_cdf`. Only
    sigmas well inside the support are checked — at sigma 20 the truncation at
    +/-80 clips real mass and the identity stops holding (measured: 19.9923
    against 20.0021), which is a property of the support, not a defect.
    """
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(sigma))
    mean = distribution.expected_margin(support, probs)
    variance = math.fsum((m - mean) ** 2 * p for m, p in zip(support, probs))
    assert math.sqrt(variance) == pytest.approx(
        math.sqrt(sigma ** 2 + 1.0 / 12.0), abs=1e-6)


# --- the base -----------------------------------------------------------------

def test_the_base_is_the_INTERVAL_mass_not_the_density_at_a_point():
    """Pins WHICH discretisation is used, because the two are close.

    At sigma 13.2 the density approximation differs from the interval mass by
    about 2e-4 relative — invisible in any output, and wrong. The second
    assertion is what stops the exact form being "simplified" into the
    approximate one without a failure.
    """
    sigma = 13.2
    interval = distribution.base_probabilities(0.0, sigma, [0])[0]
    expected = (distribution.normal_cdf(0.5 / sigma)
                - distribution.normal_cdf(-0.5 / sigma))
    assert interval == pytest.approx(expected, abs=1e-15)

    density = math.exp(0.0) / (sigma * math.sqrt(2.0 * math.pi))
    assert abs(interval - density) > 1e-9, (
        "the interval mass and the point density now agree to 1e-9, so this "
        "test no longer distinguishes them; re-derive it rather than trusting it"
    )


def test_the_base_is_not_renormalised():
    """Normalising twice would hide a mean that put no mass on the support."""
    total = math.fsum(distribution.base_probabilities(200.0, 13.2, list(range(-80, 81))))
    assert total < 1e-9


# --- the PMF ------------------------------------------------------------------

def test_a_flat_kappa_is_exactly_the_discretised_normal():
    """The tilt must be an ADDITION to a clean base, so switching it off returns."""
    support, probs = distribution.margin_pmf(1.8736, distribution.flat_shape(13.2))
    base = distribution.base_probabilities(1.8736, 13.2, support)
    total = math.fsum(base)
    for got, raw in zip(probs, base):
        assert got == pytest.approx(raw / total, abs=1e-15)


def test_the_pmf_sums_to_one():
    for mean in (-24.0, 0.0, 1.8736, 9.5):
        _, probs = distribution.margin_pmf(mean, distribution.MarginShape(13.2, REALISTIC))
        assert math.fsum(probs) == pytest.approx(1.0, abs=1e-12)


def test_a_key_tilt_lands_on_the_ABSOLUTE_MARGIN_not_the_residual():
    """THE TEST THE WHOLE PHASE TURNS ON. Dictated, and checked at two means.

    kappa is 5.0 at |m| = 3 and 1.0 everywhere else. Divide the tilted PMF by
    the untilted one and the ratio must be 5x at BOTH +3 and -3, at every mean.
    If the tilt were applied to the RESIDUAL, the mean=10 case would light up
    +13 and +7 instead, which is what misprices every buy-point and destroys
    teaser maths.
    """
    shape = distribution.MarginShape(13.2, _kappa({3: 5.0}))
    flat = distribution.flat_shape(13.2)
    for mean in (0.0, 10.0, -6.5):
        support, tilted = distribution.margin_pmf(mean, shape)
        _, plain = distribution.margin_pmf(mean, flat)
        ratio = {m: t / p for m, t, p in zip(support, tilted, plain) if p > 1e-300}
        scale = ratio[0]
        assert ratio[3] / scale == pytest.approx(5.0, abs=1e-12), f"mean={mean}"
        assert ratio[-3] / scale == pytest.approx(5.0, abs=1e-12), f"mean={mean}"
        for margin in (7, 13, 10, -7, -13):
            assert ratio[margin] / scale == pytest.approx(1.0, abs=1e-12), (
                f"mean={mean}: |{margin}| was tilted, so the multiplier is "
                "reading the residual rather than the absolute margin"
            )


def test_the_multiplier_SATURATES_at_key_max_rather_than_falling_back_to_one():
    """kappa's last entry governs "KEY_MAX or more", because that is what the
    fitter estimates: it folds every |margin| >= KEY_MAX into that bin.

    This test asserted the opposite until 2026-08-24. A fallback of 1.0 here
    priced a model nobody fitted — kappa[28] was FITTED as "28 or more" and
    PRICED as "exactly 28", which at sigma 13.2 is 3.4% of the mass.
    """
    shape = distribution.MarginShape(13.2, _kappa({distribution.KEY_MAX: 3.0}))
    for margin in (distribution.KEY_MAX, -distribution.KEY_MAX,
                   distribution.KEY_MAX + 1, -(distribution.KEY_MAX + 1),
                   distribution.SUPPORT, -distribution.SUPPORT):
        assert shape.multiplier(margin) == 3.0, margin


def test_the_last_kappa_entry_tilts_the_WHOLE_tail_by_the_same_factor():
    """The pricing consequence of saturation, checked on the PMF itself."""
    shape = distribution.MarginShape(13.2, _kappa({distribution.KEY_MAX: 5.0}))
    support, tilted = distribution.margin_pmf(1.9, shape)
    _, plain = distribution.margin_pmf(1.9, distribution.flat_shape(13.2))
    ratio = {m: t / p for m, t, p in zip(support, tilted, plain) if p > 1e-300}
    scale = ratio[0]
    for margin in (28, 35, 50, -28, -44):
        assert ratio[margin] / scale == pytest.approx(5.0, abs=1e-9), margin


def test_the_pmf_is_INVARIANT_to_the_overall_scale_of_kappa():
    """Only ratios carry meaning — and that is true only BECAUSE the multiplier
    saturates. While it fell back to 1.0 beyond KEY_MAX, scaling kappa by 7.3
    moved probabilities by up to 3.0e-03, because it changed the balance
    between a tilted body and an untilted tail. Now: 6.9e-18.
    """
    profile = _kappa({0: 0.05, 3: 1.9, 7: 1.5})
    for factor in (0.02, 7.3, 1000.0):
        for mean in (0.0, 1.8736, -9.5):
            _, one = distribution.margin_pmf(
                mean, distribution.MarginShape(13.2, profile))
            _, scaled = distribution.margin_pmf(
                mean, distribution.MarginShape(
                    13.2, tuple(k * factor for k in profile)))
            assert max(abs(a - b) for a, b in zip(one, scaled)) < 1e-15


# --- the leak: the shape carries no direction ---------------------------------

def test_reflecting_the_mean_reflects_the_WHOLE_distribution():
    """THE LEAK INVARIANT, and it holds EXACTLY rather than approximately.

    A shape with directional content could not satisfy this: mirroring the
    mean would produce something other than the mirrored PMF. Measured
    2026-08-24 across three profiles, three sigmas and six means, the worst
    elementwise deviation from an exact mirror is 4.7e-16 — floating point and
    nothing else.

    This is what "a spread reaching MarginShape has nowhere to put a location"
    means as an assertion. A kappa accidentally indexed by SIGNED margin fails
    it immediately.
    """
    for profile in (REALISTIC, EXTREME, _kappa({3: 6.0})):
        for sigma in (8.0, 13.2, 20.0):
            shape = distribution.MarginShape(sigma, profile)
            for mean in (0.5, 3.5, 7.0, 9.5, 24.0, 1.8736):
                _, positive = distribution.margin_pmf(mean, shape)
                _, negative = distribution.margin_pmf(-mean, shape)
                for forward, backward in zip(positive, reversed(negative)):
                    assert forward == pytest.approx(backward, abs=1e-14)


def test_the_expected_margin_is_strictly_increasing_in_the_mean():
    """A shape may DAMPEN the response to the mean; it may not reverse or flatten it.

    Measured 2026-08-24 over means from -30 to +30 in steps of 0.25, on three
    profiles and three sigmas: zero violations, and the smallest step is
    +0.1819 against the +0.25 a pure location shift would give. So the most
    extreme tilt tested damps the response by 27% and no more.

    This replaces a stronger claim the plan made and measurement refuted. The
    plan asserted E[M](mu + d) - E[M](mu) == d exactly; it is not, and on the
    extreme profile it is off by up to 2.8 points, because how hard the tilt
    pulls depends on where the base sits relative to the key numbers. The true
    invariant is the one below.
    """
    for profile in (REALISTIC, EXTREME, _kappa({3: 6.0})):
        for sigma in (8.0, 13.2, 20.0):
            shape = distribution.MarginShape(sigma, profile)
            previous = None
            smallest = math.inf
            mean = -30.0
            while mean <= 30.0001:
                current = distribution.expected_margin(
                    *distribution.margin_pmf(mean, shape))
                if previous is not None:
                    assert current > previous, (
                        f"E[M] did not increase at mean={mean} "
                        f"(sigma={sigma}); the shape is controlling the location"
                    )
                    smallest = min(smallest, current - previous)
                previous, mean = current, mean + 0.25
            assert smallest > 0.15, (
                f"the response to the mean fell to {smallest:.4f} per 0.25 "
                f"(sigma={sigma}); measured worst case 2026-08-24 was 0.1819"
            )


def test_the_tilt_moves_the_location_by_a_bounded_and_MEASURED_amount():
    """The drift is real, it is a shrinkage toward the key numbers, and it is small.

    Stated rather than papered over. On a realistic profile across the range a
    price is ever made in — sigma 11 to 16, |mean| up to 20 — the worst
    |E[M] - mean| measured 2026-08-24 is 0.5498, at sigma 16.0 and mean +18.5.
    At the sigma this model actually ships near, 13.2, it is 0.4995.

    The bound below is the MEASUREMENT, not a round number the sweep was
    trimmed to reach. A first draft of this test asserted "under half a point"
    from a sweep over different sigmas, and the honest fix was to move the
    bound rather than the sweep.

    The LOWER bound matters as much as the upper one: if the drift ever
    collapses to zero the tilt has silently stopped being applied, and the PMF
    is a Normal wearing a key profile's name.
    """
    worst = 0.0
    for sigma in (11.0, 13.2, 16.0):
        shape = distribution.MarginShape(sigma, REALISTIC)
        for half_step in range(-40, 41):
            mean = half_step * 0.5
            drift = distribution.expected_margin(
                *distribution.margin_pmf(mean, shape)) - mean
            worst = max(worst, abs(drift))
    assert worst < 0.56, f"drift grew to {worst:.4f}, above the 0.5498 measured"
    assert worst > 0.01, (
        f"the largest drift over the whole sweep is {worst:.6f} — the tilt is "
        "not being applied at all"
    )


def test_the_pmf_is_LOPSIDED_when_the_mean_is():
    """A symmetric fixture would let a home/away inversion through every test above.

    P2d's fixtures were all balanced round robins and three terms hid behind
    that for two rounds. Here the equivalent trap is a mean of zero.
    """
    support, probs = distribution.margin_pmf(
        9.5, distribution.MarginShape(13.2, REALISTIC))
    for margin in range(1, 60):
        assert _at(support, probs, margin) > _at(support, probs, -margin), margin
    assert math.fsum(p for m, p in zip(support, probs) if m > 0) > 0.70


# --- expected_margin and cdf_bracket ------------------------------------------

def test_expected_margin_on_a_dictated_pmf():
    assert distribution.expected_margin([-2, 0, 5], [0.25, 0.25, 0.5]) == pytest.approx(2.0)


def test_cdf_bracket_returns_the_mass_below_and_at_the_observation():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    below, at = distribution.cdf_bracket(support, probs, 3)
    assert at - below == pytest.approx(_at(support, probs, 3), abs=1e-15)
    assert below == pytest.approx(
        math.fsum(p for m, p in zip(support, probs) if m < 3), abs=1e-12)


def test_cdf_bracket_at_the_extremes_of_the_support():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    below, _ = distribution.cdf_bracket(support, probs, -distribution.SUPPORT)
    assert below == 0.0
    _, at = distribution.cdf_bracket(support, probs, distribution.SUPPORT)
    assert at == pytest.approx(1.0, abs=1e-12)


def test_cdf_bracket_outside_the_support_raises_pointing_at_the_SUPPORT():
    """Returning (F, F) would make scoring.pit_histogram raise one step later
    with a message about the forecast, which is the wrong diagnosis."""
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    with pytest.raises(ValueError, match="outside the support"):
        distribution.cdf_bracket(support, probs, distribution.SUPPORT + 1)


# --- guards -------------------------------------------------------------------

def test_a_non_positive_sigma_raises():
    with pytest.raises(ValueError, match="must be positive"):
        distribution.MarginShape(0.0, _kappa({}))
    with pytest.raises(ValueError, match="must be positive"):
        distribution.MarginShape(-13.2, _kappa({}))


def test_a_non_finite_sigma_raises():
    with pytest.raises(ValueError, match="must be finite"):
        distribution.MarginShape(float("nan"), _kappa({}))


def test_a_kappa_of_the_wrong_length_raises():
    """A short profile silently leaves the tilt at 1.0 where the mass is."""
    with pytest.raises(ValueError, match="entries"):
        distribution.MarginShape(13.2, (1.0,) * 10)


def test_a_non_finite_kappa_entry_raises():
    with pytest.raises(ValueError, match="not finite"):
        distribution.MarginShape(13.2, _kappa({3: float("inf")}))


def test_a_negative_kappa_entry_raises():
    """Negative mass still renormalises to a PMF that sums to 1 and scores."""
    with pytest.raises(ValueError, match=r"kappa\[3\]"):
        distribution.MarginShape(13.2, _kappa({3: -1.0}))


def test_an_all_zero_kappa_raises():
    with pytest.raises(ValueError, match="annihilates"):
        distribution.MarginShape(13.2, (0.0,) * (distribution.KEY_MAX + 1))


def test_a_non_finite_mean_raises_WITH_THE_RIGHT_DIAGNOSIS():
    """The guard is load-bearing for the MESSAGE, and the message was the bug.

    A NaN mean makes every base probability NaN, so `not total > 0.0` is True
    and the zero-mass guard below raises anyway — the run stops either way.
    What differs is the diagnosis: "no mass on the support" points at the
    support when the fault is the mean.

    Measured by mutation 2026-08-24: deleting this guard left the full suite
    GREEN, because the first draft of this test matched on "mean is" and the
    zero-mass message happened to contain the words "the mean is the likely
    cause". The test passed against the wrong error. Both were fixed — the
    message no longer carries that phrase, and the match below is anchored on
    text only this guard produces.
    """
    with pytest.raises(ValueError, match="compares False against every threshold"):
        distribution.margin_pmf(float("nan"), distribution.flat_shape(13.2))
    with pytest.raises(ValueError, match="compares False against every threshold"):
        distribution.margin_pmf(float("inf"), distribution.flat_shape(13.2))


def test_a_support_narrower_than_the_key_profile_raises():
    with pytest.raises(ValueError, match="narrower than KEY_MAX"):
        distribution.margin_pmf(0.0, distribution.flat_shape(13.2), support=10)


def test_a_mean_far_outside_the_support_raises_rather_than_dividing_by_zero():
    with pytest.raises(ValueError, match="no mass"):
        distribution.margin_pmf(5000.0, distribution.flat_shape(1.0))
