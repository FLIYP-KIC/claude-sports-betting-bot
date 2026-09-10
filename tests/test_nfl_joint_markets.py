"""P3b-2 Task 3: team totals, the game total, and the moneyline off the joint.

`joint_markets.py` is three thin wrappers over the shipped, already-tested
`markets.spread_price` / `markets.moneyline` — there is no second cut
implementation, per spec invariant 2 and `markets.teaser_gain`'s own
docstring recording what a second one cost when P3 tried it.

THE THREE ASSERTIONS THE PLAN NAMED ARE TAUTOLOGIES AND ARE NOT WRITTEN HERE.
`E[home] + E[away] == E[T]` and its margin equivalent hold by linearity of
expectation for ANY joint, correct or not — `total_marginal` groups cells on
`home + away` and `margin_marginal` on `home - away`, so summing either
recovers the corresponding sum of the cells regardless of whether the cells
are right. Comparing `total_price`/`team_total_price`/the joint's moneyline
against a quantity built purely from the joint's own cells is the same
mistake with new names. What is written instead compares each wrapper
against something EXTERNAL: the shipped `spread_price`/`moneyline` called
directly on the SAME marginal the wrapper is supposed to select, or (for the
moneyline) against `margin_pmf` — the independent object the joint was built
from, not `margin_marginal(scores)`, which is derived from the same cells
and would be circular.

FIXTURE TRAPS, all broken at once by `_LOPSIDED_*` below:
  1. LOPSIDED MEAN. A margin mean of zero makes the home and away marginals
     IDENTICAL, so a `side` argument silently swapped inside
     `team_total_price` cannot be caught — see
     `test_team_total_price_side_swap_is_invisible_on_the_probe_fixture`,
     which measures exactly that non-detection on a mean-zero fixture, and
     `test_team_total_price_catches_a_home_away_swap_on_the_lopsided_fixture`,
     which measures the same swap being caught on this one.
  2. THE FLOOR ACTUALLY BITES. `_LOPSIDED_*` reuses P3b-2 Task 2's own FLOOR
     fixture values (margin_mean=24.0 against total_mean=10.0), already
     measured there to truncate more than half of margin=24's own row.
  3. AN ODD MARGIN HOLDS REAL MASS. Task 2 measured margin=23 carrying
     p=0.0440 under this same fixture.

`_TILTED_*` below is the SEPARATE fixture required by the review of
2026-09-09: every fixture in `test_nfl_score_lattice.py` before Task 2's own
correction used `total_distribution.flat_shape`, silently discarding the
entire key-number tilt, and the 1,550-test suite it built on stayed green.
`_TILTED_*` uses a non-flat `TotalShape` AND `shape_fit.shipped_shape()` for
the margin, so this file does not reopen that hole for the joint-markets
layer.
"""
from __future__ import annotations

import math

import pytest

from analysis.nfl import distribution, joint, joint_markets, markets, shape_fit, total_distribution

# ---------------------------------------------------------------------------
# Fixtures.
# ---------------------------------------------------------------------------

# Task 2's own FLOOR fixture (joint.py / tests/test_nfl_score_lattice.py),
# reproduced here rather than imported across test files: a lopsided margin
# mean, a floor that truncates hard, and an odd margin (23) with real mass.
_LOPSIDED_MARGIN_MEAN = 24.0
_LOPSIDED_MARGIN_SHAPE = distribution.flat_shape(9.0)
_LOPSIDED_TOTAL_MEAN = 10.0
_LOPSIDED_TOTAL_SHAPE = total_distribution.flat_shape(14.0)

# The trap itself, isolated: a pick'em margin, so home and away marginals are
# identical and a side swap inside `team_total_price` is invisible.
_PROBE_MARGIN_MEAN = 0.0
_PROBE_MARGIN_SHAPE = shape_fit.shipped_shape().shape_for(0.0)
_PROBE_TOTAL_MEAN = 45.1102
_PROBE_TOTAL_SHAPE = total_distribution.flat_shape(13.7128)

