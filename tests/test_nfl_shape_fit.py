"""Fitting the margin shape: tuning games only, and the refusal is structural.

WHAT IS AND IS NOT IDENTIFIED. `kappa`'s overall SCALE is not — `margin_pmf`
renormalises, so multiplying every entry by a constant cannot move a price.
Comparing a fitted kappa entry to the entry that generated the data is
therefore comparing two numbers on different scales, and it fails by 15% while
the model is exactly right. Measured 2026-08-24: a dictated kappa[3] of 2.0
came back as 1.718 purely because the fit pins a different constant.

So recovery is tested on what IS identified: the RATIOS between entries, and
the PMF itself.
"""
import math

import numpy as np
import polars as pl
import pytest

from analysis.nfl import distribution, shape_fit


def _kappa(boosts: dict[int, float]) -> tuple[float, ...]:
    profile = [1.0] * (distribution.KEY_MAX + 1)
    for distance, value in boosts.items():
        profile[distance] = value
    return tuple(profile)


# LOPSIDED ON PURPOSE, three ways: the tie is suppressed, |3| is doubled and
# |7| raised by half, and the means are centred at +1.9 rather than 0. A
# symmetric fixture with a zero mean would hide a home/away inversion, a
# residual-indexed tilt, and a sign error in the support all at once.
TRUTH = distribution.MarginShape(13.2, _kappa({0: 0.2, 3: 2.0, 7: 1.5}))


def _sample(seed: int, n: int, shape: distribution.MarginShape):
    """``(means, margins)`` drawn from ``shape``. Seeded, so the test is fixed.

    Inverse-transform on the batch CDF rather than a per-game ``rng.choice``:
    the fixture was costing more than the fits it feeds, and a slow suite is a
    suite that stops being run under mutation.
    """
    rng = np.random.default_rng(seed)
    means = rng.normal(1.9, 6.0, n)
    support = np.arange(-distribution.SUPPORT, distribution.SUPPORT + 1)
    index = shape_fit._distance_index(support)
    base = shape_fit._base_matrix(means, shape.sigma, support)
    probs, _ = shape_fit._tilted(base, shape.kappa, index)
    draws = rng.random(n)[:, None]
    picked = (np.cumsum(probs, axis=1) < draws).sum(axis=1)
    return means, [int(support[min(i, len(support) - 1)]) for i in picked]


def _frame(means, margins, season: int = 2010) -> pl.DataFrame:
    return pl.DataFrame({
        "season": [season] * len(means),
        "predicted": [float(m) for m in means],
        "result": [int(m) for m in margins],
    })


@pytest.fixture(scope="module")
def sampled():
    return _sample(seed=7, n=1600, shape=TRUTH)


@pytest.fixture(scope="module")
def fitted(sampled):
    means, margins = sampled
    return shape_fit.fit_shape(_frame(means, margins), shrinkage=0.0)


# --- the exact properties -----------------------------------------------------

def test_the_fit_is_a_FIXED_POINT_of_its_own_update(sampled, fitted):
    """Exact, not approximate: expected counts must equal observed counts.

    At zero shrinkage the tilt's stationary condition is exactly
    ``expected == observed`` at every |margin|, so this is the strongest
    available statement that the ascent finished rather than merely stopped.

    Measured 2026-08-24 BEFORE the final kappa pass was added: the two differed
    by up to 2.4e-03, because the loop ends on a sigma step and kappa was still
    a fixed point of its update at the PREVIOUS sigma. After it, 2.4e-11.
    """
    means, margins = sampled
    support = list(range(-distribution.SUPPORT, distribution.SUPPORT + 1))
    index = shape_fit._distance_index(support)
    probs, _ = shape_fit._tilted(
        shape_fit._base_matrix(means, fitted.sigma, support),
        fitted.kappa, index)
    expected = shape_fit._by_distance(probs, index).sum(axis=0)
    observed = np.bincount(
        np.minimum(np.abs(margins), distribution.KEY_MAX),
        minlength=distribution.KEY_MAX + 1).astype(float)
    assert np.abs(expected - observed).max() < 1e-6


