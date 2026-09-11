"""P3b-2 Task 4: does an |M|-dependent conditional for P(T | M) earn its place?

`joint_fit.fit_conditional_bands` fits a POOLED total-residual sigma on TUNING
alone and a per-band multiplier on it, banded by |predicted margin| at the
shipped margin shape's own edges (3.0, 7.0). `BandedConditional` with every
multiplier at 1.0 is the flat null model Task 1's Finding B says is expected
to win; the fixtures below pin the arithmetic that turns a tuning frame into
those numbers, and the guard that keeps a holdout row out of the fit.

THE DICTATED FIXTURE below is used by two different tests for two different
claims — recovering the exact multipliers by hand, and proving the fitted
bands actually depend on the PER-ROW CONTENT of `predicted` rather than on
row order or game count alone. A second frame swaps which rows carry which
`predicted` value between bands 0 and 2 (same `total` values throughout) and
must therefore swap the fitted multipliers too — a DIFFERENT,
independently-derivable answer rather than the same one by coincidence.
"""
from __future__ import annotations

import math
from statistics import stdev

import polars as pl
import pytest

from analysis.nfl import joint_fit
from analysis.nfl.distribution import FITTED as MARGIN_FITTED

# ---------------------------------------------------------------------------
# THE DICTATED FIXTURE.
#
#   band    predicted        total (predicted_total = 0.0 for every row)
#   0       1.0, 1.0         -1.0, 1.0
#   1       4.0, 5.0         -3.0, 3.0
#   2       8.0, 8.0         -5.0, 5.0
#
# Each band's residual is exactly {-x, x}, so its sample sd (ddof=1) is
# sqrt(2) * x: sqrt(2), sqrt(18), sqrt(50) for bands 0/1/2. Pooled over all
# six rows the residual is {-1,1,-3,3,-5,5}, sum of squares 70, sd
# sqrt(70/5) = sqrt(14). Multipliers are band sd / pooled sd.
#
# _PREDICTED_SWAPPED trades band 0's values for band 2's and vice versa;
# band 1's own two values also shift (4.0/5.0 -> 4.5/5.5) but stay inside
# band 1's range [3.0, 7.0) either way, so which band each row lands in --
# the only thing the fit reads -- is unchanged for band 1. `total` stays
# exactly as above throughout, so fitting against _PREDICTED_SWAPPED instead
# reverses which of sqrt(2) and sqrt(50) lands in band 0 vs band 2, giving a
# different, independently-derivable tuple.
# ---------------------------------------------------------------------------
_PREDICTED = [1.0, 1.0, 4.0, 5.0, 8.0, 8.0]
_PREDICTED_SWAPPED = [8.0, 8.0, 4.5, 5.5, 1.0, 1.0]
_TOTAL = [-1.0, 1.0, -3.0, 3.0, -5.0, 5.0]


def _dictated_frame(season: int = 2016, predicted: list[float] | None = None) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [season] * 6,
        "predicted": predicted if predicted is not None else _PREDICTED,
        "total": _TOTAL,
        "predicted_total": [0.0] * 6,
    })


def test_fit_conditional_bands_recovers_the_dictated_multipliers_and_pooled_sigma():
    """Hand-derived: pooled sd sqrt(14); band sds sqrt(2), sqrt(18), sqrt(50)."""
    band = joint_fit.fit_conditional_bands(_dictated_frame())
    assert band.edges == (3.0, 7.0)
    assert band.pooled_sigma == pytest.approx(stdev(_TOTAL))
    expected = (
        stdev([-1.0, 1.0]) / stdev(_TOTAL),
        stdev([-3.0, 3.0]) / stdev(_TOTAL),
        stdev([-5.0, 5.0]) / stdev(_TOTAL),
    )
    assert band.multipliers == pytest.approx(expected)


def test_fit_conditional_bands_bands_by_the_predicted_column_per_row():
    """Swapping which rows carry which `predicted` value swaps the fit.

    `total` is IDENTICAL between the two frames — only which band each
    residual lands in changes — so a fit that ignored `predicted` (e.g. one
    that banded by row position, or that used one pooled sigma everywhere)
    would give the SAME answer for both and this would catch it.
    """
    by_predicted = joint_fit.fit_conditional_bands(_dictated_frame())
    by_swapped = joint_fit.fit_conditional_bands(
        _dictated_frame(predicted=_PREDICTED_SWAPPED)
    )
    assert by_predicted.multipliers[0] == pytest.approx(by_swapped.multipliers[2])
    assert by_predicted.multipliers[2] == pytest.approx(by_swapped.multipliers[0])
    assert by_predicted.multipliers[1] == pytest.approx(by_swapped.multipliers[1])
    assert by_predicted.multipliers[0] != pytest.approx(by_predicted.multipliers[2])


