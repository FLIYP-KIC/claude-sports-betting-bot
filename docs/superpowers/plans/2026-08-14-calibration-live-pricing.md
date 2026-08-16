# Calibration in the live pricing path — 2026-08-14

Goal: close the largest divergence from the prediction-models research report
(docs/research/README.md) — that report treats calibration as a mandatory
stage in every binary market model, and this repo had `fit_isotonic` /
`apply_isotonic` sitting unused since Phase 4 T4.3.

Secondary goal: the principled fix for the H5 over-confidence finding on
`PITCHER_K_PER_FIP_RUN`, instead of hand-tuning the coefficient.

## Where calibration goes, and why it has to go there

    anchor (market consensus) -> alpha (model) -> [CALIBRATION] -> logit blend -> EV/Kelly gate

On the **alpha**, before the blend. That is not a preference — it is the only
fittable option. Calibrating the blended price would require historical market
anchors, and no free source gives us closing odds back to 2023 (the limitation
`scripts/backtest_mlb.py` has carried since Phase 4). Alpha-vs-outcome *is*
reconstructable from statsapi plus the Phase-B boxscore harvest, so alpha is
where a map can be fitted honestly.

The alpha scored throughout is the **live configuration** — team strength +
starter FIP, `k_bullpen=0` — because `bullpen_delta` is deliberately dormant in
production. Calibrating a configuration production does not run would correct
the wrong error.

## Fit only what production actually prices

`mlb_alpha_prob` **abstains** unless BOTH starters carry a usable FIP, so a
game missing either one never reaches the blend, the gate, or a bet. The
calibration map must be fitted on that subpopulation alone.

The first version of this fit ignored that and used all 9,004 rows. The two
populations calibrate materially differently:

| population | n | fitted `a` |
|---|---|---|
| both starters known — **the only games production prices** | 5,240 | **0.5097** |
| missing a starter — production abstains | 3,764 | 0.6911 |
| all rows together (the wrong answer) | 9,004 | 0.5737 |

Coherent, and it corroborates the `k_starter` finding: the pitcher delta is
what pushes the alpha further from 0.5, so games carrying that term are the
over-confident ones and need MORE shrinking. Fitting on everything mixes in a
less-extreme population we never see and lands on a map that **under-corrects
exactly where real money is at stake**.

Fixed by `priceable()` in `scripts/fit_calibration.py`. It roughly doubled the
measured gain.

## What the walk-forward says

`scripts/fit_calibration.py`, 5,240 priceable games across 2023-2026, held-out
relative log-loss gain vs the raw alpha. Promotion needs **> 0.5% on every
fold** — the same rule that refused `k_starter` and `k_bullpen` in H5.

**1 training season per fold:**

| calibrator | 2024 | 2025 | 2026 | verdict |
|---|---|---|---|---|
| isotonic (raw PAV) | −0.485% | +0.448% | +1.111% | no |
| isotonic (10 bins) | +0.273% | +0.379% | +1.294% | no |
| isotonic (20 bins) | −0.005% | +0.535% | +0.688% | no |
| **platt (2-param)** | **+0.596%** | **+1.008%** | **+1.274%** | **PROMOTE** |

**2 training seasons per fold:**

| calibrator | 2025 | 2026 | verdict |
|---|---|---|---|
| isotonic (raw PAV) | +0.771% | +1.042% | PROMOTE |
| isotonic (10 bins) | +0.182% | +0.552% | no |
| isotonic (20 bins) | +0.524% | +0.878% | PROMOTE |
| **platt (2-param)** | **+1.037%** | **+1.211%** | **PROMOTE** |

### The headline: isotonic is the wrong calibrator *at this sample size*

The task was "wire isotonic calibration", and the measurement refused it.
Raw PAV went **backwards** on the one-season folds (−0.485%) — at ~1,400
training games it fits 12-17 blocks to noise, a known small-sample weakness of
isotonic rather than a verdict on calibration itself.

