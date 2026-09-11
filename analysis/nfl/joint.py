"""The score lattice: what arithmetic alone says about (home_score, away_score).

P3b-2 builds the joint over the two team scores as ``P(M) * P(T | M)`` —
margin first, then total conditioned on it. Before any of that is fitted,
Task 1 measures the lattice the two marginals are forced to share.

``total + margin = 2 * home`` is an identity, not a modelling choice, and it
carries two consequences for which totals can accompany a given margin:

  * PARITY. ``total`` and ``margin`` must agree mod 2, because ``2 * home`` is
    always even. The P3b plan recorded this one.

  * THE FLOOR. Both scores are non-negative, so ``home = (total + margin) / 2``
    and ``away = (total - margin) / 2`` both being ``>= 0`` forces
    ``total >= abs(margin)`` — a 30-point win cannot happen in a 20-point game.
    The P3b plan missed this one, and it is the constraint with teeth: parity
    merely halves the support at every margin, symmetrically, while the floor
    truncates the total's LOW tail exactly where ``abs(margin)`` is large,
    which is asymmetric and therefore moves the conditional mean.

``lattice_cells`` is the one function that knows this, so the fitter (which
must not spend probability mass on a lattice point that cannot occur) and the
pricing path (which must not price one) read the identical rule.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .distribution import MarginShape, margin_pmf
from .team_score import TeamScoreShape
from .total_distribution import TotalShape, expected_total, total_pmf


def lattice_cells(margin: int, totals: Sequence[int]) -> list[int]:
    """The totals reachable alongside ``margin``: same parity, and at least |margin|.

    BOTH CONDITIONS ARE ARITHMETIC, NOT MODELLING. ``total + margin = 2*home``
    forces shared parity, and both scores being non-negative forces
    ``total >= abs(margin)`` — a 30-point win cannot happen in a 20-point game.
    The P3b plan recorded the first and missed the second, and the second is the
    one with teeth: parity merely halves the support, while the floor truncates
    ASYMMETRICALLY and therefore MOVES the conditional. Measured in the probe of
    2026-09-09, that shift is +0.6022 points of expected total at a neutral game.

    One function, called by the fitter and the pricing path alike, for the reason
    `total_distribution.key_index` is a function: two implementations of one
    rule drift, and the drift is silent in the direction that matters.
    """
    threshold = abs(margin)
    return [total for total in totals if total % 2 == margin % 2 and total >= threshold]


@dataclass(frozen=True)
class ScoreJoint:
    """P(home_score, away_score), as P(M) * P(T | M) on the parity lattice.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD, again, but the field that is
    absent is different from P3's and P3b-1's. Both means arrive already fitted
    from `margin.predict()` and `total.predict()`, so location is guarded
    upstream and there is nothing here for a shape to smuggle. What this object
    can silently lose instead is its own IDENTITY as a joint: if the margin
    marginal drifts from the `margin_pmf` it was built from, then the moneyline
    priced through `markets.py` and the moneyline implied by these scores
    disagree, and nothing anywhere says so.

    So the invariant that is TESTED is `margin_marginal()` reproducing
    `margin_pmf` to 1e-12. REVISED 2026-09-09: an earlier version of this
    docstring claimed the invariant also fails on the floor applied to the
    margin rather than the total, and on a parity test written against 0
    rather than against the margin. Measured, it does not — it PASSES both
    unchanged. The reason is general: per-row renormalisation forces every
    margin row to sum to exactly `p_margin` BY CONSTRUCTION, for ANY
    reachability rule that leaves the row with positive mass, so the
    invariant is blind to the reachability rule and to the conditional's
    shape entirely. It sees only two classes of bug — normalisation that is
    not per-row, and a home/away derivation that does not invert to the
    margin. Measured 2026-09-09: a conditional renormalised over the wrong
    axis moves the margin marginal by 0.04-0.07, against a baseline of
    1e-18 / 1e-19 — the one failure mode this invariant actually catches.
    The other two are caught elsewhere, by
    `test_score_joint_every_cell_total_is_a_lattice_cell_of_its_own_margin`
    and the odd-margin trap, not by this one. The probe of 2026-09-09 reached
    1.08e-19 on the correct implementation, so the tolerance is seven orders
    of magnitude looser than the achievable error — for the mode it does
    catch.

    THERE IS NO LINE FIELD AND NO MARKET FIELD. A joint handed a book's number
    has nowhere to put it.
    """

    home: tuple[int, ...]
    away: tuple[int, ...]
    probs: tuple[float, ...]


def score_joint(
    margin_mean: float,
    margin_shape: MarginShape,
    total_mean: float,
    total_shape: TotalShape,
) -> ScoreJoint:
    """The joint, built as P(M) * P(T | M) — NOT by coupling two marginals.

    THE DECOMPOSITION IS THE POINT, and the alternative is not merely worse but
    INFEASIBLE. Fitting `margin_pmf` and `total_pmf` independently and then
    asking for a joint with both as its marginals is unsatisfiable: T and M
    share parity as a theorem, so any valid joint has P(M odd) = P(T odd)
    exactly, and two independently fitted PMFs generically disagree about that.
    A naive coupling would normalise the contradiction away and return something
    that reads like a distribution.

    Conditioning makes parity automatic instead of a constraint to satisfy, and
    keeps P3's margin PMF as the margin marginal EXACTLY, so the two phases
    cannot disagree about the same quantity.

    THE TOTAL MARGINAL IS NOT `total_pmf`, and it cannot be. The floor truncates
    low totals at large |margin| and renormalisation pushes the rest up, so the
    total marginal is `total_pmf` SHIFTED — by +0.6022 points at a neutral game
    in the probe of 2026-09-09. `total_pmf` remains the single source of truth
    for the total's SHAPE; the drift is a measured quantity with a name, not a
    discrepancy for a later reader to trip over. See `total_marginal_drift`.
    """
    margins, margin_probs = margin_pmf(margin_mean, margin_shape)
    totals, total_probs = total_pmf(total_mean, total_shape)
    total_lookup = dict(zip(totals, total_probs))

    homes: list[int] = []
    aways: list[int] = []
    probs: list[float] = []
    for margin, p_margin in zip(margins, margin_probs):
        reachable = lattice_cells(margin, totals)
        mass = math.fsum(total_lookup[total] for total in reachable)
        if not mass > 0.0:
            raise ValueError(
                f"margin={margin} (P(M={margin})={p_margin!r}) reaches no "
                f"total with positive mass, at margin_mean={margin_mean!r}, "
                f"total_mean={total_mean!r}. Dividing by that mass would "
                "produce NaN or an infinity that still sums to something and "
                "still reads like a distribution."
            )
        for total in reachable:
            homes.append((total + margin) // 2)
            aways.append((total - margin) // 2)
            probs.append(p_margin * total_lookup[total] / mass)
    return ScoreJoint(home=tuple(homes), away=tuple(aways), probs=tuple(probs))


def margin_marginal(scores: ScoreJoint) -> tuple[list[int], list[float]]:
    """P(M), reconstructed from ``scores`` by grouping on ``home - away``.

    NOT the ``margin_probs`` `score_joint` happened to compute from — this
    walks the joint's own cells, so a bug that drifts the joint away from the
    margin PMF it was built from shows up here rather than being reflected
    back at itself.
    """
    grouped: dict[int, list[float]] = {}
    for home, away, prob in zip(scores.home, scores.away, scores.probs):
        grouped.setdefault(home - away, []).append(prob)
    margins = sorted(grouped)
    return margins, [math.fsum(grouped[margin]) for margin in margins]


def total_marginal(scores: ScoreJoint) -> tuple[list[int], list[float]]:
    """P(T), reconstructed from ``scores`` by grouping on ``home + away``."""
    grouped: dict[int, list[float]] = {}
    for home, away, prob in zip(scores.home, scores.away, scores.probs):
        grouped.setdefault(home + away, []).append(prob)
    totals = sorted(grouped)
    return totals, [math.fsum(grouped[total]) for total in totals]


def team_marginal(scores: ScoreJoint, side: str) -> tuple[list[int], list[float]]:
    """P(home_score) or P(away_score), by grouping the joint on that side alone."""
    if side == "home":
        team_scores = scores.home
    elif side == "away":
        team_scores = scores.away
    else:
        raise ValueError(f"side must be 'home' or 'away', got {side!r}.")
    grouped: dict[int, list[float]] = {}
    for value, prob in zip(team_scores, scores.probs):
        grouped.setdefault(value, []).append(prob)
    keys = sorted(grouped)
    return keys, [math.fsum(grouped[key]) for key in keys]


def total_marginal_drift(scores: ScoreJoint, given_mean: float) -> float:
    """``E[T]`` under the joint's own total marginal, minus the mean it was given.

    Positive because the floor truncates the total's LOW tail at large |margin|
    and renormalisation pushes the rest up — see `score_joint`. Not the same
    quantity as `total_pmf`'s own truncation-at-zero drift, which is smaller and
    already recorded in `total_distribution.expected_total`; this measures the
    combination the joint actually produces.

    THAT SIGN IS NOT UNCONDITIONAL. True across every realistic NFL combination
    measured (Task 1's game set: min +0.0378 across 459 combinations), it flips
    negative once `total_mean` climbs into the 70s, where `total_pmf`'s
    truncation at the UPPER support edge (`total_distribution.TOTAL_SUPPORT`)
    outweighs the floor's own upward push. Measured on the probe fixture
    (margin_mean=0.0, `shipped_shape().shape_for(0.0)`, `flat_shape(13.7128)`):
    the sign flips between total_mean 73 and 74, and the drift is -0.0658 at
    80, -1.9288 at 100 and -10.6618 at 120. Unreachable for NFL as a MEAN —
    the record total is 106, but a mean forecast of 80 is not a thing this
    model or any market produces — stated so a caller who does feed this an
    out-of-domain mean does not read the sign as a bug.
    """
    totals, probs = total_marginal(scores)
    return expected_total(totals, probs) - given_mean


def tilt_team_scores(scores: ScoreJoint, shape: TeamScoreShape) -> ScoreJoint:
    """``scores`` with `shape` applied to each cell, renormalised WITHIN each
    margin row — never globally.

    THE TWO WAYS TO APPLY A TEAM-SCORE TILT ARE NOT EQUIVALENT, and only one
    of them may relax the margin-marginal invariant Task 2 established. A
    tilt applied to every cell and then renormalised OVER THE WHOLE JOINT
    changes how much mass each margin row keeps relative to the others —
    home=17/away=0 (margin +17, a common score) and home=10/away=7 (margin
    +3, also common) draw different `kappa(home) * kappa(away)` products, so
    a global renormalisation redistributes mass BETWEEN rows, and
    `margin_marginal(scores)` stops reproducing `margin_pmf`. That is
    precisely the invariant `score_joint`'s own docstring says may not be
    relaxed for this task under any circumstance.

    Renormalising WITHIN each row instead cannot move mass between rows at
    all: every row's total is fixed at whatever `score_joint` already gave
    it (`p_margin` for that margin, by construction — see `score_joint`'s own
    per-row renormalisation, which this mirrors one level up), and only the
    SHAPE of each row changes. `margin_marginal` is therefore preserved
    EXACTLY, to floating-point tolerance, for ANY `TeamScoreShape` that
    leaves every row with positive mass — the same argument `ScoreJoint`'s
    own docstring makes about the reachability rule being invisible to that
    invariant, one level further from where it is generated.

    ``kappa(home) * kappa(away)``, not one team's score alone: BOTH scores in
    a cell are team scores, and a shape that only read one side would need a
    field to say which — the field `TeamScoreShape` does not carry, by the
    same leak-guard argument as its own docstring.
    """
    rows: dict[int, list[int]] = {}
    for index, (home, away) in enumerate(zip(scores.home, scores.away)):
        rows.setdefault(home - away, []).append(index)

    tilted_probs = [0.0] * len(scores.probs)
    for margin, indices in rows.items():
        row_mass = math.fsum(scores.probs[i] for i in indices)
        if row_mass == 0.0:
            # THE ROW ARRIVED EMPTY, so there is nothing for the tilt to
            # annihilate and nothing to renormalise. `margin_pmf` underflows
            # its far tails to EXACTLY 0.0 — 13 of 161 margins at a mean of
            # +40 — and `score_joint` emits those rows without complaint. So
            # falling through to the guard below would reject a joint this
            # module itself produced, and blame the `TeamScoreShape` for a row
            # that carried no mass before the shape was ever consulted.
            # Measured 2026-09-09: the spurious raise began at a margin mean
            # of ~26.87 against a largest real |predicted| of 21.99 — latent,
            # but the tilt tests' own fixture sits at 24.0, three points away.
            continue
        tilted = [
            scores.probs[i] * shape.multiplier(scores.home[i])
            * shape.multiplier(scores.away[i])
            for i in indices
        ]
        tilted_mass = math.fsum(tilted)
        if not tilted_mass > 0.0:
            raise ValueError(
                f"margin={margin} tilts to zero mass under this "
                "TeamScoreShape. Renormalising by dividing by that mass "
                "would produce NaN or an infinity that still sums to "
                "something and still reads like a distribution."
            )
        for index, value in zip(indices, tilted):
            tilted_probs[index] = value * row_mass / tilted_mass
    return ScoreJoint(home=scores.home, away=scores.away, probs=tuple(tilted_probs))
