"""P3b-2 Task 5: `joint.tilt_team_scores` -- per-row renormalisation, and why.

THE INVARIANT UNDER TEST IS THE SAME ONE TASK 2 ESTABLISHED, one step further
from where it is generated: `margin_marginal(tilt_team_scores(scores, shape))`
must reproduce `margin_marginal(scores)` to 1e-12, for ANY `TeamScoreShape`
that leaves every row with positive mass. `score_joint`'s own per-row
renormalisation is what makes this possible; a tilt applied GLOBALLY instead
of per-row would move mass between margin rows and break it -- see
`tilt_team_scores`'s own docstring for the mechanism.

DICTATED FIXTURE, worked by hand below `_toy_joint`/`_toy_shape`, so a bug
here has to fight arithmetic rather than another run of the same code --
`test_nfl_score_lattice.py`'s own dictated test is the precedent.
"""
from __future__ import annotations

import math

import pytest

from analysis.nfl import distribution, joint, shape_fit, team_score, total_distribution

# ---------------------------------------------------------------------------
# A hand-built ScoreJoint with three margin rows, deliberately NOT produced by
# `score_joint` -- `tilt_team_scores` operates on any valid ScoreJoint, and a
# hand-built one is what makes the expected output computable by hand.
#
#   margin=0:  (1,1) p=0.10   (5,5) p=0.20              row mass 0.30
#   margin=2:  (6,4) p=0.15   (10,8) p=0.25             row mass 0.40
#   margin=-2: (3,5) p=0.10   (0,2) p=0.20              row mass 0.30
#
# Exercises score 1 (the impossible score, row margin=0), score 4 (legal,
# unobserved in this repo's own EVAL window, row margin=2), and scores 0 and
# 2 (row margin=-2) all in one small fixture. Total mass 0.30+0.40+0.30=1.00.
# ---------------------------------------------------------------------------
_TOY_HOME = (1, 5, 6, 10, 3, 0)
_TOY_AWAY = (1, 5, 4, 8, 5, 2)
_TOY_PROBS = (0.10, 0.20, 0.15, 0.25, 0.10, 0.20)


def _toy_joint() -> joint.ScoreJoint:
    return joint.ScoreJoint(home=_TOY_HOME, away=_TOY_AWAY, probs=_TOY_PROBS)


def _toy_shape() -> team_score.TeamScoreShape:
    """kappa(0)=2.0, kappa(1)=0.0 (forced), kappa(2)=0.8, kappa(4)=0.5,
    everything else 1.0 -- worked by hand in the module docstring below.
    """
    kappa = [1.0] * team_score.KEY_SPAN
    kappa[team_score.key_index(0)] = 2.0
    kappa[team_score.key_index(1)] = 0.0
    kappa[team_score.key_index(2)] = 0.8
    kappa[team_score.key_index(4)] = 0.5
    return team_score.TeamScoreShape(kappa=tuple(kappa))


# By hand (also cross-checked with `fractions.Fraction` while this file was
# written):
#
#   margin=0:  (1,1) tilt = kappa(1)*kappa(1) = 0*0 = 0 -> tilted 0.0
#              (5,5) tilt = kappa(5)*kappa(5) = 1*1 = 1 -> tilted 0.20
#              row tilted mass = 0.20; row mass = 0.30
#              new: (1,1) -> 0.0 * 0.30/0.20 = 0.0
#                   (5,5) -> 0.20 * 0.30/0.20 = 0.30
#
#   margin=2:  (6,4) tilt = kappa(6)*kappa(4) = 1*0.5 = 0.5 -> tilted 0.075
#              (10,8) tilt = kappa(10)*kappa(8) = 1*1 = 1 -> tilted 0.25
#              row tilted mass = 0.325; row mass = 0.40
#              new: (6,4)  -> 0.075 * 0.40/0.325 = 6/65
#                   (10,8) -> 0.25  * 0.40/0.325 = 4/13
#
#   margin=-2: (3,5) tilt = kappa(3)*kappa(5) = 1*1 = 1 -> tilted 0.10
#              (0,2) tilt = kappa(0)*kappa(2) = 2*0.8 = 1.6 -> tilted 0.32
#              row tilted mass = 0.42; row mass = 0.30
#              new: (3,5) -> 0.10 * 0.30/0.42 = 1/14
#                   (0,2) -> 0.32 * 0.30/0.42 = 8/35
_EXPECTED_TILTED_PROBS = (
    0.0,        # (1, 1)
    0.30,       # (5, 5)
    6.0 / 65.0,   # (6, 4)
    4.0 / 13.0,   # (10, 8)
    1.0 / 14.0,   # (3, 5)
    8.0 / 35.0,   # (0, 2)
)


def test_tilt_team_scores_dictated_example():
    tilted = joint.tilt_team_scores(_toy_joint(), _toy_shape())
    assert tilted.home == _TOY_HOME
    assert tilted.away == _TOY_AWAY
    for actual, expected in zip(tilted.probs, _EXPECTED_TILTED_PROBS):
        assert actual == pytest.approx(expected, abs=1e-9)