Platt — two parameters, `sigmoid(a·logit(p) + b)` — cleared the floor on
**every fold at both training widths**, 5 of 5 fold-evaluations. That is
stronger than it looks: the 0.5% floor was designed for a 4-D grid search with
high overfit risk, and a 2-parameter fit carries far less.

Worth noting isotonic is closing the gap: on the cleaner population with two
training seasons it now promotes (+0.771%, +1.042%). It still loses to Platt
on every column, but it is no longer hopeless — re-check it as seasons
accumulate.

### It is purely an over-confidence correction

Decomposing the gain on the all-rows fit (slope-only vs intercept-only):

| fold | a | b | slope-only | intercept-only | both |
|---|---|---|---|---|---|
| 2024 | 0.660 | −0.020 | +0.515% | +0.034% | +0.513% |
| 2025 | 0.632 | −0.004 | +0.569% | −0.003% | +0.559% |
| 2026 | 0.543 | +0.086 | +0.923% | −0.276% | +0.857% |
| 2025 (2s) | 0.647 | −0.012 | +0.565% | −0.010% | +0.533% |
| 2026 (2s) | 0.588 | +0.041 | +0.880% | −0.100% | +0.870% |

The entire gain is the slope. The intercept contributes nothing — there is no
home-side bias to fix, only over-confidence.

On the priceable population `a` sits at **0.581 / 0.601 / 0.454** (one-season
folds) and **0.591 / 0.526** (two-season): the alpha's log-odds run roughly
half again too extreme. Note the spread is WIDER than the all-rows fit's
0.54-0.66, because each fold now trains on ~1,400 games instead of ~2,400.
The direction is stable across every fold; the magnitude is not pinned.

Full-sample fit (n=5,240): **a = 0.5097, b = +0.0364**.

### This subsumes the k_starter finding

H5 found all three folds wanted `k_starter` below the shipped 0.035, but the
gains sat inside the noise floor so nothing moved. That now reads as a symptom:
if the alpha's log-odds are ~49% too extreme overall, of course every fold
wanted a smaller pitcher coefficient. Calibration corrects the whole
over-confidence at once, on evidence that *did* clear the bar, instead of
chasing one coefficient that could not.

**Do not now also lower `k_starter` by hand.** That would double-correct.

## The honest caveat: calibration and blend weight are entangled

With `w = 0.25` and `a = 0.510`, the alpha's log-odds contribution is scaled by
`a`, so the **effective blend weight falls from 0.25 to ~0.127**. To first
order, shipping this map does what lowering `w` to ~0.13 would do.