def test_fit_conditional_bands_refuses_a_holdout_row():
    """The structural guard, not an advisory one — one holdout season is enough."""
    frame = _dictated_frame(season=2023)
    with pytest.raises(ValueError, match="held-out season"):
        joint_fit.fit_conditional_bands(frame)


def test_fit_conditional_bands_refuses_a_backwards_holdout_window_before_the_membership_test():
    """A backwards window matches nothing, so the leak check would pass vacuously."""
    frame = _dictated_frame(season=2023)
    with pytest.raises(ValueError, match="runs backwards"):
        joint_fit.fit_conditional_bands(frame, holdout=(2025, 2021))


def test_fit_conditional_bands_excludes_the_empty_stadium_season():
    """2020 games are dropped from both the pooled sigma and every band.

    Two TUNING games sit at predicted=1.0 with residual +/-1 (sd sqrt(2)); a
    2020 game at predicted=1.0 with residual 100 would drag that band's sd far
    above sqrt(2) if it were not excluded, so this fixture cannot pass whether
    or not the exclusion actually fires.
    """
    frame = pl.DataFrame({
        "season": [2016, 2016, 2020, 2016, 2016, 2016, 2016],
        "predicted": [1.0, 1.0, 1.0, 4.0, 5.0, 8.0, 8.0],
        "total": [-1.0, 1.0, 100.0, -3.0, 3.0, -5.0, 5.0],
        "predicted_total": [0.0] * 7,
    })
    band = joint_fit.fit_conditional_bands(frame)
    assert band.multipliers[0] == pytest.approx(stdev([-1.0, 1.0]) / stdev(_TOTAL))


def test_fit_conditional_bands_raises_on_a_null_season():
    """A null season is neither excluded nor leak-checked -- silent either way."""
    frame = _dictated_frame().with_columns(
        pl.Series("season", [2016, None, 2016, 2016, 2016, 2016])
    )
    with pytest.raises(ValueError, match="is null in"):
        joint_fit.fit_conditional_bands(frame)


def test_fit_conditional_bands_raises_on_a_missing_column():
    """`season` is missing, so the very next line (`priced["season"]`) would
    raise a raw polars ColumnNotFoundError rather than this function's own
    ValueError if this guard were not here first — the message names the
    column and points at the producer."""
    with pytest.raises(ValueError, match="season"):
        joint_fit.fit_conditional_bands(
            pl.DataFrame({
                "predicted": [1.0, 2.0],
                "total": [40.0, 60.0],
                "predicted_total": [0.0, 0.0],
            })
        )


def test_fit_conditional_bands_raises_on_a_degenerate_pooled_residual():
    """A constant residual over EVERY band makes the pooled sd 0, and dividing
    by it is undefined. All three bands are degenerate here too — see the
    band-level test below for a fixture that isolates the band guard alone.
    """
    frame = pl.DataFrame({
        "season": [2016] * 6,
        "predicted": _PREDICTED,
        "total": [10.0] * 6,
        "predicted_total": [0.0] * 6,
    })
    with pytest.raises(ValueError, match="pooled total residual"):
        joint_fit.fit_conditional_bands(frame)


def test_fit_conditional_bands_raises_on_a_degenerate_band_residual():
    """Band 0's residual is constant while bands 1 and 2 are not, so the
    POOLED sd is clearly positive (it mixes band 0's constant 5.0 with real
    spread from the other two) and only the BAND-level guard can catch this.
    """
    frame = pl.DataFrame({
        "season": [2016] * 6,
        "predicted": _PREDICTED,
        "total": [5.0, 5.0, -3.0, 3.0, -5.0, 5.0],
        "predicted_total": [0.0] * 6,
    })
    with pytest.raises(ValueError, match=r"band \[0\.0, 3\.0\)"):
        joint_fit.fit_conditional_bands(frame)


def test_fit_conditional_bands_raises_on_a_thin_band():
    """A band with fewer than 2 games fits noise and prices with it."""
    frame = pl.DataFrame({
        "season": [2016] * 5,
        "predicted": [1.0, 1.0, 4.0, 5.0, 8.0],  # band 2 (>=7) has only one row
        "total": [-1.0, 1.0, -3.0, 3.0, 5.0],
        "predicted_total": [0.0] * 5,
    })
    with pytest.raises(ValueError, match="holds 1 games"):
        joint_fit.fit_conditional_bands(frame)


# ---------------------------------------------------------------------------
# BandedConditional itself.
# ---------------------------------------------------------------------------

