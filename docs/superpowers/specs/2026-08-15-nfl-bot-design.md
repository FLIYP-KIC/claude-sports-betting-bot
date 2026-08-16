# NFL Betting Model — Design Spec

**Written:** 2026-08-15
**Status:** approved for planning
**Supersedes:** `NFL_BOT_MASTER_PLAN.md` and `CLAUDE_CODE_PROMPTS.md` (external drafts,
`~/Downloads/NFL Prediction Bot/`). Where this document and those disagree, this wins;
§10 records every deliberate deviation and why.

---

## 1. What we are building

An NFL betting model that shares one repository and one sport-agnostic core with the
existing MLB bot. Probability-first. Every market — moneyline, spread, total, team
totals, alternate lines, player props — is derived by integration from a single joint
distribution over `(home_score, away_score)`. Optimized for Closing Line Value, not ROI.

### 1.1 Why CLV is the primary metric

272 regular-season games per year. Break-even at -110 is 52.38%. Distinguishing a 2% ROI
edge (~53.4%) from break-even at 95% confidence takes roughly 8,000 bets; even a strong
4% edge (~54.5%) takes ~2,300. A single NFL season cannot statistically validate a sides
and totals model. CLV converges in 50–150 bets and is therefore the only feedback signal
that operates on our timescale.

**Consequence:** every recommendation the system generates is logged with a graded
closing line, whether or not it is bet. A skipped recommendation is still evidence about
the model.

ROI is tracked but never used for a promotion decision inside a single season.

### 1.2 Decisions taken (2026-08-15)

| Decision | Choice | Notes |
|---|---|---|
| Repo | One repo, full restructure up front | User choice over lazy extraction |
| Bankroll | Separate per sport | NFL starts at $500, MLB continues on its own ledger |
| Stake mode | **Live from P5**, 3% unit / 15% daily / 20% stop-loss | User choice over paper-first; §7.2 records the rails and the risk clock |
| Odds budget | $0 for now | nflverse is the price spine; Odds API reserved for shopping + CLV capture |
| Deadline | Week 1 2026 released | Build the full architecture; gates are evidence-based, not calendar-based |
| Markets | ML, totals, spreads, props — all four retained | Props modelled free, prop *betting* gated on a paid odds feed (§5.4) |

---

## 2. MLB repository audit

Baseline at time of writing: **785 tests passing in 9.9s.** MLB is live in production via
five launchd jobs, last run 2026-08-15 07:00 and 09:00.

### 2.1 Classification

**LIFT** — sport-agnostic, moves to `common/` substantially as-is:

| Module | What it gives us |
|---|---|
| `analysis/edge.py` | american↔decimal↔implied, EV, proportional devig, power devig, median consensus |
| `analysis/blend.py` | logit-space market/model blend with a hard abstention contract |
| `analysis/bankroll.py` | fractional Kelly, sub-floor drop rule, drawdown halt |
| `analysis/walkforward.py` | season folds with embargo, log loss, Brier |
| `analysis/calibration.py` | isotonic PAV, Platt map loading, fail-open to identity |
| `pipeline/cache.py` | TTL disk cache |

**ADAPT** — right idea, needs generalizing:

| Module | Gap |
|---|---|
| `analysis/decision.py` | EV + Kelly gate is correct, but hard-wired to two-way moneyline |
| `tracker/` | SQLite + `odds_snapshots` (pick/close phases) is already a CLV ledger; needs a `sport` dimension and a market-agnostic schema |
| `pipeline/odds.py` | Odds API client with a sharp/executable book split. Has a low-credit **floor** guard (§8) but no monthly **budget** guard, and two callers bypass the floor guard entirely |
| `notifications/sender.py` | Telegram formatting is MLB-shaped |

**REBUILD / NEW** — does not exist:

- Additive and Shin devig (only proportional and power exist)
- ECE, reliability curves, pinball loss, CRPS
- Model registry, champion/challenger, promotion gates
- Correlation-aware Kelly and per-book exposure caps
- Point-in-time feature store
- Any distributional or simulation machinery whatsoever

### 2.2 Honest reuse estimate

**~35% of the infrastructure, ~0% of the NFL model.** The odds math, staking, CLV ledger,
calibration, walk-forward harness, notification layer, and scheduler are real and proven.
The game engine — the hard part — does not exist in any form. The master plan's "the MLB
bot is probably 40% of this" is roughly right about plumbing and badly wrong about the
whole.

