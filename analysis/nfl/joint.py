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

from collections.abc import Sequence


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
