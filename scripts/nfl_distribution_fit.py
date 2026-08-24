"""Fit the margin DISTRIBUTION, choose its form on an inner split, score once.

    python scripts/nfl_distribution_fit.py

Report-only: it prints and writes nothing. Promoting a result means editing
`distribution.FITTED` and the shipped defaults by hand — the same contract as
scripts/fit_nfl_state.py and scripts/nfl_margin_fit.py.

WHAT IT ANSWERS THAT P2D COULD NOT. MAE and RMSE score a point estimate, so
two distributions with the same mean score identically under both. This scores
distributions: CRPS as the headline (it reduces to MAE for a point mass, so
P2d's 10.3339 sits on the same axis), log-loss on the markets a bet actually
settles against, and a non-randomized PIT for calibration.

THE INNER SPLIT IS THE POINT. Score candidate shape windows on games those
windows contain and the longest window wins by construction. So the FORM —
lookback length, what the shape conditions on, how hard the tilt is shrunk — is
chosen on 2016-2019, which is out of sample for every candidate because every
candidate is fitted on seasons ending 2015. Only then is the chosen form
refitted on the same lookback ending 2020 and scored once on 2021-2025.

HISTORY_FROM IS 1999 AND IT MATTERS, for the reason nfl_margin_fit.py records:
the state filter is insensitive to it but the QB layer is not, because a
quarterback's career average depends on how much of his career was loaded.
Naming it here is how that stops being an unrecorded input.

THE MARKET GETS ITS OWN SHAPE. Wrapping the closing spread in a shape fitted to
OUR residuals would hand the market a dispersion tuned to a worse mean than its
own, and every point of that mismatch would flatter us. Both variants are
printed. The fair comparison is the one where each mean wears the shape fitted
to its own residuals, so the difference is attributable to the mean alone.
"""
from __future__ import annotations

import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import (  # noqa: E402
    backtest, distribution, fit, margin, markets, qb, scoring, state,
)
from pipeline.nfl import nflverse  # noqa: E402

HISTORY_FROM = 1999

# The QB layer's columns. Selected explicitly because load_pbp returns 372 and
# carrying them all through two passes is what made a walk-forward take 48
# minutes instead of 5.
QB_COLUMNS = ("season", "week", "posteam", "play_type",
              "passer_player_id", "qb_epa", "cpoe")

# The inner split. INNER_FIT ends before INNER_SCORE opens, so every candidate
# is scored out of sample and a longer lookback earns its place rather than
# being handed it.
INNER_FIT_END = 2015
INNER_SCORE = (2016, 2019)

# The earliest season a rating exists for: history opens in 1999 and
# fit.MIN_BURN_IN_SEASONS is 2, so 2001 is the first season whose filter is warm.
EARLIEST_RATED = HISTORY_FROM + fit.MIN_BURN_IN_SEASONS

# Candidate forms. Lookback is in SEASONS so the same number means the same
# thing at both ends of the split: 15 ending 2015 is 2001-2015, and 15 ending
# 2020 is 2006-2020.
LOOKBACKS = (5, 10, 15)
CONDITIONING = ("none", "abs_mean", "abs_spread")
SHRINKAGES = (0.0, 0.1, 0.5, 1.0, 2.0)

# THE SELECTION IS IN TWO STAGES, BECAUSE ONE METRIC CANNOT SEE BOTH THINGS.
# Measured 2026-08-24 on the pre-holdout window: across shrinkage 0 to 2 the
# holdout CRPS of the abs_spread form moves 7.3328 -> 7.3439, i.e. 0.0002
# between 0 and 1.0 — noise — while the averaged P(|margin| = 3) moves 14.84%
# -> 12.50%, a 2.3-point collapse of the exact quantity the phase gate is
# about. A first run selected shrinkage on CRPS, took 1.0 on a 0.0002 margin,
# and failed the gate by 2.5 points as a direct consequence.
#
# That is "do not fit against a metric that cannot see the thing you are
# fitting" for the third time in this project. So:
#
#   stage 1  lookback and conditioning, by inner-split CRPS. They move it by
#            0.06, three hundred times the shrinkage effect, so CRPS sees them.
#   stage 2  shrinkage, by how well the averaged PMF reproduces the key
#            numbers ON THE INNER SCORE WINDOW. That is the only instrument
#            that can see it, and it is still out of sample.
#
# Neither stage touches the holdout.
SHRINKAGE_FOR_FORM = 0.1

