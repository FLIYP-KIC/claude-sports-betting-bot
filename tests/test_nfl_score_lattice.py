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

import pytest

from analysis.nfl import joint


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
    empty list, not an error: `total_pmf` and `margin_pmf` already raise on a
    mean outside their own support, so a caller handing this an out-of-range
    margin has already been caught upstream.
    """
    assert joint.lattice_cells(50, [0, 10, 20, 40]) == []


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
        assert z > 0.0, f"margin={margin} reaches no total in this fixture"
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
    if cov == 0.0:
        return 0.0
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
