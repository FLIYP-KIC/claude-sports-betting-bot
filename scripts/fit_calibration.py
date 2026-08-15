"""Walk-forward validation + fit of the MLB alpha calibration map.

    .venv/bin/python scripts/fit_calibration.py

Answers one question before any calibration reaches live pricing: does an
isotonic map fitted on earlier seasons improve the alpha on a HELD-OUT later
season, by enough to clear the same noise floor that governed k_starter and
k_bullpen?

WHAT IS CALIBRATED, AND WHY THERE. The live path is

    anchor (market) -> alpha (model) -> logit_blend(w) -> EV/Kelly gate

and the calibration map goes on the ALPHA, before the blend. That is not a
preference, it is the only fittable option: calibrating p_final would need
historical market anchors, and no free source gives us closing odds back to
2023 (see scripts/backtest_mlb.py's limitation header). Alpha-vs-outcome is
reconstructable, so alpha is where the map can be honestly fitted.

The alpha scored here is the LIVE configuration — team strength + starter FIP,
k_bullpen=0 — because bullpen_delta is deliberately dormant in production
(run_daily.build_mlb_candidates). Calibrating a model configuration that
production does not run would produce a map that corrects the wrong error.

REPORT-ONLY, like every other fit script here: it writes a validation report
and a candidate artifact, and never edits a constant or promotes itself.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.blend import logit, sigmoid                            # noqa: E402
from analysis.bullpen_history import enrich_rows_with_fips           # noqa: E402
from analysis.calibration import apply_isotonic, fit_isotonic        # noqa: E402
from analysis.mlb_alpha import (                                     # noqa: E402
    HFA_HOME_PROB,
    PITCHER_K_PER_FIP_RUN,
    SHRINK_PRIOR_GAMES,
    _ALPHA_HI,
    _ALPHA_LO,
)
from analysis.walkforward import brier, log_loss, season_folds       # noqa: E402
from config import BLEND_WEIGHTS                                     # noqa: E402
import scripts.backtest_mlb as bt                                    # noqa: E402

SEASONS = [2023, 2024, 2025, 2026]

# One earlier season trains each fold, matching scripts/fit_bullpen.py so this
# verdict is directly comparable to the H5 k fit that preceded it.
TRAIN_SEASONS = 1

# Raw schedule cache — statsapi is fetched month-by-month and a full 4-season
# pull takes minutes (and has 503'd twice historically). Cached under data/,
# which is gitignored, so this never ships.
CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"

REPORT_DIR = Path(__file__).resolve().parent.parent / "docs" / "backtests"


def cached_season_schedule(season: int) -> list[dict]:
    """fetch_season_schedule with a plain on-disk JSON cache."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"schedule_{season}.json"
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            pass  # corrupt cache -> refetch
    games = bt.fetch_season_schedule(season)
    try:
        path.write_text(json.dumps(games, default=str))
    except Exception:
        pass  # cache is an optimisation, never a requirement
    return games


def live_alpha(row: dict) -> float:
    """The alpha exactly as production computes it (bullpen term dormant)."""
    return bt.alpha_prob_full(
        row,
        hfa=HFA_HOME_PROB,
        shrink_prior=SHRINK_PRIOR_GAMES,
        k_starter=PITCHER_K_PER_FIP_RUN,
        k_bullpen=0.0,
    )


def priceable(rows: list[dict]) -> list[dict]:
    """Keep only the games production would actually price.

    ``mlb_alpha_prob`` ABSTAINS unless BOTH starters carry a usable FIP, so a
    game missing either one never reaches the blend, the gate, or a bet. The
    calibration map must therefore be fitted on that subpopulation alone.

    This is not a technicality. Measured on 2023-2026, the two populations
    calibrate materially differently:

        both starters known (priced)     n=5,240   a=0.5097
        missing a starter  (abstained)   n=3,764   a=0.6911
        all rows together                n=9,004   a=0.5737

    Coherent, and it corroborates the k_starter finding: the pitcher delta is
    what pushes the alpha further from 0.5, so the games carrying that term
    are the over-confident ones and need MORE shrinking. Fitting on all rows
    mixes in a less-extreme population production never sees and lands on a
    map that UNDER-corrects exactly where real money is at stake.

    The enrichment applies the same 20-IP floor (MIN_STARTER_IP) that
    ``_pitcher_usable`` enforces live, so "FIP present" here means the same
    thing it means in production.
    """
    return [
        r for r in rows
        if r.get("home_sp_fip") is not None and r.get("away_sp_fip") is not None
    ]