# A non-flat TotalShape AND the banded shape_fit.shipped_shape() for the
# margin — closing the coverage hole the 2026-09-09 review found. The kappa
# profile is a synthetic stand-in built to the shape `total_distribution.py`
# itself measures (44 carries 1.41x, the top eight run 1.16x-1.49x); no
# fitted profile ships yet.
_TILTED_MARGIN_MEAN = 17.0
_TILTED_MARGIN_SHAPE = shape_fit.shipped_shape().shape_for(17.0)
_TILTED_TOTAL_MEAN = 45.0
_TILTED_TOTAL_KAPPA = tuple(
    {44: 1.41, 37: 1.16, 41: 1.24, 47: 1.32, 51: 1.49}.get(total, 1.0)
    for total in range(total_distribution.KEY_LOW, total_distribution.KEY_HIGH + 1)
)
_TILTED_TOTAL_SHAPE = total_distribution.TotalShape(
    sigma=13.7128, kappa=_TILTED_TOTAL_KAPPA
)


def _lopsided_scores() -> joint.ScoreJoint:
    return joint.score_joint(
        _LOPSIDED_MARGIN_MEAN, _LOPSIDED_MARGIN_SHAPE,
        _LOPSIDED_TOTAL_MEAN, _LOPSIDED_TOTAL_SHAPE,
    )


def _probe_scores() -> joint.ScoreJoint:
    return joint.score_joint(
        _PROBE_MARGIN_MEAN, _PROBE_MARGIN_SHAPE,
        _PROBE_TOTAL_MEAN, _PROBE_TOTAL_SHAPE,
    )


def _tilted_scores() -> joint.ScoreJoint:
    return joint.score_joint(
        _TILTED_MARGIN_MEAN, _TILTED_MARGIN_SHAPE,
        _TILTED_TOTAL_MEAN, _TILTED_TOTAL_SHAPE,
    )


# A HAND-BUILT JOINT, for the boundary/push assertions. Constructed directly
# as a `ScoreJoint` rather than through `score_joint`, so every cell — and
# therefore every team total, game total, cover, push and fail — can be
# derived by hand rather than trusted from the fitted machinery. `home` and
# `away` are both non-negative, and each row is internally consistent (no
# `score_joint` call needed to make that true).
#
#   (home, away, prob)
#   (17,   10,   0.30)
#   (20,   10,   0.20)
#   (24,   13,   0.25)
#   (20,   20,   0.15)
#   (13,   27,   0.10)
#
# HOME MARGINAL: 13 -> 0.10, 17 -> 0.30, 20 -> 0.20+0.15=0.35, 24 -> 0.25.
# AWAY MARGINAL: 10 -> 0.30+0.20=0.50, 13 -> 0.25, 20 -> 0.15, 27 -> 0.10.
# TOTAL MARGINAL: 27 -> 0.30, 30 -> 0.20, 37 -> 0.25, 40 -> 0.15+0.10=0.25.
_HAND_CELLS = (
    (17, 10, 0.30),
    (20, 10, 0.20),
    (24, 13, 0.25),
    (20, 20, 0.15),
    (13, 27, 0.10),
)
_HAND_SCORES = joint.ScoreJoint(
    home=tuple(c[0] for c in _HAND_CELLS),
    away=tuple(c[1] for c in _HAND_CELLS),
    probs=tuple(c[2] for c in _HAND_CELLS),
)


# ---------------------------------------------------------------------------
# team_total_price: a thin wrapper over spread_price(*team_marginal(...)).
# ---------------------------------------------------------------------------

def test_team_total_price_home_equals_spread_price_on_the_home_marginal():
    scores = _lopsided_scores()
    expected = markets.spread_price(*joint.team_marginal(scores, "home"), 17.0)
    assert joint_markets.team_total_price(scores, "home", 17.0) == expected


def test_team_total_price_away_equals_spread_price_on_the_away_marginal():
    scores = _lopsided_scores()
    expected = markets.spread_price(*joint.team_marginal(scores, "away"), 3.0)
    assert joint_markets.team_total_price(scores, "away", 3.0) == expected


def test_team_total_price_home_equals_spread_price_on_the_tilted_fixture():
    """Same wrapper equality, on the fixture with a non-flat total tilt and
    the banded margin shape — so the wrapper is checked with the tilt live,
    not only on flat shapes.

    ALSO pins a hardcoded number through `team_total_price`, not only through
    `total_price` (`test_total_price_picks_the_total_marginal_not_a_teams`'s
    0.8994169260850182). Recomputing `expected` from the SAME `scores` object
    the wrapper is called on — the equality check above — cannot catch a
    mutation to the tilt or the margin shape baked into `_TILTED_TOTAL_SHAPE`
    or `_TILTED_MARGIN_SHAPE` themselves, because a mutated fixture changes
    both sides of that equality identically. Only a hardcoded value pins the
    fixture: flattening either shape (measured 2026-09-09) moves this cover
    to 0.5745610202969087 (tilt flattened) or 0.4997048314177022 (margin
    flattened) — both well outside the tolerance below.
    """
    scores = _tilted_scores()
    expected = markets.spread_price(*joint.team_marginal(scores, "home"), 31.0)
    actual = joint_markets.team_total_price(scores, "home", 31.0)
    assert actual == expected
    assert actual.cover == pytest.approx(0.5744020954737672, abs=1e-9)