# Where the key-number structure changes, measured 2026-08-24 on 1999-2020:
# raw |3| frequency runs 14.56% at a pick'em, 17.90% at a spread of 3-3.5, and
# 11.25% at 10 or more. Three bands, not four, because the 5-season lookback
# holds only about 1,300 games and a band of 300 fits noise.
BAND_EDGES = (3.0, 7.0)

# The realised key-number frequencies of the benchmark set itself, measured
# 2026-08-24: REG, weeks 2-18, 2021-2025, n=1,279. NOT the 14.94% / 9.02% the
# spec's gate quotes — those are 2002-2025 including postseason, a different
# population, and |7| has decayed 1.6 points since. See MASTER_NOTES.
GATE_TARGETS = {3: 0.1501, 7: 0.0782}


def _rated(pbp: pl.DataFrame, qb_pbp: pl.DataFrame) -> pl.DataFrame:
    """The shipped P2c model: state-space rating plus the QB adjustment."""
    return qb.apply_to(
        state.run_filter(state.weekly_observations(pbp)),
        qb.team_adjustment(qb_pbp),
    )


def _price(rated: pl.DataFrame, schedules: pl.DataFrame,
           seasons: tuple[int, int]) -> pl.DataFrame:
    """Games in ``seasons`` with the rating edge and P2d's conditional mean."""
    games = backtest.evaluation_games(schedules, seasons=seasons)
    priced = backtest.rating_edges(games, lambda s, w: rated.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    return margin.predict(priced, margin.MarginParams()).with_columns(
        pl.col("predicted").abs().alias("abs_mean"),
        pl.col("spread_line").abs().alias("abs_spread"),
    )


def _fit_form(frame: pl.DataFrame, conditioning: str, shrinkage: float):
    """One candidate form, fitted. Returns something with ``shape_for``."""
    if conditioning == "none":
        shape = distribution.fit_shape(frame, shrinkage=shrinkage)
        return distribution.BandedShape(edges=(), shapes=(shape,))
    return distribution.fit_banded_shapes(
        frame, conditioning, edges=BAND_EDGES, shrinkage=shrinkage,
        band_shrinkage=max(shrinkage, 1.0))


def _score(frame: pl.DataFrame, banded, conditioning: str,
           mean_column: str = "predicted") -> dict:
    """Every distributional number, for one frame and one fitted form."""
    total_crps = 0.0
    cover_probs, cover_outcomes, pushes = [], [], 0
    home_probs, home_outcomes, ties = [], [], 0
    pit_below, pit_at = [], []
    spike = {3: 0.0, 7: 0.0}

    for game in frame.iter_rows(named=True):
        conditioner = 0.0 if conditioning == "none" else game[conditioning]
        shape = banded.shape_for(conditioner)
        support, probs = distribution.margin_pmf(game[mean_column], shape)
        observed = int(game["result"])
        total_crps += scoring.crps(support, probs, float(observed))

        price = markets.spread_price(support, probs, float(game["spread_line"]))
        if observed == game["spread_line"]:
            pushes += 1
        else:
            cover_probs.append(price.cover)
            cover_outcomes.append(1 if observed > game["spread_line"] else 0)

        home, _away, tie = markets.moneyline(support, probs)
        if observed == 0:
            ties += 1
        else:
            home_probs.append(home)
            home_outcomes.append(1 if observed > 0 else 0)

        below, at = distribution.cdf_bracket(support, probs, observed)
        pit_below.append(below)
        pit_at.append(at)
        for distance in spike:
            spike[distance] += (probs[support.index(distance)]
                                + probs[support.index(-distance)])

    n = frame.height
    return {
        "n": n,
        "crps": total_crps / n,
        "ats_logloss": scoring.log_loss(cover_probs, cover_outcomes),
        "ats_pushes": pushes,
        "ml_logloss": scoring.log_loss(home_probs, home_outcomes),
        "ml_ties": ties,
        "pit": scoring.pit_histogram(pit_below, pit_at, bins=10),
        "spike": {d: v / n for d, v in spike.items()},
    }


def _point_mass_crps(frame: pl.DataFrame, column: str) -> float:
    """CRPS of the degenerate forecast, which is exactly MAE. The ladder."""
    return sum(
        scoring.crps([float(row[column])], [1.0], float(row["result"]))
        for row in frame.iter_rows(named=True)
    ) / frame.height


def _window(frame: pl.DataFrame, lookback: int, end: int) -> pl.DataFrame:
    start = max(EARLIEST_RATED, end - lookback + 1)
    return frame.filter(pl.col("season").is_between(start, end))


def main() -> None:
    nflverse.use_shared_cache()   # disk cache: see its docstring
    fit.assert_disjoint(fit.TUNE_SEASONS, fit.HOLDOUT_SEASONS)

    last = fit.HOLDOUT_SEASONS[1]
    print(f"loading pbp {HISTORY_FROM}-{last} ...", flush=True)
    raw = nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1)))
    rated = _rated(backtest.narrow(raw), raw.select(list(QB_COLUMNS)))
    del raw
    schedules = nfl.load_schedules()

    print("pricing ...", flush=True)
    pre = _price(rated, schedules, (EARLIEST_RATED, 2020))
    inner_score = _price(rated, schedules, INNER_SCORE)
    holdout = _price(rated, schedules, fit.HOLDOUT_SEASONS)
    print(f"  pre-holdout {pre.height}   inner score {inner_score.height}   "
          f"HOLDOUT {holdout.height}")

    print(f"\nINNER SPLIT — fit on seasons <= {INNER_FIT_END}, score on "
          f"{INNER_SCORE}. The selection happens here and only here.")
    print(f"{'lookback':>9} {'conditioning':>13} {'shrink':>7}   "
          f"{'fit n':>6}  {'CRPS':>8}  {'ATS ll':>7}  {'sigma':>6}")
    results = {}
    for lookback in LOOKBACKS:
        window = _window(pre, lookback, INNER_FIT_END)
        for conditioning in CONDITIONING:
            for shrinkage in SHRINKAGES:
                key = (lookback, conditioning, shrinkage)
                try:
                    banded = _fit_form(window, conditioning, shrinkage)
                except ValueError as e:
                    print(f"{lookback:>9} {conditioning:>13} {shrinkage:>7.2f}"
                          f"   unscoreable — {e}")
                    continue
                scored = _score(inner_score, banded, conditioning)
                results[key] = scored
                sigmas = "/".join(f"{s.sigma:.2f}" for s in banded.shapes)
                print(f"{lookback:>9} {conditioning:>13} {shrinkage:>7.2f}   "
                      f"{window.height:>6}  {scored['crps']:8.4f}  "
                      f"{scored['ats_logloss']:7.4f}  {sigmas:>6}")

    # STAGE 1 — the form, by CRPS, at a fixed mild shrinkage.
    form_only = {k: v for k, v in results.items() if k[2] == SHRINKAGE_FOR_FORM}
    lookback, conditioning, _ = min(form_only, key=lambda k: form_only[k]["crps"])
    print(f"\nSTAGE 1 — form by inner CRPS at shrinkage {SHRINKAGE_FOR_FORM}: "
          f"lookback {lookback}, conditioning {conditioning}")

    # STAGE 2 — the shrinkage, by key-number reproduction on the same inner
    # window. CRPS is blind to this by construction: it integrates the CDF, so
    # reshuffling two points of mass between |3| and its neighbours barely
    # moves it.
    print("\nSTAGE 2 — shrinkage by key-number reproduction (inner score, "
          "still out of sample)")
    inner_real = {d: float((inner_score["result"].abs() == d).mean())
                  for d in GATE_TARGETS}
    print(f"{'shrink':>7}  {'P(|3|)':>8} {'err':>8}  {'P(|7|)':>8} {'err':>8}  "
          f"{'worst':>7}  {'CRPS':>7}")
    spike_errors = {}
    for shrinkage in SHRINKAGES:
        key = (lookback, conditioning, shrinkage)
        if key not in results:
            continue
        scored = results[key]
        errors = {d: scored["spike"][d] - inner_real[d] for d in GATE_TARGETS}
        spike_errors[shrinkage] = max(abs(e) for e in errors.values())
        print(f"{shrinkage:>7.2f}  {scored['spike'][3]:>8.4f} "
              f"{errors[3]:>+8.4f}  {scored['spike'][7]:>8.4f} "
              f"{errors[7]:>+8.4f}  {spike_errors[shrinkage]:>7.4f}  "
              f"{scored['crps']:>7.4f}")
    shrinkage = min(spike_errors, key=lambda s: spike_errors[s])
    chosen = (lookback, conditioning, shrinkage)
    print(f"\nCHOSEN: lookback {lookback}, conditioning {conditioning}, "
          f"shrinkage {shrinkage} "
          f"(inner CRPS {results[chosen]['crps']:.4f}, worst spike error "
          f"{spike_errors[shrinkage]:.4f})")

    final_window = _window(pre, lookback, 2020)
    banded = _fit_form(final_window, conditioning, shrinkage)
    print(f"refitted on {final_window['season'].min()}-"
          f"{final_window['season'].max()}, n={final_window.height}")

    # The market's own shape, fitted the same way on the same window from the
    # closing spread. Without it the market wears a dispersion tuned to a
    # different mean, and every point of that mismatch flatters us.
    market_window = final_window.drop("predicted").with_columns(
        pl.col("spread_line").alias("predicted"))
    market_banded = _fit_form(market_window, conditioning, shrinkage)

    print("\n" + "=" * 78)
    print(f"HOLDOUT {fit.HOLDOUT_SEASONS}, weeks 2-18, n={holdout.height}. "
          "SCORED ONCE.")
    print("=" * 78)
    model = _score(holdout, banded, conditioning)
    market_own = _score(holdout, market_banded, conditioning,
                        mean_column="spread_line")
    market_ours = _score(holdout, banded, conditioning,
                         mean_column="spread_line")

    print("\nCRPS in POINTS — a point mass scores exactly its absolute error,")
    print("so P2d's numbers and these sit on one axis.")
    print(f"  model, POINT MASS  (= P2d MAE)   {_point_mass_crps(holdout, 'predicted'):8.4f}")
    print(f"  market, POINT MASS (= P2d MAE)   {_point_mass_crps(holdout, 'spread_line'):8.4f}")
    print(f"  MODEL PMF                        {model['crps']:8.4f}")
    print(f"  market PMF, its OWN shape        {market_own['crps']:8.4f}   "
          "<- the fair comparison")
    print(f"  market PMF, wearing OUR shape    {market_ours['crps']:8.4f}   "
          "(reported so the comparison cannot be accused of being rigged)")

    # WHAT THE TILT BUYS, which is the only number that isolates P3's own
    # contribution. Against the SAME sigma with kappa switched off, so the
    # comparison is the tilt alone and not the tilt plus a re-fitted width.
    no_tilt = distribution.BandedShape(
        edges=banded.edges,
        shapes=tuple(distribution.flat_shape(s.sigma) for s in banded.shapes))
    bare = _score(holdout, no_tilt, conditioning)
    print(f"  NO TILT, same sigma               {bare['crps']:8.4f}   "
          f"<- what the key profile is worth: "
          f"{bare['crps'] - model['crps']:+.4f}")

    print("\nlog loss on the markets a bet settles against (nats, lower better)")
    for label, scored in (("model", model), ("market", market_own)):
        print(f"  {label:<8} ATS {scored['ats_logloss']:.4f} "
              f"(n={scored['n'] - scored['ats_pushes']}, "
              f"{scored['ats_pushes']} pushes excluded)   "
              f"ML {scored['ml_logloss']:.4f} "
              f"({scored['ml_ties']} ties excluded)")

    print("\nPIT (non-randomized, 10 bins; 1.00 everywhere = calibrated)")
    print("  " + "  ".join(f"{b:.2f}" for b in model["pit"]))
    print(f"  worst deviation from flat: "
          f"{max(abs(b - 1.0) for b in model['pit']):.3f}")

    print("\nGATE — the averaged PMF against the key numbers of THE GAMES IT "
          "WAS SCORED ON")
    for distance, target in GATE_TARGETS.items():
        got = model["spike"][distance]
        print(f"  P(|margin| = {distance})   model {got:.4%}   realised "
              f"{target:.4%}   diff {got - target:+.4%}   "
              f"(no tilt: {bare['spike'][distance]:.4%})")

    print("\nBOTH CONDITIONING VARIANTS ON THE HOLDOUT, whichever was chosen.")
    print("If the shape conditions on the market spread then part of any")
    print("distributional win is borrowed from the market, and the reader must")
    print("be able to see how much without re-running anything.")
    for variant in CONDITIONING:
        try:
            other = _fit_form(final_window, variant, shrinkage)
        except ValueError as e:
            print(f"  {variant:>13}  unscoreable — {e}")
            continue
        scored = _score(holdout, other, variant)
        print(f"  {variant:>13}  CRPS {scored['crps']:8.4f}   "
              f"ATS ll {scored['ats_logloss']:.4f}   "
              f"P(|3|) {scored['spike'][3]:.4%}   "
              f"P(|7|) {scored['spike'][7]:.4%}")

    print("\n" + "-" * 78)
    print("TO PROMOTE, paste this into analysis/nfl/distribution.py. A number "
          "without\nthe conditions that produced it is not a measurement, so "
          "the form and the\nwindow travel with the scores.")
    print("-" * 78)
    for line in _fitted_literal(chosen, final_window, banded, model,
                                market_own, holdout):
        print(line)

    note = promotion_note(getattr(distribution, "FITTED", None), chosen,
                          model["crps"])
    if note:
        print("\n" + note)