def clamp_breakpoints(
    breakpoints: list[tuple[float, float]],
    lo: float = _ALPHA_LO,
    hi: float = _ALPHA_HI,
) -> list[tuple[float, float]]:
    """Clamp fitted values into the alpha's own range.

    PAV can return a block of 0.0 or 1.0 when a thin tail bucket happens to go
    all-one-way. Feeding a 1.0 into logit_blend clamps to 0.99 and manufactures
    a colossal edge off a handful of games. Clamping to the same [0.02, 0.98]
    that mlb_alpha_prob already enforces means calibration can never produce a
    probability the uncalibrated model was not itself allowed to produce.
    """
    return [(x, max(lo, min(hi, v))) for x, v in breakpoints]


# ── Calibrator variants ──────────────────────────────────────────────────────
#
# Raw PAV is one choice among several, and the first run showed why that
# matters: fitted on a SINGLE season (~2,400 games) it produced 16-22 blocks
# and went BACKWARDS on one held-out fold. That is textbook isotonic overfit,
# not evidence that calibration fails. The variants below trade resolution for
# stability; all are fitted on train only and scored on held-out test.
#
# Every variant returns a callable prob -> prob, so the fold loop is identical.

def _quantize(probs: Sequence[float], n_bins: int) -> dict[float, float]:
    """Map each distinct prob to its equal-count bin's mean — PAV pooling on
    bins rather than on individual games."""
    ordered = sorted(probs)
    if not ordered:
        return {}
    size = max(1, len(ordered) // n_bins)
    edges: dict[float, float] = {}
    for start in range(0, len(ordered), size):
        chunk = ordered[start:start + size]
        rep = sum(chunk) / len(chunk)
        for p in chunk:
            edges[p] = rep
    return edges


def make_binned_isotonic(n_bins: int):
    """Isotonic on quantile-binned probabilities (regularized PAV)."""
    def fit(probs, outcomes):
        lookup = _quantize(probs, n_bins)
        binned = [lookup.get(p, p) for p in probs]
        bps = clamp_breakpoints(fit_isotonic(binned, outcomes))
        return lambda p: apply_isotonic(p, bps), len(bps)
    return fit


def fit_platt(probs: Sequence[float], outcomes: Sequence[float]):
    """Platt scaling: sigmoid(a * logit(p) + b), fitted by Newton-Raphson.

    Two parameters instead of one block per distinct probability, so it is far
    harder to overfit than PAV at this sample size. ``a < 1`` is precisely the
    "model is over-confident" correction — it shrinks every log-odds toward
    the intercept — which is the shape the held-out calibration bins show.
    """
    xs = [logit(min(max(p, 0.001), 0.999)) for p in probs]
    ys = [float(y) for y in outcomes]
    a, b = 1.0, 0.0
    for _ in range(50):
        g_a = g_b = h_aa = h_ab = h_bb = 0.0
        for x, y in zip(xs, ys):
            q = sigmoid(a * x + b)
            r = q - y
            w = max(q * (1.0 - q), 1e-12)
            g_a += r * x
            g_b += r
            h_aa += w * x * x
            h_ab += w * x
            h_bb += w
        det = h_aa * h_bb - h_ab * h_ab
        if abs(det) < 1e-12:
            break
        step_a = (h_bb * g_a - h_ab * g_b) / det
        step_b = (h_aa * g_b - h_ab * g_a) / det
        a, b = a - step_a, b - step_b
        if abs(step_a) < 1e-10 and abs(step_b) < 1e-10:
            break

    def apply(p: float) -> float:
        out = sigmoid(a * logit(min(max(p, 0.001), 0.999)) + b)
        return max(_ALPHA_LO, min(_ALPHA_HI, out))

    return apply, (a, b)


def make_platt():
    def fit(probs, outcomes):
        apply, (a, _b) = fit_platt(probs, outcomes)
        return apply, round(a, 3)
    return fit


# Grid step for expressing a fitted Platt curve as breakpoints. The live path
# knows exactly one calibration mechanism — a monotone step map (see
# analysis/calibration.py) — so the FITTER decides the functional family and
# ships the curve, rather than production growing a branch per family. (a, b)
# still travel in the artifact's metadata, so the fit stays auditable.
#
# The grid is uniform in LOGIT space, because that is where a Platt curve is
# a straight line. Sampling uniformly in probability space instead leaves the
# tails badly under-resolved: at p=0.98 with a=0.57 the curve rises 2.5x
# faster than the grid does, and a 0.002 probability step produced a 0.0025
# error there — measured, not theorised.
#
# Worst-case error with a logit step h is a * max[p(1-p)] * h/2 = 0.25*a*h,
# so h=0.01 keeps it under 0.001 everywhere for any a <= 1.
PLATT_GRID_LOGIT_STEP = 0.01


def platt_breakpoints(
    a: float,
    b: float,
    lo: float = _ALPHA_LO,
    hi: float = _ALPHA_HI,
    step: float = PLATT_GRID_LOGIT_STEP,
) -> list[tuple[float, float]]:
    """Sample a fitted Platt curve onto the breakpoint form the live path reads.

    apply_isotonic returns the value of the first breakpoint whose x_upper >=
    p, so knot i covers (x_{i-1}, x_i]. Each knot is evaluated at the MIDPOINT
    of the interval it covers, which centres the approximation error instead
    of biasing every game upward by a full step.
    """
    lo_l, hi_l = logit(lo), logit(hi)
    n = max(1, int(round((hi_l - lo_l) / step)))
    knots: list[tuple[float, float]] = []
    for i in range(n + 1):
        x_logit = lo_l + i * (hi_l - lo_l) / n
        mid_logit = x_logit if i == 0 else x_logit - (hi_l - lo_l) / n / 2.0
        x = round(sigmoid(x_logit), 6)
        value = sigmoid(a * mid_logit + b)
        knots.append((x, max(lo, min(hi, value))))
    return clamp_breakpoints(knots)


def make_raw_isotonic():
    def fit(probs, outcomes):
        bps = clamp_breakpoints(fit_isotonic(probs, outcomes))
        return lambda p: apply_isotonic(p, bps), len(bps)
    return fit


VARIANTS = {
    "isotonic (raw PAV)": make_raw_isotonic(),
    "isotonic (10 bins)": make_binned_isotonic(10),
    "isotonic (20 bins)": make_binned_isotonic(20),
    "platt (2-param)": make_platt(),
}


def compare_variants(rows: list[dict], train_seasons: int) -> dict:
    """Score every calibrator variant on the same walk-forward folds."""
    folds = season_folds(rows, train_seasons=train_seasons, embargo_days=0)
    out: dict[str, list[dict]] = {}
    for name, fit in VARIANTS.items():
        per_fold = []
        for fold in folds:
            tr_p = [live_alpha(r) for r in fold.train_rows]
            tr_y = [int(r["home_win"]) for r in fold.train_rows]
            te_p = [live_alpha(r) for r in fold.test_rows]
            te_y = [int(r["home_win"]) for r in fold.test_rows]
            apply, shape = fit(tr_p, tr_y)
            cal = [apply(p) for p in te_p]
            per_fold.append({
                "test_season": fold.test_season,
                "current_ll": log_loss(te_p, te_y),
                "candidate_ll": log_loss(cal, te_y),
                "cal_brier": brier(cal, te_y),
                "shape": shape,
            })
        out[name] = per_fold
    return out


def evaluate_fold(train_rows: list[dict], test_rows: list[dict]) -> dict:
    """Fit on train, score raw vs calibrated on the held-out test season."""
    train_probs = [live_alpha(r) for r in train_rows]
    train_outcomes = [int(r["home_win"]) for r in train_rows]
    test_probs = [live_alpha(r) for r in test_rows]
    test_outcomes = [int(r["home_win"]) for r in test_rows]

    breakpoints = clamp_breakpoints(fit_isotonic(train_probs, train_outcomes))
    cal_probs = [apply_isotonic(p, breakpoints) for p in test_probs]

    return {
        "n_train": len(train_rows),
        "n_test": len(test_rows),
        "breakpoints": len(breakpoints),
        # should_promote_all_folds reads these two keys by name.
        "current_ll": log_loss(test_probs, test_outcomes),
        "candidate_ll": log_loss(cal_probs, test_outcomes),
        "raw_brier": brier(test_probs, test_outcomes),
        "cal_brier": brier(cal_probs, test_outcomes),
        "raw_bins": bt.calibration_table(test_probs, test_outcomes),
        "cal_bins": bt.calibration_table(cal_probs, test_outcomes),
        "raw_spread": (min(test_probs), max(test_probs)),
        "cal_spread": (min(cal_probs), max(cal_probs)),
    }


def main() -> int:
    started = time.time()
    print("=" * 74)
    print("  Walk-forward validation: isotonic calibration of the MLB alpha")
    print("=" * 74)

    rows: list[dict] = []
    for season in SEASONS:
        r = bt.build_season_rows(cached_season_schedule(season), season)
        print(f"  {season}: {len(r):,} games")
        rows.extend(r)

    stats = enrich_rows_with_fips(rows)
    print(f"\n  enriched {stats['rows']:,} rows — {stats['with_starter']:,} "
          f"with both starters "
          f"({stats['with_starter'] / max(1, stats['rows']):.0%})")

    # Restrict to what production would actually price. See priceable().
    all_rows, rows = rows, priceable(rows)
    print(f"  fitting on {len(rows):,} PRICEABLE games "
          f"({len(all_rows) - len(rows):,} dropped — production abstains on "
          f"them for want of a starter FIP)")

    folds = season_folds(rows, train_seasons=TRAIN_SEASONS, embargo_days=0)
    if not folds:
        print("\n[ERROR] no walk-forward folds could be formed.")
        return 1
    print(f"  {len(folds)} walk-forward fold(s), "
          f"alpha = live config (k_starter={PITCHER_K_PER_FIP_RUN}, k_bullpen=0)")

    results = []
    print(f"\n{'test':<8}{'n_test':>8}{'bps':>6}{'raw LL':>11}{'cal LL':>11}"
          f"{'rel':>9}{'raw Brier':>12}{'cal Brier':>12}")
    for fold in folds:
        res = evaluate_fold(fold.train_rows, fold.test_rows)
        res["test_season"] = fold.test_season
        rel = (res["current_ll"] - res["candidate_ll"]) / res["current_ll"]
        res["rel_improvement"] = rel
        results.append(res)
        print(f"{fold.test_season:<8}{res['n_test']:>8,}{res['breakpoints']:>6}"
              f"{res['current_ll']:>11.5f}{res['candidate_ll']:>11.5f}"
              f"{rel:>+9.3%}{res['raw_brier']:>12.5f}{res['cal_brier']:>12.5f}")

    promote = bt.should_promote_all_folds(results)
    threshold = bt.PROMOTION_MIN_REL_IMPROVEMENT

    print("\n" + "-" * 74)
    print("  CALIBRATION SHAPE (held-out, final fold) — is the alpha "
          "over-confident?")
    final = results[-1]
    print(f"\n  {'bin':<5}{'n':>6}{'raw pred':>11}{'observed':>11}"
          f"{'cal pred':>11}")
    for i, (raw, cal) in enumerate(zip(final["raw_bins"], final["cal_bins"]), 1):
        print(f"  {i:<5}{raw['n']:>6}{raw['mean_pred']:>11.3f}"
              f"{raw['obs_rate']:>11.3f}{cal['mean_pred']:>11.3f}")
    print(f"\n  alpha range raw {final['raw_spread'][0]:.3f}-"
          f"{final['raw_spread'][1]:.3f}  ->  calibrated "
          f"{final['cal_spread'][0]:.3f}-{final['cal_spread'][1]:.3f}")

    print("\n" + "-" * 74)
    print("  VERDICT")
    rels = [r["rel_improvement"] for r in results]
    if promote:
        print(f"    PROMOTE — calibration beat raw alpha on EVERY fold by more "
              f"than {threshold:.1%} relative held-out log loss.")
        print(f"    per-fold gains: {['%+.3f%%' % (r * 100) for r in rels]}")
    else:
        wins = sum(1 for r in rels if r > 0)
        print(f"    NO PROMOTION — gains {['%+.3f%%' % (r * 100) for r in rels]} "
              f"vs a {threshold:.1%} floor.")
        print(f"    ({wins}/{len(rels)} folds improved at all; "
              f"{sum(1 for r in rels if r > threshold)}/{len(rels)} cleared "
              f"the floor.)")

    # ── Variant comparison ──────────────────────────────────────────────────
    # Raw PAV on one training season is the least stable calibrator available.
    # Before concluding anything about calibration, score the regularized
    # alternatives on the same folds, at both training widths.
    threshold_pct = threshold * 100
    for train_width in (1, 2):
        comparison = compare_variants(rows, train_seasons=train_width)
        if not any(comparison.values()):
            continue
        print("\n" + "-" * 74)
        print(f"  VARIANT COMPARISON — {train_width} training season(s), "
              f"held-out relative LL gain (floor {threshold:.1%})")
        seasons = [f["test_season"] for f in next(iter(comparison.values()))]
        print(f"\n  {'calibrator':<22}" + "".join(f"{s:>12}" for s in seasons)
              + f"{'all folds?':>13}{'shape':>10}")
        for name, per_fold in comparison.items():
            gains = [(f["current_ll"] - f["candidate_ll"]) / f["current_ll"]
                     for f in per_fold]
            passes = bt.should_promote_all_folds(per_fold)
            shapes = "/".join(str(f["shape"]) for f in per_fold)
            print(f"  {name:<22}"
                  + "".join(f"{g * 100:>+11.3f}%" for g in gains)
                  + f"{'PROMOTE' if passes else 'no':>13}{shapes:>10}")
        print(f"\n  (a calibrator must beat raw alpha by >{threshold_pct:.1f}% "
              f"on EVERY column to promote)")

    # The shippable candidate is fitted on EVERY season. The folds above test
    # whether the PROCEDURE generalises; the artifact itself should use all the
    # data it can, exactly as the live model will face an unseen future.
    #
    # Platt, not PAV: the comparison above is what chose it. Raw isotonic went
    # BACKWARDS on a held-out fold and never cleared the floor in any binning,
    # while the 2-parameter fit cleared it on every fold at both training
    # widths.
    all_probs = [live_alpha(r) for r in rows]
    all_outcomes = [int(r["home_win"]) for r in rows]
    _apply, (a, b) = fit_platt(all_probs, all_outcomes)
    full = platt_breakpoints(a, b)
    print(f"\n  full-sample Platt fit over {len(rows):,} games: "
          f"a={a:.4f} b={b:+.5f}")
    print(f"  -> {len(full)} breakpoints; alpha log-odds scaled by {a:.3f}, "
          f"so the effective blend weight falls "
          f"{BLEND_WEIGHTS['mlb']:.2f} -> {BLEND_WEIGHTS['mlb'] * a:.3f}")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"calibration-{date.today().strftime('%Y%m%d')}.json"
    out.write_text(json.dumps({
        "generated": date.today().isoformat(),
        "sport": "mlb",
        "method": "platt",
        "params": {"a": a, "b": b},
        "seasons": SEASONS,
        "n_games": len(rows),
        "alpha_config": {
            "hfa": HFA_HOME_PROB,
            "shrink_prior": SHRINK_PRIOR_GAMES,
            "k_starter": PITCHER_K_PER_FIP_RUN,
            "k_bullpen": 0.0,
        },
        "isotonic_promote": promote,
        "threshold": threshold,
        "folds": [
            {k: v for k, v in r.items() if k not in ("raw_bins", "cal_bins")}
            for r in results
        ],
        "breakpoints": [[x, v] for x, v in full],
    }, indent=2, default=str))
    print(f"  wrote candidate map -> {out}")
    print(f"  INSTALL IT LIVE by copying to "
          f"analysis/calibration_maps/mlb.json (a human decision, not this "
          f"script's)")
    print(f"\n  ({time.time() - started:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
