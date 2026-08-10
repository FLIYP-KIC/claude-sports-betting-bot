# MLB Alpha Extension — Park Factors, Bullpen, Totals

**Status:** PLAN (not started)
**Date:** 2026-08-09
**Prereqs shipped this session:** sharp Pinnacle anchor (`ded7b14`), unconditional
weather collection into `game_weather` (`9399c22`), disk TTL cache (`85f98a1`).

---

## 1. Where the model actually is

`mlb_alpha_prob()` consumes exactly three things:

| Input | Source | Fitted? |
|---|---|---|
| Shrunk team W% (log5) | statsapi standings | **Yes** — walk-forward, `grid_search` over `hfa` × `shrink_prior` |
| HFA logit shift (0.54) | constant | **Yes** — same grid |
| Starter FIP delta (`k=0.035`, clamp 0.06) | statsapi season pitching | **NO — hand-set heuristic** |

`scripts/backtest_mlb.py` says so in its own module docstring: it scores
`shrunk W% -> log5 -> HFA` with *"no pitcher_delta term"*, and calls the delta a
heuristic *"until a pitcher-aware history source lands"*. The blocker named there
is real: the schedule endpoint's probable-pitcher hydration is only populated
near game time, so historical starters cannot be read back out of it.

**Consequence for sequencing:** park factors are fittable with the data the
harness already assembles. Bullpen is not — it needs a historical source built
first, and that same source is what would finally let `k` be fitted instead of
guessed.

---

## 2. The leakage trap (read before writing any code)

Both features are trivially easy to fit *wrong* in a way that produces a
beautiful backtest and no real edge.

- **Park factors** computed from a full season's run scoring and then applied
  to games *within that season* leak the outcome into the feature. A June game
  would be priced using September's runs.
- **Bullpen quality** has the same failure in sharper form: end-of-season
  bullpen ERA reflects the very games being predicted.

Every feature must be **as-of-date**: computed only from games strictly before
the game being scored. `build_season_rows()` already establishes this pattern —
it walks chronologically and emits each row with the records both teams held
*before* that game. New features must be accumulated the same way, inside the
same chronological walk.

Cross-check: a feature that improves TRAIN log loss but not the held-out fold
is the signature of leakage or overfit. `should_promote()` already encodes the
rule — promote only on held-out improvement.

---

## 3. Phase A — Park factors (do first; unblocked)

**Why first:** `venue_id` is present in historical schedule data, and run totals
are already parsed for the finals filter. No new upstream source is required.

### A1. Extend `build_season_rows()`
Add to each emitted row: `venue_id`, `home_runs`, `away_runs`, `total_runs`.
These come from data the function already reads; it currently discards
everything but the win flag.

### A2. As-of-date park factor
```
park_factor(venue, date) =
    (mean total runs at venue, games strictly before date)
  / (mean total runs league-wide, games strictly before date)
```
Guards, all of which must be tested:
- Require a minimum sample (start at 20 games at that venue) before the factor
  is anything but 1.0. April parks otherwise swing wildly.
- Shrink toward 1.0 by sample size, mirroring `shrink_w_pct`'s prior-games
  treatment. Reuse that helper rather than inventing a second shrinkage.
- Use the **prior season's** factor as the prior for early-season games — parks
  are stable year to year, which is exactly what makes this safe to carry over.

### A3. Where it enters the model
Park factor is a **run-environment** term. It belongs in a totals model
(Phase C) and only weakly in a moneyline. Applying a symmetric run multiplier
to both teams barely moves a win probability — a high-scoring park slightly
compresses the favorite's edge, nothing more.

**Do not expect a moneyline gain here.** Fit it, measure it on held-out folds,
and if held-out log loss does not improve, keep the feature computed and stored
but weighted zero in the moneyline — it is still the input Phase C needs.

### A4. Acceptance
- Chronological as-of-date computation proven by a test where a late-season
  blowout at Coors cannot influence an April Coors game.
- Coors > 1.0 and Petco < 1.0 on 2023–2025 data, matching published factors
  directionally (a sanity check, not a target to tune toward).