### 2.3 Dead code (verified zero importers)

| Target | Evidence |
|---|---|
| `analysis/{f1,ufc,tennis,soccer,nba,nfl}_model.py` | six files, no importer between them |
| `pipeline/nfl.py` | calls `nfl.import_schedules`, which does not exist in nflreadpy 0.1.5; wrapped in bare `except` so it silently returns `[]` |
| `api/` | Trigger.dev webhook target; project retired 2026-08-15 |
| `analysis/nba_alpha.py` + `tests/test_nba_alpha.py` | only its own test imports it; NBA disabled |
| `agents/sport_agents.py` | LLM path for sports that are all disabled |
| `supabase/`, `tracker/supabase_db.py` | `--cloud` only; nothing schedules `--cloud` |
| `scripts/calibrate_models.py` | regenerates `calibration.py` from a stale template that would clobber the live isotonic loader |
| `run_daily.build_mlb_payload()` | orphaned — `main()` routes MLB through `build_mlb_candidates()` instead |

Two of these are wired into `run_daily.py` rather than free-standing (`sport_agents`,
`supabase_db` via `--cloud`). Their removal is deferred to P0b, where `run_daily.py` is
being replaced by `src/cli.py` anyway — there is no sense performing surgery on a file
about to be rewritten.

---

## 3. Repository structure

### 3.1 Target layout

```
src/
├── common/          # sport-agnostic. The contract layer.
│   ├── odds.py          american↔decimal↔prob; devig ×4
│   ├── kelly.py         fractional Kelly, correlation-aware, exposure caps
│   ├── blend.py         logit-space market/model blend
│   ├── clv.py           recommendation ledger + CLV in no-vig probability points
│   ├── metrics.py       log loss, Brier, ECE, reliability, pinball, CRPS
│   ├── calibration.py   isotonic / Platt / beta
│   ├── backtest.py      walk-forward, embargo, point-in-time joins
│   ├── registry.py      model versions, champion/challenger, promotion gates   [NEW]
│   ├── budget.py        API credit guard with per-sport allocation             [NEW]
│   └── cache.py         TTL disk cache
├── ingest/          # shared: odds_api.py, weather.py, espn.py
├── mlb/             # ingest/ features/ model/ pricing/
├── nfl/             # ingest/ features/ models/ pricing/
├── tracker/         # SQLite, Excel, Sheets — gains a `sport` dimension
├── notify/          # telegram
├── monitor/         # residuals, drift, clv_report, line_monitor
├── agents/          # LLM: news_triage, weekly_review — nothing else survives
└── cli.py           # one entrypoint
configs/
├── settings.yaml
├── stadiums.yaml        # lat/lon, roof, surface, altitude, timezone
├── markets.yaml         # market keys, limits, book tiers
└── model/{ratings,margin,props,staking}.yaml
data/
├── raw/                 # immutable, hive-partitioned, snapshot-timestamped
├── staging/
├── features/
└── nfl.duckdb
tests/
app/                     # streamlit
```

### 3.2 Restructure safety contract

Non-negotiable, because MLB is live:

1. Work happens on a branch. MLB continues running off `main` throughout.
2. The restructure is **pure import-path surgery with zero behavior change.** All 785
   tests green after every commit.
3. Any actual behavior change gets its own separate commit with its own test. It never
   rides along inside a move commit.
4. **Root entrypoint shims stay.** The five launchd plists invoke `run_daily.py` by
   absolute path. `run_daily.py` becomes a three-line shim into `src.cli`. Shims are
   deleted only after the plists are updated and a scheduled run is verified green.

Rationale for (4): this repo has already lost five days to a silent scheduler outage
caused by a path change (`launchd-tcc-log-path-outage`). Moving the entrypoint without a
shim reproduces that failure mode exactly.

---

## 4. Model architecture

```
LAYER 0  DATA SPINE      nflverse → immutable snapshots → point-in-time feature store
                          ↓
LAYER 1  STATE           team strength (state-space, EPA/SR ×4, early downs)
                          + QB value   (team_rating = non_qb_rating + qb_value)
                          ↓
LAYER 2  GAME ENGINE     joint distribution over (home_score, away_score)
                          ├── margin PMF: kernel-smoothed EMPIRICAL, conditioned on spread
                          └── total distribution
                          ↓
LAYER 3  PRICING         integrate → ML, spread, total, team totals, alt lines
                          devig ×4 → sharp consensus → edge → Kelly → ledger
```

