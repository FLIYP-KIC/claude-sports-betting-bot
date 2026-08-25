"""Every market as an integration of one distribution, and the sign convention."""
import math

import pytest

from analysis.nfl import distribution, markets


def _kappa(boosts: dict[int, float]) -> tuple[float, ...]:
    profile = [1.0] * (distribution.KEY_MAX + 1)
    for distance, value in boosts.items():
        profile[distance] = value
    return tuple(profile)


def _point_mass(margin: int) -> tuple[list[int], list[float]]:
    """All mass on one integer margin. Nothing here is left to happen."""
    support = list(range(-distribution.SUPPORT, distribution.SUPPORT + 1))
    return support, [1.0 if m == margin else 0.0 for m in support]


REALISTIC = _kappa({0: 0.05, 3: 1.9, 4: 1.1, 6: 1.15, 7: 1.5, 10: 1.15, 14: 1.1})


# --- the sign convention, dictated so it cannot be read two ways ---------------

def test_a_home_favourite_covers_only_when_the_margin_beats_the_line():
    """All mass at a 4-point home win. Every answer below is 0, 1 or exact."""
    support, probs = _point_mass(4)
    assert markets.spread_price(support, probs, 3.5).cover == pytest.approx(1.0)
    assert markets.spread_price(support, probs, 4.5).cover == pytest.approx(0.0)
    at_the_number = markets.spread_price(support, probs, 4.0)
    assert at_the_number.push == pytest.approx(1.0)
    assert at_the_number.cover == pytest.approx(0.0)
    assert at_the_number.fail == pytest.approx(0.0)


def test_a_home_DOG_covers_on_the_same_rule_with_no_branch():
    """LOPSIDED THE OTHER WAY, which is the half a favourite-only test misses.

    All mass at a 4-point home LOSS. Getting 4.5 points the home bet covers;
    getting 3.5 it does not. If the convention were reversed anywhere, this is
    the test that fails while the favourite test above still passes.
    """
    support, probs = _point_mass(-4)
    assert markets.spread_price(support, probs, -4.5).cover == pytest.approx(1.0)
    assert markets.spread_price(support, probs, -3.5).cover == pytest.approx(0.0)
    assert markets.spread_price(support, probs, -4.0).push == pytest.approx(1.0)


# --- consistency BY CONSTRUCTION, asserted anyway ------------------------------

def test_the_moneyline_is_exactly_the_spread_price_at_zero():
    """Spec invariant 2. Not approximately, and not by a reconciliation step."""
    support, probs = distribution.margin_pmf(
        1.8736, distribution.MarginShape(13.2, REALISTIC))
    home, away, tie = markets.moneyline(support, probs)
    at_zero = markets.spread_price(support, probs, 0.0)
    assert home == at_zero.cover
    assert away == at_zero.fail
    assert tie == at_zero.push


def test_the_three_outcomes_are_exhaustive_at_every_line():
    support, probs = distribution.margin_pmf(
        -6.5, distribution.MarginShape(13.2, REALISTIC))
    for half_step in range(-40, 41):
        price = markets.spread_price(support, probs, half_step * 0.5)
        assert price.cover + price.push + price.fail == pytest.approx(1.0, abs=1e-12)


def test_a_half_point_line_can_never_push():
    support, probs = distribution.margin_pmf(
        2.5, distribution.MarginShape(13.2, REALISTIC))
    for half_step in range(-31, 32, 2):
        assert markets.spread_price(support, probs, half_step * 0.5).push == 0.0


def test_an_integer_line_pushes_with_exactly_the_atom_probability():
    support, probs = distribution.margin_pmf(
        2.5, distribution.MarginShape(13.2, REALISTIC))
    for line in (-7, -3, 0, 3, 7, 10):
        assert markets.spread_price(support, probs, float(line)).push == pytest.approx(
            probs[support.index(line)], abs=1e-15)


def test_the_cover_probability_never_rises_as_the_line_rises():
    """Monotonicity across the WHOLE support, in half-point steps.

    A distribution is monotone in its own cut point by definition, so this
    fails only if the cut is being taken wrongly somewhere — which is exactly
    what a bad comparison operator or an off-by-one in the support would do,
    silently, at one line out of hundreds.
    """
    support, probs = distribution.margin_pmf(
        1.8736, distribution.MarginShape(13.2, REALISTIC))
    previous = 1.0
    for half_step in range(-2 * distribution.SUPPORT, 2 * distribution.SUPPORT + 1):
        cover = markets.spread_price(support, probs, half_step * 0.5).cover
        assert cover <= previous + 1e-15, f"cover rose at line {half_step * 0.5}"
        previous = cover


def test_a_favoured_home_team_prices_above_the_away_side():
    support, probs = distribution.margin_pmf(
        9.5, distribution.MarginShape(13.2, REALISTIC))
    home, away, _ = markets.moneyline(support, probs)
    assert home > 0.70
    assert home > away


def test_the_tie_is_reported_rather_than_split_into_the_two_sides():
    """0.2% of NFL games. Folding it is a silent 0.2% error on every price."""
    support, probs = distribution.margin_pmf(
        0.0, distribution.MarginShape(13.2, REALISTIC))
    home, away, tie = markets.moneyline(support, probs)
    assert tie > 0.0
    assert home + away + tie == pytest.approx(1.0, abs=1e-12)
    assert home + away < 1.0


# --- teasers: where the key numbers pay ---------------------------------------

