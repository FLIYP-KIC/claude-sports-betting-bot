# MLB Alpha Extension — Park Factors, Bullpen, Totals

**Status:** PLAN (not started)
**Revised:** 2026-08-09 — bullpen source solved (`pitching_stats_range`), leverage
weighting added, 2026 folds and daily capture decided, sequence reordered B→A→B2a→C.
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
harness already assembles. Bullpen was assumed blocked for the same reason —
until `pitching_stats_range` turned out to supply as-of-date reliever lines
directly (§B1). That source also carries historical starters, which is what
finally lets `k` be fitted instead of guessed (§B3).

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

## 3. Phase A — Park factors (unblocked; runs second, after bullpen)

**Why unblocked:** `venue_id` is present in historical schedule data, and run totals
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

## 4. Phase B — Bullpen (source SOLVED 2026-08-09)

**Why it matters:** starters average ~5⅓ innings, so roughly 40% of every game
is currently unmodeled. This is the largest single omission in the alpha.

### B1. The source — `pybaseball.pitching_stats_range` (verified working)

Baseball Reference data over an **arbitrary date range**, which makes it
as-of-date by construction. Already installed (pybaseball 2.2.7).

```python
df = pitching_stats_range('2024-04-01', '2024-06-01')   # 624 pitchers
relievers = df[df['GS'] == 0]                            # 380 of them
```

Columns include `Tm, G, GS, IP, ER, BB, SO, HR, BF, Pit` — everything the
existing FIP formula in `pipeline/mlb.py` needs. Verified as-of 2024-06-01:
Cleveland best at 2.46 bullpen FIP (the Clase-era Guardians — a real accuracy
check passing), Toronto worst at 4.88. A ~2.4-run spread between best and worst
bullpen is a meaningful signal.

**Also works for the live 2026 season** (595 rows, 362 relievers), so one source
covers both backtest fitting and daily use. The earlier "pybaseball broken for
2026" note in project memory refers to `pitching_stats_bref`, a different
function — `pitching_stats_range` is unaffected.

**Required data guards (both found by testing, both must be tested in code):**
- **Traded players** produce multi-team rows (`"Minnesota,New York"`) — 13 rows
  and 215 IP in one two-month sample. Splitting a combined line back to its
  constituent teams is not possible from this table, so those rows must be
  **dropped**, and the drop volume logged. Silently keeping them corrupts team
  aggregates; silently dropping them without a counter hides a growing bias as
  the trade deadline passes.
- **Tiny samples** produce nonsense (1.2 IP → FIP 39.8). Enforce a minimum team
  bullpen IP before emitting a factor; ≥50 IP left 27 clean teams at an
  early-June date. Below the minimum, abstain rather than emit noise — the same
  posture as `mlb_alpha_prob` abstaining on a sub-20-IP starter.

### B1b. MEASURED 2026-08-13: the traded-player loss is 18.6%, not ~2%

The backfill made the real number visible, and it is much worse than the
early-season sample suggested. Across 2025, **2,292 of 12,295 relief innings
(18.6%)** are dropped as unsplittable multi-team rows. It compounds through the
season — 2 dropped rows in April 2026, 52 by August — and it is **not random**:
deadline moves concentrate on good relievers going to contenders and salary
dumps leaving sellers, so the innings that vanish are systematically different
from the ones that remain.

Nearly a fifth of the signal missing, in a biased direction, on the feature
that motivated this whole phase.

**This promotes the boxscore path from cross-check to likely primary for
historical fitting.** Boxscores attribute each appearance to the team the
pitcher actually threw for, so they do not have this failure at all. The
trade-off flips: ~7,300 one-time cached calls (throttled, resumable — the
backfill script already demonstrates the pattern) against an 18.6% biased hole.

Do NOT fit `k_bullpen` on the current data and treat the result as meaningful.
Either build the boxscore harvest first, or fit and report the result as
provisional with this bias stated. Given the power analysis in §B3 already
expects the promotion rule to refuse `k_bullpen`, the honest sequencing is:
harvest boxscores, then fit once on data worth fitting.

The live daily path is far less affected — mid-season captures before the
deadline lose only a few percent — so `bullpen_stats` collection continues as
is. This is a *fitting* problem, not a production one.

### B1a. Why boxscores stay in the plan — but NOT as a weighted blend

The instinct to use both sources and weight them is right about redundancy and
wrong about blending, and the distinction matters:

`pitching_stats_range` and `statsapi.boxscore_data` are **two transcriptions of
the same ground truth** — both descend from official scoring. Averaging them
does not reduce error the way ensembling two *models* of an uncertain outcome
does; there is only one true number of innings Clase pitched. A weighted blend
would mostly average away transcription differences while adding a tuning knob
with no signal behind it, and it would quietly mask disagreements instead of
surfacing them.

Two roles where the boxscore path genuinely earns its keep:

1. **Cross-check (do this).** Reconstruct bullpen lines from boxscores for a
   sample — say 200 random team-dates across 2023–2025 — and assert they match
   `pitching_stats_range` within a tight tolerance. A material disagreement is
   a data bug (role misclassification, a swingman, a suspended game) that you
   want to find during fitting, not in production. Cheap, one-time, high value.
2. **Fallback (build the seam, defer the implementation).** pybaseball scrapes
   Baseball Reference, and BR has broken before in this very project. Keep the
   bullpen fetch behind one interface with the source selectable, so a BR
   outage is a config change rather than a rewrite. Do not build the full
   7,300-call harvest until it is actually needed.