**Every market is an integration of Layer 2.** The ML price and the spread price cannot
disagree, because they are the same distribution measured two ways. Nothing is modelled
twice.

### 4.1 Layer 1a — team strength

- Opponent-adjusted **EPA/play** split four ways: pass offense, rush offense, pass
  defense, rush defense.
- Computed on **early downs only** (1st and 2nd) to strip garbage time and desperation.
- Blended with **success rate**. EPA is explosive-play dominated and high-variance;
  success rate stabilizes faster. The composite beats either alone in small samples,
  which is the entire NFL.
- **Pass efficiency weighted far above rush.** Team rushing efficiency is close to noise
  as a predictor of future performance.
- **Estimator: state-space** (Kalman / dynamic Bayesian, weekly random walk on latent
  strength). Not a rolling window — we need shrinkage, native bye-week handling, and
  uncertainty estimates for bet sizing.
- **Preseason prior:** regressed prior-2-season adjusted EPA + roster continuity + draft
  capital + Vegas win totals. Explicit shrinkage schedule; the prior dominates through
  roughly Week 6 and yields to current-season data around games 8–10. The schedule is
  encoded, not discovered from three weeks of data.

### 4.2 Layer 1b — QB

`team_rating = non_qb_rating + qb_value`, modelled separately.

A starter→backup swap is worth roughly 3–7 points of spread. The market prices headline
names instantly; it is slower on mid-tier and backup deltas, and slower still on the
second-order effects — a backup compresses the total, shifts targets toward TE/RB, and
raises rush attempt share.

QB value from CPOE + EPA/dropback, heavily regressed, with a career prior and a
draft-capital rookie prior.

### 4.3 Layer 2 — game engine

Distributional regression for expected margin and expected total, **plus a variance
model**: σ(margin) is a function of the total, not a constant. Residuals are drawn from
the empirical distribution conditioned on the spread.

Drive-level Monte Carlo with a game-script feedback loop (leading teams run, trailing
teams pass) arrives at P8 and is what unlocks correlation and same-game parlays.

**Margin distribution — kernel-smoothed empirical PMF conditioned on the spread. Never a
Normal.** Measured 2002–2025 (n=6,499):

| \|margin\| | 3 | 7 | 6 | 10 | 4 | 14 |
|---|---|---|---|---|---|---|
| freq | **14.94%** | **9.02%** | 6.22% | 5.45% | 4.95% | 4.91% |

A Normal approximation misprices every line within a point of a key number and destroys
alternate-line, buy-point, and teaser math entirely. `test_margin_dist.py` asserts the
fitted PMF reproduces the spikes at 3 and 7.

Distribution shape varies with the spread — key numbers matter less in blowout spots — so
conditioning is on the spread, with kernel smoothing across spread bands to keep the
estimate continuous.

### 4.4 Situational effects

Bye-week rest, Thursday short week, West-coast team in a 1pm ET kickoff, post-MNF road
trip, look-ahead spot before a division rivalry, division game, international game.

The 2026 Melbourne game (Week 1, SF v LAR) has no precedent in training data. Widen
uncertainty explicitly or pass.

---

## 5. Pricing

### 5.1 Devig

Four methods — **proportional, additive, Shin, power/logarithmic** — selected per market
by out-of-sample CLV, not chosen arbitrarily.

Proportional devig is biased on longshots: it systematically under-corrects the favorite
and over-corrects the dog. On a +400 anytime-TD prop the choice between proportional and
Shin can move fair probability by 1–2 percentage points, which is the entire edge.

`common/odds.py` already has proportional and power. Additive and Shin are new.

### 5.2 Sharp consensus

Consensus is weighted by each book's historical CLV-predictiveness, never equally. A
Pinnacle no-vig line and a soft-book no-vig line are not the same object.

**Open question, resolved by a 2-credit probe in P0:** `SHARP_BOOKS = ("pinnacle",
"lowvig", "betonlineag")` is configured, but only `fanduel` and `draftkings` appear in
production logs. `config.py` claims Pinnacle availability was "measured live"; the master
plan says The Odds API free tier has no Pinnacle. If Pinnacle is not returning, the
current MLB anchor is a soft-book consensus and MLB's CLV is graded against a soft close
— which affects both bots and would need recording as a known limitation.

### 5.3 Edge and staking

`edge = model_p − fair_market_p`, with the threshold raised early-season and for
thin-history markets.

