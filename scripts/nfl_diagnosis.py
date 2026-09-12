"""P3c: where the model's gap to the closing line actually lives.

    python scripts/nfl_diagnosis.py

Report-only. It prints and writes nothing, fits nothing, and ships no
parameter — the phase exists to measure models already shipped.

BUILT AT TASK 2 RATHER THAN TASK 5, DELIBERATELY. P3b-2 measured Tasks 1, 4 and
5 with throwaway scripts that were never committed, and left three MASTER_NOTES
entries resting on prose descriptions of a method nobody could re-run. Task 6
then had to rebuild the lot — and rebuilding found two defects in its own
reconstruction, which is exactly the argument for having the driver first.

WHAT IT ANSWERS, in the plan's numbering:

  Q1  Is the gap LOCATION or DISPERSION? A bias is correctable arithmetic; a
      wider spread is a modelling limit, and no recentring touches it.
  Q3  When the model DISAGREES with the close, is it ever right? Bucketed by
      how loudly it disagrees.
  Q2  Does the gap CONCENTRATE in any of the eight pre-registered segments?
      **TUNING ONLY** — see `_report_segments` for why the holdout is not
      touched by a search.

Q4's permutation null, and the single holdout confirmation it licenses, are
Task 4 and are not in here yet.

BREAKEVEN IS 52.3810%, NOT 50%. Every rate below is printed beside it. A model
hitting 51% is a losing bet that reads like a winning model, and this phase's
single easiest misreport would be quoting a rate against a coin flip.

THE WINDOWS ARE NOT INTERCHANGEABLE. Tuning is where hypotheses are allowed to
come from. The holdout has already been read at least twice — P3's shape
selection and P3b-2's two rejected terms — so a number from it confirms, never
discovers. Both are printed side by side so the difference is visible rather
than asserted.
"""
from __future__ import annotations

import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import (  # noqa: E402
    backtest, distribution, fit, margin, market_scoring, markets, qb,
    segments, shape_fit, state, total,
)
from pipeline.nfl import nflverse  # noqa: E402

HISTORY_FROM = 1999

QB_COLUMNS = ("season", "week", "posteam", "play_type",
              "passer_player_id", "qb_epa", "cpoe")

TUNE_SEASONS = fit.TUNE_SEASONS
HOLDOUT_SEASONS = fit.HOLDOUT_SEASONS


def _rated(pbp: pl.DataFrame, qb_pbp: pl.DataFrame) -> pl.DataFrame:
    """The shipped P2c model: state-space rating plus the QB adjustment."""
    return qb.apply_to(
        state.run_filter(state.weekly_observations(pbp)),
        qb.team_adjustment(qb_pbp),
    )


