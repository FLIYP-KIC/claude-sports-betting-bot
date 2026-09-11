"""P3b-2 Task 1: the two lattice constraints, and the one the P3b plan missed.

`joint.lattice_cells` is one function encoding two arithmetic facts about
`(home_score, away_score)`: `total + margin = 2*home` forces shared PARITY, and
both scores being non-negative forces the FLOOR, `total >= abs(margin)`. The
tests below exercise the function directly, then use it to answer the
question the phase is actually built around: which of the two constraints
creates the dependence between `|margin|` and `total` that Finding B measured?

The dictated test isolates that question with a fixture whose expected values
are derived BY HAND in the module-level comment beside it, so a bug in
`lattice_cells` — or a bug in how this test wires it together — has to fight
arithmetic to pass, not just another run of the same code.
"""
from __future__ import annotations

import math
from dataclasses import fields

import pytest

from analysis.nfl import distribution, joint, shape_fit, total_distribution


# ---------------------------------------------------------------------------
# lattice_cells: the arithmetic itself.
# ---------------------------------------------------------------------------

def test_lattice_cells_keeps_only_matching_parity_when_the_floor_never_binds():
    """Totals all comfortably clear the floor, so only parity is visible.

    margin=3 is odd; of 0..9 the odd values are 1, 3, 5, 7, 9, and every one of
    them is >= |3|, so nothing here is explained by the floor.
    """
    assert joint.lattice_cells(3, list(range(0, 10))) == [3, 5, 7, 9]


def test_lattice_cells_matches_even_totals_for_an_even_margin():
    """The complementary case: an even margin keeps only even totals.

    margin=6 also puts the floor to work — 0, 2 and 4 are even but below
    |6| — so this exercises parity and the floor together rather than parity
    in isolation, which is what the PREVIOUS test does.
    """
    assert joint.lattice_cells(6, list(range(0, 10))) == [6, 8]


def test_lattice_cells_at_zero_margin_keeps_every_even_total():
    """margin=0 is even, and the floor (total >= 0) is vacuous here."""
    assert joint.lattice_cells(0, [0, 1, 2, 3, 4, 5]) == [0, 2, 4]


def test_lattice_cells_negative_margin_uses_its_absolute_value_for_the_floor():
    """PARITY reads `margin % 2` on the SIGNED value; Python gives -11 % 2 == 1,
    the same as 11 % 2, so parity is unaffected by the sign either way. The
    FLOOR is the one that must not be computed against the signed margin: a
    version that compared `total >= margin` (dropping the `abs`) would let
    every total above -11 through, which is every total there is — the floor
    would never bind for a single losing side.
    """
    assert joint.lattice_cells(-11, [9, 11, 13]) == [11, 13]
    assert joint.lattice_cells(11, [9, 11, 13]) == [11, 13]


def test_lattice_cells_floor_removes_low_totals_that_still_match_parity():
    """The floor's own contribution, isolated from parity: every candidate
    here already matches margin=11's parity (all odd), so anything removed is
    removed by `total >= abs(margin)` alone.
    """
    assert joint.lattice_cells(11, [1, 3, 5, 7, 9, 11, 13]) == [11, 13]


def test_lattice_cells_can_reach_no_total_at_all():
    """A margin far past every candidate total leaves nothing reachable — the
    empty list, not an error: `lattice_cells` is pure arithmetic over whatever
    `totals` it is handed, with no opinion on where that list came from.

    A PRIOR NOTE HERE WAS WRONG. It attributed this case being unreachable in
    practice to `total_pmf`/`margin_pmf` already raising on a mean outside
    their own support — but that guard is on the MEAN, a different argument,
    and never touches the `totals` list this function receives. The real
    reason `score_joint` never hits an out-of-range margin like this one is
    `test_total_support_is_wide_enough_for_every_margin_lattice_cell` below:
    `distribution.SUPPORT <= total_distribution.TOTAL_SUPPORT` guarantees a
    same-parity total at least |margin| for every margin `margin_pmf` can
    produce.
    """
    assert joint.lattice_cells(50, [0, 10, 20, 40]) == []