- **Quarter-Kelly maximum**, correlation-aware
- Per-game and per-book exposure caps
- Stakes rounded to non-obvious numbers (soft books limit accounts that bet $187.43)
- Configurable stop-loss and daily/weekly stake caps in `configs/model/staking.yaml`
- **One-command kill switch** halting all recommendations

### 5.4 Markets and what is bettable at $0

| Market | Modelled | Bettable at $0 | Notes |
|---|---|---|---|
| Moneyline | ✅ | ✅ | nflverse ML history 2006+ |
| Spread | ✅ | ✅ | nflverse spread history 1999+ |
| Total | ✅ | ✅ | nflverse total history 1999+ |
| Team totals, alt lines | ✅ | ⚠️ | Derived free; needs a book feed to price against |
| **Player props** | ✅ | ❌ | Fully modellable on free nflverse usage data; **no free source carries prop odds** |

Props are built as a model layer emitting full distributions. Prop *betting* is gated
behind a paid odds feed (~$99/mo tier with props coverage). The model is the long pole and
costs nothing; the feed is a switch flipped when the model is ready.

Prop structure, when built (P7): every prop is **opportunity × efficiency, simulated —
never a point projection.**

- Opportunity chain WR/TE: snap% → **route participation %** → target share → targets.
  Route participation is the most predictive receiving input and stabilizes faster than
  any yardage stat.
- Receptions: **negative binomial** (overdispersed relative to Poisson).
- Receiving/rushing yards: **gamma or lognormal with a point mass at zero.**
- Props sit **on top of** the game engine — pass volume is driven by game script from the
  simulation. The dependency is wired explicitly, not approximated.

**The skew insight:** the book's line sits near the **median**; a model produces a
**mean**. For a right-skewed stat these differ substantially, so a projection that exactly
matches the line can still carry a large Over or Under edge. Simulate and integrate. Never
compare a mean to a line.

**Cross-market consistency checks** (a free edge detector): sum of player receiving yards
must reconcile to QB passing yards; sum of targets to QB attempts; sum of anytime-TD
probabilities to team expected TDs. Every inconsistency is flagged — it is either our bug
or the book's, and both are worth knowing.

---

## 6. Data spine and the point-in-time contract

### 6.1 Sources (all free)

`nflreadpy` 0.1.5 — **not** `nfl_data_py`, which is deprecated and archived.

| Loader | Use | Caveat |
|---|---|---|
| `load_pbp()` | EPA, CPOE, success rate, air yards | Thursday AM is cleanest — stat corrections land Mon–Wed |
| `load_schedules()` | **The price spine.** spread_line, total_line, moneylines, roof, surface, temp, wind, referee, rest | See §6.2 for exact coverage |
| `load_player_stats()`, `load_team_stats()` | Weekly aggregates | |
| `load_rosters()`, `load_depth_charts()` | Roster state | Tier B (§6.4) |
| `load_injuries()` | Practice reports + designations | Tier B |
| `load_snap_counts()` | Props input | Tier B |
| `load_nextgen_stats()` | Separation, cushion, time to throw | |
| `load_ftn_charting()` | Play action, screens, personnel. 2022+ | **CC-BY-SA 4.0 — attribution to FTN Data via nflverse required** |
| `load_contracts()`, `load_officials()` | Talent prior, referee effects | |
| `load_participation()` | — | **DEAD IN-SEASON** since 2023. Backtest-only. Never a production feature. |

Plus: Open-Meteo (forecast + historical archive, no key), ESPN undocumented JSON
(scores, inactives, news — no SLA, self-rate-limit), The Odds API (execution only, §8).

### 6.2 Verified coverage of `load_schedules()`

Measured 2026-08-15 against nflreadpy 0.1.5:

- **7,548 rows, 46 columns, seasons 1999–2026**
- spread_line and total_line: **7,344 games, 1999–2026**
- home/away moneyline: **5,363 games, 2006–2026** — *not* 1999 as the master plan claims
- 2026: all 272 games present; **68 already carry spread, total, and moneyline**, including
  Week 1

This is the primary backtest price source and it costs nothing.

**Limitation:** one line per game, no opening line, no book identity. This is why the
predicted-closing-line model is deferred (§10.3).

### 6.3 Storage and the read contract

```
data/raw/<source>/<table>/season=<yyyy>/snapshot_date=<yyyy-mm-dd>/part.parquet
data/nfl.duckdb        # query layer over the parquet, not a second copy
```