def test_the_vectorised_base_matches_the_readable_one(sampled):
    """Two implementations of one formula, and the second is never compared
    unless something compares it. `base_probabilities` is what the docstrings
    describe; `_base_matrix` is what every fit actually runs."""
    means, _ = sampled
    support = list(range(-distribution.SUPPORT, distribution.SUPPORT + 1))
    batch = shape_fit._base_matrix(means[:20], 13.2, support)
    for row, mean in zip(batch, means[:20]):
        scalar = distribution.base_probabilities(float(mean), 13.2, support)
        assert np.abs(row - np.array(scalar)).max() < 1e-15


# --- recovery, on what is identified ------------------------------------------

@pytest.mark.parametrize("distance,expected_ratio", [(3, 2.0), (7, 1.5), (10, 1.0)])
def test_it_recovers_the_dictated_tilt_as_a_RATIO(fitted, distance, expected_ratio):
    """Against kappa[5], which the generating shape leaves at 1.0.

    The tolerance is three sampling standard deviations, measured over five
    seeds at n=3,000 on 2026-08-24: sd(kappa[3]/kappa[5]) = 0.105,
    sd(kappa[7]/kappa[5]) = 0.093, sd(kappa[10]/kappa[5]) = 0.107. It is not a
    number chosen because it passed.
    """
    assert fitted.kappa[distance] / fitted.kappa[5] == pytest.approx(
        expected_ratio, abs=0.35)


def test_it_recovers_the_GENERATING_PMF(fitted):
    """The identified object. Scale-free, and it is what a price is made of."""
    for mean in (0.0, 1.9, 7.0):
        support, want = distribution.margin_pmf(mean, TRUTH)
        _, got = distribution.margin_pmf(mean, fitted)
        assert max(abs(g - w) for g, w in zip(got, want)) < 0.01
        for atom in (3, 7):
            index = support.index(atom)
            assert got[index] == pytest.approx(want[index], rel=0.10)


def test_it_recovers_a_dictated_sigma_when_there_is_no_tilt_to_confound_it():
    """sd(sigma) over seeds at this n is about 0.37, so the band is ~3 sd."""
    means, margins = _sample(seed=11, n=1200, shape=distribution.flat_shape(13.2))
    shape = shape_fit.fit_shape(_frame(means, margins), shrinkage=0.0)
    assert shape.sigma == pytest.approx(13.2, abs=1.1)


def test_the_fitted_sigma_is_nearer_the_CONDITIONAL_13_2_than_the_raw_14_2(fitted):
    """The distinction MASTER_NOTES records, asserted where it would be lost."""
    assert abs(fitted.sigma - 13.2) < abs(fitted.sigma - 14.21)


# --- shrinkage ----------------------------------------------------------------

def test_shrinkage_pulls_the_tilt_toward_FLAT_and_does_so_monotonically(sampled):
    """An ORDERING, so no tolerance is involved and nothing can be tuned to pass.

    An earlier design added the pseudo-counts to the update alone. Its fixed
    point was `expected == observed` whatever the shrinkage, so the parameter
    changed how fast the fit arrived and not where — and this test is what
    distinguishes the two.
    """
    means, margins = sampled
    frame = _frame(means[:450], margins[:450])
    spread = [
        max(abs(k - 1.0) for k in shape_fit.fit_shape(frame, shrinkage=s).kappa)
        for s in (0.0, 1.0, 8.0, 80.0)
    ]
    assert spread == sorted(spread, reverse=True), spread
    assert spread[-1] < spread[0] / 4.0


def test_the_shrinkage_target_can_be_another_shape(sampled):
    """What makes a banded fit shrink toward the POOLED profile rather than
    toward no tilt at all — smoothing across bands without a kernel bandwidth
    becoming one more input nobody records."""
    means, margins = sampled
    frame = _frame(means[:450], margins[:450])
    pooled = distribution.MarginShape(13.2, _kappa({3: 3.0}))
    toward_pooled = shape_fit.fit_shape(
        frame, shrinkage=40.0, pseudo_shape=pooled)
    toward_flat = shape_fit.fit_shape(frame, shrinkage=40.0)
    assert toward_pooled.kappa[3] / toward_pooled.kappa[5] > 2.0
    assert toward_flat.kappa[3] / toward_flat.kappa[5] < 1.3