def test_total_support_is_wide_enough_for_every_margin_lattice_cell():
    """The support relation `lattice_cells` non-emptiness actually rests on.

    The largest margin `score_joint` ever hands `lattice_cells` is
    `distribution.SUPPORT` itself (the edge of `margin_pmf`'s own support).
    Reaching it needs a same-parity total at least that large somewhere in
    `0..total_distribution.TOTAL_SUPPORT` — which exists only if
    `TOTAL_SUPPORT >= SUPPORT`. Nothing else in the codebase enforces this:
    narrowing `TOTAL_SUPPORT` below `SUPPORT`, or widening `SUPPORT` past
    `TOTAL_SUPPORT`, would silently reintroduce the zero-reachable-total
    hazard for every margin beyond the narrower one, not just the deliberately
    manufactured tail case `score_joint`'s own guard is written for.
    """
    assert distribution.SUPPORT <= total_distribution.TOTAL_SUPPORT


def test_lattice_cells_returns_a_new_list_not_a_view_of_totals():
    """Independent of the input, cheaply checked."""
    totals = [3, 5, 7]
    out = joint.lattice_cells(3, totals)
    assert out == [3, 5, 7]
    assert out is not totals


# ---------------------------------------------------------------------------
# THE DICTATED FIXTURE, for test_the_floor_is_what_creates_the_dependence.
#
# MARGIN_MARGINAL and TOTAL_MARGINAL are two INDEPENDENT marginals — nothing
# here builds a joint yet, `_joint` below does that by masking one against the
# other exactly the way `lattice_cells` says a cell is reachable.
#
# All three fixture traps named in the plan are broken at once:
#   1. LOPSIDED MEAN. E[M] = -3*0.2 + 1*0.2 + 6*0.2 + 11*0.4 = 5.2, not 0 — a
#      zero-mean margin would make the home and away marginals identical and
#      let a swapped side pass unnoticed.
#   2. THE FLOOR ACTUALLY BINDS. margin=11 sits ABOVE the total marginal's
#      low tail (9 and 10): floor requires total >= 11, so 9 is excluded for
#      that margin alone. A margin support that never reaches the total's low
#      tail would leave the floor with nothing to remove, and deleting it
#      would leave this test green.
#   3. AN ODD MARGIN HOLDS REAL MASS. -3, 1 and 11 are all odd, and 11 alone
#      carries 0.4 of the margin's mass — the single largest cell. A parity
#      check written against the wrong operand (`total % 2 == 0` instead of
#      `total % 2 == margin % 2`) would misclassify every one of them.
#
# THE ARITHMETIC, worked by hand (also cross-checked once against a
# `fractions.Fraction` replica while this file was written, and both agree to
# every digit shown):
#
#   PARITY ALONE. `lattice_cells` is not used here — it always applies the
#   floor too — so the reference below keeps only same-parity totals.
#   Every margin is checked against the FULL total marginal {9, 10, 14, 15},
#   and every one of them reduces to the SAME two-point conditional:
#     odd margins  (-3, 1, 11) -> {9: 0.5, 15: 0.5}  (average 12)
#     even margin  (6)         -> {10: 0.5, 14: 0.5} (average 12)
#   Both branches were built to average to 12, so E[T | M=m] = 12 for EVERY
#   m regardless of its value — which makes Cov(|M|, T) exactly
#   E[|M|]*12 - E[|M|]*12 = 0, for ANY margin marginal at all. corr = 0.
#
#   PARITY + FLOOR (`lattice_cells`). Only margin=11 changes: total=9 fails
#   `9 >= 11`, so only {15: 1.0} remains and E[T | M=11] becomes 15 instead
#   of 12. The other three margins are unaffected (their reachable totals
#   already clear the floor). Now:
#     E[|M|]  = 0.2*3 + 0.2*1 + 0.2*6 + 0.4*11 = 6.4
#     E[T]    = 0.2*12 + 0.2*12 + 0.2*12 + 0.4*15 = 13.2
#     E[|M|T] = 0.2*3*12 + 0.2*1*12 + 0.2*6*12 + 0.4*11*15 = 90.0
#     Cov     = 90.0 - 6.4*13.2 = 5.52
#     Var(|M|) = (0.2*9 + 0.2*1 + 0.2*36 + 0.4*121) - 6.4**2 = 16.64
#     Var(T)   = (0.2*144 + 0.2*144 + 0.2*144 + 0.4*225) - 13.2**2 = 6.56
#     corr    = 5.52 / sqrt(16.64 * 6.56) = 0.52833635670483
# ---------------------------------------------------------------------------
MARGIN_MARGINAL = {-3: 0.2, 1: 0.2, 6: 0.2, 11: 0.4}
TOTAL_MARGINAL = {9: 0.25, 10: 0.25, 14: 0.25, 15: 0.25}