- Every raw row carries `snapshot_ts`. Raw data is **append-only**; stat corrections
  append a new row and never edit an existing one.
- Injury designations are versioned — Wednesday's report and Friday's report are distinct
  rows.
- Odds are archived as full timestamped snapshots, never as "latest."

**`feature_store.as_of(game_id, ts)` is the only way to obtain a feature vector.**
Enforced by:

- `src/nfl/features/_raw.py` is private; `features/__init__.py` exports `as_of` alone
- `test_leakage.py` — for sampled `(game_id, ts)`, assert no contributing row has
  `snapshot_ts > ts`. CI gate.
- `test_import_boundary.py` — AST-scan every module outside `features/`, assert none
  imports `_raw`

Python cannot make the wrong path impossible, only loud. **The AST test is the
enforcement mechanism**, and it is stated here rather than implied so nobody later
mistakes module privacy for a guarantee.

### 6.4 Feature tiering — the historical-snapshot problem

We are starting in August 2026 and hold **no historical snapshots.** nflverse serves the
*current* state of historical tables: already stat-corrected, already showing final injury
designations. A 2019 backtest reading `load_injuries()` sees Friday's designation on a
Tuesday-priced bet — and a naive `test_leakage.py` green-lights it, because *our*
`snapshot_ts` column is perfectly self-consistent.

That is exactly the backtest fantasy the discipline exists to prevent, and the master
plan walks into it.

**Every feature is tagged with a tier:**

| Tier | Definition | Backtest | Examples |
|---|---|---|---|
| **A** | Reconstructable point-in-time from game-dated facts | ✅ permitted | EPA/SR ratings, rest days, roof/surface, historical closing lines, QB starts, weather archive |
| **B** | Only final-state available historically | ❌ **forbidden** | injury designations, snap counts, depth charts, inactives, practice reports |

`backtest.py` **raises** if a Tier B feature enters a pre-2026 fold. Tier B features are
live-only, forward-tested from 2026 onward, and earn their place from real forward CLV —
never from a backtest that was always going to flatter them.

This costs model power up front. It buys a backtest whose result can be believed.

#### 6.4.1 Tier B is excluded from backtest, NOT from the model

**This is a deferral, not a deletion.** Injuries, snap counts, depth charts, practice
reports, and inactives are among the highest-signal inputs in NFL betting — a
starter→backup QB swap alone is worth 3–7 points of spread (§4.2). A model that ignores
them permanently would be crippled. The tiering rule governs *where evidence for a feature
may come from*, not whether the feature exists.

Required accommodation in later phases:

| Phase | Tier B obligation |
|---|---|
| **P1** | Begin **snapshotting Tier B sources from day one**, versioned with `snapshot_ts`. Every week we do not capture is a week of backtest history permanently unavailable. This starts before the model needs it. |
| **P2** | QB layer consumes live depth-chart and inactive status. Backtested only on Tier A proxies (QB starts derivable from pbp), with the Tier B path live-only. |
| **P4** | Tier B features enter pricing behind a registry flag, sized conservatively, with their own CLV attribution so their contribution is measurable in isolation. |
| **P6** | News triage and the Sunday 11:30am inactives handler are pure Tier B, and are the single highest-value 20 minutes of the week for props. |
| **P7** | Usage models (snap%, route participation, target share) are Tier B by nature. They forward-test only. |

**Promotion rule for a Tier B feature:** it earns weight from accumulated *forward* CLV
attribution, never from a backtest. The registry (§3.1 `registry.py`) tracks each Tier B
feature's live sample count and CLV contribution, and gates weight increases on it.

By roughly the 2027 season we will hold a genuine point-in-time archive of our own, at
which point Tier B features become backtestable against real historical snapshots. The
capture built in P1 is what makes that possible, which is why it cannot wait.

### 6.5 Data gotchas with explicit tests

- Bye weeks must not corrupt rolling windows — rolling features are **game-indexed, not
  date-indexed**
- Team abbreviation remaps: OAK→LV, SD→LAC, STL→LA
- Player IDs: `gsis_id` vs `pfr_id` vs `espn_id` vs `sleeper_id`. Use the nflverse ID map
  as single source of truth and **fail loudly on unmapped IDs** rather than dropping rows
- 2020 has no crowds — excluded or covariate-controlled for HFA (§10.1)
- Rule-change boundaries (kickoff format, OT rules) get a regime flag; never train across
  one without a season-effect term