They are not identical — Platt's intercept can correct a bias that `w` cannot
(here it doesn't need to) — but the practical warning stands:

> **Do not separately lower `BLEND_WEIGHTS["mlb"]` on top of this map without
> re-deriving both together.** That would shrink the model's opinion twice.

The reason to prefer the calibration route: `w` has never been fitted and
cannot be, for want of historical anchors. `a` *is* fitted, on held-out data,
because it only needs alpha and outcomes.

### The open question this creates, stated plainly

**Nobody decided that 0.127 is the right weight.** It is the product of a
fitted `a` and a `w` that was picked by judgement and explicitly deferred.

Two readings, and the evidence does not separate them:

1. The alpha's excess confidence was noise. Shrinking it is right, and `w=0.25`
   on a now-trustworthy alpha means the blend finally reflects real signal.
2. `w=0.25` was ALREADY conservative because the alpha was known to be rough.
   In that case the map shrinks a second time and we now under-use the model.

There is a real argument that `w` should now be **raised**: the entire point of
calibrating is that a calibrated probability can be trusted at face value, so
holding `w` fixed while shrinking `a` extracts *less* signal from the model
than before, not more.

**RESOLVED 2026-08-15 — closed as a judgement call, not deferred work.**
See [2026-08-15-blend-weight-joint-fit.md](2026-08-15-blend-weight-joint-fit.md).

The sentence that used to sit here — "the `odds_snapshots` table is the path
(Phase 3 loop) and currently holds 23 rows" — was wrong in both directions:

- **Wrong table.** `odds_snapshots` records only games that became picks, a
  sample selected on `|p_final − anchor|`, which is the exact quantity `w`
  controls. It can never fit `w`, at any size.
- **Wrong sample size.** Measured recovery of a planted effective weight
  needs *thousands* of market-anchored graded games, not hundreds — 2-4 MLB
  seasons at the rate this pipeline sees them.

Meanwhile the live `w·a = 0.127` sits squarely inside the band those intervals
cannot distinguish. There is no evidence it is wrong, only no evidence it is
right — which is a different situation from `k_starter`, where every fold
pointed the same way. So `w` stays 0.25 by documented judgement, the argument
above is left standing as an argument, and the effective weight is guarded by
`tests/test_mlb_deterministic_path.py` rather than by a pending task.

### What was NOT measured

The gains above are for the alpha **standalone**. Production blends it with the
market at `w=0.25`, so the alpha carries only a quarter of the final log-odds.
The improvement to the actual blended price is therefore materially smaller
than +0.6-1.3%, and it has not been measured because the blend cannot be
backtested without historical anchors. Nothing here should be read as "picks
got 1% better".

## Effect on pricing

EVs compress; pick count moves much less. Across a grid of anchor/alpha pairs,
12 of the 13 cells that cleared the EV gate raw still clear it calibrated
(~92%), but their EVs shrink substantially (e.g. +17.2% → +12.2%). Picks get
smaller before they get rarer, which is the intended direction: the model keeps
its strong opinions and stops overstating them.

Pick-volume impact could **not** be measured empirically — the database holds
23 odds snapshots and 41 picks, far too few. The grid above is a mechanical
calculation, not an observed frequency.

## What shipped

**Mechanism (live, safe whether or not a map is installed):**

- `analysis/calibration.py` — `load_isotonic(sport)` reads
  `analysis/calibration_maps/<sport>.json`; `calibrate_alpha(sport, alpha)`
  applies it. Both fail open to the identity.
- `run_daily.build_mlb_candidates` — calibration stage between alpha and blend.
- `analysis/decision.evaluate_game` — reasoning renders `alpha 71.8%->64.2%`
  when a map moves the number, so picks stay auditable.

**Invariants under test** (`tests/test_calibration_loader.py`,
`tests/test_fit_calibration.py`, `tests/test_mlb_deterministic_path.py`):

- **Abstention survives calibration.** `None` in, `None` out — a map can never
  turn "no opinion" into a bet.
- **Fail-open on everything.** Missing file, corrupt JSON, missing key,
  non-monotone values, unsorted x, out-of-range values, wrong arity → identity,
  never a raise. A malformed map is rejected *wholesale*, never partially
  applied: silently mispricing every game is worse than not calibrating.
- **No map = byte-identical pricing.**
- **Values clamped to [0.02, 0.98]**, the alpha's own range, so calibration can
  never produce a probability the uncalibrated model could not.

**Fitter:** `scripts/fit_calibration.py` — report-only, never edits a constant
or installs its own output. Writes a candidate to
`docs/backtests/calibration-YYYYMMDD.json`.

### One runtime mechanism, fitter picks the family

The live path knows exactly one thing: a monotone step map. A fitted Platt
curve is sampled onto that form, with `(a, b)` carried in the artifact's
metadata for auditability. So production grew no branch per calibrator family,
and a future isotonic map (once the sample supports one) needs no code change.

The grid is uniform in **logit** space, where a Platt curve is a straight line.
A probability-space grid under-resolves the tails — measured, not theorised: at
p=0.98 a 0.002 probability step produced a 0.0025 error, because a shrinking
curve there climbs 2.5x faster than the grid. Logit spacing at h=0.01 holds the
worst error to 0.00072 across all of [0.02, 0.98], verified at every 0.001 step
through the real loader.

## Status

**LIVE.** `analysis/calibration_maps/mlb.json` is installed (779 breakpoints,
Platt a=0.5097 b=+0.03640, fitted on 5,240 priceable games). MLB prices are
from this commit forward.

Verified end-to-end, not just in tests:

- The committed artifact loads through the real loader and validator, and
  reproduces the fitted curve to within 0.00072 across all of [0.02, 0.98],
  checked at every 0.001 step.
- `run_daily.build_mlb_candidates()` ran against the live 2026-08-14 slate with
  the stage active. Zero candidates — but zero uncalibrated too, so that is a
  quiet slate, not calibration suppressing picks.
- `tests/test_mlb_deterministic_path.py::test_shipped_map_is_loadable_and_shrinking`
  fails if the map is removed (confirmed by hiding the file), so a lost or
  identity map cannot pass silently.

## The map is ambient state — two consequences, both handled

Installing the map exposed a hazard worth naming: it is **production data read
off disk at runtime**, so anything downstream of `calibrate_alpha` silently
depends on a committed file. Two distinct failure modes fall out.

### 1. Tests silently re-baselining (fixed in conftest)

Installing the first map broke two engine tests that had never opted into
calibration, and would have quietly moved others. Re-fitting at every season
end would do it again.

`tests/conftest.py` now redirects `CALIBRATION_MAP_DIR` to a tmp directory for
the whole suite, so **every test prices uncalibrated unless it installs a map
itself**. This is the same treatment `isolate_disk_cache` already gives the
disk TTL cache, for the reason its docstring states: process-external state
otherwise makes tests pass or fail depending on what ran on this machine
recently. `CALIBRATION_MAP_DIR` is redirected rather than `load_isotonic` being
stubbed, so the real load-and-validate path still runs — it just finds nothing.

Verified by hiding the map and by corrupting it: in both cases **exactly one**
test fails (`test_shipped_map_is_loadable_and_shrinking`) and the other 771
pass, which is the proof that the rest are genuinely map-independent.

A related trap this caught: the first version of the test helper stubbed
`load_isotonic`, which let `calibration_status()` and the live breakpoints
disagree — the digest said UNCALIBRATED while pricing was calibrated. Tests now
write real artifacts into the isolated directory instead of stubbing.

### 2. Silently uncalibrated production (fixed by narrating it)

`load_isotonic` originally printed **only on failure**, so a successful load
and a missing file were indistinguishable in the logs. That is the wrong
default here, because **running uncalibrated by accident is not a neutral
failure**: the raw alpha is over-confident, so an unnoticed missing map widens
every divergence from the market, clears the EV gate more often, and produces
MORE picks — some spurious. Exactly the asymmetric error the `k_starter` note
in `analysis/mlb_alpha.py` warns about.

Fail-open is still right — a calibration problem must never become a betting
outage — but fail-open *and silent* is not. So:

- Every load announces itself: `[calibration] mlb: platt · a=0.5097 ·
  b=+0.03640 · fitted on 5,240 games · generated 2026-08-15`, or
  `UNCALIBRATED (no map shipped) — prices carry the raw model`. Once per
  process, not per game.
- `calibration_status(sport)` puts the same line in the **run digest**, which
  is what actually gets read — stdout only reaches a log file, and this repo
  has already lost five days to a failure nobody could see.

`pipeline/run_report.py` exists on exactly this principle: "a silent
zero-picks run is a bug; a narrated zero-picks run is just Tuesday."

**Considered and rejected: failing closed.** Refusing to price without a map
would make a missing artifact impossible to miss, but "no map" is a legitimate
state — no sport had one before today, and NBA still doesn't. Visibility is the
proportionate fix; a hard failure would turn a data gap into an outage.

## Open items

- **Re-fit as the sample grows.** `a` drifted 0.66 → 0.54 across folds; some of
  that is 2026 being a partial season (1,818 games). Re-run
  `scripts/fit_calibration.py` at season end.
- **Isotonic becomes viable with more data.** It is strictly more flexible than
  Platt; it lost here on sample size alone. Re-check when training folds carry
  several full seasons — the runtime already supports it with no code change.
- **`BLEND_WEIGHTS["mlb"]` is still unfitted** and now entangled with `a`. If
  historical odds ever become available, fit them together, not separately.