# --- the holdout refusal, structural and in fit_scale's order -----------------

def test_fitting_on_a_holdout_season_raises(sampled):
    means, margins = sampled
    frame = pl.concat([
        _frame(means[:40], margins[:40], season=2010),
        _frame(means[40:60], margins[40:60], season=2023),
    ])
    with pytest.raises(ValueError, match="held-out season"):
        shape_fit.fit_shape(frame)


def test_a_backwards_holdout_window_raises_BEFORE_the_membership_test(sampled):
    """A guard a transposition turns into a no-op is worse than no guard.

    is_between(2025, 2021) matches nothing, so the leak check passes vacuously
    and a frame of pure holdout games fits without complaint. margin.fit_scale
    and fit.assert_disjoint both reject a backwards window first, and this is
    the third place that rule has had to be written down.
    """
    means, margins = sampled
    frame = _frame(means[:60], margins[:60], season=2023)
    with pytest.raises(ValueError, match="runs backwards"):
        shape_fit.fit_shape(frame, holdout=(2025, 2021))


def test_the_empty_stadium_season_is_EXCLUDED_and_visibly_so():
    """DICTATED: 2020 is given a wildly different dispersion on purpose.

    Both seasons carry the same tilt, so only sigma can move. Pooled in, the
    fit lands between the two; excluded, it must land on 2010's alone.
    """
    a_means, a_margins = _sample(seed=3, n=350, shape=distribution.flat_shape(10.0))
    b_means, b_margins = _sample(seed=4, n=350, shape=distribution.flat_shape(19.0))
    frame = pl.concat([_frame(a_means, a_margins, season=2010),
                       _frame(b_means, b_margins, season=2020)])
    excluded = shape_fit.fit_shape(frame, shrinkage=2.0)
    pooled = shape_fit.fit_shape(frame, shrinkage=2.0, exclude_seasons=())
    assert excluded.sigma < 12.0
    assert pooled.sigma > excluded.sigma + 2.0


def test_a_null_season_raises(sampled):
    """Both filters compare against it, and a null comparison is null — so the
    row is neither counted nor checked, silently either way."""
    means, margins = sampled
    frame = _frame(means[:60], margins[:60]).with_columns(
        pl.when(pl.int_range(pl.len()) == 3).then(None)
        .otherwise(pl.col("season")).alias("season"))
    with pytest.raises(ValueError, match="is null in 1 of"):
        shape_fit.fit_shape(frame)


@pytest.mark.parametrize("column", ["season", "predicted", "result"])
def test_a_missing_column_raises_naming_it(sampled, column):
    means, margins = sampled
    frame = _frame(means[:60], margins[:60]).drop(column)
    with pytest.raises(ValueError, match=f"needs a '{column}' column"):
        shape_fit.fit_shape(frame)


def test_a_negative_shrinkage_raises(sampled):
    """It would push the tilt AWAY from flat, sharpening every spike past what
    the data says — and it would still converge and still price."""
    means, margins = sampled
    with pytest.raises(ValueError, match="finite and non-negative"):
        shape_fit.fit_shape(_frame(means[:60], margins[:60]), shrinkage=-0.5)


def test_a_margin_outside_the_support_raises(sampled):
    means, margins = sampled
    frame = _frame(means[:60], margins[:59] + [distribution.SUPPORT + 5])
    with pytest.raises(ValueError, match="outside the"):
        shape_fit.fit_shape(frame)


def test_too_few_games_to_fit_raises():
    frame = _frame([1.0], [3])
    with pytest.raises(ValueError, match="at least 2 games"):
        shape_fit.fit_shape(frame)


def test_the_ascent_raises_if_the_objective_ever_FALLS(monkeypatch, sampled):
    """The monotonicity check is a claim until something proves it can fire.

    Both half-steps maximise the same objective, so on real data it never
    fires — which is exactly the condition under which a guard rots into
    decoration. Here the objective is forced downhill.
    """
    means, margins = sampled
    calls = {"n": 0}
    real = shape_fit._augmented_loglik

    def falling(*args, **kwargs):
        calls["n"] += 1
        return real(*args, **kwargs) - 1000.0 * calls["n"]

    monkeypatch.setattr(shape_fit, "_augmented_loglik", falling)
    with pytest.raises(ValueError, match="FELL by"):
        shape_fit.fit_shape(_frame(means[:200], margins[:200]))