def test_team_total_price_away_equals_spread_price_on_the_tilted_fixture():
    scores = _tilted_scores()
    expected = markets.spread_price(*joint.team_marginal(scores, "away"), 11.0)
    assert joint_markets.team_total_price(scores, "away", 11.0) == expected


def test_team_total_price_propagates_team_marginals_invalid_side_error():
    """No second validation here — `team_marginal` already raises on a bad
    `side`, and re-checking it in `team_total_price` would be exactly the
    second implementation the module's docstring says not to write.
    """
    scores = _lopsided_scores()
    with pytest.raises(ValueError, match="side must be 'home' or 'away'"):
        joint_markets.team_total_price(scores, "bogus", 17.0)


def test_team_total_price_propagates_spread_prices_line_range_guard():
    scores = _lopsided_scores()
    with pytest.raises(ValueError, match="outside the support"):
        joint_markets.team_total_price(scores, "home", 10_000.0)


# ---------------------------------------------------------------------------
# THE SIDE SWAP: the falsifiable content of `team_total_price`, and why it
# needs the lopsided fixture rather than the mean-zero one.
# ---------------------------------------------------------------------------

def test_team_total_price_catches_a_home_away_swap_on_the_lopsided_fixture():
    """Measured 2026-09-09: at margin_mean=24.0 (E[home]=27.48, E[away]=3.48),
    quoting the HOME team total at 17.0 through the home marginal gives
    cover=0.8756; through the away marginal (the swap) gives cover=0.0035 —
    a difference of 0.8722. `team_total_price(scores, "home", 17.0)` must
    match the first, not the second.
    """
    scores = _lopsided_scores()
    home_price = joint_markets.team_total_price(scores, "home", 17.0)
    swapped_price = markets.spread_price(*joint.team_marginal(scores, "away"), 17.0)
    assert home_price.cover == pytest.approx(0.8756313902592112, abs=1e-9)
    assert swapped_price.cover == pytest.approx(0.003452768349870237, abs=1e-9)
    assert abs(home_price.cover - swapped_price.cover) > 0.5


def test_team_total_price_side_swap_is_invisible_on_the_probe_fixture():
    """The trap, measured rather than asserted away: at margin_mean=0.0 the
    home and away marginals are identical, so pricing "home" through the
    away marginal instead (the swap `team_total_price` must never make)
    differs from the correct price by essentially nothing — 1.11e-16,
    floating-point noise, not a real disagreement. This is exactly why the
    OTHER tests in this file use the lopsided fixture: this fixture alone
    could not catch a swapped `side`.
    """
    scores = _probe_scores()
    home_price = joint_markets.team_total_price(scores, "home", 22.0)
    swapped_price = markets.spread_price(*joint.team_marginal(scores, "away"), 22.0)
    assert abs(home_price.cover - swapped_price.cover) < 1e-9


# ---------------------------------------------------------------------------
# Boundary semantics at the push, hand-derived on `_HAND_SCORES`.
# ---------------------------------------------------------------------------

def test_team_total_price_push_at_an_integer_line_hand_derived():
    """HOME at line=20.0: cover=P(home=24)=0.25, push=P(home=20)=0.35,
    fail=P(home=13)+P(home=17)=0.10+0.30=0.40.
    """
    price = joint_markets.team_total_price(_HAND_SCORES, "home", 20.0)
    assert price.cover == pytest.approx(0.25)
    assert price.push == pytest.approx(0.35)
    assert price.fail == pytest.approx(0.40)