**Rejected outright:** `team_stats` season aggregates and any scraped
"current bullpen ERA rankings" page. Both are snapshots, not history — you
cannot recover "Yankees bullpen FIP on 2024-06-03" from them, and using a
season aggregate on a mid-season game is the leakage in §2. They also publish
ERA, not FIP.

### B2. Feature shape
`bullpen_delta(home_bullpen_fip, away_bullpen_fip)`, structurally identical to
`pitcher_delta`: a clamped, k-scaled logit-space shift. Reusing the shape means
one fitting procedure covers both terms.

Weight by expected bullpen innings if a starter's recent workload is available;
otherwise treat it as a flat ~40% share and let the fit absorb the scale into
`k_bullpen`.

### B2a. Leverage weighting (refinement — fit plain FIP first)

Bullpen innings are not equal. Protecting a one-run lead in the 8th is a
different skill from mop-up duty in a blowout, and a raw IP-weighted bullpen FIP
treats them identically — so a team with one elite closer and four poor middle
relievers can look average while being much better than average in the spots
that decide games.

**Availability, verified:** there is no leverage index in
`pitching_stats_range` (`Lev` is competition level, Maj-AL/Maj-NL — not
leverage; `SV` is present but saves are a crude and biased proxy). Leverage must
therefore be **computed from game state**, and Statcast has every field needed:
`inning, outs_when_up, on_1b, on_2b, on_3b, bat_score, fld_score, pitcher,
game_pk`. Measured cost: ~4,400 rows and ~9s per day, so a season is roughly
25–30 minutes — one-time, and immutable once fetched, so it caches permanently.

Approach:
1. Assign each reliever appearance a leverage index from the base-out-inning-
   score state at entry (standard LI tables, or a win-probability swing
   computed from the same state).
2. Aggregate per team as a leverage-weighted FIP alongside the plain one.
3. Fit **both** and let the walk-forward decide. Plain bullpen FIP is the
   baseline; leverage-weighted must beat it on held-out folds to be promoted.

Sequence this **after** plain bullpen FIP is fitted and promoted. Leverage adds
a season-long Statcast dependency and a second modelling choice; introducing it
alongside the base feature would make it impossible to attribute any
improvement to either one.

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

## 5a. Is 2026 in the training data? (yes — with one rule)

The harness currently runs 2023–2025. **2026 should be included**, and doing so
is safe *provided the walk-forward discipline is respected*:

- **Legitimate:** fit on games strictly before date D, evaluate on games at or
  after D. Adding 2026 as further chronological folds gives ~120 more games per
  team of recent, rule-current baseball (pitch clock, shift restrictions, the
  larger bases) — the regime we are actually betting into. 2023 is arguably
  *less* representative than 2026 for that reason.
- **Not legitimate:** fitting on the full 2026 season and evaluating anywhere
  inside it. That is the leakage in §2 wearing a different hat.
- **Practical caveat:** the current season is partial and its early folds are
  small, so early-2026 park factors and bullpen samples will be noisy. The
  minimum-sample guards in A2 and B1 handle this — they abstain rather than
  emit a confident wrong number.

Concretely: extend `season_folds` to include 2026 with the final fold ending at
"yesterday", and never let a fold's training window overlap its evaluation
window.

## 5b. Should we capture these stats daily? (yes — for different reasons than weather)

Worth being precise, because the case is **weaker than weather** and still worth
doing.

Weather *must* be captured daily: Open-Meteo serves current conditions only, so
an uncaptured day is gone forever. Bullpen stats are different —
`pitching_stats_range` can reconstruct any historical as-of-date window on
demand, so daily capture is not required for correctness.

It is still worth doing, for three reasons:

1. **Provenance.** An immutable record of exactly what the model saw on the day
   it made a pick. When a pick looks wrong three weeks later, "what did the
   bullpen numbers say that morning?" becomes answerable instead of
   reconstructed-and-hoped-for. This is the same reason `odds_snapshots` exists.
2. **Resilience.** pybaseball scrapes Baseball Reference, which has broken in
   this project before. A local daily table keeps the live model running
   through an upstream outage; a reconstruct-on-demand design does not.
3. **Speed.** A date-range scrape per run is slow; a local read is not. Route it
   through `pipeline/cache.py` regardless.

**Design:** a `bullpen_stats` table mirroring `game_weather` — one row per team
per capture date with `IP, ER, BB, SO, HR, bullpen_fip, sample_ok`, written by
the existing MLB run. Same best-effort contract: a failure logs and continues,
and can never block a pick. Backfill 2023–2026 once from
`pitching_stats_range` so the table starts complete rather than accruing from
today.

## 6. Sequencing and the honest caveat

```
A (park factors)        ──┐
B (bullpen FIP)  ──► B2a (leverage-weighted)  ──┼──► C (totals)
                                                 │
   weather (already accruing) ───────────────────┘
```

Recommended order: **B → A → B2a → C.**

This reorders the original plan. B moved first because its data source turned
out to be solved (`pitching_stats_range`, already installed) rather than
blocked, and it is the largest modelling gain — ~40% of every game currently
unmodelled, with a ~2.4-run spread between best and worst bullpen. A is cheap
and unblocked but, as §3 warns, should not be expected to move a moneyline.
B2a (leverage) is explicitly deferred until plain bullpen FIP is promoted, so
any improvement is attributable. C needs A, B, and enough weather history.

**The caveat that governs all of it:** the live engine currently has **4 CLV
data points**. That is not enough to detect whether any of this helps in
production. All fitting must happen on the walk-forward harness against
2023–2025, with `should_promote()` as the gate — never on live results, and
never by hand-tuning until the digest looks better. The failure mode this
project already survived once was a model that produced confident numbers with
nothing real behind them; the defense is that promotion is earned on held-out
data or not at all.