---

## 7. Bankroll and staking

### 7.1 Separate ledgers per sport

`bankroll_snapshots` gains a `sport` column defaulting to `'mlb'` — an additive migration
under which every existing row and query keeps working unchanged.

Per sport: starting balance, stop-loss, daily exposure cap, and pick volume caps.

- **MLB:** continues on its existing ledger ($500 start, $547.78 as of 2026-08-14)
- **NFL:** $500, independent

Accepted trade-off, recorded because it is a real one: separate bankrolls under-size bets
relative to a single-capital Kelly and allow combined exposure to exceed what either
stop-loss alone would permit. The user chose per-sport P&L attribution over that
efficiency.

### 7.2 NFL stake mode — live at the floor

NFL stakes **real money from the start of P5** — that is, the moment P4's CLV and
calibration gate passes. This was chosen over paper-first to obtain real execution data —
actual fills, book limits, account behavior — which paper trading never surfaces.

**NFL staking parameters (decided 2026-08-15):**

| Parameter | Value | On a $500 bankroll |
|---|---|---|
| `NFL_UNIT_PCT` (one unit) | **3%** | $15.00 |
| `NFL_MIN_UNIT_PCT` (sub-floor drop) | 1% | below $5.00 → no bet |
| `NFL_MAX_DAILY_EXPOSURE_PCT` | **15%** | $75.00 ≈ 5 units |
| `NFL_STOP_LOSS_PCT` | **20%** | halts at $400 |

Sizing is quarter-Kelly, capped at one unit and dropped below the 1% floor — the same
`size_bet()` contract MLB uses, with NFL's own constants. It is not flat staking; the unit
is the ceiling, not the default.

The rails:

- 20% stop-loss halts NFL at $400 without touching MLB
- Daily exposure cap enforced before sizing, not after
- One-command kill switch
- Full ledger from the first recommendation, bet or not
- **CLV governs whether the unit size ever rises above 3%** — it does not govern whether
  betting starts

**Risk being accepted, stated plainly:** maximum loss before the stop-loss fires is $100.
At a 15% daily exposure cap, that stop-loss is reachable in roughly **two losing days**,
not twenty. This is a materially faster risk clock than the 1%-floor alternative, and it
is a deliberate choice to buy execution data quickly.

---

## 8. API credit budget

Measured MLB burn from production logs, 2026-08-07 to 2026-08-14: **~21 credits/day**
(351 → 180 remaining). That is ~630/month against a 500/month free cap. **MLB alone
exhausts the free tier around 2026-08-23**, eight days before month end.

**What exists today:** a low-credit *floor* guard.
`run_daily.ODDS_CREDIT_GUARD_THRESHOLD = 50` flips `_ODDS_FETCH_DISABLED` so
`_fetch_odds()` returns `[]` below 50 remaining. That is an emergency brake roughly two
days from zero — it prevents a hard failure but does nothing to make 500 credits last a
month.

**Two gaps:**

1. **No monthly budget or per-sport allocation.** Nothing paces spend against days
   remaining in the billing month.
2. **The floor guard is bypassable.** It lives in `run_daily._fetch_odds()`, but
   `scripts/capture_closing.py:50` and `monitor/line_monitor.py:85` call
   `OddsClient.get_odds()` directly and are subject to no guard at all. The guard belongs
   in the client, where it cannot be routed around.

Three calls per day at ~7 credits each accounts for the observed burn. **The exact
per-call cost is not yet established** — the documented `markets × regions` formula
predicts 2, not 7 — and P0a measures it rather than guessing.

### 8.1 Allocation policy

- **nflverse is the free spine.** Backtest, ratings, model fitting, and paper/live
  reference prices. **Zero credits, permanently.**
- **The Odds API is the execution layer only:** multi-book shopping at bet time and
  closing capture for CLV. Nothing else.
- `common/budget.py` enforces a monthly cap with per-sport allocation and **refuses the
  call** past threshold rather than draining silently.
- NFL runs a **weekly cadence** (games are Thu/Sun/Mon), not the daily cadence MLB uses.

### 8.2 Freeing headroom

The guard stops silent drain but cannot create credits. For NFL to receive any allocation,
MLB's redundant pulls must come down: the 09:00 digest re-fetches what the 07:00 run
already holds. Trimming that is roughly a third of the burn and requires no model change.