def test_team_total_price_no_push_at_a_half_point_line_hand_derived():
    """The same HOME marginal at line=20.5: no integer equals a half-point
    line, so push is exactly 0 and the 0.35 that was push at line=20.0 moves
    entirely to fail. cover=P(home=24)=0.25 (unchanged), fail=0.10+0.30+0.35=0.75.

    line=20.5 alone is half-blind: `floor(20.5)=20` carries the atom 0.35, so
    a FLOOR mutation is caught (push would read 0.35, not 0), but
    `ceil(20.5)=21` carries no atom at all, so a CEIL mutation prices
    identically and passes unnoticed — measured by the 2026-09-09 review.
    line=23.5 closes that hole from the other side: `ceil(23.5)=24` carries
    the atom 0.25 (a CEIL mutation would read cover=0, not 0.25), while
    `floor(23.5)=23` carries no atom, so it alone would be half-blind the
    same way in reverse. Together the two lines pin both rounding directions.
    """
    price = joint_markets.team_total_price(_HAND_SCORES, "home", 20.5)
    assert price.cover == pytest.approx(0.25)
    assert price.push == 0.0
    assert price.fail == pytest.approx(0.75)

    price_23_5 = joint_markets.team_total_price(_HAND_SCORES, "home", 23.5)
    assert price_23_5.cover == pytest.approx(0.25)
    assert price_23_5.push == 0.0
    assert price_23_5.fail == pytest.approx(0.75)


def test_team_total_price_push_on_the_away_side_hand_derived():
    """AWAY at line=10.0: push=P(away=10)=0.50, cover=P(away=13)+P(away=20)
    +P(away=27)=0.25+0.15+0.10=0.50, fail=0. A push at exactly HALF the mass,
    not a sliver — the boundary is not being caught only by luck.
    """
    price = joint_markets.team_total_price(_HAND_SCORES, "away", 10.0)
    assert price.push == pytest.approx(0.50)
    assert price.cover == pytest.approx(0.50)
    assert price.fail == 0.0


# ---------------------------------------------------------------------------
# total_price: a thin wrapper over spread_price(*total_marginal(...)).
# ---------------------------------------------------------------------------

def test_total_price_equals_spread_price_on_the_total_marginal():
    scores = _lopsided_scores()
    expected = markets.spread_price(*joint.total_marginal(scores), 33.0)
    assert joint_markets.total_price(scores, 33.0) == expected


def test_total_price_equals_spread_price_on_the_total_marginal_tilted():
    scores = _tilted_scores()
    expected = markets.spread_price(*joint.total_marginal(scores), 47.0)
    assert joint_markets.total_price(scores, 47.0) == expected


def test_total_price_picks_the_total_marginal_not_a_teams():
    """The falsifiable content of `total_price`: it must select
    `total_marginal`, not `team_marginal(scores, "home")` or `"away"`. On the
    tilted fixture at line=31.0 the three prices are all measurably
    different — 0.8994 (total), 0.5744 (home), and neither equals the other —
    so a mutation that swapped `total_marginal` for either team marginal
    would move this price by more than rounding.
    """
    scores = _tilted_scores()
    total = joint_markets.total_price(scores, 31.0)
    home = markets.spread_price(*joint.team_marginal(scores, "home"), 31.0)
    away = markets.spread_price(*joint.team_marginal(scores, "away"), 31.0)
    assert total.cover == pytest.approx(0.8994169260850182, abs=1e-9)
    assert abs(total.cover - home.cover) > 0.1
    assert abs(total.cover - away.cover) > 0.1


def test_total_price_push_at_an_integer_line_hand_derived():
    """TOTAL at line=40.0: push=P(T=40)=0.25, cover=P(T>40)=0 (nothing above
    40 in this fixture), fail=P(T=27)+P(T=30)+P(T=37)=0.30+0.20+0.25=0.75.

    Also line=39.5, which pins the CEIL direction a bare 40.0 test cannot:
    `ceil(39.5)=40` carries the atom 0.25, so a CEIL mutation would read
    cover=0, push=0.25 instead of the correct cover=0.25, push=0 — caught.
    `floor(39.5)=39` carries no atom, so 39.5 alone says nothing about a
    FLOOR mutation; that direction is pinned by the paired 37.5 line below.
    """
    price = joint_markets.total_price(_HAND_SCORES, 40.0)
    assert price.cover == 0.0
    assert price.push == pytest.approx(0.25)
    assert price.fail == pytest.approx(0.75)

    price_39_5 = joint_markets.total_price(_HAND_SCORES, 39.5)
    assert price_39_5.cover == pytest.approx(0.25)
    assert price_39_5.push == 0.0
    assert price_39_5.fail == pytest.approx(0.75)