def _fitted_literal(chosen, final_window, banded, model, market, holdout) -> list[str]:
    """The FITTED dict, ready to paste. Printed rather than written, on purpose.

    Promotion is a hand edit here for the same reason it is in
    scripts/fit_nfl_state.py and scripts/nfl_margin_fit.py: a script that
    rewrites the model it just scored can change a shipped price without anyone
    reading the diff.
    """
    lookback, conditioning, shrinkage = chosen
    sigmas = ", ".join(f"{s.sigma:.4f}" for s in banded.shapes)
    return [
        "FITTED = {",
        f'    "lookback": {lookback},',
        f'    "conditioning": {conditioning!r},',
        f'    "shrinkage": {shrinkage},',
        f'    "band_edges": {BAND_EDGES if conditioning != "none" else ()},',
        f'    "fit_seasons": ({final_window["season"].min()}, '
        f'{final_window["season"].max()}),',
        f'    "fit_n": {final_window.height},',
        f'    "sigmas": ({sigmas},),',
        f'    "holdout_n": {holdout.height},',
        f'    "holdout_crps": {model["crps"]:.4f},',
        f'    "holdout_crps_market": {market["crps"]:.4f},',
        f'    "holdout_crps_model_point_mass": '
        f'{_point_mass_crps(holdout, "predicted"):.4f},',
        f'    "holdout_crps_market_point_mass": '
        f'{_point_mass_crps(holdout, "spread_line"):.4f},',
        f'    "holdout_ats_logloss": {model["ats_logloss"]:.4f},',
        f'    "holdout_ml_logloss": {model["ml_logloss"]:.4f},',
        f'    "holdout_pit_worst": '
        f'{max(abs(b - 1.0) for b in model["pit"]):.4f},',
        f'    "spike_3": {model["spike"][3]:.6f},   # realised '
        f'{GATE_TARGETS[3]:.4f}',
        f'    "spike_7": {model["spike"][7]:.6f},   # realised '
        f'{GATE_TARGETS[7]:.4f}',
        "}",
    ]


def promotion_note(shipped: dict | None, chosen: tuple,
                   holdout_crps: float) -> str | None:
    """What, if anything, to say about the fit against what is already shipped.

    ``shipped`` is None on a bootstrap run — the first fit, or any re-fit after
    someone deletes FITTED to start clean. That is a real case, not a
    placeholder: nothing is being drifted away from yet.
    """
    if shipped is None:
        return ("Nothing is shipped yet, so there is nothing to have drifted "
                "from. Paste the block above.")
    current = (shipped["lookback"], shipped["conditioning"], shipped["shrinkage"])
    if current != chosen:
        return (f"NOTE: the chosen form {chosen} differs from the shipped "
                f"{current}. Promote it by editing analysis/nfl/distribution.py, "
                "not from here.")
    if abs(shipped["holdout_crps"] - holdout_crps) > 5e-5:
        return (f"NOTE: the form is unchanged but the holdout CRPS moved, "
                f"{shipped['holdout_crps']:.4f} -> {holdout_crps:.4f}. Upstream "
                "data changed under a fixed model; record that before "
                "promoting, because a score whose input moved is a new "
                "measurement wearing an old one's name.")
    return None


if __name__ == "__main__":
    main()