**Sequencing:** P0a caps *spend* (month-paced budget, per-sport allocation, enforcement
moved into the client so nothing can bypass it). Changing *cadence* — when the launchd
jobs run — is deferred to P1, because it is a scheduling decision that wants the measured
per-call cost from P0a's probe in hand first. Capping without knowing the true unit cost
would be guessing at the right cadence.

---

## 9. Phasing and gates

Gates are evidence-based. No phase promotes on a date.

| Phase | Scope | Promotion gate |
|---|---|---|
| **P0a** | Unbypassable credit budget guard, dead-code purge, book/cost probe | Suite green; `run_daily.py --dry-run` completes; documented Pinnacle and per-call-cost answers |
| **P0b** | The `src/` restructure, `run_daily.py` → `src/cli.py`, launchd plists updated | Suite green after every commit; MLB unaffected in production; a scheduled run verified green post-merge |
| **P1** | nflverse ingest, point-in-time store, feature tiering, Tier B capture, weather join, MLB cadence trim | `test_leakage.py`, `test_point_in_time.py`, `test_import_boundary.py`, tier enforcement — all green in CI |
| **P2** | State-space team ratings, QB layer, dynamic HFA | Ratings sanity-check against published nfelo; walk-forward stable across folds |
| **P3** | Margin PMF, total distribution, derive all markets | PMF reproduces 3 (14.9%) and 7 (9.0%) spikes; ML and spread prices provably consistent by construction |
| **P4** | Devig ×4, sharp consensus, edge engine, staking, ledger, Streamlit dashboard | Beats a market-only baseline on CLV in ≥3 of 5 held-out seasons; ECE < 0.02 on held-out seasons |
| **P5** | **Live at floor stakes** + continuous CLV grading | Zero ledger rows with a null closing price after grading; kill switch verified |
| **P6** | News triage, inactives handler, alerting, runbook | Sunday 11:30am inactives sequence dry-run end to end |
| **P7** | Props model layer, one market family at a time | 100+ paper recommendations with positive CLV per family before real money |
| **P8** | Drive simulator, correlation, SGP, alt lines, teasers | Key-number machinery validated against realized outcomes |

P7 order, by edge-per-effort: **receiving yards & receptions → rushing yards → passing
yards/attempts/completions → anytime TD → kicking → defensive props.** Kicking has
arguably the highest edge per market and the lowest volume — worth building, not worth
building first.

### 9.1 Plan decomposition

This spec is deliberately larger than one implementation plan. **Each phase gets its own
plan document**, written only when the prior phase's gate has passed — so P1's plan is
informed by what P0 actually found (notably the Pinnacle answer), rather than guessing at
it now.

The immediate deliverable is the **P0 plan**. Everything from P1 onward is scoped here but
not yet planned.

---

## 10. Deliberate deviations from the source documents

Each of these was measured against live data on 2026-08-15, not reasoned from the drafts.

### 10.1 HFA is ~2.3 points and did not decline post-2020

The master plan states HFA is "~1.5–2.0 points, not 3" and "declined materially
post-2020." Measured mean `(home_score − away_score)` for true home games:

| Era | HFA | n | sd |
|---|---|---|---|
| 2002–2010 | +2.55 | 2,386 | 14.91 |
| 2011–2019 | +2.41 | 2,365 | 14.50 |
| **2020** | **+0.17** | 265 | 14.13 |
| 2021–2025 | **+2.25** | 1,392 | 14.21 |

2020 was the anomaly — empty stadiums — and HFA returned to +2.25 immediately after. The
master plan's figure is anchored on the poisoned season, which is the exact contamination
it warns about two paragraphs later.

**Prior set to 2.3, estimated dynamically, with an explicit empty-stadium covariate for
2020.**

### 10.2 σ(margin) is ~14.2, not 13.0–13.5

Measured 2021–2025: **14.21**. The master plan's 13.0–13.5 understates variance by ~8%,
which systematically overprices model confidence at every line.

### 10.3 Moneyline history starts 2006, and the predicted-closing-line model is deferred

`load_schedules()` carries moneylines for **5,363 games from 2006**, not "back to 1999."
Spread and total do reach 1999 (7,344 games).

