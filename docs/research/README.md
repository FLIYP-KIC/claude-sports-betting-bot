# Research

External research reports that inform modelling decisions. Cite these in plans
and in code comments when a choice traces back to one, so the reasoning is
recoverable later.

| File | Source | What it covers | Load it when |
|---|---|---|---|
| [2026-prediction-models-deep-research.md](2026-prediction-models-deep-research.md) | OpenAI Deep Research | Production sports-prediction architecture: model families by sport and market, feature taxonomy, leakage-free backtesting, calibration workflow, evaluation metrics, MVP build order | Choosing a model family, designing an evaluation, deciding what to build next, or justifying a modelling constant |

## What the prediction-models report actually settles for this repo

Points where it directly confirms or contradicts choices already made:

- **CONFIRMS** walk-forward-only validation, human promotion gates, and
  probability-first outputs — all already how `scripts/backtest_mlb.py` and
  `should_promote_all_folds` work.
- **CONFIRMS** the sport choice and market order: its recommended build order
  opens with "MLB moneyline + totals", which is exactly this repo's path.
- **CONFIRMS** bullpen as a core MLB feature (its MLB row lists "bullpen
  freshness" alongside SP quality, park factors and weather) — Phase B was
  aimed at the right thing.
- **GAP IT EXPOSED, now closed**: it treats calibration as a mandatory stage in
  every binary market model, and cites evidence that calibration-based model
  selection beats accuracy-based selection for betting. That stage did not
  exist here until 2026-08-14; see
  [2026-08-14-calibration-live-pricing.md](../superpowers/plans/2026-08-14-calibration-live-pricing.md).
- **WHERE IT WAS WRONG FOR US, on the method**: the report names Platt scaling
  and isotonic regression as the usual starting points, and this repo reached
  for isotonic. The walk-forward refused it — raw PAV went backwards on a
  held-out fold and no binning cleared the noise floor, because ~2,400
  training games is too few for a step function. Platt cleared it on every
  fold at both training widths. Take the report's *stage* as prescriptive and
  its *method menu* as a menu: at this sample size the two-parameter fit wins,
  and the choice was made by measurement, not by the report.
- **DOES NOT SETTLE** the value of any structural coefficient. It contains no
  FIP-to-win-probability conversion factor, so it cannot validate or refute
  `PITCHER_K_PER_FIP_RUN`. What it prescribes instead is that systematic
  over/under-confidence be corrected by a calibration layer rather than by
  hand-tuning coefficients — which is what the fitted slope `a ≈ 0.51` now
  does, and why `k_starter` should be left alone rather than lowered.