# --- banded shapes ------------------------------------------------------------

def test_a_banded_shape_selects_by_the_absolute_conditioning_value():
    shapes = tuple(distribution.flat_shape(s) for s in (11.0, 13.0, 15.0))
    banded = shape_fit.BandedShape(edges=(3.0, 7.0), shapes=shapes)
    assert banded.shape_for(0.0).sigma == 11.0
    assert banded.shape_for(2.9).sigma == 11.0
    assert banded.shape_for(3.0).sigma == 13.0
    assert banded.shape_for(6.9).sigma == 13.0
    assert banded.shape_for(7.0).sigma == 15.0
    assert banded.shape_for(40.0).sigma == 15.0


def test_a_NEGATIVE_conditioning_value_raises():
    """The direction-free guard, one level up from MarginShape's absent field.

    A banded shape keyed on the SIGNED spread could pick a different
    distribution for a home favourite than for a home dog of the same size,
    which is direction — the one thing the shape may never carry.
    """
    banded = shape_fit.BandedShape(
        edges=(3.0,), shapes=(distribution.flat_shape(11.0),
                              distribution.flat_shape(15.0)))
    with pytest.raises(ValueError, match="is negative"):
        banded.shape_for(-3.0)


def test_a_non_finite_conditioning_value_raises():
    banded = shape_fit.BandedShape(
        edges=(3.0,), shapes=(distribution.flat_shape(11.0),
                              distribution.flat_shape(15.0)))
    with pytest.raises(ValueError, match="conditioning value is"):
        banded.shape_for(float("nan"))


def test_edges_and_shapes_must_line_up():
    with pytest.raises(ValueError, match="shapes were given"):
        shape_fit.BandedShape(edges=(3.0, 7.0),
                                 shapes=(distribution.flat_shape(13.0),))


def test_edges_must_be_increasing_and_non_negative():
    two = (distribution.flat_shape(11.0), distribution.flat_shape(15.0))
    three = two + (distribution.flat_shape(17.0),)
    with pytest.raises(ValueError, match="not strictly increasing"):
        shape_fit.BandedShape(edges=(7.0, 3.0), shapes=three)
    with pytest.raises(ValueError, match="is negative"):
        shape_fit.BandedShape(edges=(-1.0,), shapes=two)


def test_a_banded_fit_gives_the_bands_DIFFERENT_shapes():
    """Dictated: the low band is generated at sigma 10, the high band at 18."""
    low_means, low_margins = _sample(
        seed=21, n=350, shape=distribution.flat_shape(10.0))
    high_means, high_margins = _sample(
        seed=22, n=350, shape=distribution.flat_shape(18.0))
    frame = pl.concat([
        _frame(low_means, low_margins).with_columns(pl.lit(1.0).alias("abs_spread")),
        _frame(high_means, high_margins).with_columns(pl.lit(9.0).alias("abs_spread")),
    ])
    banded = shape_fit.fit_banded_shapes(
        frame, "abs_spread", edges=(5.0,), band_shrinkage=0.5)
    assert banded.shape_for(1.0).sigma < banded.shape_for(9.0).sigma - 3.0


def test_a_banded_fit_refuses_a_SIGNED_conditioning_column(sampled):
    """The absolute value is taken at the CALL SITE, so the property is visible
    there rather than buried in the fit."""
    means, margins = sampled
    frame = _frame(means[:200], margins[:200]).with_columns(
        pl.lit(-3.0).alias("spread"))
    with pytest.raises(ValueError, match="ABSOLUTE quantity"):
        shape_fit.fit_banded_shapes(frame, "spread", edges=(5.0,))


def test_a_band_with_too_few_games_raises_rather_than_fitting_noise(sampled):
    means, margins = sampled
    frame = _frame(means[:200], margins[:200]).with_columns(
        pl.lit(1.0).alias("abs_spread"))
    with pytest.raises(ValueError, match=r"band \[5.0, inf\) holds"):
        shape_fit.fit_banded_shapes(frame, "abs_spread", edges=(5.0,))


