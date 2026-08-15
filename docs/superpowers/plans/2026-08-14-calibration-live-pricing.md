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

## What the walk-forward says

`scripts/fit_calibration.py`, 9,004 games across 2023-2026, held-out relative
log-loss gain vs the raw alpha. Promotion needs **> 0.5% on every fold** — the
same rule that refused `k_starter` and `k_bullpen` in H5.

**1 training season per fold:**

| calibrator | 2024 | 2025 | 2026 | verdict |
|---|---|---|---|---|
| isotonic (raw PAV) | −0.113% | +0.226% | +0.725% | no |
| isotonic (10 bins) | −2.359% | −0.001% | +0.741% | no |
| isotonic (20 bins) | −0.003% | −0.007% | +0.504% | no |
| **platt (2-param)** | **+0.513%** | **+0.559%** | **+0.857%** | **PROMOTE** |

**2 training seasons per fold:**

| calibrator | 2025 | 2026 | verdict |
|---|---|---|---|
| isotonic (raw PAV) | +0.351% | +0.790% | no |
| isotonic (10 bins) | −0.190% | +0.562% | no |
| isotonic (20 bins) | +0.125% | +0.628% | no |
| **platt (2-param)** | **+0.533%** | **+0.870%** | **PROMOTE** |

### The headline: isotonic is the wrong calibrator here

The task was "wire isotonic calibration", and the measurement refused it.
Isotonic went **backwards** on a held-out fold and never cleared the floor
under any binning. At ~2,400 training games PAV fits 16-22 blocks to noise —
textbook isotonic overfit, which is a known small-sample weakness, not a
verdict on calibration itself.

Platt scaling — two parameters, `sigmoid(a·logit(p) + b)` — cleared the floor
on **every fold at both training widths**, 5 out of 5 fold-evaluations. That
is a stronger result than it first looks: the 0.5% floor was designed for a
4-D grid search with high overfit risk, and a 2-parameter fit on thousands of
games carries far less.

### It is purely an over-confidence correction

Decomposing the gain (slope-only vs intercept-only):

| fold | a | b | slope-only | intercept-only | both |
|---|---|---|---|---|---|
| 2024 | 0.660 | −0.020 | +0.515% | +0.034% | +0.513% |
| 2025 | 0.632 | −0.004 | +0.569% | −0.003% | +0.559% |
| 2026 | 0.543 | +0.086 | +0.923% | −0.276% | +0.857% |
| 2025 (2s) | 0.647 | −0.012 | +0.565% | −0.010% | +0.533% |
| 2026 (2s) | 0.588 | +0.041 | +0.880% | −0.100% | +0.870% |

The entire gain is the slope. The intercept contributes nothing — there is no
home-side bias to fix, only over-confidence. `a` sits in **0.54-0.66 on every
fold**: the alpha's log-odds run roughly 40% too extreme, consistently, across
four seasons.

Full-sample fit (n=9,004): **a = 0.5737, b = +0.0247**.

### This subsumes the k_starter finding

H5 found all three folds wanted `k_starter` below the shipped 0.035, but the
gains sat inside the noise floor so nothing moved. That now reads as a symptom:
if the alpha's log-odds are ~43% too extreme overall, of course every fold
wanted a smaller pitcher coefficient. Calibration corrects the whole
over-confidence at once, on evidence that *did* clear the bar, instead of
chasing one coefficient that could not.

**Do not now also lower `k_starter` by hand.** That would double-correct.

## The honest caveat: calibration and blend weight are entangled

With `w = 0.25` and `a = 0.574`, the alpha's log-odds contribution is scaled by
`a`, so the **effective blend weight falls from 0.25 to ~0.143**. To first
order, shipping this map does what lowering `w` to ~0.14 would do.

They are not identical — Platt's intercept can correct a bias that `w` cannot
(here it doesn't need to) — but the practical warning stands:

> **Do not separately lower `BLEND_WEIGHTS["mlb"]` on top of this map without
> re-deriving both together.** That would shrink the model's opinion twice.

The reason to prefer the calibration route: `w` has never been fitted and
cannot be, for want of historical anchors. `a` *is* fitted, on held-out data,
because it only needs alpha and outcomes.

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
Platt a=0.5737 b=+0.02465, fitted on 9,004 games). MLB prices are calibrated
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

- Every load announces itself: `[calibration] mlb: platt · a=0.5737 ·
  b=+0.02465 · fitted on 9,004 games · generated 2026-08-14`, or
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