def test_total_price_at_a_different_integer_line_hand_derived():
    """TOTAL at line=37.0: push=P(T=37)=0.25, cover=P(T=40)=0.25,
    fail=P(T=27)+P(T=30)=0.30+0.20=0.50.

    Also line=37.5, which pins the FLOOR direction a bare 37.0 test cannot:
    `floor(37.5)=37` carries the atom 0.25, so a FLOOR mutation would read
    push=0.25 instead of the correct push=0 — caught. `ceil(37.5)=38` carries
    no atom, so 37.5 alone says nothing about a CEIL mutation — see the
    paired 39.5 line above, which was untested before the 2026-09-09 review:
    `total_price` had ZERO half-point coverage and both a floor mutation and
    a ceil mutation survived the full 1,573-test suite.
    """
    price = joint_markets.total_price(_HAND_SCORES, 37.0)
    assert price.cover == pytest.approx(0.25)
    assert price.push == pytest.approx(0.25)
    assert price.fail == pytest.approx(0.50)

    price_37_5 = joint_markets.total_price(_HAND_SCORES, 37.5)
    assert price_37_5.cover == pytest.approx(0.25)
    assert price_37_5.push == 0.0
    assert price_37_5.fail == pytest.approx(0.75)


def test_total_price_at_the_main_and_the_alternate_line_is_the_same_function():
    """An alternate total is `total_price` called again at a different
    ``line`` — nothing else changes. Calling it at 37.0 (the "main" number
    in this fixture) and 40.0 (an "alternate" number four points off) both
    go through the identical wrapper and both match `spread_price` on the
    SAME `total_marginal`; there is no second code path selected by which
    line is asked for.
    """
    main = joint_markets.total_price(_HAND_SCORES, 37.0)
    alternate = joint_markets.total_price(_HAND_SCORES, 40.0)
    expected_main = markets.spread_price(*joint.total_marginal(_HAND_SCORES), 37.0)
    expected_alternate = markets.spread_price(*joint.total_marginal(_HAND_SCORES), 40.0)
    assert main == expected_main
    assert alternate == expected_alternate
    assert main != alternate


def test_total_price_propagates_spread_prices_line_range_guard():
    scores = _lopsided_scores()
    with pytest.raises(ValueError, match="outside the support"):
        joint_markets.total_price(scores, -10_000.0)


# ---------------------------------------------------------------------------
# moneyline: a thin wrapper over markets.moneyline(*margin_marginal(...)),
# checked against the EXTERNAL margin_pmf the joint was built from — NOT
# against margin_marginal(scores), which would be circular.
# ---------------------------------------------------------------------------

def test_joint_moneyline_matches_markets_moneyline_on_the_original_margin_pmf():
    scores = _lopsided_scores()
    actual = joint_markets.moneyline(scores)
    expected_support, expected_probs = distribution.margin_pmf(
        _LOPSIDED_MARGIN_MEAN, _LOPSIDED_MARGIN_SHAPE
    )
    expected = markets.moneyline(expected_support, expected_probs)
    assert actual == pytest.approx(expected, abs=1e-9)


def test_joint_moneyline_matches_markets_moneyline_on_the_tilted_fixtures_margin_pmf():
    """Same external check, on the fixture whose margin shape is the banded
    `shape_fit.shipped_shape()` rather than a flat one.
    """
    scores = _tilted_scores()
    actual = joint_markets.moneyline(scores)
    expected_support, expected_probs = distribution.margin_pmf(
        _TILTED_MARGIN_MEAN, _TILTED_MARGIN_SHAPE
    )
    expected = markets.moneyline(expected_support, expected_probs)
    assert actual == pytest.approx(expected, abs=1e-9)


def test_joint_moneyline_returns_a_plain_three_tuple():
    """`markets.moneyline` returns a plain ``(home, away, tie)`` tuple, not a
    `SpreadPrice` — the moneyline route off the joint must match that shape
    rather than leaking the intermediate `SpreadPrice` it is built from.
    """
    scores = _lopsided_scores()
    result = joint_markets.moneyline(scores)
    assert isinstance(result, tuple)
    assert len(result) == 3
    assert math.fsum(result) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# No second implementation: the module's public surface is exactly the
# three wrappers, nothing that would duplicate a rule `spread_price` or
# `moneyline` already owns.
# ---------------------------------------------------------------------------

def test_joint_markets_module_defines_exactly_the_documented_public_functions():
    public = {
        name for name, value in vars(joint_markets).items()
        if not name.startswith("_")
        and callable(value)
        and getattr(value, "__module__", None) == joint_markets.__name__
    }
    assert public == {"team_total_price", "total_price", "moneyline"}