def test_tilt_team_scores_row_masses_are_unchanged():
    """The mechanism stated directly, not just its numeric consequence: each
    of the three rows keeps EXACTLY the mass `score_joint` gave it.
    """
    tilted = joint.tilt_team_scores(_toy_joint(), _toy_shape())
    rows: dict[int, float] = {}
    for home, away, prob in zip(tilted.home, tilted.away, tilted.probs):
        rows[home - away] = rows.get(home - away, 0.0) + prob
    assert rows[0] == pytest.approx(0.30, abs=1e-9)
    assert rows[2] == pytest.approx(0.40, abs=1e-9)
    assert rows[-2] == pytest.approx(0.30, abs=1e-9)


def test_tilt_team_scores_probabilities_sum_to_one():
    tilted = joint.tilt_team_scores(_toy_joint(), _toy_shape())
    assert math.fsum(tilted.probs) == pytest.approx(1.0)


def test_tilt_team_scores_zeroes_the_impossible_score_cell():
    """Score 1 is reachable in the toy fixture's margin=0 row (cell (1, 1)),
    and after tilting it must carry EXACTLY zero probability, not merely a
    small one.
    """
    tilted = joint.tilt_team_scores(_toy_joint(), _toy_shape())
    for home, away, prob in zip(tilted.home, tilted.away, tilted.probs):
        if home == 1 and away == 1:
            assert prob == 0.0
            return
    pytest.fail("cell (1, 1) is missing from the tilted joint")


def test_tilt_team_scores_does_not_zero_a_merely_unobserved_score():
    """Score 4 (cell (6, 4)) is legal and merely carries a REDUCED
    multiplier (0.5) in the toy shape -- it must keep strictly positive
    probability, the exact distinction TRAP 2 in `test_nfl_team_score.py`
    guards at the shape level, checked here one level up at the joint level.
    """
    tilted = joint.tilt_team_scores(_toy_joint(), _toy_shape())
    for home, away, prob in zip(tilted.home, tilted.away, tilted.probs):
        if home == 6 and away == 4:
            assert prob > 0.0
            assert prob == pytest.approx(6.0 / 65.0, abs=1e-9)
            return
    pytest.fail("cell (6, 4) is missing from the tilted joint")


def test_tilt_team_scores_raises_when_a_row_tilts_to_zero_mass():
    """Every cell in the margin=0 row is (1, 1) -- the impossible score on
    both sides -- so the whole row tilts to zero and there is nothing to
    renormalise by.
    """
    degenerate = joint.ScoreJoint(home=(1, 1), away=(1, 1), probs=(0.4, 0.6))
    with pytest.raises(ValueError, match="zero mass"):
        joint.tilt_team_scores(degenerate, team_score.flat_team_shape())


def test_tilt_team_scores_with_flat_team_shape_only_changes_the_row_with_score_one():
    """`flat_team_shape()` is the null model minus the one structural fact
    (see `team_score.py`). Applied to the toy joint, the margin=0 row is the
    ONLY row that contains score 1 (cell (1, 1)), so it is the only row that
    moves: (1, 1) goes to exactly zero and its row-mate (5, 5) absorbs the
    whole 0.10 that leaves it (0.20 -> 0.30, its row's full mass). The other
    two rows -- margin=2 and margin=-2, neither of which reaches score 1 at
    all -- must come back UNCHANGED, cell for cell.
    """
    tilted = joint.tilt_team_scores(_toy_joint(), team_score.flat_team_shape())
    lookup = dict(zip(zip(tilted.home, tilted.away), tilted.probs))
    assert lookup[(1, 1)] == 0.0
    assert lookup[(5, 5)] == pytest.approx(0.30, abs=1e-9)
    for cell in ((6, 4), (10, 8), (3, 5), (0, 2)):
        original = dict(zip(zip(_TOY_HOME, _TOY_AWAY), _TOY_PROBS))[cell]
        assert lookup[cell] == pytest.approx(original, abs=1e-9)


# ---------------------------------------------------------------------------
# THE invariant, on a REAL score_joint fixture: lopsided mean (Lessons #4),
# the floor actually biting (Lessons #3/#4), and a NON-FLAT TeamScoreShape
# with several distinct entries (Lessons #3: a flat fixture cannot catch a
# tilt that silently does nothing).
# ---------------------------------------------------------------------------
_MARGIN_MEAN = 24.0
_MARGIN_SHAPE = shape_fit.shipped_shape().shape_for(24.0)
_TOTAL_MEAN = 10.0
_TOTAL_SHAPE = total_distribution.flat_shape(14.0)