def test_a_one_point_tease_gains_exactly_the_atom_it_crosses():
    """Derivable in closed form: the gain is ``P(line - points < M <= line)``.

    At a half-point line moved one point, that interval contains exactly one
    integer, so the gain IS that atom's probability. Nothing approximate.
    """
    support, probs = distribution.margin_pmf(
        1.8736, distribution.MarginShape(13.2, REALISTIC))
    for line, crossed in ((3.5, 3), (9.5, 9), (-2.5, -3), (7.5, 7)):
        assert markets.teaser_gain(support, probs, line, 1.0) == pytest.approx(
            probs[support.index(crossed)], abs=1e-15)


def test_teasing_through_THREE_buys_more_than_teasing_through_NINE():
    """DICTATED: kappa is spiked at |3| alone, so the direction is derivable.

    This is the property a Normal cannot have, and the reason spec 4.3 forbids
    one. Under a Normal centred near +1.9 the atom at 3 and the atom at 9 are
    both just points on a smooth curve, and 3 wins only because it is nearer
    the mean. The assertion below is stronger than that: the RATIO must exceed
    what the untilted base gives, so the tilt is doing the work.
    """
    shape = distribution.MarginShape(13.2, _kappa({3: 3.0}))
    support, probs = distribution.margin_pmf(1.8736, shape)
    through_three = markets.teaser_gain(support, probs, 3.5, 1.0)
    through_nine = markets.teaser_gain(support, probs, 9.5, 1.0)
    assert through_three > through_nine

    flat_support, flat_probs = distribution.margin_pmf(
        1.8736, distribution.flat_shape(13.2))
    flat_ratio = (markets.teaser_gain(flat_support, flat_probs, 3.5, 1.0)
                  / markets.teaser_gain(flat_support, flat_probs, 9.5, 1.0))
    assert through_three / through_nine > flat_ratio * 2.5


def test_a_six_point_tease_gains_more_than_a_one_point_tease():
    support, probs = distribution.margin_pmf(
        1.8736, distribution.MarginShape(13.2, REALISTIC))
    assert (markets.teaser_gain(support, probs, 2.5, 6.0)
            > markets.teaser_gain(support, probs, 2.5, 1.0))


# --- guards -------------------------------------------------------------------

def test_a_line_outside_the_support_raises_rather_than_pricing_zero():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    with pytest.raises(ValueError, match="outside the support"):
        markets.spread_price(support, probs, distribution.SUPPORT + 1.0)


def test_a_non_finite_line_raises():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    with pytest.raises(ValueError, match="line is"):
        markets.spread_price(support, probs, float("nan"))


def test_a_tease_that_would_run_off_the_support_raises():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    with pytest.raises(ValueError, match="outside the support"):
        markets.teaser_gain(support, probs, -distribution.SUPPORT + 1.0, 5.0)


def test_a_zero_or_negative_tease_raises():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    for points in (0.0, -3.0):
        with pytest.raises(ValueError, match="toward the home bet"):
            markets.teaser_gain(support, probs, 0.0, points)


def test_a_non_finite_tease_raises():
    support, probs = distribution.margin_pmf(0.0, distribution.flat_shape(13.2))
    with pytest.raises(ValueError, match="points is"):
        markets.teaser_gain(support, probs, 0.0, float("inf"))


def test_an_unnormalised_distribution_raises_before_it_is_priced():
    """markets shares scoring's validator so the two cannot drift apart.

    THE MATCH IS ANCHORED ON THE VALIDATOR'S OWN WORDS, not on "not 1.0",
    which SpreadPrice's exhaustiveness check also says. Measured by mutation
    2026-08-24: with the validator removed the unnormalised case still raised —
    from the dataclass, one step later — and a looser regex passed against
    that. The same false positive had already happened once this phase, in
    test_nfl_distribution.py.
    """
    with pytest.raises(ValueError, match="unnormalised distribution scores"):
        markets.spread_price([0, 1], [0.3, 0.3], 0.0)


def test_a_distribution_with_NEGATIVE_MASS_that_still_sums_to_one_raises():
    """The case SpreadPrice's own check is structurally unable to catch.

    probs [0.5, -0.2, 0.7] sums to exactly 1.0, so cover + push + fail sums to
    exactly 1.0 too and the dataclass is satisfied. The price would then be
    built on negative probability mass and would look like any other price.
    This is what makes the validator load-bearing rather than merely
    better-worded.
    """
    with pytest.raises(ValueError, match="negative value"):
        markets.spread_price([0, 1, 2], [0.5, -0.2, 0.7], 0.5)


def test_a_repeated_support_point_raises_although_the_mass_still_sums_to_one():
    """Same shape of hole: the totals reconcile, the distribution is nonsense."""
    with pytest.raises(ValueError, match="strictly increasing"):
        markets.spread_price([0, 0, 1], [0.5, 0.3, 0.2], 0.5)


def test_a_spread_price_whose_parts_do_not_sum_to_one_raises():
    """Guards the dataclass itself, not just the function that builds it."""
    with pytest.raises(ValueError, match="not 1.0"):
        markets.SpreadPrice(cover=0.5, push=0.1, fail=0.1)


def test_the_atoms_of_a_priced_distribution_still_sum_to_one():
    """A sanity check on the fixture helper, so a broken point mass cannot
    make every dictated test above pass vacuously."""
    support, probs = _point_mass(4)
    assert math.fsum(probs) == pytest.approx(1.0, abs=1e-15)
    assert len(support) == 2 * distribution.SUPPORT + 1