PARITY_ONLY_CORR = 0.0
FLOOR_CORR = 0.52833635670483


def _parity_only(margin: int, totals) -> list[int]:
    """Reachable totals under PARITY ALONE — the constraint the P3b plan named.

    NOT `joint.lattice_cells`, which is the two constraints TOGETHER and has
    no way to apply just one of them; that is the structural half of the
    argument that the two are separable. This is the reference the dictated
    test measures the floor's marginal contribution against.
    """
    return [t for t in totals if t % 2 == margin % 2]


def _joint(reachable) -> dict[tuple[int, int], float]:
    """`P(M) * P(T | M)`, where `P(T | M=m)` masks `TOTAL_MARGINAL` by
    ``reachable(m, totals)`` and renormalises — the same construction P3b-2
    builds for real, with a plug-in reachability rule so this file can swap
    the floor in and out.
    """
    cells: dict[tuple[int, int], float] = {}
    totals = list(TOTAL_MARGINAL)
    for margin, p_margin in MARGIN_MARGINAL.items():
        kept = reachable(margin, totals)
        z = sum(TOTAL_MARGINAL[t] for t in kept)
        if z <= 0.0:
            raise ValueError(f"margin={margin} reaches no total in this fixture")
        for t in kept:
            cells[(margin, t)] = p_margin * TOTAL_MARGINAL[t] / z
    return cells


def _corr_abs_margin_total(cells: dict[tuple[int, int], float]) -> float:
    """corr(|M|, T) under a joint given as ``{(margin, total): prob}``."""
    e_abs_m = sum(p * abs(m) for (m, t), p in cells.items())
    e_t = sum(p * t for (m, t), p in cells.items())
    e_abs_m_t = sum(p * abs(m) * t for (m, t), p in cells.items())
    e_abs_m2 = sum(p * abs(m) ** 2 for (m, t), p in cells.items())
    e_t2 = sum(p * t ** 2 for (m, t), p in cells.items())
    cov = e_abs_m_t - e_abs_m * e_t
    var_m = e_abs_m2 - e_abs_m ** 2
    var_t = e_t2 - e_t ** 2
    return cov / math.sqrt(var_m * var_t)


def test_the_floor_is_what_creates_the_dependence() -> None:
    """Parity alone induces NO correlation between |margin| and total; the floor does.

    This separates the two constraints, which is the claim Finding B rests on.
    Applying parity alone to independent marginals leaves corr(|M|, T) at zero
    because it removes exactly half the support at every margin, symmetrically.
    Adding the floor removes low totals at large |M| ONLY, which is a
    correlation by construction.

    If this test ever fails the phase's headline is wrong, so it is dictated
    rather than fitted: the fixture's expected values are derived by hand below.
    """
    parity_joint = _joint(_parity_only)
    floor_joint = _joint(joint.lattice_cells)

    assert sum(parity_joint.values()) == pytest.approx(1.0)
    assert sum(floor_joint.values()) == pytest.approx(1.0)

    assert _corr_abs_margin_total(parity_joint) == pytest.approx(
        PARITY_ONLY_CORR, abs=1e-12
    )
    assert _corr_abs_margin_total(floor_joint) == pytest.approx(FLOOR_CORR)

    # THE FLOOR MUST HAVE MOVED SOMETHING, not merely left corr unequal to
    # zero by rounding. margin=11's conditional total is 15 under the floor
    # against a 50/50 split with 9 under parity alone — the fixture's
    # largest-mass margin, so this is not a corner the aggregate could hide.
    assert floor_joint[(11, 15)] == pytest.approx(0.4)
    assert (11, 9) not in floor_joint
    assert parity_joint[(11, 9)] == pytest.approx(0.2)