- `should_promote()` verdict recorded either way.

---

## 4. Phase B — Bullpen (blocked on data; solve sourcing first)

**Why it matters:** starters average ~5⅓ innings, so roughly 40% of every game
is currently unmodeled. This is the largest single omission in the alpha.

### B1. The data problem, honestly
No endpoint gives "team bullpen quality as of date X". Two candidate paths:

- **Boxscore accumulation (preferred, correct).** Walk `statsapi.boxscore_data`
  per historical game, take every pitcher who was not the starter, accumulate
  IP/ER/K/BB/HR per team chronologically, and derive a rolling bullpen FIP.
  Cost: ~2,430 games/season × 3 seasons ≈ 7,300 boxscore calls. Slow but
  one-time, and it is genuinely as-of-date.
- **Season aggregates (rejected).** `team_stats` season splits are fast and
  **leak** — they encode the outcomes being predicted. Not usable for fitting.

Route the boxscore walk through `pipeline/cache.py` with a long TTL; historical
boxscores are immutable, so a re-run costs nothing after the first pass.

### B2. Feature shape
`bullpen_delta(home_bullpen_fip, away_bullpen_fip)`, structurally identical to
`pitcher_delta`: a clamped, k-scaled logit-space shift. Reusing the shape means
one fitting procedure covers both terms.

Weight by expected bullpen innings if a starter's recent workload is available;
otherwise treat it as a flat ~40% share and let the fit absorb the scale into
`k_bullpen`.

### B3. Fit `k_starter` and `k_bullpen` together
Once the boxscore walk exists, historical starters come with it — which finally
unblocks fitting `k` for the starter term too. Extend `grid_search` from a 2-D
(`hfa`, `shrink_prior`) to a 4-D search adding `k_starter`, `k_bullpen`.

Guard against the obvious overfit: 4-D grid search on 3 seasons of folds will
find *something*. Require held-out improvement on **every** fold, not on the
mean, before promoting either k off its current value.

### B4. Acceptance
- As-of-date proven by test (a September bullpen collapse cannot affect a May
  game).
- Held-out log loss beats the current team-only + heuristic-k model.
- `k_starter` fitted value reported against today's 0.035 — if the fit lands
  far from it, that is a finding worth writing down either way.

---

## 5. Phase C — Totals (depends on A, and on weather history accruing)

Totals are already fetched (`TotalsQuote`, coherence-checked) and discarded;
`decision.py` has only `evaluate_moneyline`.

- Model: Poisson / negative-binomial on expected runs per side. Inputs:
  team offense, starter, bullpen (Phase B), **park factor (Phase A)**,
  **weather (now accruing in `game_weather`)**.
- Wind needs `azimuth_deg` to become "blowing out to left" rather than a raw
  compass bearing — that is why the azimuth is being stored now.
- `evaluate_totals()` mirrors `evaluate_moneyline`: EV at the best executable
  over/under price, same `DECISION_MIN_EV` + quarter-Kelly gate.

**Timing constraint:** weather history only started accruing 2026-08-09. Open-Meteo
serves current conditions and cannot be backfilled cheaply, so a weather-aware
totals model has roughly one season of usable history at the earliest. Phase C
can be fit *without* weather first and have weather added as its history builds.

---

## 6. Sequencing and the honest caveat

```
A (park)  ──► C (totals)
B (bullpen, needs boxscore walk) ──┘
```

Recommended order: **A → B → C.** A is unblocked and cheap. B is the biggest
modeling gain but needs the boxscore harvest built first. C needs both.

**The caveat that governs all of it:** the live engine currently has **4 CLV
data points**. That is not enough to detect whether any of this helps in
production. All fitting must happen on the walk-forward harness against
2023–2025, with `should_promote()` as the gate — never on live results, and
never by hand-tuning until the digest looks better. The failure mode this
project already survived once was a model that produced confident numbers with
nothing real behind them; the defense is that promotion is earned on held-out
data or not at all.