def test_banded_conditional_sigma_for_selects_the_correct_band_at_the_edges():
    """|predicted margin| < edge stays in the lower band; == edge moves up."""
    band = joint_fit.BandedConditional(
        pooled_sigma=10.0, edges=(3.0, 7.0), multipliers=(0.5, 1.0, 2.0)
    )
    assert band.sigma_for(2.9) == pytest.approx(5.0)
    assert band.sigma_for(3.0) == pytest.approx(10.0)
    assert band.sigma_for(6.9) == pytest.approx(10.0)
    assert band.sigma_for(7.0) == pytest.approx(20.0)
    assert band.sigma_for(100.0) == pytest.approx(20.0)
    assert band.sigma_for(0.0) == pytest.approx(5.0)


def test_banded_conditional_sigma_for_refuses_a_negative_conditioning_value():
    """The conditioner is an ABSOLUTE predicted margin; a signed one has nowhere
    honest to go — it would let the band carry direction."""
    band = joint_fit.flat_conditional(10.0)
    with pytest.raises(ValueError, match="negative"):
        band.sigma_for(-1.0)


def test_banded_conditional_sigma_for_refuses_a_non_finite_conditioning_value():
    """NaN compares False against every `< edge` test below, so an unguarded
    NaN would silently fall through every band and return the LAST band's
    sigma rather than raising — the same failure shape `pit_histogram` and
    `fit.select` both guard against elsewhere in this repo."""
    band = joint_fit.flat_conditional(10.0)
    with pytest.raises(ValueError, match="conditioning value"):
        band.sigma_for(float("nan"))


def test_flat_conditional_has_multiplier_one_for_every_band():
    """The null model: every band disperses exactly like the pool."""
    band = joint_fit.flat_conditional(13.5, edges=(3.0, 7.0))
    assert band.multipliers == (1.0, 1.0, 1.0)
    assert band.sigma_for(0.0) == pytest.approx(13.5)
    assert band.sigma_for(3.0) == pytest.approx(13.5)
    assert band.sigma_for(50.0) == pytest.approx(13.5)


def test_banded_conditional_refuses_a_mismatched_multiplier_count():
    """2 edges define 3 bands; 2 multipliers describe only 2 of them."""
    with pytest.raises(ValueError, match="3 bands"):
        joint_fit.BandedConditional(
            pooled_sigma=10.0, edges=(3.0, 7.0), multipliers=(1.0, 1.0)
        )


def test_banded_conditional_refuses_a_non_finite_edge():
    """A NaN edge compares False against every check that would otherwise
    catch it: `7.0 <= nan` is False (so the ordering check passes) and
    `nan < 0.0` is False (so the negativity check passes too), leaving that
    band's multiplier permanently unreachable rather than raising -- the
    same failure shape `sigma_for`'s own conditioning-value guard exists
    for."""
    with pytest.raises(ValueError, match="not finite"):
        joint_fit.BandedConditional(
            pooled_sigma=10.0, edges=(float("nan"), 7.0), multipliers=(0.5, 1.0, 2.0)
        )


def test_banded_conditional_refuses_a_negative_edge():
    """An edge cuts |predicted margin|, which is never negative; a negative
    edge would define a band nothing can ever fall into."""
    with pytest.raises(ValueError, match="negative"):
        joint_fit.BandedConditional(
            pooled_sigma=10.0, edges=(-1.0, 7.0), multipliers=(1.0, 1.0, 1.0)
        )


def test_banded_conditional_refuses_non_increasing_edges():
    with pytest.raises(ValueError, match="not strictly increasing"):
        joint_fit.BandedConditional(
            pooled_sigma=10.0, edges=(7.0, 3.0), multipliers=(1.0, 1.0, 1.0)
        )


def test_banded_conditional_refuses_a_nonpositive_multiplier():
    """A zero or negative multiplier makes that band's sigma zero or negative --
    a point mass or an invalid distribution, not a wide or narrow one."""
    with pytest.raises(ValueError, match="multipliers\\[1\\]"):
        joint_fit.BandedConditional(
            pooled_sigma=10.0, edges=(3.0, 7.0), multipliers=(1.0, 0.0, 1.0)
        )


def test_banded_conditional_refuses_a_nonpositive_pooled_sigma():
    with pytest.raises(ValueError, match="pooled_sigma"):
        joint_fit.BandedConditional(
            pooled_sigma=0.0, edges=(3.0, 7.0), multipliers=(1.0, 1.0, 1.0)
        )


def test_band_edges_default_matches_the_shipped_margin_shapes_own_edges():
    """Task 1's review measured the lattice-induced dependence inheriting a
    discontinuity from the shipped margin shape's own non-monotone sigma at
    exactly these edges. A drift here would silently stop testing that."""
    assert joint_fit.BAND_EDGES == MARGIN_FITTED["band_edges"]
