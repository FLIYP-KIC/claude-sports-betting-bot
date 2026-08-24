"""Every margin market, as an integration of ONE distribution.

SPEC INVARIANT 2: "ML / spread / total / team totals are integrations of the
same distribution. Never separate models." So the moneyline price and the
spread price cannot disagree — not because they are checked against each other
afterwards, but because they are the same sum with a different cut point. The
consistency assertions in the tests exist anyway, because "by construction" is
a claim until something fails when it stops being true.

THE SIGN CONVENTION IS NFLVERSE'S, END TO END. `result` is home minus away, and
`spread_line` is POSITIVE when the home team is favoured — so a home bet covers
when ``margin > line`` at every line, favourite or dog, and no branch anywhere
needs to know which. Carrying the books' own convention (a favourite quoted at
-3) into the model would have introduced exactly one place where a sign had to
be flipped, which is one place too many.

A PUSH IS NOT A LOSS. It is reachable only at an integer line, it is precisely
the key-number mass this phase exists to model, and folding it into a loss
would charge the model for the thing it got right. `SpreadPrice` gives it its
own field, and `scoring.log_loss` refuses an outcome outside {0, 1} so a caller
cannot quietly forget to exclude the pushed games.

WHAT IS NOT HERE. Totals, team totals, and anything needing the joint over
(home_score, away_score) — those need a total MEAN, which P2 never built, and
they are P3b. Odds conversion, devigging and edge are P4: this module returns
PROBABILITIES, never prices in American odds, because a probability is the
thing that is model output and an odds quote is the thing a book says.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from .scoring import validated_distribution


@dataclass(frozen=True)
class SpreadPrice:
    """A THREE-way price. A push is not a loss and is not folded into one."""

    cover: float
    push: float
    fail: float

    def __post_init__(self) -> None:
        total = self.cover + self.push + self.fail
        if abs(total - 1.0) > 1e-9:
            raise ValueError(
                f"cover {self.cover!r} + push {self.push!r} + fail "
                f"{self.fail!r} = {total!r}, not 1.0. The three outcomes are "
                "exhaustive and mutually exclusive; anything else means a "
                "region of the support was counted twice or not at all."
            )


def _cut(support: Sequence[float], probs: Sequence[float],
         line: float) -> tuple[float, float, float]:
    """Mass strictly above ``line``, exactly at it, and strictly below it."""
    above = math.fsum(p for m, p in zip(support, probs) if m > line)
    at = math.fsum(p for m, p in zip(support, probs) if m == line)
    below = math.fsum(p for m, p in zip(support, probs) if m < line)
    return above, at, below


def _checked_line(support: Sequence[float], line: float) -> None:
    if not math.isfinite(line):
        raise ValueError(
            f"line is {line!r}. Every comparison against it is False, so the "
            "price comes back 0/0/0 and SpreadPrice raises one step later "
            "about a total that is not 1."
        )
    lo, hi = support[0], support[-1]
    if not lo <= line <= hi:
        raise ValueError(
            f"line {line} is outside the support [{lo}, {hi}], so the price is "
            "0 or 1 by truncation rather than by the model. Returning it "
            "silently would quote an alternate line the distribution cannot "
            "actually express."
        )


def spread_price(support: Sequence[int], probs: Sequence[float],
                 line: float) -> SpreadPrice:
    """P(home covers), P(push), P(home fails) at ``line``.

    ``line`` follows nflverse: positive means the home team is favoured by that
    many points. Home covers iff ``margin > line``, which holds for a favourite
    and a dog alike.
    """
    x, p = validated_distribution(support, probs)
    _checked_line(x, line)
    above, at, below = _cut(x, p, line)
    return SpreadPrice(cover=above, push=at, fail=below)


def moneyline(support: Sequence[int],
              probs: Sequence[float]) -> tuple[float, float, float]:
    """``(home win, away win, tie)`` — the spread price at a line of zero.

    THE TIE IS RETURNED, NEVER SPLIT. NFL ties run around 0.2% of games, and
    folding them into either side is a silent 0.2% error on every moneyline
    price. The caller decides what to do with a market that voids on a tie
    versus one that does not; this does not decide for it.
    """
    price = spread_price(support, probs, 0.0)
    return price.cover, price.fail, price.push


def teaser_gain(support: Sequence[int], probs: Sequence[float],
                line: float, points: float) -> float:
    """Cover probability GAINED by moving ``line`` ``points`` toward the home bet.

    Exactly ``P(line - points < M <= line)``, which is where the key numbers
    pay: teasing a line through 3 buys far more than teasing it through 9, and
    that difference is the entire reason spec 4.3 forbids a Normal.
    """
    if not math.isfinite(points):
        raise ValueError(f"points is {points!r}.")
    if points <= 0.0:
        raise ValueError(
            f"points={points} does not move the line toward the home bet. A "
            "zero or negative tease is a different bet — buying points AWAY "
            "from yourself — and returning a negative 'gain' for it would read "
            "as a tease that lost value."
        )
    # NO LINE OR DISTRIBUTION CHECK HERE. Both spread_price calls below make
    # exactly the same checks, so a copy at this level is unreachable —
    # measured by mutation 2026-08-24: deleting the range check on the TEASED
    # line left the full suite green, because the inner call had already
    # raised. Two code paths enforcing one rule drift, and the drift is silent
    # in the direction that matters; MASTER_NOTES records the same lesson from
    # install_launchd.sh's LABELS array. Derive the second from the first, or
    # do not have a second.
    return (spread_price(support, probs, line - points).cover
            - spread_price(support, probs, line).cover)