More consequentially: it carries **one line per game, with no opening line and no book
identity.** The master plan's predicted-closing-line model — train `(opening line,
features) → closing line` — **cannot be trained on this data at all.** It becomes
buildable only once our own odds ledger has accumulated opening/closing history from live
capture. Deferred to P6+, not cut.

### 10.4 The point-in-time guarantee is weaker than claimed

See §6.4. The master plan's `test_leakage.py` validates our own `snapshot_ts` consistency
and would pass while sitting on top of already-corrected historical tables. Feature
tiering (§6.4) is the honest fix.

### 10.5 P0 is not a pure refactor

The master plan's P0 is "harvest the MLB repo." Ours additionally carries the credit
budget guard, the MLB cadence trim, and the Pinnacle probe — because the free tier is
already failing (§8) and no later phase is reachable if the odds source goes dark.

---

## 11. Non-negotiable invariants

1. Point-in-time correctness. Features only via `feature_store.as_of(game_id, ts)`.
2. One game engine. ML / spread / total / team totals are integrations of the same
   distribution. Never separate models.
3. Empirical margin PMF, never Normal. Key numbers: 3, 7, 6, 10, 4, 14.
4. Devig with four methods; select per market by out-of-sample CLV.
5. Quarter-Kelly maximum, correlation-aware, exposure caps enforced.
6. Every recommendation hits the ledger, bet or not.
7. No LLM anywhere in the pricing path. Cron + Python only. The LLM classifies; Python
   decides.
8. Tier B features never enter a backtest fold.
9. Never read a data file into context — write a script that prints a ≤50-line summary.
10. Never use `nfl_data_py` (deprecated). Never use `load_participation()` for an
    in-season feature.

---

## 12. Risk register

| Risk | Mitigation |
|---|---|
| **Odds API exhaustion** | Hard budget guard with per-sport allocation; nflverse spine means model work never blocks on credits (§8) |
| **Restructure breaks live MLB** | Branch-only work, 785-test gate per commit, root entrypoint shims retained until plists verified (§3.2) |
| **Historical injury/snap leakage** | Feature tiering; `backtest.py` raises on Tier B in a pre-2026 fold (§6.4) |
| **Stat corrections rewriting history** | Append-only raw; snapshot at cutoff, never recompute from current tables |
| **Anchor is soft, not sharp** | P0 Pinnacle probe; if absent, record as a known limitation affecting both bots' CLV grading (§5.2) |
| **Real money on an unvalidated model** | 3% unit ($15), 15% daily cap ($75), 20% stop-loss caps total loss at $100, kill switch (§7.2). Stop-loss reachable in ~2 losing days — accepted deliberately. |
| **Tier B features never getting built** | §6.4.1 assigns each phase an explicit Tier B obligation; P1 begins snapshotting them immediately so 2027 backtests become possible |
| **`load_participation()` dead in-season** | Backtest-only, enforced by tiering |
| **Bye weeks breaking rolling windows** | Game-indexed rolling features; explicit test |
| **Team abbreviation churn** | Explicit remap test (OAK→LV, SD→LAC, STL→LA) |
| **Player ID join failures** | nflverse ID map as sole source of truth; fail loudly on unmapped |
| **2020 poisoning HFA** | Empty-stadium covariate (§10.1) |
| **Rule-change regime breaks** | Season-effect term; flagged boundaries |
| **Books limiting the account** | Round stakes to non-obvious numbers; spread action; budget for account churn |
| **Overfitting recent seasons** | Walk-forward with embargo across 1999–2025, or it did not happen |
| **International games** | Melbourne Week 1 2026 has no precedent — widen uncertainty or pass |
| **First-season P&L is noise** | Promotion decisions on CLV only; ROI tracked, never used to promote inside a season |

---

## 13. Open questions

1. **Does The Odds API free tier return Pinnacle?** Resolved by a 2-credit probe in P0.
   Determines whether the anchor is sharp or soft — for both bots.
2. **Is `load_schedules().spread_line` the closing or opening line?** Affects how the
   backtest interprets its own baseline. Resolve in P1 by cross-checking a sample against
   a known historical source.
3. **Will `w` (market/model blend weight) be fittable for NFL?** MLB's `w` was closed as a
   judgement call because the walk-forward harness had no market anchor for historical
   seasons. NFL is different — `load_schedules()` *does* supply a historical market anchor
   back to 1999, so a joint fit of `w` may be genuinely possible here where it was not for
   MLB. **Agreed 2026-08-15: test this in P4.** Do not inherit MLB's conclusion; the
   constraint that forced it does not apply here.

---

## 14. Attribution

FTN charting data accessed via nflverse is licensed CC-BY-SA 4.0 and **requires
attribution to FTN Data via nflverse.** Any published output using those fields must carry
it.
