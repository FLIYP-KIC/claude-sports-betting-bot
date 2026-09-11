"""P3b-2 Task 5: `TeamScoreShape` -- the structural zero, and the trap next to it.

The two things this file exists to keep apart: `IMPOSSIBLE_SCORE` (1) must
ALWAYS carry exactly zero probability, on every instance this module can
build, and every OTHER legal score must NEVER be allowed to carry zero --
even when a fit found no evidence for it. Those are opposite failure modes
and a fixture that only ever tests one of them cannot tell a correct
implementation from one that collapsed the distinction (see
`team_score.py`'s own module docstring for the football reasoning).
"""
from __future__ import annotations

import math
from dataclasses import fields

import pytest

from analysis.nfl import team_score


# ---------------------------------------------------------------------------
# key_index
# ---------------------------------------------------------------------------

def test_key_index_at_key_low_is_zero():
    assert team_score.key_index(team_score.KEY_LOW) == 0


def test_key_index_at_key_high_is_the_last_slot():
    assert team_score.key_index(team_score.KEY_HIGH) == team_score.KEY_SPAN - 1


def test_key_index_saturates_above_key_high():
    """A team score past KEY_HIGH reads the SAME slot as KEY_HIGH itself --
    the "KEY_HIGH or more" convention `total_distribution.key_index` uses.
    """
    assert team_score.key_index(team_score.KEY_HIGH + 1) == team_score.KEY_SPAN - 1
    assert team_score.key_index(team_score.KEY_HIGH + 30) == team_score.KEY_SPAN - 1


def test_key_index_saturates_below_key_low():
    """Structurally a no-op (team scores are never negative), kept as a real
    clamp anyway -- see the function's own docstring for why.
    """
    assert team_score.key_index(team_score.KEY_LOW - 1) == 0
    assert team_score.key_index(-10) == 0


def test_key_index_interior_values_are_distinct():
    assert team_score.key_index(3) != team_score.key_index(7)
    assert team_score.key_index(3) == 3 - team_score.KEY_LOW


# ---------------------------------------------------------------------------
# TeamScoreShape.__post_init__ -- both traps, kept apart.
# ---------------------------------------------------------------------------

def _kappa(overrides: dict[int, float] | None = None) -> tuple[float, ...]:
    """An all-1.0 profile with `IMPOSSIBLE_SCORE` forced to 0.0, the one
    baseline every constructive test in this file starts from, plus whatever
    `overrides` (by absolute score, not index) a test wants to break.
    """
    values = [1.0] * team_score.KEY_SPAN
    values[team_score.key_index(team_score.IMPOSSIBLE_SCORE)] = 0.0
    for score, value in (overrides or {}).items():
        values[team_score.key_index(score)] = value
    return tuple(values)


def test_team_score_shape_accepts_the_baseline_profile():
    team_score.TeamScoreShape(kappa=_kappa())  # must not raise


def test_team_score_shape_rejects_a_short_kappa():
    with pytest.raises(ValueError, match="entries"):
        team_score.TeamScoreShape(kappa=_kappa()[:-1])


def test_team_score_shape_rejects_a_long_kappa():
    with pytest.raises(ValueError, match="entries"):
        team_score.TeamScoreShape(kappa=_kappa() + (1.0,))


def test_team_score_shape_rejects_nan():
    bad = list(_kappa())
    bad[team_score.key_index(10)] = float("nan")
    with pytest.raises(ValueError, match="not finite"):
        team_score.TeamScoreShape(kappa=tuple(bad))


def test_team_score_shape_rejects_infinity():
    bad = list(_kappa())
    bad[team_score.key_index(10)] = float("inf")
    with pytest.raises(ValueError, match="not finite"):
        team_score.TeamScoreShape(kappa=tuple(bad))


def test_team_score_shape_rejects_a_negative_entry():
    bad = list(_kappa())
    bad[team_score.key_index(10)] = -0.5
    with pytest.raises(ValueError, match="negative"):
        team_score.TeamScoreShape(kappa=tuple(bad))


def test_team_score_shape_rejects_a_nonzero_impossible_score():
    """TRAP 1: score 1 must be EXACTLY zero -- not merely small, and not left
    to whatever a fit or a caller happened to hand it.
    """
    bad = list(_kappa())
    bad[team_score.key_index(team_score.IMPOSSIBLE_SCORE)] = 0.0001
    with pytest.raises(ValueError, match="1"):
        team_score.TeamScoreShape(kappa=tuple(bad))


def test_team_score_shape_rejects_a_legal_score_pinned_to_zero():
    """TRAP 2, the one the plan warns is easy to get backwards: a LEGAL score
    (4 -- two safeties, never observed in this repo's own EVAL window but
    reachable) may never be priced at exactly zero. `TotalShape`'s own guard
    permits an individual entry of 0.0; this object's guard is deliberately
    STRICTER than that precedent, and this is the test that proves it is
    actually enforced rather than merely claimed in the docstring.
    """
    bad = list(_kappa())
    bad[team_score.key_index(4)] = 0.0
    with pytest.raises(ValueError, match="legal"):
        team_score.TeamScoreShape(kappa=tuple(bad))


def test_team_score_shape_permits_a_legal_score_close_to_zero():
    """The boundary next to trap 2: a SMALL but strictly positive multiplier
    on a legal, rarely-drawn score is exactly what a shrunk fit produces for
    an unobserved-but-legal score, and must be accepted.
    """
    team_score.TeamScoreShape(kappa=_kappa({4: 1e-6}))  # must not raise


def test_team_score_shape_is_frozen():
    shape = team_score.TeamScoreShape(kappa=_kappa())
    with pytest.raises(AttributeError):
        shape.kappa = _kappa()


def test_team_score_shape_has_no_location_or_side_field():
    """STRUCTURAL enforcement of the leak guard: locks the field list so a
    future edit cannot quietly add a mean, a market line, or a home/away
    flag.
    """
    assert {f.name for f in fields(team_score.TeamScoreShape)} == {"kappa"}


# ---------------------------------------------------------------------------
# multiplier
# ---------------------------------------------------------------------------

def test_multiplier_at_impossible_score_is_always_zero():
    shape = team_score.TeamScoreShape(kappa=_kappa({10: 5.0}))
    assert shape.multiplier(team_score.IMPOSSIBLE_SCORE) == 0.0


def test_multiplier_reads_the_fitted_entry():
    shape = team_score.TeamScoreShape(kappa=_kappa({10: 2.75}))
    assert shape.multiplier(10) == pytest.approx(2.75)


def test_multiplier_saturates_beyond_key_high():
    shape = team_score.TeamScoreShape(kappa=_kappa({team_score.KEY_HIGH: 3.0}))
    assert shape.multiplier(team_score.KEY_HIGH + 5) == pytest.approx(3.0)
    assert shape.multiplier(team_score.KEY_HIGH + 50) == pytest.approx(3.0)


# ---------------------------------------------------------------------------
# flat_team_shape
# ---------------------------------------------------------------------------

def test_flat_team_shape_is_one_everywhere_except_the_impossible_score():
    shape = team_score.flat_team_shape()
    for score in range(team_score.KEY_LOW, team_score.KEY_HIGH + 1):
        if score == team_score.IMPOSSIBLE_SCORE:
            assert shape.multiplier(score) == 0.0
        else:
            assert shape.multiplier(score) == pytest.approx(1.0)


def test_flat_team_shape_is_a_valid_team_score_shape():
    shape = team_score.flat_team_shape()  # must not raise on construction
    assert isinstance(shape, team_score.TeamScoreShape)