def _varied_team_shape() -> team_score.TeamScoreShape:
    kappa = [1.0] * team_score.KEY_SPAN
    for score, value in {
        0: 2.8, 3: 2.1, 4: 0.3, 6: 1.4, 7: 1.7, 10: 2.5, 13: 1.4,
        17: 1.9, 21: 0.9, 24: 1.7, 27: 1.6, 48: 0.9,
    }.items():
        kappa[team_score.key_index(score)] = value
    kappa[team_score.key_index(team_score.IMPOSSIBLE_SCORE)] = 0.0
    return team_score.TeamScoreShape(kappa=tuple(kappa))


def test_tilt_team_scores_preserves_margin_marginal_to_1e_minus_12():
    scores = joint.score_joint(_MARGIN_MEAN, _MARGIN_SHAPE, _TOTAL_MEAN, _TOTAL_SHAPE)
    tilted = joint.tilt_team_scores(scores, _varied_team_shape())

    expected_margins, expected_probs = joint.margin_marginal(scores)
    margins, probs = joint.margin_marginal(tilted)
    assert margins == expected_margins
    worst = max(abs(a - b) for a, b in zip(probs, expected_probs))
    assert worst < 1e-12


def test_tilt_team_scores_actually_changed_the_joint():
    """The invariant above holds trivially if the tilt did nothing at all --
    this confirms the fixture is not degenerate in that way.
    """
    scores = joint.score_joint(_MARGIN_MEAN, _MARGIN_SHAPE, _TOTAL_MEAN, _TOTAL_SHAPE)
    tilted = joint.tilt_team_scores(scores, _varied_team_shape())
    assert any(
        abs(a - b) > 1e-9 for a, b in zip(scores.probs, tilted.probs)
    )


def test_tilt_team_scores_preserves_probabilities_summing_to_one_on_real_fixture():
    scores = joint.score_joint(_MARGIN_MEAN, _MARGIN_SHAPE, _TOTAL_MEAN, _TOTAL_SHAPE)
    tilted = joint.tilt_team_scores(scores, _varied_team_shape())
    assert math.fsum(tilted.probs) == pytest.approx(1.0)


def test_tilt_team_scores_home_and_away_are_never_negative_on_real_fixture():
    scores = joint.score_joint(_MARGIN_MEAN, _MARGIN_SHAPE, _TOTAL_MEAN, _TOTAL_SHAPE)
    tilted = joint.tilt_team_scores(scores, _varied_team_shape())
    assert min(tilted.home) >= 0
    assert min(tilted.away) >= 0


def test_tilt_team_scores_eliminates_score_one_from_the_team_marginals():
    """The structural consequence at the marginal level: after tilting, team
    score 1 carries zero probability on BOTH sides, on a real fixture --
    complementing the toy-fixture cell-level check above.
    """
    scores = joint.score_joint(_MARGIN_MEAN, _MARGIN_SHAPE, _TOTAL_MEAN, _TOTAL_SHAPE)
    tilted = joint.tilt_team_scores(scores, _varied_team_shape())
    home_keys, home_probs = joint.team_marginal(tilted, "home")
    away_keys, away_probs = joint.team_marginal(tilted, "away")
    home_lookup = dict(zip(home_keys, home_probs))
    away_lookup = dict(zip(away_keys, away_probs))
    assert home_lookup.get(team_score.IMPOSSIBLE_SCORE, 0.0) == 0.0
    assert away_lookup.get(team_score.IMPOSSIBLE_SCORE, 0.0) == 0.0


def test_tilt_team_scores_passes_an_already_empty_row_through_untouched():
    """A row that ARRIVED with zero mass is not the shape's fault.

    `margin_pmf` underflows its far tails to EXACTLY 0.0 -- 13 of 161 margins
    at a margin mean of +40 -- and `score_joint` emits those rows without
    complaint, so a joint this module itself produces can contain them.
    Before 2026-09-09 the zero-mass guard fired on exactly that case and
    named the `TeamScoreShape`, which had not yet been consulted: measured,
    the spurious raise began at a margin mean of ~26.87 against a largest
    real |predicted| of 21.99, and THIS FILE's own real fixture sits at 24.0.

    Dictated rather than fitted. Two rows, neither carrying the impossible
    score, so the empty row is empty for exactly one reason: margin 0 holds
    (3,3) and (5,5) at 0.5 each; margin 4 holds (7,3) at 0.0. Under
    `flat_team_shape()` every multiplier here is 1.0, so the surviving row
    must come back bit-identical and the empty row must stay zero.

    The GENUINE case -- a row that has mass which the tilt annihilates --
    still raises, and
    `test_tilt_team_scores_raises_when_a_row_tilts_to_zero_mass` pins it.
    """
    scores = joint.ScoreJoint(home=(3, 5, 7), away=(3, 5, 3),
                              probs=(0.5, 0.5, 0.0))

    tilted = joint.tilt_team_scores(scores, team_score.flat_team_shape())

    assert tilted.probs == (0.5, 0.5, 0.0)
    assert math.fsum(tilted.probs) == pytest.approx(1.0, abs=1e-12)