# ---------------------------------------------------------------------------
# Task 2: `ScoreJoint` and `score_joint`, built for real off `margin_pmf` and
# `total_pmf` rather than off the toy marginals above.
#
# THE THREE FIXTURE TRAPS, ALL BROKEN AT ONCE by _FLOOR_* below:
#   1. LOPSIDED MEAN. margin_mean=24.0, not 0 — a zero-mean margin makes the
#      home and away marginals IDENTICAL, and a swapped side would pass.
#   2. THE FLOOR ACTUALLY BITES HARD. total_mean=10.0 sits far below
#      margin_mean=24.0: for margin=24 itself, reaching the required
#      total >= 24 keeps only 0.1140 of the 0.5070 total mass that clears
#      parity alone — well over half the row is truncated. Deleting
#      `total >= abs(margin)` from `lattice_cells` would leave this suite
#      green were the floor's bite this fixture's only guard; the drift
#      assertions below are what actually catch it.
#   3. AN ODD MARGIN HOLDS REAL MASS. margin=23 is odd and carries p=0.0440
#      under this fixture — not a corner case being swept under a rounding
#      tolerance.
# ---------------------------------------------------------------------------
_FLOOR_MARGIN_MEAN = 24.0
_FLOOR_MARGIN_SHAPE = distribution.flat_shape(9.0)
_FLOOR_TOTAL_MEAN = 10.0
_FLOOR_TOTAL_SHAPE = total_distribution.flat_shape(14.0)

# The probe of 2026-09-09 (recorded in `joint.score_joint`'s own docstring):
# a pick'em margin against the market's own average total, with a FLAT total
# shape at the market residual sigma. This is the fixture that number is
# checked against.
_PROBE_MARGIN_MEAN = 0.0
_PROBE_MARGIN_SHAPE = shape_fit.shipped_shape().shape_for(0.0)
_PROBE_TOTAL_MEAN = 45.1102
_PROBE_TOTAL_SHAPE = total_distribution.flat_shape(13.7128)

# MINOR 4's own worked example: at this total sigma/mean, 14 of the 161
# margins in `margin_pmf`'s support reach zero total mass under the floor.
_ZERO_MASS_MARGIN_MEAN = 0.0
_ZERO_MASS_MARGIN_SHAPE = shape_fit.shipped_shape().shape_for(0.0)
_ZERO_MASS_TOTAL_MEAN = 40.0
_ZERO_MASS_TOTAL_SHAPE = total_distribution.flat_shape(4.0)

# A DELIBERATELY TILTED TotalShape, for the review of 2026-09-09's finding
# that every OTHER fixture in this file uses `total_distribution.flat_shape`,
# so nothing anywhere exercises a non-flat `TotalShape` reaching `score_joint`
# — a mutation replacing the `total_shape` argument that reaches `total_pmf`
# with `TotalShape(sigma=ts.sigma, kappa=(1.0,)*KEY_SPAN)`, keeping dispersion
# and discarding the tilt entirely, left the full 1,550-test suite green.
# The lift figures are the ones `total_distribution.py`'s own module
# docstring cites as measured (44 carries 1.41x, the top eight run
# 1.16x-1.49x); no fitted kappa ships yet, so this is a synthetic profile
# built to that same shape, not the shipped one.
_TILTED_TOTAL_MEAN = 45.0
_TILTED_TOTAL_KAPPA = tuple(
    {44: 1.41, 37: 1.16, 41: 1.24, 47: 1.32, 51: 1.49}.get(total, 1.0)
    for total in range(total_distribution.KEY_LOW, total_distribution.KEY_HIGH + 1)
)
_TILTED_TOTAL_SHAPE = total_distribution.TotalShape(
    sigma=13.7128, kappa=_TILTED_TOTAL_KAPPA
)


def _reference_total_marginal_drift(margin_mean, margin_shape, total_mean,
                                    total_shape) -> float:
    """A SECOND implementation of `score_joint` + `total_marginal_drift`,
    sharing no line of arithmetic with either. Reuses `lattice_cells` — Task 1
    already put it through an 8-mutation sweep — but re-derives the
    conditional renormalisation and the total marginal from scratch, with a
    plain dict accumulation rather than `joint.py`'s grouped `math.fsum`, so
    agreement between the two is evidence rather than a second run of one
    implementation.
    """
    margins, margin_probs = distribution.margin_pmf(margin_mean, margin_shape)
    totals, total_probs = total_distribution.total_pmf(total_mean, total_shape)
    total_lookup = dict(zip(totals, total_probs))
    total_marginal: dict[int, float] = {}
    for margin, p_margin in zip(margins, margin_probs):
        reachable = joint.lattice_cells(margin, totals)
        mass = sum(total_lookup[t] for t in reachable)
        for t in reachable:
            total_marginal[t] = (
                total_marginal.get(t, 0.0) + p_margin * total_lookup[t] / mass
            )
    e_t = sum(t * p for t, p in total_marginal.items())
    return e_t - total_mean


