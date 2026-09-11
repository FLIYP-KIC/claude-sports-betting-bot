"""Team totals, the game total, and the moneyline — more cuts of the one joint.

SPEC INVARIANT 2: "ML / spread / total / team totals are integrations of the
same distribution. Never separate models." `markets.py` already integrates
the margin PMF for the spread and the moneyline; this module integrates the
SAME kind of cut over the marginals `joint.py` derives from a `ScoreJoint` —
`team_marginal` for a team total, `total_marginal` for the game total, and
`margin_marginal` for a moneyline that agrees with the joint it was built
from rather than one computed independently.

EVERY FUNCTION HERE IS A THIN WRAPPER OVER `markets.spread_price` /
`markets.moneyline`. An alternate total is the same cut at a different
number, so there is no `alt_total_price` and no `alt_team_total_price` — see
`markets.teaser_gain`'s own docstring for what a second cut implementation
cost when P3 tried one: "Two code paths enforcing one rule drift, and the
drift is silent in the direction that matters."

WHY A HOME/AWAY SWAP NEEDS A LOPSIDED FIXTURE TO CATCH. At margin_mean=0 the
home and away marginals are NUMERICALLY IDENTICAL — `team_marginal(scores,
"home")` and `team_marginal(scores, "away")` return the same numbers — so a
`side` argument silently swapped inside `team_total_price` prices identically
either way and no fixture built around a pick'em game can see the bug. Every
test that relies on `side` distinguishing the two teams uses a fixture with a
real margin mean for exactly that reason.
"""
from __future__ import annotations

from . import markets
from .joint import ScoreJoint, margin_marginal, team_marginal, total_marginal
from .markets import SpreadPrice


def team_total_price(joint: ScoreJoint, side: str, line: float) -> SpreadPrice:
    """P(over), P(push), P(under) for one team's score at ``line``.

    REUSES `SpreadPrice` rather than defining a parallel three-way type. A push
    is not a loss here either — it is reachable at every integer line, team
    totals are quoted at integers constantly, and folding it into a loss would
    charge the model for the thing it got right.

    ``side`` is "home" or "away" and is validated rather than defaulted. A
    silent default would price the wrong team on a caller's typo, and the two
    marginals are NOT interchangeable: they differ whenever ``margin_mean !=
    0``, in the direction of the favourite — home OR away, roughly half of
    NFL games have a road favourite. That asymmetry is the only thing
    distinguishing them, which is exactly why a fixture with a margin mean of
    zero cannot catch a swap — see the fixture note.
    """
    return markets.spread_price(*team_marginal(joint, side), line)


def total_price(joint: ScoreJoint, line: float) -> SpreadPrice:
    """P(over), P(push), P(under) for the GAME total at ``line``.

    An alternate total is this SAME call at a different ``line`` — there is
    no separate `alt_total_price`. The only content beyond `spread_price`
    itself is picking `total_marginal` over a team's AND over `total_pmf`,
    which is why the tests check that choice specifically rather than
    trusting a one-line body.

    `total_marginal` is NOT `total_pmf`: `joint.total_marginal_drift` measured
    +0.5846 points of E[T] drift between them on a home-favoured-by-3,
    total-45 game, which moves a 44.5 line's over probability by +0.0148 —
    `total_pmf` is not this function's pricing path.
    """
    return markets.spread_price(*total_marginal(joint), line)


def moneyline(joint: ScoreJoint) -> tuple[float, float, float]:
    """``(home win, away win, tie)`` off the joint's own margin marginal.

    `markets.moneyline` already IS the spread price at a line of zero; this
    hands it `margin_marginal(joint)` — the margin PMF reconstructed from the
    joint's own cells — rather than a fresh `margin_pmf` call, so a caller
    holding only a `ScoreJoint` gets a moneyline that is provably the SAME
    joint's, not a second, independently-built one that could disagree with
    it.
    """
    return markets.moneyline(*margin_marginal(joint))