def test_a_missing_band_column_raises(sampled):
    means, margins = sampled
    with pytest.raises(ValueError, match="not a column"):
        shape_fit.fit_banded_shapes(
            _frame(means[:200], margins[:200]), "abs_spread", edges=(5.0,))



# --- what the 2026-08-24 mutation sweep found unguarded ------------------------

def test_the_model_that_is_FITTED_is_the_model_that_is_PRICED(sampled, fitted):
    """THE TEST THAT WOULD HAVE CAUGHT IT, and did not exist.

    The fitter builds probabilities through `_base_matrix` and `_tilted`, using
    `_distance_index` to fold |margin| onto the key profile. Pricing builds them
    through `margin_pmf`, using `MarginShape.multiplier`. Two paths, one model —
    and for a while they were two models: `multiplier` fell back to 1.0 beyond
    KEY_MAX while `_distance_index` folded the tail into kappa[28]. Every score
    in the ascent was computed against a distribution nobody could buy.
    """
    means, _ = sampled
    support = list(range(-distribution.SUPPORT, distribution.SUPPORT + 1))
    index = shape_fit._distance_index(support)
    probs, _ = shape_fit._tilted(
        shape_fit._base_matrix(means[:8], fitted.sigma, support),
        fitted.kappa, index)
    for row, mean in zip(probs, means[:8]):
        _, priced = distribution.margin_pmf(float(mean), fitted)
        assert np.abs(row - np.array(priced)).max() < 1e-15


def test_kappa_is_normalised_to_an_expectation_weighted_mean_of_one(sampled, fitted):
    """Pins the convention, so removing the normalisation is a failure.

    It is cosmetic — the PMF is scale-invariant — but a fitted profile whose
    numbers are not comparable across fits is a fitted profile nobody can read,
    and FITTED records these values by hand.
    """
    means, _ = sampled
    support = list(range(-distribution.SUPPORT, distribution.SUPPORT + 1))
    index = shape_fit._distance_index(support)
    probs, _ = shape_fit._tilted(
        shape_fit._base_matrix(means, fitted.sigma, support),
        fitted.kappa, index)
    expected = shape_fit._by_distance(probs, index).sum(axis=0)
    weighted = float((expected * np.array(fitted.kappa)).sum() / expected.sum())
    assert weighted == pytest.approx(1.0, abs=1e-9)


def test_a_key_profile_that_cannot_converge_RAISES(monkeypatch, sampled):
    """Unreachable on real data, which is exactly when a guard rots.

    Returning a half-converged profile would ship a shape that is not a fixed
    point of its own update, and nothing downstream could tell.
    """
    monkeypatch.setattr(shape_fit, "MAX_KAPPA_STEPS", 1)
    means, margins = sampled
    with pytest.raises(ValueError, match="did not converge in 1 steps"):
        shape_fit.fit_shape(_frame(means[:300], margins[:300]))


def test_an_ascent_that_cannot_SETTLE_raises(monkeypatch, sampled):
    monkeypatch.setattr(shape_fit, "MAX_SIGMA_STEPS", 1)
    means, margins = sampled
    with pytest.raises(ValueError, match="still gaining"):
        shape_fit.fit_shape(_frame(means[:300], margins[:300]))


def test_SPARSE_data_at_zero_shrinkage_drives_a_key_entry_to_zero_and_raises():
    """A reachable failure, and the reason `shrinkage` defaults above zero.

    With no margin beyond |5| in the sample, every distance from 6 up has an
    observed count of 0. At zero shrinkage the multiplicative update sets those
    kappa entries to exactly 0 on the first pass, and the next pass divides by
    their now-zero expected count. Raising names the cause; clamping would hide
    a sample too thin to fit the profile it was asked for.
    """
    rng = np.random.default_rng(0)
    means = rng.normal(0.0, 1.0, 300)
    margins = [int(m) for m in rng.integers(-5, 6, 300)]
    with pytest.raises(ValueError, match="zero expected count"):
        shape_fit.fit_shape(_frame(means, margins), shrinkage=0.0)
    # And the shipped default survives the same sample.
    shape_fit.fit_shape(_frame(means, margins),
                           shrinkage=shape_fit.KAPPA_SHRINKAGE)


