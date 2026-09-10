"""The team-score tilt: a multiplier on ONE team's score, carrying no location.

P3b-2 Task 1 measured that the flat joint (shipped margin tilt, flat total)
places 2.3146% of its holdout team-score mass on values that occurred ZERO
times in the tuning window -- nine times the pre-registered 0.25% gate. This
module is the tilt that gate mandated. `team_score_fit.fit_team_tilt` fits it
on TUNE; `joint.tilt_team_scores` applies it to a `ScoreJoint`, per margin row,
so that `joint.margin_marginal` is unaffected by construction -- see that
function's docstring for why the renormalisation must be per-row rather than
global. WHETHER IT SHIPS is a HOLDOUT CRPS question, answered in MASTER_NOTES,
not in this module: see 2026-09-09, P3b-2 Task 5.

THE SAME STRUCTURAL FORM AS `total_distribution.TotalShape`. `TeamScoreShape`
carries `kappa` and NOTHING ELSE -- no mean, no location, no market line, no
side (home/away). A team score does not have a "direction" the way a margin
does, so there is no sign to guard against; what there IS to guard against is
a location leaking in as an additive offset, and there is nowhere here to put
one. `key_index` mirrors `total_distribution.key_index` exactly -- clamped at
both ends of a measured range -- because it is the same problem (a one-sided,
right-skewed, non-negative quantity) solved the same way.

THE DOMAIN, MEASURED RATHER THAN GUESSED. Over EVAL (`backtest.total_games`,
2002-2025, REG weeks 2+, n=5,840 games, 11,680 team-score draws): scores with
at least 30 draws span 0 to 48 (42 of the 49 integers in that range qualify;
above 48 and everywhere below 0 the per-value sample is noise). The same
30-draws threshold `total_distribution.py` used for its own 2002-2025 count,
carried over unchanged -- team-score draws run 2x a game count rather than 1x,
so 30 is a slightly looser bar here than it was there, stated rather than
hidden. `KEY_LOW=0`, not some positive floor: a shutout (score 0) is the
STRONGEST key number measured against a Normal fit to the team-score mean/sd
-- freq 1.224%, lift 3.39x, rank 1 of 49, just ahead of score 3's 3.20x --
and clamping it away would discard the tilt's single best-evidenced entry.

RANK AND FIGURE MUST COME FROM THE SAME BASELINE, and the first version of
this docstring said "SECOND-STRONGEST ... 3.39x", which took the rank from one
baseline and the number from another. Against a LOCAL-WINDOW baseline instead
of a Normal, score 0 is 2.33x and score 3 is 2.49x, so 0 ranks second there
and both fall below the margin's own 2.83x. The lift metric is baseline-
sensitive by about 30% and this module does not depend on which baseline wins:
`fit_team_tilt` uses neither, fitting against the flat joint's own per-game
expected marginal. Corrected in review 2026-09-09 -- the same trap Task 1's
review named one module over.

THE TRAP THIS MODULE EXISTS TO NOT FALL INTO: A SINGLE POINT IS ARITHMETICALLY
IMPOSSIBLE AND MUST NEVER BE TREATED LIKE AN UNOBSERVED-BUT-LEGAL SCORE.
No NFL scoring sequence sums to exactly 1 -- the only 1-point play, the extra
point, requires a preceding touchdown, so `count(1) = 0` of 11,680 EVAL
team-score draws is a STRUCTURAL zero, true by the rules of the game rather
than by what happened to occur in this sample. Four is a different animal:
two safeties sum to it (2 + 2 = 4) and safeties DO occur in this record
(`count(2) = 1`, `count(5) = 5`), so 4 is legal and merely never drawn in
11,680 tries -- `count(4) = 0` is a SAMPLING fact, not a rule of football.

A gate that clamps score 4 to zero probability because it was unobserved would
be a modelling error, not a correction: zero probability on a legal outcome
means a bet on it can never be priced, and the first future occurrence makes
the model infinitely surprised (an unbounded CRPS contribution and an
undefined log-likelihood). So the two get DIFFERENT treatment, structurally
rather than by convention a caller could forget:

  * `IMPOSSIBLE_SCORE = 1` is not a fitted parameter. `TeamScoreShape.
    __post_init__` REQUIRES `kappa[key_index(1)] == 0.0` exactly, on every
    instance this module can construct -- there is no way to build a
    `TeamScoreShape` that assigns team score 1 positive probability, fitted or
    flat, because the fact it guards is about the rules of football, not about
    what a fit happened to estimate.

  * Every OTHER legal score is required to carry `kappa > 0.0` STRICTLY --
    not merely `>= 0.0`, which is what `TotalShape`'s own guard allows (a
    total may legitimately carry a fitted zero if the fit says so; a team
    score coming back at exactly 0.0 for anything other than the one
    structural exception is exactly the "unobserved treated as impossible"
    failure this module is built to refuse). `flat_team_shape` keeps this
    property too: it is the untilted model MINUS the one structural fact,
    not the untilted model unconditionally.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# The measured range: EVAL team-score draws (backtest.total_games, 2002-2025,
# REG weeks 2+, n=11,680) carrying at least 30 of them span 0..48. See the
# module docstring for the full measurement and why 30 is reused rather than
# re-derived.
KEY_LOW = 0
KEY_HIGH = 48
KEY_SPAN = KEY_HIGH - KEY_LOW + 1

# The one team score no NFL sequence can sum to. Not a fitted quantity -- see
# the module docstring's trap section. `TeamScoreShape.__post_init__` enforces
# `kappa[key_index(IMPOSSIBLE_SCORE)] == 0.0` on every instance.
IMPOSSIBLE_SCORE = 1


def key_index(score: int) -> int:
    """Position of ``score`` in the key profile, clamped to both ends.

    Mirrors `total_distribution.key_index` exactly, for the identical reason
    that function is a function and not an inline expression: the fitter and
    `joint.tilt_team_scores` must agree about what each entry means, or one
    ends up fitted against a different rule than it is priced with -- see
    `total_distribution.key_index`'s own docstring for the cost measured when
    two copies of a folding rule drifted.

    The LOWER clamp is a structural no-op for a team score (which is never
    negative -- `joint.score_joint`'s own cells guarantee it), kept anyway so
    this function has the exact same two-sided shape as its total counterpart
    rather than a one-sided special case that reads like a different rule.
    """
    return min(max(int(score), KEY_LOW), KEY_HIGH) - KEY_LOW


@dataclass(frozen=True)
class TeamScoreShape:
    """A multiplier on ONE team's score, indexed by the score's own value.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD, the same argument `TotalShape`
    and `MarginShape` both make. There is no mean here and no side (home or
    away) -- `joint.tilt_team_scores` applies the SAME shape to both teams'
    scores in a cell (`kappa(home) * kappa(away)`), because both are team
    scores and a shape that could tell them apart would need a field for
    which one it was looking at, which is exactly the field this object does
    not carry.

    `kappa[key_index(s)]` multiplies the probability of a team scoring
    exactly ``s``, with both end entries covering everything beyond them
    (below 0 is a structural no-op; above KEY_HIGH is "KEY_HIGH or more", the
    same convention `total_distribution.TotalShape` uses). Scale is absorbed
    by `joint.tilt_team_scores`'s per-row renormalisation, so only the RATIOS
    between entries carry meaning -- all-1.0 is no tilt, and so is all-7.3,
    with the one exception below.

    THE ONE EXCEPTION IS STRUCTURAL, NOT A RATIO. `kappa[key_index(
    IMPOSSIBLE_SCORE)]` must be EXACTLY 0.0 -- see the module docstring's trap
    section. Every OTHER entry must be STRICTLY POSITIVE, which is a TIGHTER
    guard than `TotalShape` carries (that object permits an individual `kappa`
    entry of exactly 0.0 for a total the fit found no evidence for; this one
    does not, because "no evidence yet" and "cannot happen" are different
    facts about a legal team score and only the second may ever read as zero).
    """

    kappa: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.kappa) != KEY_SPAN:
            raise ValueError(
                f"kappa has {len(self.kappa)} entries; the profile spans "
                f"{KEY_LOW}..{KEY_HIGH}, so it needs {KEY_SPAN}. A short "
                "profile would silently leave the tilt at whatever the last "
                "entry happens to be for every score past it, rather than "
                "raising."
            )
        for index, value in enumerate(self.kappa):
            if not math.isfinite(value):
                raise ValueError(
                    f"kappa[{index}] (score {index + KEY_LOW}) is {value!r}, "
                    "which is not finite."
                )
            if value < 0.0:
                # MUTATION-TESTED 2026-09-09 AND FOUND REDUNDANT WITH THE
                # TWO LOOPS BELOW, THE WAY joint_fit.py's POOLED-RESIDUAL
                # GUARD IS: deleting this check leaves the suite green for
                # a negative entry AT the impossible index (the very next
                # check below still raises, "not exactly 0.0") and for a
                # negative entry at any OTHER index (the strictly-positive
                # loop at the bottom of this method still raises, "must
                # carry strictly positive probability") -- between those two
                # loops, every index is covered, so no fixture can reach this
                # branch without also tripping one of them. Kept for the
                # same reason the pooled guard in `joint_fit.py` is: this
                # message names the failure ("negative") specifically,
                # rather than through whichever of the other two happens to
                # fire first -- message specificity, not defence in depth.
                raise ValueError(
                    f"kappa[{index}] (score {index + KEY_LOW}) is {value!r}. "
                    "A negative multiplier makes that probability negative, "
                    "and the joint still sums to 1 after renormalisation -- "
                    "so it scores as a distribution."
                )
        impossible_index = key_index(IMPOSSIBLE_SCORE)
        if self.kappa[impossible_index] != 0.0:
            raise ValueError(
                f"kappa[{impossible_index}] (score {IMPOSSIBLE_SCORE}) is "
                f"{self.kappa[impossible_index]!r}, not exactly 0.0. No NFL "
                f"scoring sequence sums to {IMPOSSIBLE_SCORE} -- the only "
                "1-point play requires a preceding touchdown -- so this is a "
                "structural fact about football, not a fitted quantity a "
                "caller may override with a nonzero estimate."
            )
        for index, value in enumerate(self.kappa):
            if index == impossible_index:
                continue
            if value <= 0.0:
                raise ValueError(
                    f"kappa[{index}] (score {index + KEY_LOW}) is {value!r}. "
                    "Every team score other than the one structural "
                    f"impossibility ({IMPOSSIBLE_SCORE}) is legal and must "
                    "carry strictly positive probability: a legal score "
                    "that merely went undrawn in the fitting window is NOT "
                    "the same fact as one the rules of football forbid, and "
                    "collapsing the two would price a legal outcome at zero "
                    "-- unbacktable, and infinitely surprising the first "
                    "time it occurs."
                )

    def multiplier(self, score: int) -> float:
        """The tilt at ``score``, saturating at both ends of the profile."""
        return self.kappa[key_index(score)]


def flat_team_shape() -> TeamScoreShape:
    """The null model MINUS the one structural fact: no key-number tilt at
    all, except that team score `IMPOSSIBLE_SCORE` still carries exactly
    zero probability.

    NOT "no tilt at all" unconditionally -- unlike `total_distribution.
    flat_shape` and `distribution.flat_shape`, which really do hand back an
    all-1.0 profile with no exception, this one cannot, because
    `TeamScoreShape.__post_init__` forbids constructing an instance that
    prices the impossible score above zero. The honest null model for a team
    score is therefore "untilted, less the one thing that is not a matter of
    taste."
    """
    kappa = [1.0] * KEY_SPAN
    kappa[key_index(IMPOSSIBLE_SCORE)] = 0.0
    return TeamScoreShape(kappa=tuple(kappa))