def _priced(rated: pl.DataFrame, schedules: pl.DataFrame,
            seasons: tuple[int, int]) -> pl.DataFrame:
    """Games in ``seasons`` with the rating edge and P2d's conditional mean."""
    games = backtest.evaluation_games(schedules, seasons=seasons)
    priced = backtest.rating_edges(games, lambda s, w: rated.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    return margin.predict(priced, margin.MarginParams()).with_columns(
        pl.col("spread_line").abs().alias("abs_spread")
    )


def _cover_probabilities(frame: pl.DataFrame, banded) -> list[float]:
    """P(home covers) per game, off the shipped margin PMF.

    THE CONDITIONER IS THE SHIPPED ONE. `distribution.FITTED["conditioning"]`
    records what P3 selected out of sample; hardcoding a different one here
    would score a model this repo does not run.
    """
    conditioning = distribution.FITTED["conditioning"]
    out = []
    for game in frame.iter_rows(named=True):
        value = 0.0 if conditioning == "none" else game[conditioning]
        support, probs = distribution.margin_pmf(game["predicted"],
                                                 banded.shape_for(value))
        out.append(markets.spread_price(support, probs,
                                        float(game["spread_line"])).cover)
    return out


def _report_decomposition(label: str, frame: pl.DataFrame) -> None:
    """Q1 for one window: the model's error against reality, and the market's."""
    observed = frame["result"].to_list()
    model = market_scoring.error_decomposition(frame["predicted"].to_list(),
                                               observed)
    market = market_scoring.error_decomposition(frame["spread_line"].to_list(),
                                                observed)
    print(f"\n  {label}  n={model['n']}")
    print(f"    {'':<18}{'bias':>9}{'sd':>10}{'MAE':>10}{'MSE':>11}")
    for name, d in (("model", model), ("market (close)", market)):
        print(f"    {name:<18}{d['bias']:>+9.4f}{d['sd']:>10.4f}"
              f"{d['mae']:>10.4f}{d['mse']:>11.4f}")
    print(f"    identity residual: model {model['identity_residual']:.2e}, "
          f"market {market['identity_residual']:.2e}  (mse = bias^2 + var)")

    excess_bias = abs(model["bias"]) - abs(market["bias"])
    excess_sd = model["sd"] - market["sd"]
    print(f"    EXCESS over the market:  |bias| {excess_bias:+.4f}   "
          f"sd {excess_sd:+.4f}")
    verdict = ("LOCATION" if abs(excess_bias) > abs(excess_sd) else "DISPERSION")
    print(f"    -> the gap is mostly {verdict}")

    gap = market_scoring.mean_with_interval(
        [p - line for p, line in zip(frame["predicted"].to_list(),
                                     frame["spread_line"].to_list())])
    print(f"    mean(predicted - close) = {gap['mean']:+.4f} "
          f"[{gap['lo']:+.4f}, {gap['hi']:+.4f}]  sd {gap['sd']:.4f}")


def _report_buckets(label: str, frame: pl.DataFrame, probs: list[float]) -> None:
    """Q3 for one window: is the model ever right when it disagrees loudly?"""
    print(f"\n  {label}")
    print(f"    {'gap':<14}{'n':>6}{'push':>6}{'rate':>9}{'edge':>9}"
          f"{'95% CI':>20}{'need':>9}")
    for b in market_scoring.disagreement_buckets(frame, probs):
        if b.get("empty"):
            print(f"    {b['bucket']:<14}{0:>6}{'':>6}{'(empty)':>9}")
            continue
        need = b["resolvable_at"]
        need_s = f"{need:,}" if need else "--"
        print(f"    {b['bucket']:<14}{b['graded']:>6}{b['pushes']:>6}"
              f"{b['rate']:>8.2%}{b['edge']:>+9.2%}"
              f"   [{b['ci'][0]:.2%}, {b['ci'][1]:.2%}]{need_s:>9}")


def _report_segments(frame: pl.DataFrame, probs: list[float]) -> None:
    """Q2 and Q4 on the TUNING window only. Discovery, never confirmation.

    THIS FUNCTION IS NOT CALLED ON THE HOLDOUT AND THAT IS THE POINT. 2021-2025
    has already been read at least twice — P3's shape selection and P3b-2's two
    rejected terms — and a segment search is exactly the work that destroys a
    holdout: twenty comparisons on a twice-read sample finds a winner by
    construction. Tuning is where hypotheses are allowed to come from. Task 4
    freezes the candidates, builds the permutation null, and spends the holdout
    once.
    """
    print(f"\n    {'segment':<22}{'level':<20}{'n':>6}{'rate':>9}{'edge':>9}"
          f"{'95% CI':>20}{'need':>10}")
    for segment in segments.SEGMENTS:
        levels = segments.assign(frame, segment)
        dropped = sum(1 for level in levels if level is None)
        for level in segment.levels:
            keep = [i for i, got in enumerate(levels) if got == level]
            if not keep:
                print(f"    {segment.name:<22}{level:<20}{0:>6}{'(empty)':>9}")
                continue
            record = market_scoring.ats_record(frame[keep],
                                               [probs[i] for i in keep])
            lo, hi = market_scoring.wilson_interval(record["wins"],
                                                    record["graded"])
            need = (market_scoring.games_needed(record["rate"])
                    if record["rate"] > market_scoring.BREAKEVEN_AT_MINUS_110
                    else None)
            need_s = f"{need:,}" if need else "--"
            flag = " *" if record["rate"] > market_scoring.BREAKEVEN_AT_MINUS_110 else ""
            print(f"    {segment.name:<22}{level:<20}{record['graded']:>6}"
                  f"{record['rate']:>8.2%}{record['edge']:>+9.2%}"
                  f"   [{lo:.2%}, {hi:.2%}]{need_s:>10}{flag}")
        if dropped:
            print(f"    {'':<22}{'(dropped)':<20}{dropped:>6}")


# FROZEN 2026-09-12 FROM THE TUNING SEARCH, BEFORE THE HOLDOUT WAS TOUCHED.
# The four levels that cleared breakeven on tuning, ranked by how close each is
# to resolvable (games needed / games held). Written into MASTER_NOTES the same
# day. Confirming FOUR pre-specified hypotheses is four comparisons, not the
# nineteen the search ran, which is why these are tested at Bonferroni 0.05/4
# while the full search below gets the permutation null instead.
FROZEN_CANDIDATES = (
    ("rest edge", "away rested"),
    ("week phase", "early (2-4)"),
    ("wind (outdoor only)", "windy (>=15)"),
    ("favourite size", "big (>7)"),
)
CANDIDATE_ALPHA = 0.05 / len(FROZEN_CANDIDATES)


def _level_groups(frame, probs):
    """Every segment level as indices into the PUSH-FREE outcome list."""
    kept, _kept_probs, outcomes = market_scoring.ats_outcomes(frame, probs)
    position = {frame_index: i for i, frame_index in enumerate(kept)}
    groups, labels = [], []
    for segment in segments.SEGMENTS:
        levels = segments.assign(frame, segment)
        for level in segment.levels:
            members = [position[i] for i, got in enumerate(levels)
                       if got == level and i in position]
            if members:
                groups.append(members)
                labels.append((segment.name, level))
    return outcomes, groups, labels


def _report_holdout_confirmation(frame, probs) -> None:
    """SPENDS THE HOLDOUT. Once, on a candidate list frozen before this ran.

    Two different questions, deliberately answered two different ways. The four
    frozen candidates are four PRE-SPECIFIED hypotheses, so a Bonferroni
    correction over four is the right price. Re-running the whole nineteen-level
    search here would be a second search on a third window, and gets the
    permutation null instead -- comparing its winner against 52.3810% would
    answer a question nobody asked.
    """
    outcomes, groups, labels = _level_groups(frame, probs)
    lookup = dict(zip(labels, groups))

    print("\n  A. the FOUR FROZEN CANDIDATES, Bonferroni at "
          f"{CANDIDATE_ALPHA:.4f}")
    print(f"    {'candidate':<42}{'n':>6}{'rate':>9}{'p':>10}  verdict")
    for key in FROZEN_CANDIDATES:
        members = lookup.get(key)
        if not members:
            print(f"    {key[0] + ' / ' + key[1]:<42}{'(absent)':>6}")
            continue
        wins, n = sum(outcomes[i] for i in members), len(members)
        rate = wins / n
        p = market_scoring.binomial_tail_p(wins, n)
        verdict = "SURVIVES" if p < CANDIDATE_ALPHA else "fails"
        print(f"    {key[0] + ' / ' + key[1]:<42}{n:>6}{rate:>8.2%}"
              f"{p:>10.4f}  {verdict}")

    print("\n  B. the full 19-level search, priced by PERMUTATION")
    for two_sided in (True, False):
        null = market_scoring.best_segment_null(outcomes, groups, draws=2000,
                                                two_sided=two_sided)
        kind = "two-sided |rate - breakeven|" if two_sided else "one-sided rate"
        print(f"    {kind:<30} observed {null['observed']:.4f}   "
              f"null median {null['null_median']:.4f}   "
              f"p95 {null['null_p95']:.4f}   p = {null['p_value']:.4f}")
    print(f"    ({len(groups)} levels, 2,000 shuffles. The reference is the best")
    print("     of the SAME search on shuffled outcomes, not a fixed threshold.)")


def main() -> None:
    nflverse.use_shared_cache()

    last = HOLDOUT_SEASONS[1]
    print(f"loading pbp {HISTORY_FROM}-{last} ...", flush=True)
    raw = nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1)))
    pbp = backtest.narrow(raw)
    qb_pbp = raw.select(QB_COLUMNS)
    schedules = nfl.load_schedules()

    print("running the state filter with the QB layer ...", flush=True)
    rated = _rated(pbp, qb_pbp)

    tune = _priced(rated, schedules, TUNE_SEASONS).filter(
        ~pl.col("season").is_in(total.EMPTY_STADIUM_SEASONS))
    hold = _priced(rated, schedules, HOLDOUT_SEASONS)
    banded = shape_fit.shipped_shape()

    print(f"\nbreakeven at -110 = {market_scoring.BREAKEVEN_AT_MINUS_110:.4%}"
          "   (NOT 50% -- a 51% model is a losing bet)")

    print("\n=== Q1. is the gap LOCATION or DISPERSION? ===")
    _report_decomposition(f"TUNE    {TUNE_SEASONS} excl 2020", tune)
    _report_decomposition(f"HOLDOUT {HOLDOUT_SEASONS}", hold)

    print("\n=== Q3. when the model disagrees with the close, is it right? ===")
    _report_buckets(f"TUNE    {TUNE_SEASONS} excl 2020", tune,
                    _cover_probabilities(tune, banded))
    _report_buckets(f"HOLDOUT {HOLDOUT_SEASONS}", hold,
                    _cover_probabilities(hold, banded))
    print("\n=== Q2/Q4. the eight PRE-REGISTERED segments -- TUNING ONLY ===")
    print("  Discovery window. The holdout is not touched here: it has already")
    print("  been read twice, and a twenty-comparison search would find a")
    print("  winner on it by construction. Task 4 freezes these candidates,")
    print("  builds the permutation null, and spends the holdout once.")
    # ATTACH FIRST, THEN PRICE. `attach` is an inner join and polars does not
    # promise it preserves row order, so computing the cover probabilities on
    # `tune` and then indexing them against the JOINED frame would silently
    # pair each game with another game's price. Pricing the attached frame
    # makes the alignment structural rather than hoped for.
    tune_segmented = segments.attach(tune, schedules)
    _report_segments(tune_segmented,
                     _cover_probabilities(tune_segmented, banded))
    print("\n  * marks a level above the 52.3810% breakeven. Four buckets in")
    print("  Q3 plus twenty here is ~24 comparisons -- the BEST of that many")
    print("  noisy rates clears breakeven routinely with no edge present, which")
    print("  is what Task 4's permutation null exists to price.")

    print("\n=== Q4. THE HOLDOUT, SPENT ONCE, ON A FROZEN LIST ===")
    hold_segmented = segments.attach(hold, schedules)
    _report_holdout_confirmation(hold_segmented,
                                 _cover_probabilities(hold_segmented, banded))

    print("\n  'need' is the games required to DEMONSTRATE that bucket's rate")
    print("  at 80% power. Compare it against the bucket's own n before")
    print("  believing any of them.")


if __name__ == "__main__":
    main()
