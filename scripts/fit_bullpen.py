"""Walk-forward fit of k_starter and k_bullpen (plan §B3 / H5).

    .venv/bin/python scripts/fit_bullpen.py

Fits on the boxscore harvest, whose team attribution is exact — the Baseball
Reference path drops 18.6% of relief innings as unsplittable traded-player rows
and a k fitted on that would be biased, not merely noisy.

PROMOTION IS DELIBERATELY HARD. A candidate must beat the incumbent on EVERY
held-out fold, not on the mean, because a 4-D grid over ~9,700 games will find
something and a mean can be carried by one lucky fold. Nothing here edits a
constant; the verdict is a recommendation for a human.

Expect k_bullpen to be REFUSED at this sample size — the recovery test in
backtest_mlb.py's header shows binary outcomes leave the log-loss surface flat
in k. That refusal is the guard working.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.bullpen_history import enrich_rows_with_fips           # noqa: E402
from analysis.mlb_alpha import BULLPEN_K_PER_FIP_RUN, PITCHER_K_PER_FIP_RUN  # noqa: E402
from analysis.walkforward import season_folds                        # noqa: E402
import scripts.backtest_mlb as bt                                    # noqa: E402

SEASONS = [2023, 2024, 2025, 2026]


def main() -> int:
    print("=" * 66)
    print("  Walk-forward fit: k_starter / k_bullpen")
    print("=" * 66)

    rows: list[dict] = []
    for season in SEASONS:
        r = bt.build_season_rows(bt.fetch_season_schedule(season), season)
        print(f"  {season}: {len(r):,} games")
        rows.extend(r)

    stats = enrich_rows_with_fips(rows)
    print(f"\n  enriched {stats['rows']:,} rows — "
          f"{stats['with_bullpen']:,} with both bullpens "
          f"({stats['with_bullpen']/max(1,stats['rows']):.0%}), "
          f"{stats['with_starter']:,} with both starters "
          f"({stats['with_starter']/max(1,stats['rows']):.0%})")

    folds = season_folds(rows, train_seasons=1, embargo_days=0)
    if not folds:
        print("\n[ERROR] no walk-forward folds could be formed.")
        return 1
    print(f"  {len(folds)} walk-forward fold(s)")

    incumbent = dict(k_starter=PITCHER_K_PER_FIP_RUN, k_bullpen=BULLPEN_K_PER_FIP_RUN)
    per_fold, fitted = [], []

    print(f"\n{'fold':<6}{'train':>8}{'test':>8}  {'fitted (hfa/shrink/kSP/kBP)':<32}"
          f"{'incumbent LL':>14}{'candidate LL':>14}")
    for i, fold in enumerate(folds, 1):
        best = bt.grid_search_full(fold.train_rows)
        cur = bt.score_alpha_full(fold.test_rows, best["hfa"], best["shrink_prior"],
                                  incumbent["k_starter"], incumbent["k_bullpen"])["log_loss"]
        cand = bt.score_alpha_full(fold.test_rows, best["hfa"], best["shrink_prior"],
                                   best["k_starter"], best["k_bullpen"])["log_loss"]
        per_fold.append({"current_ll": cur, "candidate_ll": cand})
        fitted.append(best)
        label = (f"{best['hfa']}/{best['shrink_prior']}/"
                 f"{best['k_starter']}/{best['k_bullpen']}")
        print(f"{i:<6}{len(fold.train_rows):>8,}{len(fold.test_rows):>8,}  "
              f"{label:<32}{cur:>14.5f}{cand:>14.5f}")

    print("\n" + "-" * 66)
    print(f"  incumbent : k_starter={incumbent['k_starter']}  "
          f"k_bullpen={incumbent['k_bullpen']}")
    ks = [f["k_starter"] for f in fitted]
    kb = [f["k_bullpen"] for f in fitted]
    print(f"  fitted    : k_starter={ks}  k_bullpen={kb}")
    print(f"  stable across folds? k_starter={len(set(ks))==1}  k_bullpen={len(set(kb))==1}")

    promote = bt.should_promote_all_folds(per_fold)
    print("\n  VERDICT")
    if promote:
        print("    PROMOTE — the fitted values beat the incumbent on EVERY fold.")
        print("    Update the constants in analysis/mlb_alpha.py by hand.")
    else:
        # Two distinct reasons a candidate can be refused, and conflating
        # them misreads the result. Report which one actually bit.
        rels = [(f["current_ll"] - f["candidate_ll"]) / f["current_ll"]
                for f in per_fold]
        better = sum(1 for r in rels if r > 0)
        cleared = sum(1 for r in rels if r > bt.PROMOTION_MIN_REL_IMPROVEMENT)
        print(f"    KEEP CURRENT — better on {better}/{len(per_fold)} folds, but only "
              f"{cleared}/{len(per_fold)} cleared the")
        print(f"    {bt.PROMOTION_MIN_REL_IMPROVEMENT:.1%} noise threshold "
              f"(relative gains: {', '.join(f'{r:.3%}' for r in rels)}).")
        if better == len(per_fold):
            print("    So the DIRECTION is consistent — every fold prefers the fitted")
            print("    values — but the magnitude is inside the noise floor. That is")
            print("    the expected outcome at this sample size, not a failure.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