def test_a_PREDICTED_margin_outside_the_support_raises(sampled):
    """Before this guard the failure surfaced as the monotonicity check
    tripping on the sigma step, which points at the ascent rather than at the
    input that broke it."""
    means, margins = sampled
    broken = list(means[:100])
    broken[7] = 500.0
    with pytest.raises(ValueError, match="predicted margin of"):
        shape_fit.fit_shape(_frame(broken, margins[:100]))


def test_tilted_raises_when_a_game_has_no_mass_anywhere():
    """Defence in depth: `fit_shape` now range-checks both the predicted mean
    and the realised margin, so this is unreachable from there. Exercised
    directly, because a guard that is never executed is a guard nobody knows
    still works."""
    support = list(range(-distribution.SUPPORT, distribution.SUPPORT + 1))
    index = shape_fit._distance_index(support)
    empty = np.zeros((2, len(support)))
    with pytest.raises(ValueError, match="summed to zero"):
        shape_fit._tilted(empty, (1.0,) * (distribution.KEY_MAX + 1), index)


def test_bands_shrink_toward_the_POOLED_profile_not_toward_FLAT():
    """The band_shrinkage target, asserted where dropping it would show.

    At a large band shrinkage every band's tilt must collapse onto the POOLED
    tilt, not onto no tilt at all. Dictated: the pooled sample carries a strong
    |3| spike, so a band shrunk toward it keeps that spike and a band shrunk
    toward flat loses it.
    """
    spiked = distribution.MarginShape(13.2, _kappa({3: 3.0}))
    low_means, low_margins = _sample(seed=31, n=500, shape=spiked)
    high_means, high_margins = _sample(seed=32, n=500, shape=spiked)
    frame = pl.concat([
        _frame(low_means, low_margins).with_columns(pl.lit(1.0).alias("abs_spread")),
        _frame(high_means, high_margins).with_columns(pl.lit(9.0).alias("abs_spread")),
    ])
    banded = shape_fit.fit_banded_shapes(
        frame, "abs_spread", edges=(5.0,), shrinkage=0.1, band_shrinkage=60.0)
    for conditioner in (1.0, 9.0):
        shape = banded.shape_for(conditioner)
        assert shape.kappa[3] / shape.kappa[5] > 2.0, (
            f"band at {conditioner} lost the pooled spike, so it is shrinking "
            "toward flat rather than toward the pooled profile"
        )


# --- FITTED: the promoted numbers, and the conditions that produced them ------

def test_fitted_records_the_form_and_the_window_not_only_the_scores():
    """A number without the conditions that produced it is not a measurement.

    P2a's 0.2596 could not be reproduced, P2c's 0.3655 depended on a history
    window nobody wrote down, and P2d measured its own estimator's bias and
    filed it as noise. This asserts the conditions are present, so a later
    edit that trims FITTED to the "interesting" numbers fails.
    """
    for key in ("lookback", "conditioning", "shrinkage", "band_edges",
                "fit_seasons", "fit_n", "holdout_n"):
        assert key in distribution.FITTED, key
    assert distribution.FITTED["fit_seasons"][1] < 2021, (
        "the shape was fitted into the holdout"
    )


def test_the_fitted_form_is_one_the_driver_can_actually_produce():
    """Guards a hand edit that drifts away from the grid that was searched."""
    from scripts.nfl_distribution_fit import (
        BAND_EDGES, CONDITIONING, LOOKBACKS, SHRINKAGES,
    )
    assert distribution.FITTED["lookback"] in LOOKBACKS
    assert distribution.FITTED["conditioning"] in CONDITIONING
    assert distribution.FITTED["shrinkage"] in SHRINKAGES
    assert distribution.FITTED["band_edges"] == BAND_EDGES