def test_score_joint_has_no_line_or_market_field():
    """STRUCTURAL enforcement: a joint handed a book's number has nowhere to
    put it. Locks the field list so a future edit cannot quietly add one.
    """
    assert {f.name for f in fields(joint.ScoreJoint)} == {"home", "away", "probs"}


def test_score_joint_is_frozen():
    """`@dataclass(frozen=True)` is part of the leak guard too: a mutable
    joint could be patched in place after its margin marginal was checked.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    with pytest.raises(AttributeError):
        scores.home = ()


def test_score_joint_fields_are_tuples_not_lists():
    """The annotation says `tuple[int, ...]` / `tuple[float, ...]`; a list
    would be mutable in place despite the frozen dataclass wrapper.

    THE CONTAINER CHECK ALONE DOES NOT ENFORCE THE ANNOTATION'S ELEMENT TYPE.
    Changing ``(total + margin) // 2`` to ``(total + margin) / 2`` gives float
    scores and still a tuple: ``24.0 % 2 == 0``, ``24.0 in {24}`` hashes
    equal, and ``[24.0] == [24]``, so nothing else in this file would notice
    (review of 2026-09-09). The `isinstance(..., int)` checks below are what
    actually pin ``tuple[int, ...]`` rather than merely ``tuple``.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    assert isinstance(scores.home, tuple)
    assert isinstance(scores.away, tuple)
    assert isinstance(scores.probs, tuple)
    assert all(isinstance(value, int) for value in scores.home)
    assert all(isinstance(value, int) for value in scores.away)


def test_score_joint_probabilities_sum_to_one():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    assert math.fsum(scores.probs) == pytest.approx(1.0)


def test_score_joint_margin_marginal_reproduces_margin_pmf_to_1e_minus_12():
    """THE invariant the phase is built to hold: `margin_marginal()`
    reconstructed from the joint's own cells must reproduce `margin_pmf`
    exactly, not approximately. Checked on the LOPSIDED fixture (trap 1) so a
    swapped home/away side cannot pass by symmetry.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    expected_margins, expected_probs = distribution.margin_pmf(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE
    )
    margins, probs = joint.margin_marginal(scores)
    assert margins == expected_margins
    worst = max(abs(a - b) for a, b in zip(probs, expected_probs))
    assert worst < 1e-12


def test_score_joint_margin_marginal_matches_margin_pmf_at_the_probe_game_too():
    """The same invariant, on the probe fixture the module's own docstring
    cites — `shipped_shape()` rather than a flat shape, so the tilt is
    exercised too.
    """
    scores = joint.score_joint(
        _PROBE_MARGIN_MEAN, _PROBE_MARGIN_SHAPE, _PROBE_TOTAL_MEAN, _PROBE_TOTAL_SHAPE
    )
    expected_margins, expected_probs = distribution.margin_pmf(
        _PROBE_MARGIN_MEAN, _PROBE_MARGIN_SHAPE
    )
    margins, probs = joint.margin_marginal(scores)
    assert margins == expected_margins
    worst = max(abs(a - b) for a, b in zip(probs, expected_probs))
    assert worst < 1e-12


def test_score_joint_reproduces_the_probes_total_marginal_drift():
    """The +0.6022 points `score_joint`'s own docstring and `joint.py`'s
    module docstring both cite, reproduced by the code they describe.
    """
    scores = joint.score_joint(
        _PROBE_MARGIN_MEAN, _PROBE_MARGIN_SHAPE, _PROBE_TOTAL_MEAN, _PROBE_TOTAL_SHAPE
    )
    drift = joint.total_marginal_drift(scores, _PROBE_TOTAL_MEAN)
    assert drift == pytest.approx(0.60218, abs=1e-4)


def test_score_joint_home_scores_are_never_negative():
    """Second assertion form: derive the scores back out of every cell rather
    than trusting they held at construction.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    assert len(scores.home) > 0
    assert min(scores.home) >= 0


def test_score_joint_away_scores_are_never_negative():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    assert len(scores.away) > 0
    assert min(scores.away) >= 0


def test_score_joint_every_cell_satisfies_the_floor():
    """``home + away >= abs(home - away)`` is ALGEBRAICALLY EQUIVALENT to
    ``home >= 0 and away >= 0`` — expand ``|home - away|`` by cases and the
    two reduce to the same inequality (confirmed against 200,000 random
    non-negative pairs, 0 violations, review of 2026-09-09).
    `test_score_joint_home_scores_are_never_negative` and
    `test_score_joint_away_scores_are_never_negative`, immediately above,
    already assert exactly that via ``min(scores.home) >= 0`` and
    ``min(scores.away) >= 0``. This is a THIRD phrasing of the same check, not
    an independent one — kept because it matches the floor's own statement in
    `lattice_cells`' docstring, not because it adds coverage those two lack.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    for home, away in zip(scores.home, scores.away):
        assert home + away >= abs(home - away)


def test_score_joint_every_cell_satisfies_parity():
    """``(home + away) % 2 == (home - away) % 2`` is an ARITHMETIC IDENTITY,
    not an assertion about `score_joint`: their difference is ``2*away``, so
    it holds for ANY (home, away) pair, related to a margin/total or not.
    200,000 random integer pairs in [-500, 500] found 0 violations, and
    swapping `scores.home` / `scores.away` for integers entirely unrelated to
    any margin or total still passed the original form of this test (review
    of 2026-09-09) — it cannot fail. `scoring.odd_fraction`'s docstring
    records the identical trap being caught by a mutation sweep on
    2026-09-08.

    The FALSIFIABLE form compares against something EXTERNAL to the cell
    instead: the set of margins the joint's own cells reconstruct to must
    equal the set `margin_pmf` gives positive mass to — not a superset a
    stray extra margin could add, and not a subset a dropped one could leave.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    expected_margins, _ = distribution.margin_pmf(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE
    )
    actual_margins = {home - away for home, away in zip(scores.home, scores.away)}
    assert actual_margins == set(expected_margins)


def test_score_joint_every_cell_total_is_a_lattice_cell_of_its_own_margin():
    """The STRONGEST reconstruction check: for every cell, the total derived
    from ``home + away`` must be a member of `lattice_cells` called on the
    margin derived from ``home - away``. `lattice_cells` is Task 1's own
    frozen, 8-mutation-sweep-surviving function, so this pins `score_joint`
    to using the SAME reachability rule rather than a hand-rolled copy that
    could drift from it.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    totals = list(range(0, total_distribution.TOTAL_SUPPORT + 1))
    cache: dict[int, set[int]] = {}
    for home, away in zip(scores.home, scores.away):
        margin = home - away
        total = home + away
        if margin not in cache:
            cache[margin] = set(joint.lattice_cells(margin, totals))
        assert total in cache[margin]


def test_score_joint_lopsided_margin_gives_different_home_and_away_marginals():
    """TRAP 1, made an assertion. At margin_mean=0 the home and away team
    marginals are identical and a swapped side passes unnoticed; at
    margin_mean=24.0 they must differ.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    home_keys, home_probs = joint.team_marginal(scores, "home")
    away_keys, away_probs = joint.team_marginal(scores, "away")
    assert (home_keys, home_probs) != (away_keys, away_probs)


def test_score_joint_home_minus_away_mean_matches_the_margin_mean_it_was_built_from():
    """The size of trap 1's separation, not just its existence: the team
    marginals' means must differ by (approximately) `_FLOOR_MARGIN_MEAN` —
    catching a swapped side even if it happened to leave the two marginals
    merely unequal rather than swapped outright.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    home_keys, home_probs = joint.team_marginal(scores, "home")
    away_keys, away_probs = joint.team_marginal(scores, "away")
    e_home = math.fsum(k * p for k, p in zip(home_keys, home_probs))
    e_away = math.fsum(k * p for k, p in zip(away_keys, away_probs))
    assert (e_home - e_away) == pytest.approx(_FLOOR_MARGIN_MEAN, abs=1e-6)


def test_score_joint_floor_shifts_the_total_marginal_upward_when_it_bites_hard():
    """TRAP 2, made an assertion. At margin_mean=24.0 against total_mean=10.0
    the floor is not a rounding correction: measured, the drift is +20.96
    points, because most of the margin support needs a total the given
    total_mean sits nowhere near.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    drift = joint.total_marginal_drift(scores, _FLOOR_TOTAL_MEAN)
    assert drift == pytest.approx(20.9621, abs=0.01)
    assert drift > 15.0  # not a rounding correction