def test_the_key_tilt_is_worth_what_an_HONEST_ablation_says_it_is():
    """0.0987 of CRPS, not the 0.1766 a strawman baseline reported.

    The strawman switches the tilt off while KEEPING the sigma it was co-fitted
    with — which reads a band sigma as a dispersion, the exact thing
    distribution.py says it is not. Refitting sigma by maximum likelihood with
    the tilt off gives 13.96 / 13.66 / 14.28, landing on the raw residual sds,
    and the tilt's value drops 44%.

    This test asserted `> 0.15` until 2026-08-24 and would have kept the
    inflated figure alive through any re-measurement.
    """
    fitted = distribution.FITTED
    tilt = fitted["holdout_crps_no_tilt"] - fitted["holdout_crps"]
    assert 0.09 < tilt < 0.12, f"the tilt is now worth {tilt:.4f}"
    # The claim that survived unchanged: a Normal is wrong at |3| by ~3x.
    assert fitted["spike_3"] > 2.5 * fitted["spike_3_no_tilt"]
    # And the honest no-tilt sigmas must stay near the raw residual sds, or the
    # ablation has drifted back into holding a co-fitted width.
    for sigma in fitted["no_tilt_sigmas"]:
        assert 13.0 < sigma < 15.0, sigma


def test_the_model_still_loses_to_the_market_and_says_so():
    """P2d found the same gap on points. A phase that quietly stopped
    recording it would be a phase that started flattering itself."""
    fitted = distribution.FITTED
    assert fitted["holdout_crps"] > fitted["holdout_crps_market"]
    assert fitted["holdout_crps_model_point_mass"] > (
        fitted["holdout_crps_market_point_mass"])


def test_the_crps_gain_over_the_point_mass_is_the_HEDGING_BONUS_not_skill():
    """1/sqrt(2) = 0.7071 for any calibrated forecast. Measured: 0.7096.

    Pinned because an earlier draft of scoring.py's docstring presented this
    ratio as evidence the distribution beat the point estimate. It is
    arithmetic. If this ever drifts far from 0.7071 the model has become badly
    miscalibrated, which is the only thing the comparison can actually detect.
    """
    fitted = distribution.FITTED
    ratio = fitted["holdout_crps"] / fitted["holdout_crps_model_point_mass"]
    assert ratio == pytest.approx(1 / math.sqrt(2), abs=0.02)


def test_the_SEVEN_spike_miss_is_recorded_WITHOUT_overclaiming_it():
    """+1.41 points, and at n=1,279 that is NOT distinguishable from noise.

    The realised 7.82% carries a 95% interval of roughly [6.41%, 9.43%] and the
    model's 9.23% falls inside it (binomial p = 0.082). An earlier draft called
    the miss "measured rather than suspected" and said the break falls exactly
    on the holdout boundary — but 2014 (5.83%) and 2017 (6.64%) sit inside the
    training window and below the holdout mean, so it does not.

    The bound below is therefore deliberately one-sided and loose: it asserts
    the shipped number has not silently moved, and it does NOT assert that the
    miss is real. A later phase that fixes |7| should not turn this red.
    """
    fitted = distribution.FITTED
    realised, n = 0.0782, fitted["holdout_n"]
    half_width = 1.96 * math.sqrt(realised * (1 - realised) / n)
    assert abs(fitted["spike_7"] - realised) < 1.96 * half_width + 0.01, (
        "the fitted |7| mass has moved far enough that the noise explanation "
        "no longer covers it; re-measure before treating it as a break"
    )
    assert abs(fitted["spike_3"] - 0.1501) < 0.01, (
        "|3| no longer reproduces the benchmark window it is scored on"
    )


def test_a_very_large_shrinkage_does_not_trip_the_monotonicity_check(sampled):
    """The monotonicity threshold must be RELATIVE to the objective.

    Measured 2026-08-24: at shrinkage 1e7 the augmented objective reaches
    -2.19e10, where float64 resolves it to about 4e-06. An absolute threshold
    of 1e-08 therefore fired on a healthy fit — "the augmented log-likelihood
    FELL by 3.433e-05" — which is the same defect this module already fixed
    once for the CONVERGENCE criterion, arriving in the other guard.
    """
    means, margins = sampled
    shape = shape_fit.fit_shape(_frame(means[:400], margins[:400]),
                                   shrinkage=1e7)
    # At that shrinkage the fit is pinned to its target, which is the point:
    # what matters is that it RETURNS rather than raising.
    assert shape.sigma == pytest.approx(shape_fit.SIGMA_INIT, abs=1e-3)
    assert max(abs(k - 1.0) for k in shape.kappa) < 0.01