def test_score_joint_total_marginal_drift_is_confirmed_by_an_independent_implementation():
    """Cross-checked against `_reference_total_marginal_drift`, a SECOND
    implementation sharing no arithmetic with `score_joint` /
    `total_marginal` / `total_marginal_drift`. Deleting the floor from
    `lattice_cells` would move both readings together and this test alone
    would not catch it — Task 1's own mutation sweep already covers that
    function; what this catches is `score_joint` drifting from the
    construction its own docstring specifies.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    drift = joint.total_marginal_drift(scores, _FLOOR_TOTAL_MEAN)
    reference = _reference_total_marginal_drift(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    assert drift == pytest.approx(reference, abs=1e-9)


def test_total_marginal_is_not_total_pmf():
    """THE CLAIM `score_joint`'s own docstring makes explicit: the total
    marginal is `total_pmf` SHIFTED, not `total_pmf` itself. If `total_
    marginal` ever collapsed to returning `total_pmf(total_mean, total_shape)`
    unchanged — dropping the floor's renormalisation entirely — this is what
    would catch it.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    joint_totals, joint_probs = joint.total_marginal(scores)
    plain_totals, plain_probs = total_distribution.total_pmf(
        _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    assert joint_totals != plain_totals or any(
        abs(a - b) > 1e-6 for a, b in zip(joint_probs, plain_probs)
    )


def test_score_joint_conditional_within_a_row_is_proportional_to_total_pmf():
    """PINS `total_pmf` AS THE SINGLE SOURCE OF TRUTH FOR THE TOTAL'S SHAPE —
    the claim `score_joint`'s own docstring makes, and nothing before this
    test exercised: every other fixture in this file uses
    `total_distribution.flat_shape`, so a mutation that swaps the
    `total_shape` reaching `total_pmf` for
    `TotalShape(sigma=ts.sigma, kappa=(1.0,)*KEY_SPAN)` — keeping dispersion,
    discarding the entire key-number tilt — left the full 1,550-test suite
    green (review of 2026-09-09).

    WITHIN ONE MARGIN ROW, ``P(T=t | M=m)`` must be exactly `total_pmf`'s own
    probabilities at the reachable totals, renormalised — nothing else, and
    in particular not flattened. That means
    ``p(cell) / p_margin == total_pmf[t] / sum(total_pmf[t'] for reachable t')``
    for every reachable total in every row, checked here against
    `_TILTED_TOTAL_SHAPE` rather than the flat shape every other test in this
    file builds its joint from.

    Rows where `margin_pmf` gives the margin exactly 0.0 probability (the
    deep tail, where the float underflows to zero) are skipped: the ratio is
    0/0 there, which is undefined rather than wrong.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _TILTED_TOTAL_MEAN, _TILTED_TOTAL_SHAPE
    )
    totals, total_probs = total_distribution.total_pmf(
        _TILTED_TOTAL_MEAN, _TILTED_TOTAL_SHAPE
    )
    total_lookup = dict(zip(totals, total_probs))
    margins, margin_probs = distribution.margin_pmf(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE
    )
    p_margin = dict(zip(margins, margin_probs))

    rows: dict[int, list[tuple[int, float]]] = {}
    for home, away, prob in zip(scores.home, scores.away, scores.probs):
        rows.setdefault(home - away, []).append((home + away, prob))

    checked = 0
    tilted_totals_seen = 0
    for margin, cells in rows.items():
        if p_margin[margin] == 0.0:
            continue
        reachable = [total for total, _ in cells]
        row_mass = math.fsum(total_lookup[total] for total in reachable)
        for total, prob in cells:
            expected_ratio = total_lookup[total] / row_mass
            actual_ratio = prob / p_margin[margin]
            assert actual_ratio == pytest.approx(expected_ratio, rel=1e-9)
            checked += 1
            if total in (44, 37, 41, 47, 51):
                tilted_totals_seen += 1

    # Not vacuous: the tilted totals must actually appear in what was checked.
    assert checked > 0
    assert tilted_totals_seen > 0


def test_score_joint_totals_reachable_at_an_odd_margin_match_lattice_cells_exactly():
    """TRAP 3, made an assertion. margin=23 is ODD and carries real mass
    (p=0.0440) under this fixture, so a parity check written against the
    wrong operand (`total % 2 == 0` instead of `total % 2 == margin % 2`)
    would misclassify every cell built from it.
    """
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    totals = list(range(0, total_distribution.TOTAL_SUPPORT + 1))
    expected = set(joint.lattice_cells(23, totals))
    actual = {home + away for home, away in zip(scores.home, scores.away)
              if home - away == 23}
    assert actual == expected
    assert len(actual) > 0
    assert all(total % 2 == 1 for total in actual)


def test_score_joint_raises_on_a_margin_with_zero_reachable_mass():
    """MINOR 4's own hazard: a non-empty `lattice_cells` result can still
    carry zero probability mass. Guarded explicitly in `score_joint`, which
    must raise rather than divide by it — the division would otherwise raise
    `ZeroDivisionError` on its own, uninformatively, or silently produce a
    NaN that compares False against every later threshold.
    """
    with pytest.raises(ValueError, match=r"margin=-80"):
        joint.score_joint(
            _ZERO_MASS_MARGIN_MEAN, _ZERO_MASS_MARGIN_SHAPE,
            _ZERO_MASS_TOTAL_MEAN, _ZERO_MASS_TOTAL_SHAPE,
        )


def test_score_joint_zero_mass_error_names_both_means():
    """The error must name what a caller needs to diagnose it: the means, not
    just the margin — a bare `ZeroDivisionError` would name neither.
    """
    with pytest.raises(ValueError, match=r"margin_mean=0\.0.*total_mean=40\.0"):
        joint.score_joint(
            _ZERO_MASS_MARGIN_MEAN, _ZERO_MASS_MARGIN_SHAPE,
            _ZERO_MASS_TOTAL_MEAN, _ZERO_MASS_TOTAL_SHAPE,
        )


def test_score_joint_propagates_the_margin_pmf_mean_guard():
    """`score_joint` takes no shortcut around `margin_pmf`'s own validation:
    a mean outside `distribution.SUPPORT` must still raise, unchanged, rather
    than being caught and re-reported as a `score_joint`-specific failure.
    """
    with pytest.raises(ValueError, match="support"):
        joint.score_joint(500.0, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN,
                          _FLOOR_TOTAL_SHAPE)


def test_score_joint_propagates_the_total_pmf_mean_guard():
    """The same pass-through for `total_pmf`'s guard: a negative total mean
    is outside `total_pmf`'s own support and must still raise.
    """
    with pytest.raises(ValueError, match="support"):
        joint.score_joint(_FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, -5.0,
                          _FLOOR_TOTAL_SHAPE)


def test_team_marginal_raises_on_an_invalid_side():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    with pytest.raises(ValueError, match="side must be 'home' or 'away'"):
        joint.team_marginal(scores, "bogus")


def test_team_marginal_home_side_sums_to_one():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    _, probs = joint.team_marginal(scores, "home")
    assert math.fsum(probs) == pytest.approx(1.0)


def test_team_marginal_away_side_sums_to_one():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    _, probs = joint.team_marginal(scores, "away")
    assert math.fsum(probs) == pytest.approx(1.0)


def test_margin_marginal_sums_to_one():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    _, probs = joint.margin_marginal(scores)
    assert math.fsum(probs) == pytest.approx(1.0)


def test_total_marginal_sums_to_one():
    scores = joint.score_joint(
        _FLOOR_MARGIN_MEAN, _FLOOR_MARGIN_SHAPE, _FLOOR_TOTAL_MEAN, _FLOOR_TOTAL_SHAPE
    )
    _, probs = joint.total_marginal(scores)
    assert math.fsum(probs) == pytest.approx(1.0)
