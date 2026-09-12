# MASTER NOTE SHEET

The running notebook for this project — both bots. Append, don't rewrite. Newest entries
at the top of each section.

**How to use this file**

- **Decisions** — anything settled that a future session must not relitigate. Include the
  *why*, and the date.
- **Deferred / Owed** — work consciously postponed. Every entry names the phase that owes
  it. This section is the guard against "we said we'd come back to that."
- **Measured facts** — numbers established from real data, with how they were measured.
  Beats re-deriving or trusting a draft doc.
- **Gotchas** — things that bit us, or will.
- **Open questions** — unresolved, with the step that resolves them.

Keep entries short. Link out to specs and plans rather than duplicating them.

---

## Decisions

### 2026-09-12 — P3c: the model has no demonstrable edge anywhere, and P4 IS NOT BUILT

Implements [the P3c plan](docs/superpowers/plans/2026-09-10-p3c-where-the-gap-lives.md),
five tasks, **1,645 → 1,703 tests**. A diagnosis phase: it fitted nothing,
shipped no parameter, and changed no model.

**THE GATE, PRE-REGISTERED BEFORE ANY OF IT RAN:** *P4 is built iff a
pre-registered subset beats the closing line on tuning, survives a
permutation-corrected holdout test, and is large enough that the power table
says the result is resolvable.* **It fails at every limb. P4 is not built.**

| | question | answer |
|---|---|---|
| **Q1** | location or dispersion? | **101.4% dispersion.** Our \|bias\| is 0.2607 against the market's 0.5383 — we are better CENTRED and beaten entirely on spread |
| **Q2** | does the gap concentrate? | **No.** 4 of 19 segment levels cleared breakeven against **3.82 expected from pure noise** |
| **Q3** | right when we disagree loudly? | **No — most wrong there.** [3,7) points of disagreement runs 47.71% on the holdout |
| **Q4** | any subset beating the close? | **No.** All four frozen candidates failed; permutation p = **0.2424** |

**THE SINGLE MOST INSTRUCTIVE NUMBER IN THE PHASE.** `rest edge / away rested`
was the strongest tuning candidate — 58.59%, and the closest of the four to
resolvable. On the holdout it came back **43.54%**, fifteen points lower, p =
0.9871 against breakeven. Had the phase skipped its own holdout step and taken
the tuning result to P4, it would have built a staking system around a segment
that points the other way. **That is what the three-window discipline bought,
and it is the whole argument for it.**

**THERE IS NO LOCATION ERROR TO CORRECT.** Q1 removes an entire class of cheap
fix: the model is better centred than the closing line, so recentring makes it
slightly worse, and the 0.57-point MAE gap is a modelling limit rather than
arithmetic anyone can adjust.

**THE TIER B STORY DID NOT SURVIVE EITHER, AND IT WAS THE FAVOURED ONE.** Going
in, the most plausible account of the gap was information the market has and we
do not — injuries, inactives, late news. The QB-change segment was built to
detect exactly that and was the only segment with a measured prior behind it
(knowing the real starter is worth +0.0078 held out against +0.0013 for
projecting one). It returned **50.69% against 50.77%**, a difference of 0.08
points. Underpowered at n=144, so a modest effect is not excluded — but the
hypothesis made a prediction and the prediction failed.

**WHAT THIS DOES NOT MEAN.** It does not mean no edge exists. The power table,
computed and written into the plan **before** the phase ran, says this sample
cannot see anything below roughly 57% in a large subset: demonstrating a 55%
rate needs 2,861 games against a holdout of 1,279. Three candidates sit near
54.5%, which is precisely the regime that is invisible here. **The claim is "no
edge large enough for 1,279 games to demonstrate", and nothing stronger.**

**WHAT WAS REGISTERED FOR 2026**, in `analysis/nfl/registration.py`, pinned by
test: the three candidates that cleared breakeven on the holdout, scored forward
against a season that had never been read. The arithmetic is stated there rather
than softened — at their observed rates they need **59 to 275 seasons**. They
are registered because the cost is zero and because `games_needed` scales with
the square of the edge, so a genuinely larger effect would surface far sooner.
`rest edge / away rested` is recorded as **deliberately NOT registered**, with
its reversal, so a later session does not rediscover it as new.

**`wind` CANNOT BE BET PROSPECTIVELY AT ALL** — of 168 outdoor 2026 games the
field was populated for **zero**. It is registered as evaluation-only rather
than quietly dropped, because the distinction between a hypothesis you can
evaluate and one you can bet is exactly what a backtest hides.

**WHERE THIS LEAVES THE NFL BUILD.** Four phases of modelling produced a
well-constructed, well-tested, honestly-measured model that **loses to the
market on every benchmark that has one** and has no demonstrable edge on any
subset. The remaining levers are not modelling: the Tier B archive matures
around 2027, and P6's inactives handler is the one piece with a measured prior
still unrealised. **The defensible position is that the NFL build is waiting on
data rather than on ideas**, and that P4 should not be built until something
changes that.

### 2026-09-10 — P3b-2: the joint is calibrated, both fitted terms were rejected, and the phase's real lesson is about claims rather than code

Implements [the P3b-2 plan](docs/superpowers/plans/2026-09-09-p3b2-score-joint.md),
seven tasks, **1,514 → 1,645 tests**. PR #41.

**WHAT SHIPPED.** `P(home_score, away_score)` as `P(M) · P(T|M)` on the
parity-and-floor lattice (`analysis/nfl/joint.py`), team totals and alternate
totals as one cut of it (`joint_markets.py`), and a driver that regenerates
every figure (`scripts/nfl_joint_fit.py`). **Nothing is priced, scheduled or
staked** — that is P4.

**THE P3b PLAN NAMED ONE MECHANICAL CONSTRAINT AND THERE ARE TWO.** Parity
(`T + M = 2·home`) was recorded. The floor — `T ≥ |M|`, because both scores are
non-negative, so a 30-point win cannot happen in a 20-point game — was not, and
it is the one with teeth: parity halves the support symmetrically, the floor
truncates asymmetrically and therefore MOVES the conditional, by **+0.7985**
points of expected total across the holdout.

**THE MARGIN–TOTAL DEPENDENCE IS A LATTICE ARTIFACT, NOT SIGNAL.** Imposing
both constraints on independent marginals induces pooled `corr(|M|, T) =
0.1042` against a realised **0.0625** on the same games. The lattice
OVER-explains what is there. A fitted `|M|`-term therefore has nothing to
capture, which is what the holdout then said.

**THE JOINT IS CALIBRATED.** Held out n=1,279, scored once: team-score CRPS
**5.4450 home / 5.2373 away** against a tuning-window empirical constant's
5.6750 / 5.5221, paired **t = +4.51 / +5.77**, PIT flat in both directions. The
baseline is not sandbagged — the *oracle* constant, the holdout's own empirical
PMF, scores 5.6809 / 5.5128.

**BUT "BEATS A CONSTANT" IS NECESSARY, NOT SUFFICIENT, AND THAT IS THE MOST
IMPORTANT SENTENCE HERE.** No free feed carries team-total lines, so a constant
is the ONLY bar available. P3b-1's own total mean — which feeds this joint —
loses to the market by 0.29 points, and the margin model loses by 0.57. The
precedent is in this repo already: P3b-1's total beat a constant (10.9311 →
10.5994) while losing to the close (10.3127). **Calibration is measurable here;
edge is not.**

**BOTH FITTED TERMS WERE BUILT AND REJECTED ON PRE-REGISTERED GATES.**

| term | flat | fitted | P(sign flip) | verdict |
|---|---|---|---|---|
| `\|M\|`-banded conditional | 7.5883 | 7.5939 | 0.127 | rejected |
| team-score tilt (home CRPS) | 5.4450 | 5.4413 | 0.256 | rejected |
| team-score tilt (away CRPS) | 5.2373 | 5.2341 | 0.292 | rejected |

Neither is distinguishable from zero. **The tilt is nonetheless a much better
DENSITY** — log-loss −0.157 nats, **t = −13.56** — and worth **nothing** to any
market this repo prices: team-total O/U t = −0.14 over 2,558 decisions, game
total at the closing line t = −1.16, every line 16.5–27.5 at |t| ≤ 1.53,
moneyline invariant by construction. Every market settles on a THRESHOLD, and
at a threshold the tilt reshuffles mass either side of the line and nets out.
**A future phase that prices a density should not re-derive it.**

**SHIPPING THE STRUCTURAL ZERO ALONE WAS PROPOSED AND IS MEASURABLY WORSE.**
`kappa(1) = 0` is a theorem — no NFL sequence sums to 1 — so splitting it from
the fitted tilt looked principled. Measured, it moves pooled CRPS the WRONG way
(+0.000557) and degrades the game-total price at **t = +2.80**, because zeroing
score 1 frees 0.538% of mass that per-row renormalisation pushes upward into a
joint whose E[T] is already +0.80 too high. Correct theorem, wrong transport.

**THE PHASE'S REAL LESSON IS THAT THE CODE WAS RIGHT EVERY TIME AND THE CLAIMS
ABOUT IT WERE NOT.** No review found a mispricing, a NaN, a broken invariant or
a wrong number in any shipped function. What they found, repeatedly, were
assertions that could not fail and sentences that outran their measurement:

- **Six false claims traced to the plan itself** — three tautologies in Task 3's
  consistency assertions (`E[home] + E[away] == E[T]` holds by linearity of
  expectation because both marginals are grouped from the same cells), two
  false failure modes in Task 2's `ScoreJoint` docstring, and "home scores
  more", which is false for road favourites.
- **The self-referential test class shipped three separate times** — a parity
  assertion that is an arithmetic tautology, a tilted-fixture check that
  recomputed its expectation from the object under test, and a shrinkage
  constant whose two tests derived their expected value from the constant.
- **A difference quoted without an interval, three times.** Task 1's "3.19σ"
  became 1.7–2.1σ once bootstrapped; Task 4's "flat wins" flips in one resample
  in eight; Task 5's tilt in one in four.
- **Single-cause attribution across a multi-input change, twice** — and the
  second instance came *after* the first had been caught and recorded.
- **A cited precedent that said the reverse of what it was cited for**
  (`pit_histogram` documents REMOVING an unreachable guard; it was cited as
  keeping one).

The plan was written by someone who knew these traps and named them in advance,
and it shipped six of them anyway. **The review layer is not optional here, and
the evidence is that every single defect was found by PROBING rather than
reading.**

**THE HOLDOUT BUDGET IS SPENT.** 2021–2025 has been read at least twice —
Task 4's flat-vs-banded choice and Task 5's flat-vs-tilted choice — and Task 5's
total shape is the arm Task 4 selected using that holdout. Both reads were
pre-registered so neither is a leak, but a third question does not get a fresh
look, and `scripts/nfl_joint_fit.py` re-running does not refresh it.

### 2026-09-07 — the per-game capture is built; `w` is still years away and that is not why we built it

Implements Tasks 1–3 of
[the blend-weight joint fit plan](docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md),
written 2026-08-15 and never started, plus a closing-anchor column that plan
did not have.

**What now accumulates, per MLB game, bet or not:** morning anchor, raw and
calibrated alpha, `p_final`, the `w` and calibration map in force, the
**closing** anchor, and the outcome. `odds_snapshots` could never do this —
it records only games that became picks, a sample selected on
`|p_final − anchor|`, the exact quantity `w` controls.

**The expected payoff was overstated when this was proposed, and the plan's
own §2 already said so.** Recovery of a planted effective weight of 0.15
needs *thousands* of graded games: at n=400 the recovered values straddle
zero, and the error bar does not drop below the quantity being measured until
several thousand. Against ~9 usable rows/day (15 games × 58% with both
starters) that is **1,600 rows/season and a trustworthy `w` two to four
seasons out** — not the three weeks suggested when this work was agreed. The
remaining 2026 season is ~400 rows and is worth capturing only because the
data compounds.

**So `w` is the LAST of this capture's uses to mature, not the first.** The
nearer ones, in order of arrival:

1. The first honest measurement of the engine **as production actually runs
   it**. Every number we have — the calibration map, `k_starter`, the whole
   walk-forward — comes from *reconstructed* statsapi history. Nothing has
   ever scored the live engine's own published price against reality.
2. **Closing-line comparison**, which the original plan lacked. Asking whether
   the morning divergence predicted where the market closed is measurable per
   game, where the outcome-based fit needs a season of them. This is the one
   that can say something before the season ends.
3. **Re-fitting the calibration map on live alpha.** The current map is fitted
   on reconstructed alpha; `a` is estimable from far fewer rows than `w`.
4. **The production abstention rate**, assumed to be the historical 58% and
   never once checked live.

Not starting is the only choice here that cannot be reversed, and MLB is out
of season after October.

### 2026-09-07 — the MLB stake floor stays at 1%, and the drought fix is instrumentation only

`MIN_UNIT_PCT` stays **0.010**, `BLEND_WEIGHTS["mlb"]` stays **0.25**,
`DECISION_MIN_EV` stays **0.03**. No betting constant changed for the pick
drought. What shipped is the reporting fix in PR #36.

**Why not lower the floor.** The floor's effective threshold really is
`EV >= 4b` — 6.4% at +160, 8.0% at +200 — and the model's best EV in its
entire live history is 4.90%, so no underdog past about +122 is reachable
(see Measured facts, same date). That is a real and large effect. But it is
not established that it is the *binding* one on a typical day. The two slates
that exist disagree:

| slate | floor 1.0% | floor 0.5% | no floor | binding gate |
|---|---|---|---|---|
| 2026-08-24 | 0 | 1 | 1 | the stake floor |
| 2026-09-07 | 0 | 0 | 0 | none — no side is +EV at all |

Choosing between them on a sample of two would be picking whichever slate was
fetched last. The floor is a live money constant; it gets changed on a count,
not on an anecdote.

**Why not raise `w`.** Already settled 2026-08-15 — no historical market
anchor exists, so nothing can produce evidence about `w`, and the entry says
do not hand-tune it. Raising it *because it makes more picks* would be fitting
`w` against pick count, a metric that cannot see whether the picks are any
good. That is the same error as P2d's HFA and P3's gate, twice recorded.
The alpha is also barely better than a coin flip on its own walk-forward
(Brier 0.2468–0.2495 against 0.2500), so more weight on it is not obviously
an improvement.

**What resolves it.** PR #36 makes every run record which gate stopped each
side. After ~2 weeks of live runs the question "how often is the stake floor
the binding gate, and at what prices" is a count off the digests rather than a
judgement call. Revisit then, with the number.

### 2026-08-24 — P3: the margin distribution, and the third time one metric could not see the parameter it was choosing

P3 wraps a distribution around P2d's conditional mean and derives every
margin market from it. **Scope was cut to margin only** on 2026-08-24; totals
became P3b. The gate names only margin-derived markets, and a total
distribution today would be centred on `total_line` and price zero edge by
construction — a second modelling exercise wearing a corollary's clothes.

**THE MODEL.** `P(M = m) ∝ base(m; μ, σ) · κ(|m|)` over integer margins
±80, renormalised. `μ` comes only from `margin.predict()`. The tilt multiplies
the **absolute margin**, not the residual, because 3 is a field goal and 7 is a
touchdown regardless of who was favoured — a tilt on the residual would slide
the spikes around with the mean and misprice every buy-point.

**THE LEAK GUARD IS AN ABSENT FIELD.** `MarginShape` carries `sigma` and a key
profile indexed by `|margin|`, and nothing else. A tilt symmetric about zero
cannot express direction, and direction is the entire content of a spread's
location, so a spread reaching the shape has nowhere to put one. Its assertion
form is reflection equivariance — `margin_pmf(−μ)` is the exact mirror of
`margin_pmf(+μ)`, holding to **4.7e-16**.

**THE HOLDOUT, scored once, n=1,279 (REG, weeks 2–18, 2021–2025).**

| | CRPS | ATS log-loss | ML log-loss |
|---|---|---|---|
| model point mass (P2d) | 10.3339 | — | — |
| market point mass | 9.7658 | — | — |
| **model PMF** | **7.3327** | 0.7117 | 0.6416 |
| **market PMF, own shape** | **7.0388** | 0.6926 | 0.6095 |
| no tilt, same σ | 7.5092 | — | — |

The model **loses to the market on every distributional metric**, by the same
margin P2d found on points. Nothing here overturns that.

**BEATING THE POINT MASS IS NOT EVIDENCE, and a docstring here said it was.**
For any calibrated forecast CRPS sits below the MAE of its own mean by exactly
`1/√2 = 0.7071`, as arithmetic. Measured: 7.3327/10.3339 = **0.7096**. So
essentially all of "10.33 → 7.33" is the hedging bonus a proper score hands
every distribution. The comparisons that mean something are
distribution-against-distribution.

**WHAT THE PHASE ACTUALLY BUYS, against an honest counterfactual.** Switching
the tilt off while keeping the σ it was co-fitted with is a strawman — only
their product is identified — and it reports the tilt as worth 0.1766. Refit σ
by maximum likelihood with the tilt off and you get 13.9631 / 13.6585 /
14.2849, landing on the raw residual sds; against **that** baseline the tilt is
worth **0.0987 CRPS**. The claim that was always the point survives unchanged:
`P(|margin| = 3)` goes from **5.23%** to **14.42%** against a realised
**15.01%**, a factor of **2.8**. A Normal misprices the most important line in
the sport by nearly three times — spec §4.3 asserts it, this measures it.

**THE LESSON, EARNED A THIRD TIME.** The first real run selected every
parameter by inner-split CRPS. It took `shrinkage = 1.0` on a CRPS margin of
**0.0002** — noise — and failed the gate by 2.5 points, because that same move
costs **2.3 points of `P(|3|)`**. CRPS integrates the CDF, so reshuffling mass
between |3| and its neighbours is very nearly invisible to it. Selection is now
two-stage: **form by CRPS** (it moves 0.06 across candidates, 300× the
shrinkage effect), **shrinkage by key-number reproduction**. The fit was never
at fault — at shrinkage 0 it reproduces its own training window to **+0.01pp**.

**THE HOLDOUT HAS BEEN READ TWICE, and that qualifies the gate.** Seeing the
first run's gate failure is what prompted the split. The per-run mechanics
never read the holdout; the *choice of criterion* did. Quantified rather than
confessed: across the whole shrinkage grid the holdout CRPS moves **0.011**, so
**7.3327 is a first-read number and stands**; `P(|3|)` moved **1.92 points**,
so **the gate is a second-read number** and should be treated as such until a
fresh season grades it. (An earlier version of this entry claimed neither stage
touched the holdout, and quoted a rejected candidate's holdout transfer as
evidence — which was holdout mining in plain view.)

**THE GATE: |3| passes at −0.59pp. |7| misses by +1.41pp — and at n=1,279 that
miss is not distinguishable from noise.** The realised 7.82% carries a 95%
interval of roughly [6.41%, 9.43%] and the model's 9.23% falls **inside** it
(binomial p = 0.082). An earlier version of this entry called the miss
"measured rather than suspected" and said the break falls exactly on the
holdout boundary; neither survives the arithmetic — 2014 (5.83%) and 2017
(6.64%) sit inside the training window below the holdout mean. The direction is
real and worth chasing forward; the significance is not there yet.

**And the gate target was moved AGAINST this phase's interest.** Under the
spec's original 14.94% / 9.02% the model passes both key numbers (−0.52 /
+0.21). Re-measuring the target on the benchmark set is what created the |7|
miss in the first place — recorded because the opposite move is the one a
reader should be watching for.

**E[PMF] IS NOT THE MEAN IT WAS GIVEN, and the leak guard stops at the sign.**
A symmetric tilt on an off-centre base rescales the magnitude: at μ = +7 the
shipped bands give **0.655× / 0.887× / 1.149×**, and the band is chosen by the
market spread. On the holdout the drift has sd 0.940 and reaches 2.94 points,
exceeding half a point in 53.7% of games. So the market never touches the
model's **sign** and demonstrably scales its **magnitude**. Whether that is
acceptable at all is a P4 question — it is recorded, not resolved. `FITTED`
ships the full shape (three σ and three 29-entry κ profiles) plus
`shape_fit.shipped_shape()`, so P4 can price without re-running the fit.

**The model's ATS log-loss is worse than a coin flip.** 0.7117 against
`ln 2 = 0.6931`. The market's 0.6926 is the coin flip, which is what an
efficient close should be. On the moneyline the model does carry information
(0.6416 against a 0.6894 base-rate constant). Worth stating plainly, because a
CRPS of 7.3327 reads respectable while the spread price is anti-informative.

**Band σ is not a dispersion.** The fitted per-band σ is 17.57 / 14.73 / 13.02
while the raw residual sd across those same bands is flat at 13.963 / 13.646 /
14.159. σ and the tilt trade off — a wider base with a sharper tilt is the same
distribution as a narrower base with a milder one — and only their product is
identified. A first reading of 17.57 as "our model is worse on close games" was
wrong, and the data says so.

**The PIT is middle-heavy at 0.193**, so the distributions are slightly too
wide. Consistent with fitting on 2006–2020, where the model's residual sd is
13.927, and scoring on 2021–2025, where it is 13.248.

Plan: [P3](docs/superpowers/plans/2026-08-24-p3-margin-distribution.md).
1,182 → **1,354** tests — 1,349 passed plus 5 network-deselected, read off CI at
`4015fd5`. The project's headline number counts COLLECTED, which is how the
1,182 baseline was read too (P2d's merge ran 1,179 passed, 3 deselected). An
earlier version of this entry said 1,341, which matched neither the passed count
nor the collected one; corrected 2026-08-28. Installs nothing and schedules
nothing: a PMF that loses to the market still has no threshold, no Kelly and no
ledger. Those are P4.


### 2026-08-22 — P2d was the wrong phase, and the measurement is the deliverable

P2d was scoped as "dynamic home-field advantage". Two things measured **before**
planning changed what it is.

**The metric was exactly blind to the subject.** Correlation is invariant under
`x -> a*x + b`, and HFA is the `b`. On the shipped model, `corr(edge + c, result)`
is `+0.3650997432` for c = 0, 2.3, 100 and −50 — identical to ten decimal places.
Fitting HFA against it would have selected noise, the same trap `fit.py` already
documents for week 1.

**And there is nothing dynamic to fit.** With team strength cancelled, the
implied true between-team variance of HFA is **negative on both windows** —
tune −1.381, holdout −0.698. The teams differ by *less* than chance alone would
make them differ. The single most legible number: on the tuning window the
decomposition ranks **NYJ top at +5.34 points and NYG bottom at −7.02**, and
they play in the same building.

Priced in points on the holdout, every dynamic candidate is worse, in
proportion to how much of it is applied:

```
SHIPPED: constant hfa + scale    MAE 10.3339 (+0.0000)  RMSE 13.2453 (+0.0000)
no HFA at all (hfa = 0)          MAE 10.4317 (+0.0979)  RMSE 13.4136 (+0.1683)
per-team HFA, shrink 0.25        MAE 10.3919 (+0.0580)  RMSE 13.3081 (+0.0628)
per-team HFA, shrink 0.50        MAE 10.5394 (+0.2055)  RMSE 13.4646 (+0.2193)
per-team HFA, shrink 1.00        MAE 11.0199 (+0.6860)  RMSE 14.0446 (+0.7993)
neutral site -> hfa 0            MAE 10.3403 (+0.0064)  RMSE 13.2447 (-0.0006)
MARKET (closing spread)          MAE  9.7658 (-0.5681)  RMSE 12.6160 (-0.6293)
```

**So the phase shipped the instrument and the constant.** `backtest.mae/rmse`
give the harness an eye for points; `analysis/nfl/margin.py` is the fitted
`margin = hfa + points_per_rating * edge`; `margin.hfa_components` is the
measurement that says no. Reproduce all of it with
`python scripts/nfl_margin_fit.py` — report-only, writes nothing.

**A constant HFA is worth +0.17 RMSE against having none.** That is the whole
of what this subject supports. Only the neutral-site term is *correct* rather
than merely harmless, and at 0.0006 RMSE on 23 games it cannot be told from
nothing. Both are measured and recorded rather than asserted — this is the P2b
draft-capital result and the P2c CPOE result a third time.

**MASTER_NOTES' league HFA of ~2.3 is deliberately NOT used as the constant.**
It was measured over 2002–2019 **and** 2021–2025, and 2021–2025 is the holdout.
Importing it would be a leak that reads like prudence. What ships is fitted on
the tuning window alone, and `fit_scale` raises rather than accept a holdout row.

**P3 keeps the distribution** — the margin PMF with its spikes at |3| and |7|,
σ ≈ 14.2, totals, deriving every market. It inherits a fitted and tested
conditional mean instead of building one, and a points metric so its own work
is measurable from its first task.

### 2026-08-21 — P2c: the QB layer, and why most of its value is not backtestable

`team_rating = non_qb_rating + qb_value` (spec §4.2) ships as a **difference**, never a
level: `value(projected starter) − value(the QB mix that built the rating)`, both sides
strictly earlier. An unchanged starter cancels to exactly 0.0, so the layer cannot
double-count passing the team rating already contains.

**The layer splits in two, and only one half is backtestable:**

| | tier | status |
|---|---|---|
| how good is this quarterback | **A** — every dropback is game-dated | shipped, point-in-time |
| who will start this game | **A** gives only "last game's starter", right **89.2%** | shipped |
| | **B** — depth charts, injuries — the real answer | captured since 2026-08-20, owed to P6 |

Held out on 2021-2025, n=1,279:

    projection = last game's lead passer      +0.0013   <- what ships
    projection = the QB who actually started  +0.0078   <- ORACLE, a leak

**Five sixths of the value is locked behind knowing who starts** — (0.0078 − 0.0013)/0.0078 = 0.83. That is not a failure
of the model; it is the measurement that tells us what the Tier B capture is worth and
why P6 matters. The seam has to exist before that can be plugged in.

The aggregate +0.0013 is the wrong way to read the layer. By how large the adjustment is:
games where a quarterback changed (n=257) improve **+0.0078**; steady-starter games
(n=1,022) move **+0.0001**. Inert where it should be inert, biting where designed — and
only 32.5% of team-weeks get a non-zero adjustment at all.

**Two spec inputs measured and not shipped.** CPOE: the 192-point grid included weights
0.25 and 0.5 and chose **0.0** — it shares 67% of its variance with qb_epa and is null on
31.5% of dropbacks. A draft-capital rookie prior: would serve the **1.2%** of
lead-passer team-weeks with zero prior dropbacks, which shrinkage already sends to the
league mean, at the cost of registering `load_draft_picks` and the leak surface P2b
already declined.

### 2026-08-21 — P2b: the rating is a FILTER, and prior seasons decay rather than pool

Layer 1a is no longer a batch fixed-point solve over whatever plays the caller passed
in. It is a weekly state-space filter: four latent strengths per team on a random walk,
observed through that week's plays, opponent-adjusted against the opponent's *current*
filtered state rather than by a separate solve over all history.

Walk-forward, parameters fitted on 2016-2020 and scored **once** on the held-out
2021-2025 (n=1,279):

| rating | overall | wk 2-4 | wk 5-9 | wk 10-18 |
|---|---|---|---|---|
| batch, full 1999-2025 history | 0.1643 | 0.0996 | 0.1541 | 0.1935 |
| batch, 2021-2025 window (what P2a reported) | 0.2596 | 0.1845 | 0.2111 | 0.3212 |
| batch, best possible window (+1 prior season) | 0.3047 | — | — | — |
| **state-space** | **0.3642** | **0.3125** | **0.2970** | **0.4145** |
| closing spread | 0.4647 | 0.4003 | 0.4276 | 0.5040 |

Better in every phase, and most in weeks 2-4 where the sample is thinnest — which is
what shrinkage is for. Against P2a's own reported baseline that closes 51% of the gap to
the market; against the best possible batch tuning, 37%.

**Three properties fall out of the model rather than being bolted on.** Shrinkage: the
Kalman gain is `P/(P + r/n)`, so two plays cannot move a rating like two hundred. Byes: a
week with no game is a predict step with no update — the mean holds, the variance widens.
Uncertainty: the variance travels with the mean, which P4 needs for sizing.

**Prior seasons enter ONLY through the season-boundary carryover, never as raw plays.**
That is the deliberate answer to "multi-season history is included whole and unweighted".
The weight on season S-k is `carryover**k` (0.70 / 0.49 / 0.34), which is spec §4.1's
"regressed prior-2-season adjusted EPA" in recursive form with no cutoff to choose. The
practical consequence: the held-out score is **identical whether the filter is started in
1999, 2015 or 2020**. The batch solve had no such property, and that mattered — see
Measured facts.

**The preseason prior is the carryover ALONE.** Three other inputs from spec §4.1 were
built and measured, and none earned a place:

- **Draft capital hurts, monotonically**, at every weight tried (holdout week 1: 0.3203
  / 0.2968 / 0.2394 / 0.1083 at weights 0 / 0.02 / 0.05 / 0.10). The reason is
  structural, not a bad value curve: bad teams pick early, so draft capital largely
  restates "you were bad last year" — which the carryover already encodes and already
  corrects for by regressing toward the mean. `load_draft_picks` is therefore
  deliberately **NOT registered**; registering it would add a Tier-A-labelled table
  carrying four zero-filled career-outcome columns the null-rate leak test cannot catch,
  to buy a feature that makes the model worse.
- **Coach continuity is neutral** (holdout week 1: 0.3203 unpenalised, 0.3090 / 0.2953 /
  0.2727 at penalties 0.15 / 0.30 / 0.50). Genuinely Tier A and genuinely knowable before
  kickoff, which is why it was worth testing. It carries nothing this layer lacks.
- **Roster continuity is unavailable**, on two independent grounds: `rosters_weekly` is
  Tier B, and its weeks start at 1, so a point-in-time read returns nothing for the
  season being opened. Deferred to the live path.

**Without a prior there is no week-1 price at all.** At carryover 0 every team opens
identical, every week-1 edge is exactly 0.000, and the correlation is undefined — not a
weak signal, no signal.

**`asof.py` and `ratings.opponent_adjusted` are kept, not deleted.** They are the
baseline the harness measures against, which is a real production caller and stops them
rotting into the dead code P2a found twice.

### 2026-08-21 — the irreplaceable half of the store is backed up; the rest deliberately is not

Measured: `tmutil destinationinfo` reported **no Time Machine destination**, so the one
thing in this project that cannot be re-fetched at any price sat on a single disk with
zero backup.

The store has two halves and they are not equally precious:

| | Size | Recoverable |
|---|---|---|
| `data/nfl/raw/` | 5.3 MB | **No.** Our own point-in-time snapshots. nflverse serves current state only, The Odds API the current board only. A lost day is lost. |
| `data/nfl/backfill/` | 23 MB | **Yes** — historical final-state, re-creatable with `scripts/nfl_backfill.py`. |

So `com.amilli.nfl-backup` (08:30 local, after the day's captures) mirrors **raw only**
to iCloud Drive. Backing up what can be rebuilt buys nothing.

It **verifies** rather than assuming: file count and byte total on both sides, non-zero
exit on mismatch. An unverified backup is a belief, and this repo's recurring failure is
exactly that shape — a job dying with no output, a plist drifting unnoticed, a report
saying "ok" while capturing the wrong data.

**Committing the store to git was considered and rejected.** Git handles append-only
binary parquet badly: the repo would grow monotonically and never prune. `data/nfl/` stays
gitignored, as P1a decided.

### 2026-08-21 — the first CI run found a bug deferred since August

requirements.txt was **not installable from scratch**. It declared `httpx>=0.27.0`
(driven by supabase, which needs `>=0.26,<0.29`) while pinning
`python-telegram-bot==20.7`, which needs `httpx~=0.25.2`. A clean
`pip install -r requirements.txt` failed with ResolutionImpossible. The local venv
only worked because it predated the conflict and was built incrementally.

The August MLB backlog audit listed this exact item as *"python-telegram-bot / httpx
conflict — Open. Defer — separate maintenance pass."* It stayed deferred until a gate
existed to force the issue.

**The fix was deleting it.** Nothing imports `telegram` anywhere.
`notifications/sender.py` posts to the Bot HTTP API directly via `requests`, and its
own docstring explains why: PTB 20.7 passes `proxies=` to httpx, which httpx>=0.28
removed, and that killed the first unattended launchd run on 2026-07-17 with no
message delivered. The docstring still claimed PTB was needed for "interactive polling
features (chat agent / bet logger)" — those retired with Trigger.dev, and
chat_agent.py's only mention is a trace-name string literal.

So the dependency was simultaneously dead weight and the thing blocking a clean
install. Removed; docstring corrected.

### 2026-08-21 — CI exists, and the PR gate is deterministic

Two agents have worked this repo in parallel with no automated gate — a risk the August
MLB planning notes flagged and nothing acted on. Every phase was verified by hand, which
worked, but "worked so far" is not a gate.

`.github/workflows/tests.yml` runs on every PR: the suite, the **entrypoint import
check**, and plist validity. The entrypoint check is the one that matters — five launchd
jobs invoke scripts by absolute path, and a bad import takes production down silently.
This repo has already lost five days to exactly that.

**Network tests are split out.** Two tests hit live upstreams to catch SCHEMA DRIFT. They
are marked `@pytest.mark.network`, excluded from the PR gate so a CDN hiccup cannot fail
an unrelated change, and run on a daily schedule instead — upstream changing is not a
contributor's fault and should not block their merge, but it still needs to be loud.


### 2026-08-20 — the market prior is Tier B, and it is captured as a fixed line item

**The Odds API has no NFL season win-totals market.** Every candidate market key
returned 422 (verified, 0 credits). It exposes exactly three NFL keys, and the only
futures one is `americanfootball_nfl_super_bowl_winner` — outrights, 32 teams, **1
credit** per call rather than the 2 a game-odds call costs.

**A market prior is Tier B by our own rule.** There is no historical archive of
preseason boards to buy at any price, so it is current state with no version history.
Two consequences that pull opposite ways:

- It **cannot be backtested.** P2b's backtestable preseason prior must come from Tier A
  alone — prior-2-season adjusted EPA, roster continuity, draft capital.
- It is **unrecoverable if not captured.** The 2026 board is live now and gone at Week
  1. Same argument that forced P1a.

**Budget: a fixed line item, deliberately outside apportionment.** `apportion_calls()`
exists to divide a scarce VARIABLE pool across game slates, where the right share
depends on how many games each sport has. One futures call a day is a different kind of
cost, so it is capped by `ODDS_FUTURES_DAILY_CALLS` and enforced inside `OddsClient` —
never drawing on the picks/close reserve that protects MLB's CLV capture. Verified:
`phase_allowance()` still returns 0 for an unrecognised phase, and MLB's picks and close
allowances are unchanged.

**It does NOT consult ENABLED_SPORTS.** That set gates pick-MAKING, and NFL futures must
be capturable before an NFL model exists. Adding "nfl" there would switch on NFL picks
with no model behind them.

Cadence: daily through the preseason, weekly once the season opens.


### 2026-08-20 — the MLB cadence item was a RETIMING, not a trim

P0a deferred this as "reducing MLB's cadence (the digest-noon re-fetch)",
pending a measured per-call cost. With the measurement in hand, both halves of
the premise turned out to be false, and the change went the other way.

**Cost.** One `get_odds()` call is 2 credits, and the second MLB bot has moved
off this key. Today's log: `spent 1/18 today | 494 credits left` — two calls
against an allowance of eighteen. The second pass is ~12% of the monthly
budget, not a scarcity problem. `orchestrate_daily_picks` is deterministic
unless `ORCHESTRATOR_LLM=1`, so its marginal LLM cost is the Haiku veto sweep
and the explainer only.

**Redundancy.** Across 12 logged `digest-noon` runs reaching the save step, 6
produced net-new picks — 9 in total. `save_picks` already dedupes on
(sport, event, selection, game_date), so those are additions, not
double-counts.

**Mechanism.** `mlb_alpha` abstains on missing starter data, `blend` reads
`None` as `w=0`, and a pure market anchor cannot diverge from the books. No
confirmed starter means no pick, not a weak pick. MLB confirms probables
through the morning — so the second pass finds picks *because* it runs later.
The 09:00 run was still abstaining on four games for missing starter data.

**Decision.** Retime 09:00 → 11:00 local (14:00 ET) rather than delete. Keep
the `digest-noon` Label: a launchd Label is the job's identity, and a
half-applied rename leaves two jobs running, each spending credits. Accept
losing the 13:05 ET day-game cohort, which `_game_is_valid` drops as already
underway — those games have the least starter-confirmation time.

**Also added:** `tests/test_launchd_plists.py`, the first tests to read
`scripts/launchd/` at all. Guards the TCC log-path outage, dead entrypoints,
Label/filename mismatch, and hour collisions between the two `run_daily.py`
passes.

**Not installed.** The plist is committed only. Loading it is the user's:

```bash
launchctl bootout gui/$(id -u)/com.amilli.digest-noon
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amilli.digest-noon.plist
```


### 2026-08-20 — P1b: the feature store, and why a denylist was not enough

`as_of(game_id, ts)` is the only supported way to obtain a feature vector.
Raw unfiltered reads live in a private `_raw` module; an AST scan over the repo
is the enforcement, because a leading underscore is a convention nothing checks.

**Two leaks, not one.** TIME (a row observed after the bet) is closed by
`snapshot_ts <= ts`. COLUMN (a value nobody could know pre-game) is the one that
looks safe — `schedules` is legitimately Tier A and carries the final score, the
closing line, the QB who actually played, and the realised temperature.

**The column boundary is an ALLOWLIST, derived by measurement.** The first
version was a hand-written denylist of 5 columns. It missed 11 real leaks,
including `home_qb_name` and `temp`, and a vector for a game priced ten days out
carried `home_qb_name = 'Mitch Trubisky'`. The empirical test is that a column
100% null across the 272 scheduled-but-unplayed games is populated only after
the game. A denylist admits whatever upstream adds next; only an allowlist fails
closed.

**`tier_b_available` is a fact about the DATA, not the calendar.** Being in the
capture era does not mean a capture exists — the job can go live mid-season or
die. Tier B keys are OMITTED, never zeroed, and the returned dict raises on
`.get("home_injuries_out", 0)` rather than fabricating. Omission is only a
guarantee if reading past it is loud.

**The boundary covers attribute access, not just imports.** `features/__init__.py`
does `from . import _raw`, publishing it as a package attribute — so
`features._raw.load_schedules()` is a fully unfiltered read that no import
statement announces, and it is the EASIER wrong path. The scan flags it for
production code; `tests/` is exempt because a test patching `_raw` substitutes a
stub rather than reading raw data.

**A post-kickoff `ts` is refused unless asked for.** Such a vector is still
honestly as-of `ts`, so it is not a leak — but it is a vector nobody could have
acted on, and it is almost always a harness bug (the close time, an off-by-one
week). `allow_post_kickoff=True` is what CLV grading uses. Kickoff is built from
`gameday` plus `gametime` read as US Eastern, falling back to end-of-gameday for
the 259 rows with no slot assigned.

**`as_of` serves Tier A for every season.** An earlier draft called
`assert_backtestable()` and so refused every pre-2026 game outright — which
would have made the P2-P4 backtest impossible, since the store is the only way
to get features. The rule is "no Tier B in a pre-capture-era fold", not "no
historical games".


### 2026-08-20 — phase staffing: quality review always, spec review only on doubt

Measured across three phases, not assumed:

| Phase | Staffing | Subagent tokens | Real bugs found |
|---|---|---|---|
| P1a | implementer + spec + quality, per task | ~945k over 3 tasks (hit a spend ceiling) | 1 |
| P1a-2 | implementer + scripted diff + quality | ~311k, whole phase | 1 |
| P1a-3 | inline edit + quality | ~165k, whole phase | 1 |

**Every real defect in all three was found by the quality reviewer, and every one
by PROBING rather than reading** — a null partition value that silently dropped a
row; a loader default capturing the fantasy draft board instead of the weekly
consensus; an `as_of` comparing a UTC date against a local one.

**No spec reviewer ever found anything `plan_task_diff.py` and `git` could not.**
Two spent ~120k tokens each reproducing `diff(1)` to report "byte-for-byte
identical."

So: the diff script and a handful of shell checks establish spec compliance for
free; `phase-spec-reviewer` is dispatched only when the diff shows a divergence
whose authorization is genuinely unclear. `phase-quality-reviewer` runs every
task on opus and is never skipped — it is the only staffing that has ever caught
anything, and what it catches is the silent kind of failure.


### 2026-08-19 — P1a-3: the snapshot store is now safe to run unattended

All five items deferred from P1a are closed. They were deferred deliberately to keep
P1a to its plan; they came due when the launchd job started running unattended over
seven tables daily, which is the context where a killed write actually happens.

- **Writes are atomic.** `write_parquet` wrote straight to its destination, so a crash
  left a *truncated* `.parquet` — which matches the read glob, so polars raised
  `ComputeError` on every later read of that table until a human deleted it. Writes now
  go to a temp name and `os.replace` into place. Verified by `kill -9` on a real
  seven-table capture: **zero tables broken, zero debris.**
- **`latest_snapshot_date()` is honest.** It read directory names, and `mkdir` runs
  *before* `write_parquet`, so a failed write reported the table as fresh — the one
  failure the staleness report exists to catch was the one it misreported.
- **The empty read is typed**, so a caller that filters gets an empty result rather
  than `ColumnNotFoundError`. P1b's `as_of(game_id, ts)` filters.
- **`as_of` prunes partitions** via the `snapshot_date` hive key.
- **`rosters_weekly`** was pinned by P1a-2's literal Tier B test.

**A write failure no longer costs the day.** `capture.run_capture()` isolated *loader*
failures but not *write* failures, so one full disk aborted the run and every table
after it lost the day entirely — while `format_report()`, which exists to report
exactly that, never ran. Writes are now isolated per table, and the report distinguishes
`FAILED` from an out-of-season `EMPTY`. Calling a disk-full "Normal out of season" is
how a broken job goes unnoticed for a week.

**`snapshot_ts` must be timezone-aware.** The read path now declares it as UTC, so a
naive stamp is refused at write rather than silently reinterpreted.


### 2026-08-19 — P1a-2: tier by GAME ANCHOR, not by the presence of a `season` column

nflverse exposes 25 loaders; P1a registered 8. Ten more are now registered so the
props-relevant surface starts accruing before Week 1.

**The rule, corrected.** An earlier note the same week treated a missing `season`
column as the signature of current-state-only data. That is wrong. The discriminator
is whether a row is anchored to a specific **game or play** (`game_id`,
`nflverse_game_id`, `play_id`, or `season`+`week`) — anchored means reconstructable
point-in-time, therefore Tier A. `participation` proves it: no `season` column, but
`nflverse_game_id` and `play_id` are zero-null across 45,184 rows, so it is per-play
data from completed games. Tiering it B on the missing column would have needlessly
barred it from every backtest.

Tier A gained `participation`, `ff_opportunity`, `ftn_charting`, `nextgen_stats`,
`pfr_advstats`, `team_stats`, `officials` — registered and tiered but NOT captured
daily, since `run_capture()` defaults to Tier B and these stay reconstructable
forever. Tier B gained `ff_rankings`, `players`, `contracts`, taking the daily job
from four tables to seven.

**Tier B membership is now pinned by literal**, not derived from `TIER_MAP`. A table
quietly moved to Tier A is doubly silent — admissible in a pre-2026 fold, AND dropped
from the default capture set. The pre-existing capture test derives its expectation
from the same dict and is structurally incapable of noticing; `rosters_weekly` could
be flipped with the whole suite staying green. It cannot now.

**`contracts` is captured without `season_history`/`contract_history`.** Those two
nested columns were 91% of the table and 83% of the entire daily job. They are
upstream's *own* history, and re-snapshotting a full history every day is precisely
what Tier B capture exists to replace — our snapshot series already carries the change
record. Current deal state (value, apy, years, is_active, guaranteed) is retained.


### 2026-08-18 — P1a: we write NFL history down ourselves, because nobody else does

**The finding that forced this.** nflverse serves the **current state** of its tables,
not a version history. Measured: in `load_injuries([2024])`, **6,211 of 6,213
player-weeks carry exactly one row**, holding the *final* designation; only 2 have
more than one distinct `date_modified`. So the Wednesday-DNP → Friday-Questionable
sequence — which *is* the signal, since a veteran rest-day DNP is noise while a
rookie's new DNP is not — **is not in the archive at all.**

A backtest reading those tables for a 2019 game therefore sees Friday's injury
report on a Tuesday-priced bet. That is not a leak to patch; the point-in-time data
does not exist upstream. Hence the Tier A / Tier B split in `pipeline/nfl/tiers.py`:
Tier B is barred from pre-2026 folds and earns weight only from forward CLV
attribution. `tier_of()` raises on an unregistered table rather than defaulting to
backtestable, so a forgotten registration fails loudly.

**Consequence:** every day not captured is history that can never be recovered.
That is why capture shipped before any model code.

**Loaders never pass a season.** `nflreadpy.get_current_season()` flips to the new
year only on the Thursday after Labor Day — **2026-09-10** — but the Week 1 opener
is **2026-09-09**. In that window `load_injuries([2026])` raises *"Season must be
between 2009 and 2025"* while the data is live. The no-arg form dodges the
validation entirely. So: ask for current, record what arrived.

**No DuckDB.** The spec named it as a query layer; polars already does the whole
job, and it is not installed. Verified that a hive layout round-trips through
`scan_parquet(hive_partitioning=True)` with partition columns recovered and as-of
filtering intact. A second query engine would earn nothing. **Do not add it.**

**`partition_by` is not used, despite what the plan said.** It reuses one generated
filename per call, so a second same-day capture silently clobbered the first. Writes
build the hive layout manually and the filename carries a wall-clock suffix. Sundays
are the case that matters: inactives land ~90 minutes before kickoff and the
morning snapshot must survive.

**The launchd job is committed but NOT installed.** `scripts/launchd/com.amilli.nfl-capture.plist`,
08:00 daily. Installing is a production change, left deliberately to a human.
### 2026-08-18 — P0b-2 (the `src/` restructure) is CLOSED, won't-do

Spec §3.1 proposed moving everything under `src/`. It has been "deferred and
possibly skipped" since P0b-1 landed, which made it a phantom dependency — every
phase adds files that would supposedly have to move later, so the notional cost
grew while nobody intended to pay it. Closing it.

**Why not:** MLB is live and runs from `run_daily.py` via **five launchd plists that
invoke it by absolute path**. Restructuring means touching all five plus every
entrypoint — precisely the failure mode that already cost five silent days
(see Gotchas: the TCC log-path outage). It buys zero model accuracy, and the
existing `pipeline/` / `analysis/` / `tracker/` convention is working: P1a added
`pipeline/nfl/` under it cleanly, with no friction.

**What replaces it:** nothing. New sports follow the existing top-level package
convention. If a restructure is ever genuinely wanted, it should be its own
project with its own production-verification plan, not a side effect of a
modelling phase.

### 2026-08-18 — phase execution runs on pinned subagents, not ad-hoc dispatch

P1a was implemented with `superpowers:subagent-driven-development` and hit a spend
ceiling mid-phase: ~945k subagent tokens across three tasks. The diagnosis was not
"too many agents" — it was that **every spec reviewer independently rewrote the
plan's code blocks to scratch files and ran `diff` by hand**, ~120k tokens each, to
conclude "byte-for-byte identical."

So the mechanical half is now a script and the agents keep their full three-stage
rigor:

- `scripts/plan_task_diff.py` — extracts each file the plan specifies verbatim and
  diffs it against the tree. Deterministic, free, and it cannot miscount whitespace.
  Validated against the P1a plan: it reproduces the Task 1 reviewer's verdict and
  correctly surfaces Task 2's sanctioned deviation while confirming its test file
  was untouched.
- `.claude/agents/phase-implementer.md` (sonnet), `phase-spec-reviewer.md` (sonnet,
  consumes the diff), `phase-quality-reviewer.md` (opus, adversarial probing).
- `.claude/skills/execute-phase-plan/SKILL.md` — the loop, plus this repo's traps:
  the main-checkout venv, MLB isolation, and the test-count contract.

**The quality reviewer keeps opus deliberately.** It is the agent that found P1a's
null-`season` row-loss bug, and it found it by *constructing an adversarial input*,
not by reading — three careful readings had missed it.


### 2026-08-17 — Supabase stays DORMANT; revisit at P5
**It does not help the model.** Pricing is deterministic math over odds and stats; where
results are stored has zero effect on prediction quality.

Measured state when the question was asked:
- `data/bets.db` (SQLite) is the real source of truth — 41 picks/bets, newest 2026-08-13
- Supabase is **unreachable**: `tracker/supabase_db.py` raises `KeyError: 'SUPABASE_URL'`
- Nothing writes it (`--cloud` unscheduled since Trigger.dev), but `web/server.py:45` and
  `monitor/line_monitor.py:26` still **read** it — so the web dashboard queries a database
  that is neither written nor reachable. Broken, and silently.

**The one real argument for it, deferred to P5:** `data/bets.db` is a single gitignored
file on one Mac, and TCC already took this system down for five days once. Losing that disk
loses the entire CLV record every promotion decision depends on. The Google Sheets sync is
off-machine and carries picks + results, so the exposure is partial rather than total.
Revisit when real money is live and "off-machine durability + a phone-readable dashboard"
is an actual requirement rather than speculative infrastructure.

### 2026-08-17 — NBA deferred, chat_agent retained
- **NBA:** fetcher only (its alpha went in P0a). October season. Revisit then.
- **`agents/chat_agent.py`:** zero importers, zero tests — kept deliberately. It is the
  local half of the interactive Telegram bot, wanted later for texting back bets to place.
  Do not delete it as dead code; it is parked, not abandoned.

### 2026-08-17 — 28 unscoreable bets deleted from the ledger
26 F1 (all `void`) and 2 pending soccer. Both sets were **$0 realized P&L**, so the
bottom line is unchanged: 13 bets, $38.28, still 9W-4L. The 3 *graded* soccer bets were
KEPT — real settled money, not in scope.

Backup before the edit: `data/bets.db.backup-20260817-232826`. `PRAGMA integrity_check` ok
afterwards; 0 orphaned picks; 1 stale odds_snapshot removed with them.

**What the F1 rows showed, worth remembering:** the same Hungarian GP was re-picked on six
consecutive days, model probabilities were all round numbers (68.0%, 72.0%, 58.0% …), and
EVs ran +29.8% to +33.7%. Real edges are 2-5%. Those numbers were invented by the LLM that
also "confirmed" them — the circularity the deterministic anchor→alpha→blend→gate rebuild
exists to prevent. Deleting the rows costs nothing because the lesson lives in
`config.ENABLED_SPORTS` and here.

Standing caution: **13 graded bets at 34.9% ROI is noise, not evidence.** Per spec §0.1,
ROI cannot validate anything on this sample. CLV is the metric.


### 2026-08-17 — F1, soccer, tennis, and UFC are RETIRED, not parked
P0b-1. Their fetchers, the Optic Odds client, the payload builders, the LLM sport-agent
pick path, and the Kaggle loader are all deleted. 27 files, −1,812 lines. Suite 842 → 825;
every removed test went with its subject.

**The bar for a sport entering `ENABLED_SPORTS`** — now written into `config.py` beside the
set — is BOTH feedback legs: `auto_grade.py` must grade it, and the pipeline must emit odds
snapshots. F1 is the cautionary case; it shipped 26 bets nobody could ever score.

Retained deliberately: `agents/prompts.ORCHESTRATOR_SYSTEM` (live orchestrator imports it),
NBA's fetcher, and Supabase. See Open decisions.

### 2026-08-17 — the per-sport odds-band override survives, decoupled from prod config
Five tests asserted `odds_band_for` against `SPORT_ODDS_OVERRIDES["f1"]`. Retiring F1 broke
them. They were **rewritten to monkeypatch a fixture, not deleted**, because:

- Coupling tests to *production config* is the real defect — a config edit should never
  break unrelated tests.
- The mechanism is not dead. NFL props price outside the default `(-200, 300)` band
  (anytime TD lands near +400), so it gets used again shortly.

Found in passing: `test_f1_rejects_plus_1001` was **vacuous** — +1001 also exceeds the
default +300, so it passed without ever exercising the override it named.

### 2026-08-17 — P0a merged and DEPLOYED to the production checkout
PR #8 squashed to `344d350`. The production checkout (`.../Claude Sports Betting Bot`,
which launchd invokes by absolute path) was **pulled to that commit** — merging alone
would not have made the guard live, since the jobs run from the checkout, not from the
worktree. 842 tests green there; all entrypoints import; no budget-state pollution.
All five launchd jobs loaded, including the restored `digest-noon`.

### 2026-08-15 — NFL bot: architecture and terms
Spec: [docs/superpowers/specs/2026-08-15-nfl-bot-design.md](docs/superpowers/specs/2026-08-15-nfl-bot-design.md)

- **One repo, full restructure up front** into `src/{common,ingest,mlb,nfl,tracker,notify,monitor,agents}`.
  Chosen over lazy extraction. MLB is live, so: branch-only work, 785 tests green per
  commit, root entrypoint shims retained until launchd plists are updated and verified.
- **Separate bankrolls per sport.** NFL starts at $500. Accepted cost: under-sizes vs
  single-capital Kelly, and combined exposure can exceed either stop-loss alone. Chosen
  for per-sport P&L attribution.
- **NFL staking:** 1 unit = **3%** ($15), sub-floor drop at 1%, daily exposure cap
  **15%** ($75 ≈ 5 units), stop-loss **20%** (halts at $400). Quarter-Kelly capped at one
  unit — not flat staking.
- **NFL goes live with real money at P5**, not paper-first. Chosen to obtain real
  execution data (fills, limits, account behavior). CLV governs whether the unit rises
  above 3%, not whether betting starts.
- **nflverse is the free price spine; The Odds API is the execution layer only** (multi-book
  shopping + closing capture for CLV). Backtest and model fitting cost zero credits.
- **Week 1 2026 deadline released.** Gates are evidence-based, never calendar-based.
- **All four markets retained** (ML, totals, spreads, props). Props are modelled free on
  nflverse usage data; prop *betting* is gated behind a paid odds feed.
- **`w` (blend weight) will be fitted for NFL, not inherited from MLB.** MLB closed `w` as
  a judgement call only because its backtest had no historical market anchor. NFL's
  `load_schedules()` supplies one back to 1999, so the constraint does not apply. Test at P4.

### 2026-08-15 — MLB: blend weight `w` stays a judgement call
`BLEND_WEIGHTS["mlb"] = 0.25`. The walk-forward harness reconstructs history from statsapi
and has no market anchor for 2023–25, so it is structurally incapable of producing
evidence about `w`. Live product `w × a = 0.25 × 0.5097 = 0.127` sits inside the band the
data cannot distinguish. Do not hand-tune; do not open a task to fit it.

### 2026-08-15 — Trigger.dev retired
Eleven cloud tasks ran in parallel with the local launchd jobs against the same quotas and
the same Telegram chat. Production is now **local only**, five launchd jobs. See CLAUDE.md.

---

## Deferred / Owed

### The |7| spike, which drifted down and cannot yet be called a break
**Owed by:** P5 (live CLV grading) · **Measured:** 2026-08-24

P3's gate asks the averaged PMF to reproduce the key numbers of the games it is
scored on. |3| does, at −0.59 points. |7| misses by **+1.41** — but the model's
9.23% falls **inside** the 95% interval of the realised 7.82% ([6.41%, 9.43%],
binomial p = 0.082), so at n=1,279 this is a direction, not a demonstrated
break. Every pre-holdout window does sit near 9.4% (2002–2020: 9.46%,
2016–2020: 9.38%) against 2021–2025's 7.82%, but 2014 (5.83%) and 2017 (6.64%)
sit inside the training window below the holdout mean, so it is not a clean
boundary effect either.

The fix is a shape that updates forward — recency weighting on the tilt, or
re-fitting κ as graded results accumulate. Both need the live ledger, which is
P5. **Do not close this by shortening the lookback**: 2016–2020 alone is still
9.38%, so the shortest available window does not help.


### The Tier B starter projection — five sixths of the QB layer's value
**Owed by:** P6 (news triage, inactives handler) · **Spec:** §4.2, §6.4.1

Measured 2026-08-21: projecting "last game's starter" is worth **+0.0013** held out,
while knowing who actually starts is worth **+0.0078** — an oracle that is a leak in a
backtest and simply the truth on a Wednesday. `analysis/nfl/qb.py` takes the projection
as its own step precisely so a Tier B source can replace it without touching the value
model. Depth charts and injuries have been captured daily since 2026-08-20; they become
backtestable from the 2026 season and earn weight from forward CLV attribution before
that.

### ✅ RESOLVED 2026-08-21 — the P2b fit.py review is done
**Was owed by:** P2c. Completed on a re-run with its own worktree and the
already-fixed findings ruled out, so its budget went to new ground. Verdict:
**no holdout leak, and no live correctness defect in fit.py** — verified by
measurement, not reading (tuning scores are bit-identical with and without the
holdout window's observations present, max |Δ| = 0.000e+00 across 24
candidates). What it found was that the EVIDENCE was thin: see Measured facts.

### ✅ RESOLVED 2026-08-22 — rating edge → points, the scale and the HFA
**Was owed by:** P3. Delivered early by P2d, because the subject P2d was named for
was invisible without it. `analysis/nfl/margin.py` ships
`margin = 1.8736 + 49.4637 * edge`, fitted on the tuning window alone, and
`backtest.mae/rmse` score it in points. A rating edge of +0.15 is now +7.4 points.

**✅ RESOLVED 2026-08-24 — the distribution shipped.** What this entry owed to
P3 is merged in PR #33 (`4015fd5`): the margin PMF with its spikes at |3| and
|7| (`analysis/nfl/distribution.py`), the fitted σ and κ profiles
(`analysis/nfl/shape_fit.py`), and moneyline / spread / alt lines / teasers
derived from the one distribution (`analysis/nfl/markets.py`). **Totals are not
part of it** — they were split out to P3b on 2026-08-24, because P2 built no
total MEAN and a total distribution centred on `total_line` prices zero edge by
construction.

**What is still not built is PRICING.** A PMF is not a bet. There is no
threshold, no Kelly, no ledger and no scheduled job — those are P4, and the
model loses to the market on every distributional metric measured so far, so
nothing here is a licence to stake it.

### Roster continuity — unavailable to a backtest, deferred to the live path
**Owed by:** P6 (news/inactives) · **Spec:** §4.1

Measured 2026-08-21: `rosters_weekly` is Tier B **and** its weeks start at 1, so a
strictly point-in-time read returns nothing for the season a preseason prior is opening.
Both grounds are independent, so no amount of care in our own snapshot bookkeeping fixes
it before our own capture era matures. Rolls up under the existing Tier B entry below:
it earns weight from forward CLV attribution, never from a backtest.

### Stale `docs/project/` — six files still describe Trigger.dev as production

`tasks.md` (8 mentions), `next_steps.md` (3), plus `context.md`, `audit.md`,
`decisions.md`, `agent_handoff.md`. Trigger.dev was retired 2026-08-15 and the tree
deleted; these docs were never updated and **actively misled a past session** into
believing there were two live pipelines.

Harvested 2026-08-21 from two uncommitted draft plans in the
`mlb-model-architecture-planning-157bd8` worktree, which was then removed. Those drafts
were superseded — `trigger/` deletion and the totals decision are done, and the
afternoon-pick-window question was answered by the considered retiming in #21. The
backlog audit inside them was the only part still live: it named CI (now built), dead
code `build_mlb_payload()` (already removed), and these docs (still owed).

Not urgent, but cheap: a single pass deleting or correcting the Trigger.dev claims.


> Every entry names the phase that owes it. Nothing here is cancelled.

### Tier B features — excluded from backtest, NOT from the model
**Owed by:** P1 (capture), P2 (QB), P4 (pricing), P6 (news/inactives), P7 (usage)
**Spec:** §6.4.1

Injuries, snap counts, depth charts, practice reports, and inactives cannot enter a
pre-2026 backtest fold — we hold no historical snapshots, and nflverse serves
already-corrected tables, so a backtest using them is measuring the future. But these are
among the highest-signal inputs in NFL betting (a starter→backup QB swap is worth 3–7
points of spread). They are **deferred to the live path, not dropped.**

- **P1 must begin snapshotting Tier B sources immediately**, versioned by `snapshot_ts`.
  Every uncaptured week is backtest history permanently lost. This starts before the model
  needs it.
- Tier B features earn weight from accumulated **forward CLV attribution**, tracked per
  feature in `common/registry.py`. Never from a backtest.
- By roughly the 2027 season we hold our own point-in-time archive and Tier B becomes
  properly backtestable.

### Gameday inactives — the one Tier B item nflverse does not carry
**Owed by:** P6 (news triage, inactives handler) · **Measured:** 2026-09-11

Official inactives drop ~90 minutes before kickoff and are absent from nflverse
entirely. `injuries.report_status` already gives us the Friday designation, so
what the inactive list adds is **resolution of the Questionable cases only** —
for a player listed Out on Friday it adds nothing.

Not built now, deliberately. Nothing prices NFL, so there is no forward CLV
attribution to weight the feature with, and a scraper against a site we do not
control fails silently — which is the failure mode this repo has recorded three
times. **The cost of waiting is real and should be stated**: every uncaptured
week is point-in-time history that cannot be reconstructed, the same argument
P1a used to start Tier B capture before the model needed it. Revisit when P4
gives it something to earn weight against.

### Scheduling the DST switch and the drift check
**Owed by:** whoever is on the machine on **2026-11-01** · **Measured:** 2026-09-11

Two manual steps nothing enforces, both recorded under Measured facts the same
day: the ET-targeted plists need their `Hour` edited at the November DST switch,
and `scripts/check_launchd_drift.py` is manual-only. The cheap fix for the
second is a plist; the first needs either a reminder or plists that compute the
offset. Neither is urgent — MLB's season ends in October and nothing prices NFL
— but both are exactly the class of silent gap that produced the 7-day outage.

### Predicted-closing-line model
**Owed by:** P6+
**Spec:** §10.3

`load_schedules()` carries one line per game — no opening line, no book identity — so
`(opening, features) → closing` cannot be trained on it. Becomes buildable once our own
odds ledger has accumulated opening/closing history from live capture. Deferred, not cut.

### Prop betting (model is not deferred; betting is)
**Owed by:** P7 model, paid feed for betting
**Spec:** §5.4

No free source carries prop odds. The props model is built and validated on free nflverse
usage data; flipping on actual prop betting requires the ~$99/mo tier with props coverage.

### ✅ RESOLVED — digest-noon restored 2026-08-17
**Was owed by:** P0a completion. Done: the guard is live, so the job cannot over-spend.
**Paused:** 2026-08-16 · `launchctl bootout gui/$(id -u)/com.amilli.digest-noon`

Unloaded to protect the last 79 Odds API credits while the budget guard is built. The
plist is untouched at `~/Library/LaunchAgents/com.amilli.digest-noon.plist`.

Restore with:
```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.amilli.digest-noon.plist
```

`picks-morning`, `close-capture`, `autograde-nightly`, and `weekly-summary` are still
running — picks still generate and CLV closing capture is intact.

### ✅ RESOLVED 2026-08-16 — the "extra" Odds API calls are a second bot
A **separate MLB bot** (a competing model the user runs) shares the same `ODDS_API_KEY`.
That accounts for the ~10 calls/day beyond our 3. The user is moving that bot to its own
key.

**Why the guard is unaffected:** it reads `x-requests-remaining` from the API as ground
truth, which already reflects *both* consumers, so our allowance automatically shrinks to
whatever the other bot leaves. `budget_state` counts only our own calls, which is correct
— it is answering "how much of OUR allowance have we spent", not "what is the balance".

Keep the caller-attribution logging regardless: it is cheap and it is how this class of
question gets answered next time.

### 🔍 (superseded) ~13 Odds API calls/day, only 3 accounted for
**Resolved above.** Kept for the reasoning trail.

421 credits used in 16 days at a **verified 2 credits/call** = ~210 calls = **~13/day**.
Only three scheduled `get_odds()` calls exist (picks-morning, digest-noon, close-capture).
A factor of four is unexplained, and the burn accelerated from ~20/day (Aug 10–14) to
**~44/day** (Aug 14–16).

Ruled out at zero cost:
- No rogue processes — only the five launchd jobs; the crontab is unrelated trading bots
- `GET /sports/` bills **0 credits** (`x-requests-last: 0`), so `get_remaining_credits()`
  is not the leak

The guard still caps the burn regardless, because it reads actual remaining credits from
the API as ground truth and every path to the API runs through `OddsClient.get_odds()`.
**Task 5 must log the calling module** so the next day of production logs identifies the
caller instead of us guessing.

### MLB launchd plist update
**Owed by:** P0 merge
Root entrypoint shims (`run_daily.py` → `src.cli`) exist so the five plists keep working
through the restructure. Shims are deleted only after plists are updated **and a scheduled
run is verified green.**

### `fit_conditional_bands` (and its three shipped siblings) will fit on pure holdout data if handed it
**Owed by:** Task 6 (the total driver), wherever it decides whether the
default `holdout` argument gets bypassed or not

`joint_fit.fit_conditional_bands(hold, holdout=(2030, 2031))` does not
raise and happily fits its pooled sigma and band multipliers on games that
are pure holdout — nothing enforces that the caller passes the *real*
tuning/holdout seasons; the leak check only compares against whatever
window it is handed. `margin.fit_scale` and `total.fit_scale` have the
IDENTICAL hole, so `joint_fit`'s own docstring claim that it "refuses a
holdout row, exactly as `margin.fit_scale` and `total.fit_scale` do" is
accurate as written — all three share the same structural gap rather than
one of them closing it. `fit.assert_disjoint` would not catch a mistaken
call either: (2016, 2020) and (2030, 2031) are disjoint windows, so a caller
who passes the wrong pair sails through both the disjointness assertion and
the leak check. Not fixed here — deferred to wherever Task 6's driver
resolves the same question for the two functions this one copied the
pattern from.

**ADDED 2026-09-09, P3b-2 Task 5:** `team_score_fit.fit_team_tilt` copies
the identical structural pattern (and therefore the identical hole) from
`joint_fit.fit_conditional_bands` — a caller who passes a wrong-but-disjoint
`holdout` argument sails through unfitted. A fourth function with the same
gap, not a new one; still owed to wherever Task 6's driver resolves it for
the others.

---

## Measured facts

### 2026-09-12 — P3c Task 4: NO SUBSET BEATS THE CLOSE. The gate is answered and P4 is not built

**The holdout was spent once, on a candidate list frozen the same day before it
was touched.** HOLDOUT 2021–2025, n=1,279. Breakeven **52.3810%**.
`scripts/nfl_diagnosis.py` regenerates all of it.

**A. THE FOUR FROZEN CANDIDATES — ALL FOUR FAIL**, at Bonferroni 0.05/4 = 0.0125:

| candidate | TUNE | **HOLDOUT** | n | p | verdict |
|---|---|---|---|---|---|
| rest edge / away rested | 58.59% | **43.54%** | 147 | 0.9871 | **fails** |
| week phase / early (2-4) | 56.08% | 54.55% | 231 | 0.2769 | fails |
| wind / windy (≥15) | 53.42% | 54.32% | 81 | 0.4065 | fails |
| favourite size / big (>7) | 52.53% | 54.70% | 298 | 0.2289 | fails |

**THE STRONGEST TUNING CANDIDATE REVERSED COMPLETELY.** `away rested` was the
one closest to resolvable — 58.59% on tuning, needing 509 games against 128, the
best ratio in the table. On the holdout it is **43.54%**, fifteen points lower,
with p = 0.9871 against breakeven. It is not merely unconfirmed; it points the
other way. That is the cleanest demonstration this project has produced of why a
discovery window cannot be trusted, and it is exactly what the three-window
discipline existed to catch.

Three candidates did land above breakeven (54.55%, 54.32%, 54.70%) and **not one
reaches significance** — p = 0.28, 0.41, 0.23.

**B. THE FULL 19-LEVEL SEARCH, PRICED BY PERMUTATION** (2,000 shuffles of the
per-game outcomes, segment memberships and sizes held fixed):

| statistic | observed | null median | null p95 | **p** |
|---|---|---|---|---|
| two-sided \|rate − breakeven\| | 0.0884 | 0.0680 | 0.1164 | **0.2424** |
| one-sided rate | 0.5797 | 0.5525 | 0.6014 | **0.1659** |

The best of nineteen levels sits **between the null median and its 95th
percentile** in both framings. A search on the holdout finds nothing a search on
shuffled outcomes would not.

**SO Q4 IS ANSWERED: there is no subset of games where this model beats the
closing line, at any effect size this sample can resolve.** The plan's
pre-registered gate — survive on tuning, survive a permutation-corrected holdout
test, and be large enough to resolve — is failed at every limb. **P4 is not
built.**

**WHAT THIS DOES AND DOES NOT MEAN.** It does not mean no edge exists. The power
table says this sample cannot see anything below roughly 57% in a large subset,
so a real 54% edge would be invisible here and three candidates sit near that
value. It means **no edge large enough for 1,279 games to demonstrate**, which
is the only claim the arithmetic supports.

**The honest summary of P3c's four questions:**

| | question | answer |
|---|---|---|
| Q1 | location or dispersion? | **101.4% dispersion.** Our bias is *smaller* than the market's. Nothing to recentre |
| Q2 | does the gap concentrate? | **No.** 4 of 19 levels cleared breakeven against 3.82 expected from pure noise |
| Q3 | right when we disagree loudly? | **No — most wrong there.** [3,7) runs 47.71% on the holdout |
| Q4 | any subset beating the close? | **No.** All four candidates fail; permutation p = 0.24 |

**And the Tier B story did not survive either.** The QB-change segment — the one
with a measured prior behind it — showed 50.69% against 50.77%, a difference of
0.08 points. The most plausible explanation for the gap going in was information
the market has and we do not; the segment built to detect exactly that found
nothing.

### 2026-09-12 — P3c Task 3: the segment search found exactly what noise produces, and the Tier B proxy shows nothing

**TUNING ONLY (2016–2020 excl. 2020, n=961). The holdout was not touched.** The
eight segments were pre-registered in the plan before any of this was measured
and are pinned by name in `analysis/nfl/segments.py`; `scripts/nfl_diagnosis.py`
regenerates the table. Breakeven at −110 is **52.3810%**.

| segment | level | n | rate | 95% CI | need |
|---|---|---|---|---|---|
| week phase | **early (2-4)** | 189 | **56.08%** | [48.96, 62.97] | 1,431 |
| week phase | mid (5-13) | 496 | 50.20% | [45.82, 54.58] | — |
| week phase | late (14-18) | 247 | 47.77% | [41.63, 53.99] | — |
| divisional | divisional | 355 | 48.17% | [43.02, 53.36] | — |
| divisional | non-divisional | 577 | 52.34% | [48.26, 56.39] | — |
| rest edge | **away rested** | 128 | **58.59%** | [49.93, 66.75] | 509 |
| rest edge | even | 703 | 49.64% | [45.96, 53.33] | — |
| rest edge | home rested | 101 | 48.51% | [39.00, 58.14] | — |
| roof | indoors | 219 | 48.40% | [41.87, 54.99] | — |
| roof | outdoors | 713 | 51.47% | [47.81, 55.12] | — |
| wind (outdoor) | **windy (≥15)** | 73 | **53.42%** | [42.10, 64.41] | 18,014 |
| wind (outdoor) | calm (<15) | 624 | 50.48% | [46.57, 54.39] | — |
| primetime | sunday afternoon | 720 | 52.22% | [48.57, 55.85] | — |
| primetime | **primetime** | 207 | **45.41%** | [38.77, **52.22**] | — |
| favourite size | **big (>7)** | 217 | **52.53%** | [45.90, 59.08] | 831,591 |
| favourite size | close (<3) | 208 | 50.48% | [43.74, 57.20] | — |
| favourite size | moderate (3-7) | 507 | 50.10% | [45.76, 54.43] | — |
| **qb change** | **same qbs** | 715 | **50.77%** | [47.11, 54.42] | — |
| **qb change** | **qb change** | 144 | **50.69%** | [42.62, 58.74] | — |

**FOUR OF NINETEEN LEVELS CLEAR BREAKEVEN. UNDER A TRUE 50% EVERYWHERE, 3.82
WOULD.** Summing the per-level probability that a coin flip's sample rate
exceeds 52.3810% at that level's own n gives an expectation of **3.82**; the
search returned **4**. The segment analysis found what pure noise produces, and
found it to two significant figures. (Levels partition the same games so they
are not independent — Task 4's permutation null prices this properly. The
back-of-envelope is directional, not the verdict.)

**NOT ONE CANDIDATE IS RESOLVABLE.** Every above-breakeven CI includes
breakeven, and the sample each would need dwarfs what it has: `away rested`
needs 509 games and has 128; `early (2-4)` needs 1,431 and has 189; `big (>7)`
needs **831,591** and has 217.

**THE TIER B PROXY SHOWS NOTHING, AND THAT WAS THE SEGMENT WITH A PRIOR.**
Games where either team changed starting quarterback since its own previous
appearance: **50.69%**, against **50.77%** where neither did. A difference of
0.08 points. The QB layer measured that knowing the real starter is worth
+0.0078 held out against +0.0013 for projecting one, so the expectation was
that the model would be visibly *worse* on games where the market knew
something it did not. It is not.

That is evidence **against** the tidy story that the gap to the close is Tier B
information we are missing — at least for the QB channel specifically, which is
the largest single one. It is underpowered (n=144, CI [42.62, 58.74]) so it
cannot rule out a modest effect, but the point estimate is dead level and the
hypothesis predicted a gap.

**THE MOST STATISTICALLY DISTINGUISHABLE CELL IS A LOSS, NOT A WIN.** Primetime
is **45.41%** with an upper bound of **52.22%** — the only interval in the table
that excludes breakeven, and it excludes it on the wrong side. Fading the model
there would give 54.59%, whose own interval [47.78, 61.23] straddles breakeven,
so the inverse is not demonstrated either. It is also the single most extreme
cell of nineteen in the losing direction, which is what a search produces.

**FROZEN CANDIDATE LIST FOR TASK 4**, written here before the holdout is
touched, ranked by how close each is to resolvable (need ÷ n):

1. `rest edge / away rested` — 58.59%, n=128, need 509 (ratio 4.0)
2. `week phase / early (2-4)` — 56.08%, n=189, need 1,431 (ratio 7.6)
3. `wind / windy (≥15)` — 53.42%, n=73, need 18,014 (ratio 247)
4. `favourite size / big (>7)` — 52.53%, n=217, need 831,591 (ratio 3,832)

**A REFINEMENT TASK 4 OWES.** The plan's permutation null tests the best
segment's rate one-sided. Primetime shows the symmetric question is live — a
segment extreme in the *losing* direction is equally a product of the search,
and a fade strategy is an edge claim needing the same evidence. Task 4 should
price the best-of-k on |deviation from breakeven|, or state explicitly that it
tests only the winning tail.

### 2026-09-12 — P3c Task 2: the gap to the close is 101% DISPERSION, and the model is better CENTRED than the market

**Measured by `scripts/nfl_diagnosis.py`, committed and re-runnable.** Model is
the shipped state+QB rating through `margin.predict`; market is `spread_line`,
a CLOSING line. TUNE 2016–2020 excl. 2020 (n=961), HOLDOUT 2021–2025 (n=1,279).

| | bias | sd | MAE | MSE |
|---|---|---|---|---|
| **TUNE** model | −0.0000 | 13.1897 | 10.2733 | 173.9682 |
| **TUNE** market | +0.0983 | 12.6337 | 9.7414 | 159.6204 |
| **HOLDOUT** model | **−0.2607** | **13.2428** | 10.3339 | 175.4385 |
| **HOLDOUT** market | **−0.5383** | **12.6045** | 9.7658 | 159.1632 |

The holdout MAE pair reproduces P2d's recorded 10.33 vs 9.77 exactly, which is
the check that this driver prices the model the repo actually ships.

**DECOMPOSED, THE ANSWER IS UNAMBIGUOUS.** `mse = bias² + variance` is an
identity, and the driver returns its residual rather than trusting it — measured
0.00e+00 on three of the four rows and 2.84e-14 on the fourth. Splitting the
holdout's excess MSE of **+16.2753**:

| source | contribution | share |
|---|---|---|
| **DISPERSION** | **+16.4983** | **+101.4%** |
| LOCATION | **−0.2218** | **−1.4%** |

**The model's |bias| is SMALLER than the market's — 0.2607 against 0.5383.** We
are better centred than the close and beaten entirely on spread. So:

> **There is no location error to correct. Recentring the model would make it
> slightly WORSE, and the 0.57-point MAE gap is not correctable arithmetic — it
> is a modelling limit.**

This closes Q1, and it removes an entire class of cheap fix from the table
before P4 could be built around one.

**`mean(predicted − close)` flips sign between windows** — −0.0984
[−0.3444, +0.1476] on TUNE, +0.2776 [+0.0721, +0.4831] on HOLDOUT. The holdout
interval excludes zero, but a systematic bias that reverses direction between
adjacent windows is not systematic. `sd(predicted − close)` is 3.89 / 3.75, so
the model disagrees with the close by nearly four points routinely while being
worse than it.

**Q3 — THE MODEL IS MOST WRONG EXACTLY WHEN IT DISAGREES LOUDEST**, and the
pattern holds on both windows independently:

| \|predicted − close\| | TUNE rate | HOLDOUT rate | holdout 95% CI |
|---|---|---|---|
| [0, 1) | 48.92% | 50.79% | [44.67%, 56.88%] |
| **[1, 3)** | **54.31%** | **52.90%** | [48.44%, 57.32%] |
| [3, 7) | 49.47% | **47.71%** | [43.06%, 52.39%] |
| [7, ∞) | **45.76%** | 50.00% | [38.89%, 61.11%] |

Breakeven at −110 is **52.3810%**, not 50%. **No bucket demonstrates an edge:
every 95% interval straddles breakeven.** The [1, 3) bucket sits above it on
both windows, which is the only mildly interesting cell in the table — and it
needs **5,257 games** (TUNE) and **71,570 games** (HOLDOUT) to resolve at 80%
power, against bucket sizes of 313 and 482. It is 1 of 4 buckets in a search,
it has not been through the permutation null, and it is not evidence of
anything yet. Tasks 3–4 own that question.

**The loud-disagreement buckets are the phase's real signal.** [3, 7) on the
holdout is 47.71% — the model's *confident* disagreements with the close lose
at a rate that would cost money quickly. That is the cleanest available evidence
that the market holds information the model does not, which is precisely the
Tier B hypothesis, and it points at P6 rather than at more modelling.

### 2026-09-11 — the NFL capture cadence is ALREADY over-sampling its source, and a second daily pass would record duplicates

**Asked because the 2026 season has started and the obvious worry was that one
daily capture is too thin for a Thursday/Sunday/Monday game week. Measured, the
worry is backwards.**

**nflverse does not change intra-day.** At 18:05 UTC on 2026-09-11 — three hours
after that day's 08:00 capture — `load_injuries(2026)` and
`load_depth_charts(2026)` were **bit-identical** to the stored snapshots, row
counts and all (167 and 511,958). A second same-day pass would have written a
duplicate.

**It does not even change every day.** Day-over-day diffs across the 2026
snapshots held in `data/nfl/raw/`:

| table | snapshots | day-transitions that CHANGED |
|---|---|---|
| `depth_charts` | 16 | **9 of 15**, alternating (Sat, Mon, Wed, Fri, Sun, Mon, Wed, Fri) |
| `players` | 16 | **9 of 15**, same alternating pattern |
| `injuries` | 2 | 1 of 1 — the table only wakes up once the season starts (139 → 167 rows on Fri 09-11, the Week 1 report populating) |
| `snap_counts` | 1 | first game only just played |

The Sept 1–6 hole in that series is the recorded 7-day outage, not stable data.

**So the daily 08:00 pass samples roughly twice as often as the source
refreshes, which is the correct side to err on.** No additional nflverse capture
is justified, and adding one would add rows without adding information.

**THE 2026 SEASON'S ACTUAL SHAPE**, from `load_schedules()`: 272 REG games,
2026-09-09 → 2027-01-10, opening on a **Wednesday** (NE @ SEA, 20:20 ET).
Sunday carries **228 of 272** games (kickoffs 09:30 London / 13:00 / 16:05 /
16:25 / 20:20 ET); Thursday 19; Monday 17 (all 20:15); Friday 4; Saturday 2;
Wednesday 2. As of 2026-09-11 exactly **one** game had been played, which the
93 `snap_counts` rows confirm — one game is two teams of ~46.

**WHAT IS GENUINELY NOT COVERED, and it is narrower than it sounds.** Official
gameday inactives, declared ~90 minutes before kickoff, are **not in nflverse at
all**. But `injuries.report_status` already carries the Friday designation
(Out / Doubtful / Questionable) and we capture it, so the inactive list adds
information only by **resolving the Questionable cases** — for a player already
listed Out on Friday it adds nothing. Worth capturing eventually, from a source
outside nflverse; not worth a fragile scraper while nothing prices NFL and no
CLV attribution exists to weight it. See Deferred / Owed.

**TWO LATENT SCHEDULING RISKS, both real, neither firing today.**

1. **The ET↔local offset SHIFTS on 2026-11-01 and the fix is manual.** This Mac
   is MST year-round; ET is EDT (+3) until early November and EST (+2) after. The
   plists document this in their own headers ("set Hour to 9 at the Nov DST
   switch") but **nothing enforces or reminds**. Every ET-targeted job —
   `close-capture-early`, `close-capture`, `picks-morning` — drifts an hour on
   that date unless a human edits them.
2. **`scripts/check_launchd_drift.py` is not scheduled.** It exists precisely
   because a retimed job once ran at the old time for as long as nobody looked,
   and it is still manual-only. Run 2026-09-11: **production matches the repo
   exactly, all nine jobs.**

### 2026-09-09 — P3b-2 Task 5: the team-score tilt is BUILT (the gate fired 9x over) and REJECTED on held-out CRPS (the improvement is not distinguishable from noise)

**The gate fired.** Task 4 measured the flat joint placing 2.3146% of its
holdout team-score mass on values that occurred zero times in the tuning
window — nine times the pre-registered 0.25% threshold. Built per the plan:
`analysis/nfl/team_score.py` (`TeamScoreShape`, the leak-guarded kappa
profile), `analysis/nfl/team_score_fit.py` (`fit_team_tilt`, TUNE-only),
`joint.tilt_team_scores` (applies the shape to a `ScoreJoint`, per margin
row).

**Measured with a throwaway script (not committed — see the PR), reusing
probe2's cached TUNE/HOLDOUT price frames from Task 4's own run the same
day: `state.run_filter` + `qb.apply_to` for the margin, `state.run_filter`
alone for the total, means from `margin.predict()`/`total.predict()` off the
state ratings — never `spread_line` or `total_line`. TUNE = 2016-2020 excl.
2020 (n=961), HOLDOUT = 2021-2025 (n=1,279, read once). `total_shape` is
Task 4's own winning choice: FLAT, pooled sigma 13.8290 from
`joint_fit.fit_conditional_bands(tune)` (matches Task 4's own figure
exactly, confirming the same tuning frame).**

**The domain, KEY_LOW=0..KEY_HIGH=48.** Over EVAL (`backtest.total_games`,
2002-2025, n=5,840 games, 11,680 team-score draws, mean 22.3063, sd 10.2219
— reproduces Task 1's headline numbers to 4 decimals): 42 of the 49 scores
in 0..48 carry at least 30 draws (the same absolute threshold
`total_distribution.py` used for totals, carried over rather than
re-derived; team-score draws run 2x a game count so it is a slightly looser
bar here). `count(1)=0` (structural — no NFL sequence sums to 1), `count(4)=0`
even across the full 11,680-draw EVAL window (legal — reachable via 2+2 —
but never once drawn in this record; `count(2)=1`, `count(5)=5` confirm
safeties do occur), matching Task 1's own item 2 finding exactly.

**The fit** (`fit_team_tilt`, shrinkage 0.10 reused from
`shape_fit.KAPPA_SHRINKAGE`, `kappa(s) = (o + shrinkage*e) / (e*(1+shrinkage))`
against the flat joint's own per-game expected team-score marginal, pooled
home+away): score 1 forced to exactly 0.0 by `TeamScoreShape`'s own
structural guard, never entering the formula. A sample of the fitted profile
(TUNE, n=961 games / 1,922 team-score draws):

| score | 0 | 2 | 3 | 4 | 5 | 6 | 7 | 10 | 13 | 14 | 17 | 21 | 23 | 24 | 27 | 48 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| observed | 24 | 0 | 30 | 0 | 2 | 30 | 42 | 95 | 69 | 59 | 126 | 69 | 93 | 134 | 114 | 20 |
| expected | 8.00 | 11.23 | 13.24 | 15.49 | 18.00 | 20.82 | 23.98 | 35.00 | 47.75 | 52.23 | 64.47 | 74.75 | 75.54 | 75.00 | 68.47 | 22.03 |
| kappa | 2.82 | 0.09 | 2.15 | 0.09 | 0.19 | 1.40 | 1.68 | 2.56 | 1.40 | 1.12 | 1.87 | 0.93 | 1.21 | 1.72 | 1.60 | 0.92 |

Score 4 — unobserved, legal — comes back at exactly
`shrinkage/(1+shrinkage) = 0.0909`, the shrinkage floor every never-drawn
legal score converges to regardless of its own expected mass, and strictly
positive as the plan requires. Score 2 (also unobserved in TUNE, count 0)
gets the same 0.0909. Score 5, drawn only twice against an expectation of
18, is the tilt's strongest DOWNWARD correction (kappa 0.19) — the flat
model over-predicts it, and the fit pulls it down rather than merely adding
lift everywhere.

**The margin-marginal invariant holds to 1.388e-17** (max
`|margin_marginal(flat) − margin_marginal(tilted)|`, over every one of the
1,279 holdout games, `_varied_team_shape`-style non-flat kappa) — **4.86**
orders of magnitude inside the required 1e-12, and **2.11 orders APART** from
the 1.08e-19 Task 2 achieved for the analogous invariant one level down. (The
first version of this entry said "six orders" and "the SAME order of
magnitude"; both were arithmetic errors, corrected in review 2026-09-09.)
The per-row-versus-global choice is what earns this: the global-renormalisation
counterfactual gives max |dP(M)| = **1.2570e-02**, ten orders the WRONG side of
the 1e-12 tolerance, so the docstring's argument is load-bearing rather than
decorative. Per-row
renormalisation (`joint.tilt_team_scores`) preserves it by construction, as
argued in the module docstring and confirmed here on real data rather than
only on fixtures.

**CRPS, HOLDOUT (n=1,279), flat vs tilted, home and away, against the
TUNE-excl-2020 empirical team-score PMF baseline** (Task 4's own figures,
reproduced bit-for-bit as the "flat" row here, confirming the same joint
construction):

| | flat | tilted | baseline (TUNE empirical PMF) |
|---|---|---|---|
| CRPS home | 5.4450 | **5.4413** | 5.6750 |
| CRPS away | 5.2373 | **5.2341** | 5.5221 |

Tilted beats flat on the RAW POINT ESTIMATE on both sides — home by
0.00376, away by 0.00320. **Neither difference survives a confidence
interval.** Paired t-test and 20,000-resample bootstrap of the per-game
`tilted − flat` CRPS difference:

    HOME  tilted-flat = -0.00376  se 0.00582  t=-0.646
          bootstrap 95% CI [-0.01520, +0.00758]   P(sign flip) = 0.256
    AWAY  tilted-flat = -0.00320  se 0.00581  t=-0.550
          bootstrap 95% CI [-0.01451, +0.00834]   P(sign flip) = 0.292

Both CIs straddle zero and both |t| < 1. Task 4's own review found its
comparable finding ("flat wins by 0.0056", P(sign flip)=0.127, "one resample
in eight reverses the winner") already too weak to call a result; THIS
comparison is weaker still on every axis — smaller point estimate (0.0038 /
0.0032 vs 0.0056), smaller |t|, and roughly one resample in FOUR reverses
the sign rather than one in eight. Task 4's own review also measured this
exact test's power: it cannot see an effect below roughly 0.01 CRPS, and
both of this task's point estimates sit inside that floor.

**PIT (10 bins, 1.0 = calibrated), flat vs tilted:**

    home flat   [0.943, 1.034, 1.033, 1.047, 1.003, 1.096, 1.029, 0.832, 0.979, 1.005]
    home tilted [0.898, 1.008, 0.965, 1.059, 1.010, 1.058, 1.017, 0.910, 1.019, 1.056]
    away flat   [0.943, 0.977, 0.997, 1.125, 1.114, 0.982, 0.994, 0.941, 1.014, 0.915]
    away tilted [0.931, 0.929, 0.918, 1.092, 1.169, 0.971, 0.948, 0.993, 1.060, 0.989]

Both stay close to flat around 1.0 with no consistent middle- or edge-heavy
pattern either way; the tilt visibly softens home bin 8 (0.832 → 0.910,
Task 4 flagged this as the one bin worth watching) but otherwise reshuffles
individual bins without a systematic direction — consistent with "no
detectable calibration difference at this n", not with a clean win.

**Unreachable-score mass, before and after — CORRECTED 2026-09-09 in review.**
The first version of this block paired Task 4's **2.3146%** (which is over
**all** zero-in-TUNE values) with **0.1354%** (which is over the `{1,2,4}`
subset alone) and called it "roughly 7x (structural) to 7x (full set)". Both
figures were wrong, and the mismatched ratio was quoted onward by a reader as
"17x" before this correction landed. **A ratio between two different score
sets is not a ratio.** Measured like-for-like on the holdout joint, pooled
home+away, per game:

| score set | flat | structural-only | fitted tilt | like-for-like |
|---|---|---|---|---|
| structural {1, 2, 4} | 2.0371% | 1.5448% | **0.1354%** | **15.0x** |
| incl. sparse-TUNE {1, 2, 4, 50, 56} | 2.2201% | 1.7365% | **0.3213%** | **6.9x** |
| all zero-in-TUNE (Task 4's set) | 2.3146% | 1.8396% | **0.4136%** | **5.6x** |

**AND THE REASON THE FIRST VERSION GAVE FOR THE CRPS NULL WAS SELF-FLATTERING.**
It said CRPS "is a low-power instrument for a correction concentrated on a
handful of low-mass cells". The power claim is true — `se = 0.005822`, power
against the observed 0.0038 effect is **0.099**, and the 80%-power MDE is
**0.0163 CRPS** — but it implies a product gain that CRPS cannot see. Measured
in review, there isn't one.

**The tilt IS a much better DENSITY.** Log-loss at the realised team score,
out of sample: home 3.67732 → 3.53358 (t = −9.07), away 3.63262 → 3.46194
(t = −10.68), **pooled −0.157209 nats, se 0.011594, t = −13.56.** Decisive.

**But every market this repo prices disagrees.** Team-total over/under through
`joint_markets.team_total_price` (2,558 decisions): log-loss t = −0.14, Brier
t = −0.14, and every line 16.5–27.5 has |t| ≤ 1.53. Game total through
`total_price` at the real closing `total_line`: CRPS t = −0.73, O/U log-loss
t = −1.16. Moneyline is invariant by construction (margin marginal preserved
to 1.4e-17).

**So CRPS is not missing a gain — it is the CDF-integral metric, and it agrees
with all four threshold metrics.** Every market this repo settles on a
half-point or integer THRESHOLD, and at a threshold the tilt reshuffles mass on
both sides of the line and nets out. The benefit lives entirely in exact-score
density, which nothing here prices.

**A future phase that prices a density** — correct score, integer team totals
with pushes, alt-score props — **should know this tilt already exists, is
tested, and is worth 0.157 nats.** Do not re-derive it.

These review figures were measured 2026-09-09 by rebuilding the pipeline
independently; they are REVIEW-SOURCED and were not re-derived a third time
when this correction was written.

**VERDICT: REJECTED against the pre-registered second limb** ("ship it iff
it improves held-out team-score CRPS"). The point estimate favours the tilt
on both sides, but the improvement is not statistically distinguishable
from zero at n=1,279 — the same standard Task 4 applied to keep its own
`|M|`-term out, applied here with the sign of the point estimate reversed
and the evidence weaker on every measured axis. Built-and-rejected, per the
plan's own second limb, recorded the way the pace term was in `total.py`:
the code exists, is tested, and is not wired into any pricing path.
`analysis/nfl/team_score.py` and `team_score_fit.py` are new, standalone
modules; nothing in `joint_markets.py` or `markets.py` calls them.

**SHIPPING THE STRUCTURAL ZERO ALONE WAS PROPOSED AND IS MEASURABLY WORSE THAN
DOING NOTHING.** The tempting split is to ship `kappa(1) = 0.0` — which is a
THEOREM, not a fit, since no NFL sequence sums to 1 — while rejecting the
fitted key-number tilt. Measured in review, `flat_team_shape()` on its own:

| | flat | structural-only | |
|---|---|---|---|
| pooled CRPS | — | **+0.000557** | WRONG DIRECTION — also fails the gate |
| game-total O/U log loss @ `total_line` | 0.71250 | **0.71355** | t = **+2.80**, P(flip) = 0.998 |
| E[T] drift | +0.7985 | **+1.0128** | |

The mechanism is mechanical: zeroing score 1 removes 0.538% of mass and
per-row renormalisation pushes it **upward** within each margin row, worsening
a joint whose E[T] is already +0.80 too high. **The theorem is correct;
applying it in isolation through this transport makes the model worse.** So
the split is not "pre-registration being relitigated because the answer
disappointed" — it is a worse idea than the thing being relitigated, and it
has a t-statistic.

**Unreachable mass must stay a gate INPUT and never a ship criterion.** It is
trivially driven toward zero by any shape that zeroes those cells, independent
of whether the distribution improved — demonstrated directly above, where
`flat_team_shape()` drives score-1 mass to exactly 0 and makes a real priced
market worse.

**Corrections to this entry's own bookkeeping, all found in review 2026-09-09:**

- **The guard inventory is 17, not 13.** The four `backtest.require_finite`
  calls in `fit_team_tilt` were excluded from the count; all four survive
  deletion against the full suite. Not dangerous — a NaN still reaches
  `TeamScoreShape`'s own isfinite check — but "13 guards found" reads as an
  inventory and it was short by four.
- **"The +48 comes from mutation-resistant fixtures" is only partly true.** A
  32-mutation kill matrix found 12 of 48 tests are the sole killer of at least
  one mutation, and **four kill nothing**: the three `key_index` tests
  (arithmetically unfalsifiable while `KEY_LOW = 0` — dropping the `- KEY_LOW`
  offset leaves them green) and `test_team_score_shape_accepts_the_baseline_profile`.
  They are kept, because the phase count is a contract and they do document —
  but the characterisation was generous.
- **`KEY_HIGH = 48` is unpinned** (mutating it to 47 survives the full suite).
  This matches `total_distribution`'s own precedent so it is not a divergence,
  but the boundary is one game wide: score 49 carries **29** draws against the
  30-draw threshold.
- **HOLDOUT INDEPENDENCE IS BEING SPENT.** 2021–2025 has now been read at
  least twice in this phase — Task 4's flat-vs-banded selection and Task 5's
  flat-vs-tilted — and Task 5's `total_shape` is the arm Task 4 chose *using
  that holdout*. Pre-registration covers both reads, but Tasks 6 and 7 should
  know the budget is not fresh.

**The plan's own text was self-contradictory as written** (apply the tilt
"to the joint's cells and renormalised", which "necessarily perturbs the
margin marginal", while also saying that invariant "is not relaxed... under
any circumstance") — resolved, per the plan's own closing sentence ("a tilt
that cannot hold it is a tilt that must be applied to the conditional
instead"), by renormalising WITHIN each margin row rather than globally.
This is not a new discovery — `score_joint` itself already renormalises
`P(T|M)` the same way for the identical reason — but it is the one place in
Task 5's own text that needed resolving before any code could be written,
and it is recorded here because a later reader hitting the same sentence
should not have to re-derive the resolution.

**Score 1 vs score 4, structurally distinct, not by convention.** `kappa[
key_index(1)]` must be EXACTLY 0.0 in every `TeamScoreShape`
`__post_init__` can construct — not a fitted value, a THEOREM the object
enforces on itself. Every OTHER legal score (4 included) must be STRICTLY
POSITIVE, a guard TIGHTER than `TotalShape`'s own (which permits an
individual fitted 0.0). Proven load-bearing directly:
`fit_team_tilt(frame, total_shape, shrinkage=0.0)` on a fixture where a
legal score is never drawn RAISES via this exact guard (score 4's raw MLE
ratio at zero shrinkage is 0/e = 0.0 exactly) — nonzero shrinkage is not a
tuning nicety, it is what keeps `fit_team_tilt` from ever being able to
construct an invalid shape at all.

**Mutation-tested: 13 guards found across the three new modules
(`team_score.py`'s `TeamScoreShape.__post_init__`, `team_score_fit.py`'s
`fit_team_tilt`, `joint.py`'s new `tilt_team_scores`).** 11 killed cleanly
and in isolation. 2 are REDUNDANT WITH A DOWNSTREAM GUARD, the way
`joint_fit.py`'s pooled-residual guard is — deleting either leaves the
suite non-green (a test still fails), just via a DIFFERENT message than the
deleted guard's own, so neither is decorative in the "suite stays green"
sense, but neither is doing unique work either:

  * `TeamScoreShape`'s general "kappa < 0.0" check is subsumed by the two
    loops beside it (a negative value AT the impossible index still trips
    "not exactly 0.0"; a negative value at any OTHER index still trips "must
    carry strictly positive probability" — between the two, every index is
    covered).
  * `fit_team_tilt`'s shrinkage finiteness/non-negativity check is subsumed
    by `TeamScoreShape`'s own guards one call later (a bad shrinkage
    produces a NaN or negative `kappa` entry, which construction then
    refuses) — found because an initial test used a regex loose enough
    (`match="finite"`) to pass against EITHER guard's message; tightened to
    `match="shrinkage=nan"`, which only `fit_team_tilt`'s own message
    contains, to make the mutation sweep actually discriminating.

Both are KEPT, honestly, for message specificity rather than defence in
depth — documented in place in both modules, matching how `joint_fit.py`'s
own mutation 07 was resolved.

**What the plan got wrong.** The plan's example table (0, 3, 10, 7, 17, 13,
6, 24, 27, 14, 23, 21) cited lift against a Normal fit to the team-score
mean/sd as though it were the sizing input; this fit does not use that
baseline at all — Task 1's own review flagged the Normal-vs-local-window
lift as baseline-sensitive by about 30%, and the plan's own text said "fit
it, and let the fit decide" rather than sizing off the Normal lift. The fit
built here uses the FLAT JOINT's own per-game expected marginal as the
baseline instead (a game-specific, not pooled-Normal, reference), which is
a different and more defensible choice than either baseline the plan or its
review discussed — recorded because a future reader comparing this fit's
kappa values against the plan's own lift table will otherwise expect them
to roughly match, and they do not (e.g. plan/Task 1 lift for score 0 is
3.39x against a Normal; this fit's kappa for score 0 is 2.82x against the
flat joint's own prediction, which already carries some of that key-number
shape via the margin's shipped tilt).

### 2026-09-09 — P3b-2 Task 4: the joint beats a naive baseline on real scores, and a flat `|M|`-term beats a fitted one

**Measured with a throwaway script (not committed — see the PR), following
`scripts/nfl_total_fit.py`'s own route: `state.run_filter` + `qb.apply_to`
for the margin (state+QB, matching the shipped `margin.MarginParams()`),
`state.run_filter` alone for the total (state-only, matching the shipped
`total.TotalParams()`). TUNE = 2016-2020 excl. 2020 (n=961 after exclusion,
1,201 before), HOLDOUT = 2021-2025 (n=1,279 — matches `total.FITTED
["holdout_n"]` exactly, confirming the window). Means are `margin.predict()`
and `total.predict()` off the state ratings — never `spread_line` or
`total_line` — read against the holdout exactly once.**

**Q1 — calibration.** CRPS (points, lower better) of the model joint's
`home_score`/`away_score` marginals (margin shape = `shape_fit.shipped_shape()
.shape_for(|predicted margin|)`, total shape = `total_distribution.flat_shape`
at the pooled sigma `fit_conditional_bands` fits on TUNE) against the
TUNE-excl-2020 empirical team-score PMF (n=961 games, 1,922 team-score draws,
support 0-57 — same window and count as the 2026-09-09 Task 1 entry's item 3):

| | model | baseline (TUNE empirical PMF) | n |
|---|---|---|---|
| CRPS home | **5.4450** | 5.6750 | 1,279 |
| CRPS away | **5.2373** | 5.5221 | 1,279 |

The model beats the naive constant-PMF baseline on both sides, by 0.2300
(home) and 0.2848 (away) points of CRPS. **There is no market benchmark for
team totals to beat instead** — no free feed carries them, so a constant is
the only baseline available here, unlike the game total itself, where
P3b-1 measured the total mean feeding this joint LOSING to the market by
0.29 points. What makes the win over that baseline real: the baseline is
not sandbagged — the ORACLE constant (the holdout's own empirical PMF,
unavailable in practice) scores 5.6809/5.5128 against the TUNE PMF's
5.6750/5.5221, so the achievable baseline is already close to the best any
constant could do — and the model's margin over it is significant (paired
t = +4.51 home / +5.77 away; bootstrap 95% CI [+0.130, +0.331] home /
[+0.189, +0.382] away).

Consistency check against P3's own CRPS identity (`scoring.py`: CRPS ≈
0.7071 × MAE-of-own-mean for a CALIBRATED GAUSSIAN forecast):
`total.FITTED["holdout_mae"]` is 10.5994, and 0.7071 × 10.5994 = 7.494
against this run's own flat-total CRPS of 7.5883 (Q2 below). **Not, as
first written, "expected for a margin-plus-total joint rather than the pure
total alone"** — measured on the same 1,279 games, plain `total_pmf` at the
same sigma scores 7.5930, so the joint is 0.0047 points BETTER than the
plain total, not worse (t = -0.40, i.e. the delta itself is noise, and the
bonus finding is that the +0.7985 drift below costs nothing). The real
reason for the 7.494-vs-7.5883 gap: the identity is exact only for a
calibrated Gaussian, and the observed ratio is 7.5883 / 10.5994 = 0.7159,
1.2% above the Gaussian constant 0.7071 — an ordinary departure from
Gaussian calibration, not a joint-versus-marginal effect.

PIT (10 bins, 1.0 = calibrated, `scoring.pit_histogram` + `distribution
.cdf_bracket`):

    home: [0.9428, 1.0335, 1.0332, 1.0467, 1.0032, 1.0958, 1.0294, 0.8318, 0.9787, 1.0049]
    away: [0.9426, 0.9770, 0.9965, 1.1246, 1.1140, 0.9815, 0.9940, 0.9406, 1.0140, 0.9153]

Both are close to flat around 1.0 with no consistent middle-heavy or
edge-heavy pattern and no directional tilt — read as reasonably calibrated at
n=1,279, the one bin worth flagging is home bin 8 (0.8318), a single low bin
rather than a trend, plausibly sampling noise at this n.

**Total marginal drift and unreachable-score mass, computed on the model's
own joint across the holdout (n=1,279) — the SAME two quantities Task 1's
Finding C measured on EVAL with market lines, recomputed here with model
means as Task 4 requires:** drift (`joint.total_marginal_drift`) mean
**+0.7985**, sd 0.3173, range [0.2564, 3.2636] — same sign and order of
magnitude as Task 1's EVAL/market-line figure (mean +1.0371, sd 0.6076).
**Not, as first written, attributable to one cause** (the holdout's own
smaller mean |predicted margin| than EVAL's mean |spread_line|) — that
conditioner change is one of four, and changing them one at a time on the
holdout game set shows it is 19% of the gap, not the explanation:

    Task 4 as reported  predicted / predicted_total / 13.8290 : +0.7985
    + Task 1's sigma     predicted / predicted_total / 14.0459 : +0.8403  (+0.0417, 17%)
    + Task 1's total      predicted / total_line      / 14.0459 : +0.9082  (+0.0680, 29%)
    + Task 1's margin     spread_line / total_line     / 14.0459 : +0.9546  (+0.0464, 19%)
    Task 1 EVAL/market figure                                    +1.0371   (remainder 35% = window)

Same sign, same order of magnitude either way — the sigma source (17%), the
total mean's own source (29%), the named conditioner (19%) and the
EVAL-vs-holdout window itself (the 35% remainder) each contribute comparably,
so no single one of them is "the" reason for the gap. Unreachable-score mass
(mass the model's joint puts on team scores that were zero-occurrence in the
TUNE-excl-2020 histogram) mean **2.3146%**, sd 0.6931% — close to Task 1's
own TUNE-window figure (2.1055% structural / 2.3329% including the two
sparse-TUNE values), which is a second independent cross-check that both
measurements are sound.

**Q2 — does the `|M|`-term earn its place? NO — flat is kept, though at
n=1,279 the win over fitted is not distinguishable from a tie.**
`fit_conditional_bands` on TUNE gives pooled sigma **13.8290** and
multipliers **(1.0292, 1.0206, 0.8950)** at edges (3.0, 7.0) — **TUNE-only**.
On TUNE alone, band 2's 0.8950 IS distinguishable from 1.0 (bootstrap 95%
CI [0.8041, 0.9825], P(≥1.0) = 1.1%), so it is not a rounding artifact
there — but **it does not generalise**: refit on the holdout (a review
probe, never a fitting input) gives multipliers (1.0321, 0.9743, 0.9799) —
band 2 comes back at 0.98, not 0.895, and the sign the TUNE fit found does
not survive out of sample.

**The sign was also attributed to the wrong quantity.**
`fit_conditional_bands` (`joint_fit.py:242-253`) fits `sd(residual | band) /
sd(residual)` — a marginal DISPERSION ratio that never sees the lattice at
all — while Finding B's overshoot is a MEAN dependence between |M| and T. A
dispersion ratio cannot test a mean dependence, so "band 2 below 1.0, as
predicted, correcting the lattice's overshoot" claimed more than was
measured: on the holdout, the fitted term moves the model-implied pooled
corr(|M|, T) by only **-0.0037** against a **+0.0417** overshoot (flat
0.1042, fitted 0.1005, realised 0.0625) — it closes 9% of what it is
credited with correcting.

Scored once on HOLDOUT, CRPS of the game total (`joint.total_marginal`,
`scoring.crps`):

    flat    (pooled sigma everywhere) CRPS = 7.5883
    fitted  (banded multipliers)      CRPS = 7.5939
    fitted - flat = +0.00562  se 0.00499  t = +1.127
    bootstrap 95% CI [-0.00397, +0.01559]   P(sign flips) = 0.127

**Flat and fitted are indistinguishable at n=1,279** — the CI straddles
zero and one resample in eight reverses the winner. The decision to keep
flat is right and was pre-registered either way, but "flat wins by 0.0056"
understates the uncertainty: this test cannot see an effect smaller than
roughly 0.01 CRPS, and most of the sample carries little signal to find one
— 79% of holdout games (band counts [529, 480, 270]) draw a multiplier
within 3% of 1.0. The simpler model is kept because nothing here earns the
extra parameters, not because the lattice was shown to "already account for"
the dependence — that claim is the mean-vs-dispersion conjecture above, and
this measurement cannot support it either way.

**Band edges: reused from `shape_fit.shipped_shape()`'s own (3.0, 7.0)**
rather than a fresh choice — Task 1's review measured the lattice-induced
corr(|M|, T) inheriting a ~15% discontinuity at exactly this edge from the
shipped margin shape's own non-monotone sigma (band 0's 17.5675 exceeds band
1's 14.7325). Fitting a smooth term through a quantity that is neither
monotone nor continuous at its own mode would be fitting against noise by
construction; reusing the shipped shape's own seam at least does not invent
a second discontinuity the margin side has nothing to match.

**Guards, mutation-tested.** All 15 guards in `analysis/nfl/joint_fit.py`
(the holdout refusal, the backwards-window check, the empty-stadium-season
exclusion, the null-season check, the missing-column check, the thin-band
check, the pooled- and band-level degenerate-residual checks, and
`BandedConditional`'s five `__post_init__` checks plus `sigma_for`'s two)
were deleted one at a time and the full suite re-run. All 15 were initially
found load-bearing except four that showed decorative on a first pass — not
because the checks themselves were wrong, but because the FIXTURES used to
exercise them happened to trip a second, still-intact guard with an
overlapping error message first (the missing-column fixture used a column
`backtest.require_finite` also protects downstream; the "degenerate" fixture
made every band degenerate at once, so the band-level guard masked the
pooled one and vice versa; `sigma_for`'s NaN path had no test at all). Fixed
by testing `season` missing specifically (the one column with no downstream
protection), by isolating a fixture where only ONE band is degenerate while
the pool is not (proven impossible in the other direction: pooled variance is
the weighted average of within-band variances plus the between-band term, so
a degenerate pool implies every band is also degenerate — the pooled guard
can only ever fire when a band guard would have caught it too), and by
adding the missing NaN test. Re-run after the fixes: all 15 KILLED.

**The pooled guard is redundant control flow, kept for its message alone —
and the precedent first cited for keeping it was backwards.** Mutation
07 (the pooled-degenerate-residual guard) dies only on its message text
(`match="pooled total residual"`): delete the guard's code and the
band-level guard still raises on the same fixture, so nothing gets past it
uncaught — the pooled guard's only remaining value is naming the POOLED
residual specifically rather than a band. It is **not** kept "the way
`pit_histogram`'s own unreachable isfinite check is kept" — `pit_histogram`
(`scoring.py:277-282`) documents REMOVING an isfinite check for the
identical reason ("deleting an isfinite guard here left the full suite
green, which is the signature of a guard that cannot fire"), so it is the
COUNTER-precedent, not the precedent, for this one. Kept anyway, honestly:
message specificity, not defence in depth.

**MINOR 8, added same day:** `edges` was checked for ordering and
negativity but not finiteness. `inf` is already caught by the ordering
check when it is not the last edge (nothing compares greater than it), but
NaN passes both: `7.0 <= nan` is False, so the ordering check never fires,
and `nan < 0.0` is False, so the negativity check never fires either —
leaving that band's multiplier permanently unreachable rather than raising.
Fixed with one `math.isfinite(edge)` check in the same loop, plus one test
(`test_banded_conditional_refuses_a_non_finite_edge`) that fails with "DID
NOT RAISE" when the guard is deleted. 15 guards -> 16; re-run: all 16
KILLED.

### 2026-09-09 — P3b-2 Task 1: across the real game set the lattice over-explains the dependence MORE than the probe found, not less

**Measured by `analysis/nfl/joint.py` Task 1, using a throwaway script (not
committed — see the PR).** The 2026-09-09 probe measured the two mechanical
score-lattice constraints (parity, and the floor `total >= abs(margin)`) at a
single neutral game. This re-measures all six numbers across the real game
set, and every one of the three that has a probe counterpart (items 1, 3 and
4) comes back LARGER — same sign, bigger magnitude — than "extend the single
neutral game to the real slate unchanged" would have predicted.

**CORRECTED same day by quality review.** Three claims below were wrong or
overstated and are fixed in place rather than re-run from scratch, because
`analysis/nfl/joint.py` itself was confirmed correct (an 8-mutation sweep,
all die). (1) 14.0459 is the total's UNCONDITIONAL sd, used below as a stand-in
for the conditional dispersion around `total_line` — the conditional value is
13.3470, and the margin side has the same defect. (2) The "pick'em minimises
the floor's bite" causal story is falsified by this entry's own numbers, once
decomposed one change at a time. (3) Item 6's +0.0334 parity drift was cited as
evidence for "independently fitted PMFs generically disagree" when the total
side has no fit at all — `total_distribution.py` exports only `flat_shape`.
Every corrected figure below was independently re-derived (not copied from the
review) using `backtest.total_games`, `shape_fit.shipped_shape()` and
`total_distribution.flat_shape()` exactly as the Method paragraph describes;
where my numbers disagree with the review's, both are stated.

**Windows used, stated once here because every number below names which one it
used:**

| label | filter | seasons | n |
|---|---|---|---|
| EVAL | `backtest.total_games`, REG, weeks 2+ | 2002–2025 | **5,840** |
| TUNE | same, excluding 2020 | 2016–2020 | **961** |
| HOLDOUT | same | 2021–2025 | **1,279** |

EVAL matches the filter the 2026-09-08 total-key-number entry used, so its
`corr(|margin|, total) = 0.0745` is the same number, reproduced here as a
sanity check (0.07446832737579392 both times).

**Method for items 1, 3, 4 and 6 (the ones that need a joint, not just a
count):** for each EVAL/TUNE game, the margin "mean" is that game's own
`spread_line` and the total "mean" is its own `total_line` — pre-kickoff
market values, not model predictions, because reproducing P2d's ratings here
would mean re-running the state filter over 27 seasons of pbp for a
report-only task. Item 5 explicitly authorises the market spread as a stand-in
for "the model's `\|M\|`", and that is the same authorisation this leans on for
the other three. The margin shape is `shape_fit.shipped_shape().shape_for
(abs(spread_line))` — P3's FITTED, tilted shape — and the total shape is
`total_distribution.flat_shape(sigma)` with `sigma` measured fresh on
whichever window is in play (14.0459 on EVAL, matching the 2026-09-08 entry to
four decimals; 14.0209 on TUNE), because no total tilt has been fitted yet —
this is deliberately the FLAT joint the probe used. For each game the two
independent PMFs are masked by `joint.lattice_cells` and the total side is
renormalised PER MARGIN ROW, i.e. `P(M) * P(T\|M)`, exactly the construction
P3b-2 builds for real. Reproducing the probe's own single game (mean margin
0.0, `shipped_shape().shape_for(0.0)`, `flat_shape(13.7128)`, mean total
45.1102) through this same code gives corr **0.09183** and drift **+0.60218**
— matching the probe's 0.0918 and +0.6022, which is the check that the
methodology here is the probe's, not a different one.

**CORRECTION: 14.0459 IS THE WRONG SIGMA, AND SO IS THE SHIPPED MARGIN SHAPE
ON THIS WINDOW — both over-dispersed, in the same direction.** 14.0459
(re-confirmed here, ddof=1) is `sd(total)` — the UNCONDITIONAL dispersion of
the realised total, the same quantity the 2026-08-24 entry warned about for
margin ("σ ≈ 14.2 is the UNCONDITIONAL sd; the PMF's σ is ≈ 13.2"). Used as a
PER-GAME conditional σ around `total_line` it is too wide: the conditional
value, `sd(total − total_line)` on EVAL, is **13.3470** (re-measured here,
matches the value already confirmed independently). The margin side has the
same defect for a different reason: `shipped_shape()` (`FITTED["sigmas"]` =
17.5675 / 14.7325 / 13.0176) was fitted on 2006–2020 and is applied here,
unchanged, to 2002–2025. Measured per band (EVAL, |`spread_line`| bands
(3.0, 7.0), n=1,189/2,852/1,799): the shipped PMF's own implied sd — the
band-average of each game's PMF sd taken at THAT GAME'S OWN `spread_line`
mean, because `kappa` indexes ABSOLUTE margin and so is not invariant to where
the mean sits — is **14.1373 / 13.8925 / 14.0147**, against a realised
`sd(result − spread_line)` of **13.1301 / 13.1004 / 13.3847**. Pooled: model
mean|M| **12.2244** against a realised mean|result| of **11.6045**. Both
sides are too wide on this window, and both push corr and drift UP, not down.

**1. Lattice-implied corr(\|M\|, T), EVAL, n=5,840.** Computed per game (each
game's own joint has a well-defined corr(\|M\|,T) over its own outcome space)
and reported as a distribution across games: **mean 0.1169**, sd 0.0497,
median 0.1093, range [0.0103, 0.3823]. The POOLED version (one 2-D histogram
over every game, equal weight) gives **0.1150**. **POOLED is the statistic
actually comparable to the realised 0.0745** — the per-game mean is a
secondary dispersion statistic, not the same estimand — verified by
simulation: drawing one (M, T) per game from each game's own joint and
computing the pooled correlation the way the realised one is computed gives
**0.1175, sd 0.0113 over 20 replications** (seed 20260909), consistent with
the analytic pooled 0.1150.

**CORRECTED confound check: `corr(\|spread_line\|, total_line) = +0.0180` is
the WRONG quantity.** It is small, but pooled and per-game agreeing is not
evidence of no confound — it is two inflations nearly cancelling. The
operative quantity is **`corr(E[\|M\|]_g, E[T]_g) = 0.0930`** — five times
larger — because the floor-induced drift is itself a function of \|spread\|:
**`corr(\|spread_line\|, drift_g) = 0.4965`**. A wider \|spread\| pushes both
the model's own E[\|M\|] and its drift up together, and pooled vs per-game
only look alike here because a ~+5% numerator effect nearly cancels a ~+7%
denominator inflation — not because there is nothing going on between games.

**BOOTSTRAP of the realised 0.074468 (4,000 resamples, seed 20260909):
sd 0.0127, 95% CI [0.0502, 0.0992]** (independently confirmed; my own
reproduction of the same procedure gives sd 0.0124, CI [0.0505, 0.0988] —
close but not bit-identical, most likely a different resampling-index
implementation under the same seed, not a substantive disagreement). Against
this, the AS-SHIPPED pooled gap is (0.1150 − 0.0745) / 0.0127 = **3.19σ**.

**CORRECTION: "pick'em minimises the floor's bite" is FALSIFIED by this
entry's own numbers.** The claim was that real games' higher mean
\|spread_line\| (5.39 against the probe's 0.0) explains most of the gap
between the probe (corr 0.0918) and the real game set (corr 0.1169,
per-game mean). A one-change-at-a-time decomposition says otherwise:

```
PROBE as run    spread 0.00  meanT 45.1102  sig 13.7128   corr 0.09183  drift +0.60218
+ EVAL sigma    spread 0.00  meanT 45.1102  sig 14.0459   corr 0.09409  drift +0.65530
+ EVAL mean T   spread 0.00  meanT 43.8459  sig 14.0459   corr 0.10431  drift +0.75383
+ mean |spread| spread 5.39  meanT 43.8459  sig 14.0459   corr 0.10249  drift +0.81672
EVAL game set   (full per-game simulation, mean)           corr 0.1169  drift +1.0371
```

(`meanT 43.8459` is `mean(total_line)` on EVAL, not the realised total's mean
44.6127 — the joint's per-game mean is always the market value, per the
Method paragraph.) **Moving from pick'em to the slate's mean \|spread\| LOWERS
corr**, 0.10431 → 0.10249 (Δ = −0.00182), a small NEGATIVE contribution to a
total change of +0.0251 (0.1169 − 0.09183). The real drivers are the window's
lower mean `total_line` (+0.0102) and dispersion/Jensen effects across the
slate (the remaining +0.0144 to reach the full-simulation mean). Every number
above was independently re-derived and matches the figures already
circulating on this defect to 4–5 decimals.

**Cause: the shipped BANDED shape is non-monotone in \|spread\|** — band 0's σ
(17.5675) exceeds band 1's (14.7325) — so a pick'em game has a WIDER margin
PMF and MORE floor bite than a 3-point game, not less. A sweep at fixed
`meanT = 43.8459`, `sig = 14.0459` shows a real discontinuity at the band
edge:

```
|spread|=2.90  corr 0.10826  drift +0.77864
|spread|=3.00  corr 0.09163  drift +0.73029   <- band 0 -> band 1, corr drops ~15%
|spread|=5.39  corr 0.10249  drift +0.81672
|spread|=6.90  corr 0.11215  drift +0.89855
|spread|=7.00  corr 0.11119  drift +0.99273   <- band 1 -> band 2, drift jumps
```

**RECORDED AS AN EXPLICIT INPUT TO TASK 4** (the `|M|`-term fit): the true
relationship between \|spread\| and this dependence is locally DECREASING
through the slate's own mode (2.90 → 3.00) and discontinuous at both band
edges. A term fitted as though it were monotone in \|spread\| would be fit
against a quantity that is neither, on the window that actually matters.

**CALIBRATED SENSITIVITY, re-derived here (margin bands recalibrated by
solving, per band and holding `kappa` fixed, for the σ whose band-average
own-mean PMF sd matches the realised band residual sd above — 16.2055 /
13.9272 / 12.4634 against the shipped 17.5675 / 14.7325 / 13.0176):**

| | pooled corr | per-game mean | drift |
|---|---|---|---|
| as shipped | 0.1150 | 0.1169 | +1.0371 |
| σ_T = 13.3470 only | 0.1097 | 0.1119 | +0.8897 |
| both calibrated, σ_T = 13.3470 | 0.0965 | 0.0973 | +0.7866 |
| both calibrated, pooled sd(T) matched (σ_T = 13.9502) | 0.1012 | 0.1017 | +0.9060 |

(The last row's σ_T is solved so the JOINT's — post-floor-masking — pooled
Var(T) matches the realised unconditional Var(total); solving against the raw
total marginal alone, ignoring the floor, gives a materially different
σ_T = 13.2813 and a visibly worse match to the other three rows, which is why
the post-floor version is the one reported.) These numbers track the review's
figures for this table to 3–4 decimals (row 3 here reads 0.0965/0.0973/+0.7866
against 0.0965/0.0972/+0.7863; row 4 here reads σ_T = 13.9502 against 13.9488,
0.1012/0.1017/+0.9060 against 0.1011/0.1016/+0.9053 — differences at the
noise floor of independent calibration solves, not a disagreement worth
chasing further).

**Finding B survives, at a smaller margin than the uncorrected numbers
implied.** Using pooled corr and the confirmed bootstrap sd (0.0127): the
AS-SHIPPED gap over the realised 0.0745 is 3.19σ; under "both calibrated,
σ_T = 13.3470" it is (0.0965 − 0.0745)/0.0127 = **1.73σ**; under "both
calibrated, pooled sd(T) matched" it is (0.1012 − 0.0745)/0.0127 = **2.10σ**.
**The gap is ~1.7–2.1σ, not the 3.19σ the uncorrected numbers imply** — real,
in the same direction, but a materially smaller effect than first reported.

**Item 3's gate input, recomputed under the same calibration (TUNE, n=961,
shipped margin + σ_T=14.0459 vs both calibrated + σ_T=13.3470):** the
structural-set mass moves from **2.1089%** to **1.8415%**, and the full set
including the two sparse-TUNE values from **2.3372%** to **2.0107%** (my
reproduction of the as-shipped headline, 2.3372%, sits 0.004 points above the
entry's own 2.3329% — implementation-level rounding, not a defect; the
calibrated figure, 2.0107%, lands within 0.0005 points of the review's
2.0112%). The plan's gate is ≥0.25%, so it still fires either way, but 2.01%
is the honest number, not 2.33%.

**4. Total marginal drift, EVAL, n=5,840.** Per-game `E[T]_joint - total_line`:
**mean +1.0371**, sd 0.6076, range [0.0507, 5.3134]. Against the probe's
single-game **+0.6022**, the real number is **73% larger** — the same
mechanism as item 1: the probe's neutral game was the least-affected point in
the space, not a representative one.

**2. Team-score key numbers — this repo's first measurement of them, EVAL,
n=11,680 team-score draws (2 x 5,840 games), mean 22.3063, sd 10.2223:**

| score | 0 | 3 | 10 | 7 | 17 | 13 | 6 | 24 | 27 | 14 | 23 | 21 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| freq | 1.224% | 2.098% | 5.068% | 2.765% | 6.824% | 4.666% | 1.849% | 6.318% | 5.676% | 3.570% | 4.623% | 3.527% |
| lift | 3.39x | 3.20x | 2.68x | 2.17x | 2.00x | 1.81x | 1.69x | 1.64x | 1.62x | 1.27x | 1.19x | 0.91x |

**They are strong, as the plan expected, and 0 and 3 individually EXCEED the
margin's own headline \|3\| lift of 2.83x** against a Normal fit to the
team-score mean/sd (22.3063 / 10.2223), same convention as the margin's own
figure. **The lift is baseline-sensitive, by about ±30%, and that matters for
Task 5's gate.** Team scores have skew 0.268 against the margin's 0.077, so a
Normal is a worse local fit here than it is for margin. Review reports
local-window-baseline lifts of 2.33x (score 0) and 2.49x (score 3) — both
still below the margin's 2.83x, reversing which side of the margin's figure
the headline lift sits on. I could not independently settle on a local-window
definition that reproduced those two numbers in the time available (my own
neighbour-average attempt returns nonsense, because nearly every score near 0
is itself a legitimate scoring combination, so a "non-key local window" there
is nearly empty) — so 2.33x/2.49x are REVIEW-SOURCED here, not
independently re-derived, and are flagged as such rather than adopted as
measured fact. The qualitative point stands regardless of which baseline
wins: this headline number should not be read as decisive on its own.

**CORRECTED: `1` is arithmetically IMPOSSIBLE; `4` is merely UNOBSERVED, and
Task 5 must not treat them the same way.** A single point requires a
preceding touchdown, so no NFL sequence sums to exactly 1 — that is a
structural zero. Four is a legal score (two safeties, 2 + 2 = 4) that simply
did not occur in this sample: confirmed directly, `count(1)=0, count(2)=1,
count(4)=0, count(5)=5` of 11,680 EVAL team-score draws — safeties DO occur
(count(2)=1, count(5)=5), so 4 is reachable and only unobserved. A Task 5
gate that clamps score 4 to zero probability because this entry once called
it a "hard zero" would be encoding a sampling artifact as an arithmetic law.

**3. Mass the FLAT joint puts on team scores unreached in TUNE, n=961 games
(1,922 team-score draws).** Zero-occurrence scores in TUNE, `[0, 57]`: **{1, 2,
4, 50, 56}**. 50 and 56 are a small-sample artifact of TUNE, not a structural
zero — both occur in the wider EVAL window (3 and 9 times respectively), so
they are reported separately rather than folded into the headline:

| score | 1 | 2 | 4 | 50 | 56 |
|---|---|---|---|---|---|
| joint mass | 0.5622% | 0.6567% | 0.8866% | 0.1814% | 0.0460% |

**Mass on the structural set {1, 2, 4}: 2.1055%. Including the two sparse-TUNE
values: 2.3329%.** Both exceed the probe's single-game **1.9656%** on {1, 4,
5} — a third disagreement in the same direction as items 1 and 4, for the same
reason: TUNE's real games are not, on average, the probe's neutral one.

**5. sigma(T \| \|M\| band), conditioner = `\|spread_line\|` (pre-kickoff,
never the realised margin), by tercile:**

| | T1 (low) | T2 | T3 (high) |
|---|---|---|---|
| EVAL, n=5,840 | n=1,946, \|spread\| in [0,3], **sd 14.1161** | n=1,947, [3,6.5], **sd 14.5301** | n=1,947, [6.5,27], **sd 13.4587** |
| HOLDOUT, n=1,279 | n=426, [1,3], **sd 13.3251** | n=426, [3,6.5], **sd 14.6986** | n=427, [6.5,20.5], **sd 12.8767** |

**THE TIE-BREAK, undocumented until now.** The EVAL bands `[0,3]` / `[3,6.5]`
/ `[6.5,27]` overlap at 3 and 6.5, and the quoted n's (1,946/1,947/1,947) are
only reachable by splitting `|spread_line|` ties across the boundary by rank
— a plain `>=`/`<` value split does not land on those counts (STRICT
value-based cuts at the same tercile quantiles give n=1,189/2,584/2,067
instead, verified directly). Re-derived here with a stable sort on
`|spread_line|` and a straight rank cut at 1,946/3,893: sd **14.1158 /
14.6078 / 13.3898** — close to but not identical to this entry's own
published 14.1161 / 14.5301 / 13.4587, because the original script's specific
tie-break order (which row wins a tied `|spread_line|`) was never recorded and
is not fully recoverable from a stable sort alone. **The STRICT-quantile
variant (no tie-splitting, n=1,189/2,584/2,067) gives sd 14.2295 / 14.4202 /
13.4547 — verified directly, and matches exactly.** The non-monotone
conclusion (rises then falls) holds in every variant tried.

**AND: "flat in the same way P3b-1 found... (+0.43, flat)" was a FALSE
EQUIVALENCE — dropped.** Range (max − min) of this item's own published
sds: **1.0714 on EVAL** (verified: 14.5301 − 13.4587), and **1.8219 on
HOLDOUT** (verified: 14.6986 − 12.8767) — 2.5× and 4.2× the +0.43 spread
in `total_line`'s σ(margin)-by-tercile finding, not the same order of
magnitude. (The review quoted 1.73 for HOLDOUT; the entry's own published
numbers give 1.82. A strict-quantile reconstruction of the HOLDOUT tercile
gives range 1.7259, which is close to the review's figure — so the review's
1.73 most likely reads a different tie-break variant than the one actually
published here. Either number is 4×+ the +0.43 it was wrongly equated to, so
this does not change the conclusion.) Non-monotone is the correct and
operative finding on its own; it needed no borrowed "flatness" from a
different item to make its case.

`corr(\|spread_line\|, total) = -0.0032`, consistent with no usable
relationship. The pre-kickoff-knowable conditioner gives nothing monotone
here either; the same caution applies: an outcome-conditioned version would
very likely look cleaner and would mean nothing.

**6. Parity, EVAL, n=5,840.** Realised **P(M odd) = P(T odd) = 0.539384**,
matching the 2026-09-08 entry's theorem-exact figure. The two INDEPENDENTLY
fitted marginals do not agree: margin's shipped (tilted) PMF gives its own
odd-mass **mean 0.5333** (sd 0.0099) averaged over games at each game's own
conditions, while total's flat (untilted — nothing has been fitted yet) PMF
gives **mean 0.4999** (sd 0.00008, i.e. indistinguishable from the exactly-0.5
an untilted symmetric discretisation should give). **Drift: +0.0334** (all
four figures re-verified directly).

**CORRECTED: this is NOT evidence for "independently fitted PMFs generically
disagree" — the total side has no fit to disagree with.**
`total_distribution.py` exports only `flat_shape`; there is no fitted total
`kappa` anywhere in this repo, so "the untilted total puts 0.4999 on odd
against a realised 0.5394" is what the +0.0334 drift actually says — the
total's parity tilt is unfitted, not that two fitted models disagree. The
decomposition this drift was cited to support — parity equality holds by
theorem, the floor argument is independent of it, and the joint therefore has
to be `P(M) * P(T\|M)` rather than a coupling of two separately-fit marginals —
is still the right architecture. This specific number is just not the
evidence for it, and should not be quoted as though it were until a total
tilt actually exists to disagree with something.

**Net effect on the plan.** Every number here that has a probe counterpart
(items 1, 3 and 4) came back LARGER than the probe reported, never smaller —
the probe was optimistic about the SIZE of the effect (not, as an earlier
version of this entry claimed, because pick'em minimises the floor's bite —
see the correction above, which is not monotone in \|spread\| and does not
support that story). Tasks 2–7 should size the correction the floor needs
against the real-game-set numbers above, not the probe's, and Task 4 in
particular should treat the band-edge discontinuity above as a hazard rather
than fit a smooth term through it.

**Reproducibility.** All six of this entry's original numbers, and every
corrected or added figure above, come from an uncommitted scratchpad script,
consistent with the 2026-08-15 blend-weight-fit plan's own precedent for
report-only measurement. Task 6's `scripts/nfl_joint_fit.py` driver is where
this gap closes: it is the first COMMITTED script over this construction, and
running it should reproduce every number in this entry without a fresh
scratchpad each time.

### 2026-09-07 — the drought is 25 days, the digest was never silent, and on today's slate the stake floor is not the binding gate

Follow-up to the 2026-08-24 diagnosis on branch `claude/mlb-drought-diagnosis`.
Three of that entry's claims do not survive re-measurement, and the correction
matters because two of them would have sent a fix at the wrong target.

**1. The drought is 25 days, not 11.** Last MLB bet 2026-08-13; still none on
2026-09-07. `picks-morning.out.log` shows `[INFO] No sport data available
today. Exiting.` on every run in between.

**2. `run_daily.py` did NOT exit before the digest, and never has.** The
diagnosis said a zero-pick day "sends NOTHING" at `run_daily.py:616`. The line
immediately after that print is `_emit_digest(report)`, added by `3ffaca3`
("digest emitted on every exit path") on **2026-07-12** — a month before the
drought began and an ancestor of the diagnosis's own base commit. No
`[WARN] Telegram digest failed` and no stdout fallback appears in 25 days of
logs, so the digest was built and delivered every single day.

**The real defect is worse than silence.** `SportReport` has carried
`dropped_ev_floor`, `dropped_zero_stake` and `best_rejected_ev` since Phase 0,
and `_format_sport_line` renders all three — but the deterministic MLB path
never wrote to them. `analysis/decision.py::evaluate_moneyline` discarded gated
sides without returning anything. So the digest of 2026-08-24 read:

    MLB: 10 games, 6 odds, 0 candidates, 0 dropped EV-floor,
         0 dropped $0-stake, 0 dropped band, 0 picks

on the day a +4.36% EV bet was killed by the 1% stake floor. A zero that means
"never measured" is indistinguishable from one that means "nothing was close",
and it reads as the second. Silence prompts an investigation; a confident zero
ends one. Fixed here — see the PR for the before/after.

**3. On the 2026-09-07 slate the stake floor is not the binding gate at all.**
11 games, 7 priced, 4 with a non-abstaining alpha. Replayed offline against a
cached fetch (2 credits, one fetch, `slate_2026-09-07.pkl`):

| policy | picks | best EV on slate |
|---|---|---|
| shipped (w=0.25, floor 1.0%, EV>=3%) | 0 | **-0.26%** |
| no calibration map | 0 | -0.21% |
| floor 0.5% | 0 | -0.26% |
| floor 0.25% | 0 | -0.26% |
| **no Kelly floor at all** | **0** | -0.26% |
| w=0.40 | 0 | +4.04% |
| w=0.40 + floor 0.5% | 1 | +4.04% |
| w=0.60 | 1 | +9.88% |
| w=1.00 (pure alpha) | 2 | +21.84% |

**Not one side on the slate is +EV at the shipped weight.** Removing the Kelly
floor entirely changes nothing today. The 2026-08-24 slate, where the floor
*was* the binding gate, and this one are both real and they disagree about the
mechanism — so "lower the floor" is not a general fix for the drought, and one
slate remains not evidence. Whatever is chosen, the digest must say which gate
fired on the day, which is what the fix above delivers.

### 2026-09-07 — every MLB pick the bot has ever made is a favourite or a coin flip, and the arithmetic says it must be

Zero credits: recomputed from the 10 MLB rows in `data/bets.db::picks` using
the shipped `calculate_ev` and `kelly_fraction`. The identity
`quarter_kelly == EV / (4b)` was asserted exactly on all 10 rows, so the
"clearing a 1% floor needs `EV >= 4b`" rule is verified against the real
functions, not assumed.

| price | b | EV | qKelly | EV required | slack |
|---|---|---|---|---|---|
| -112 | 0.893 | +3.79% | 1.06% | 3.57% | +0.21% |
| -122 | 0.820 | +3.28% | 1.00% | 3.28% | **+0.01%** |
| -124 | 0.806 | +4.36% | 1.35% | 3.23% | +1.13% |
| -164 | 0.610 | +3.04% | 1.25% | 3.00% | +0.04% |
| +104 | 1.040 | +4.59% | 1.10% | 4.16% | +0.43% |
| -138 | 0.725 | +4.51% | 1.56% | 3.00% | +1.51% |
| -146 | 0.685 | +3.35% | 1.22% | 3.00% | +0.35% |
| -122 | 0.820 | +3.94% | 1.20% | 3.28% | +0.66% |
| -135 | 0.741 | +4.90% | 1.65% | 3.00% | +1.90% |
| -123 | 0.813 | +4.43% | 1.36% | 3.25% | +1.18% |

**9 of 10 are favourites. The single underdog is +104.** Every pick sits within
1.9% of its own boundary; two are within 0.05% of it.

**The model's largest EV in its entire live history is 4.90%.** Since the floor
permits `b <= EV/0.04`, that best-ever edge licenses a price no longer than
**+122**, and a typical 3.5–4.5% edge licenses **-114 to +112**:

| model EV | longest bettable price |
|---|---|
| 3.0% | -133 |
| 4.0% | +100 |
| 4.9% (best ever) | +122 |
| 6.4% | +160 — never produced |

So the shipped policy confines the bot to favourites and near-pick'ems as a
matter of arithmetic, not of taste. The Giants +160 needed 6.4%; nothing this
model has ever priced would have cleared it.

### 2026-09-07 — a 7-day scheduler outage, Aug 31 to Sep 6 — CAUSE CONFIRMED 2026-09-08: the Mac was unplugged

`picks-morning` and `nfl-capture` both jump 2026-08-30 -> 2026-09-07 with
nothing between; `digest-noon` and `close-capture` last wrote 2026-08-30.
Every job stopped and resumed together, which is the signature of the host
being off or asleep rather than of any one plist.

**Confirmed by the operator 2026-09-08: the machine was unplugged and they were
out of town, so it could not be turned back on.** Nothing in the repo is at
fault and nothing here needs fixing. Recorded so the gap is never re-diagnosed
as a code or plist failure.

It overlaps the drought window and inflates the apparent run of consecutive
zero-pick days: **6 of those days had no run at all**, so any count of
"consecutive days without a bet" spanning that window is 6 days shorter than it
looks.

**The standing consequence is capture loss, not breakage.** Production is a
single Mac with no redundancy: while it is off, nothing fetches, nothing is
captured, and none of it is backfillable — odds and closing lines are
point-in-time and no free source sells them back to us. A week away costs a
week of the dataset permanently. Worth knowing before any trip; there is no
fix short of moving the schedule off this machine, which is not planned.


### 2026-08-24 — `spread_line` is a CLOSING line, and it is published before kickoff

**Open question 2, closed.** Not by inference: `nflverse/nfldata` — the repository
that publishes the very `games.csv` that `load_schedules()` serves — publishes
`data/closing_lines.csv` and `data/initial_lines.csv` beside it. So the question
is a join.

| Comparison | n | exact | mean \|diff\| | MAE vs realised margin |
|---|---|---|---|---|
| `spread_line` vs `closing_lines.csv` (2006–2018, home SPREAD side) | 3,368 | 67.31% | 0.2295 | **10.4374** vs 10.4388 |
| `spread_line` vs `initial_lines.csv` (Westgate openers, 2021) | 272 | 6.25% | 3.3989 | **10.7812** vs 11.1949 |

Against the closing series the disagreement is a **rounding** signature — 0
(n=2,267), +0.5 (443), −0.5 (359), 91.12% within a half point, 97.15% within a
point — and predictive accuracy is identical to **0.0015 points of MAE**.
Against the opening series it disagrees 93.75% of the time by a mean of 3.40
points and is **0.41 MAE / 0.51 RMSE better**. An opening line is measurably
worse than a closing line. This one is not.

**And it is populated BEFORE kickoff.** Of 272 unplayed 2026 games, 112 carry a
`spread_line` — weeks 1–13 in full plus four week-16 games, exactly the horizon
books have posted. 27 of 28 seasons carry zero nulls; only the in-progress 2026
does. So for a completed game the stored value is the last pre-kickoff quote,
and for an upcoming game it is a live one.

Three consequences:

1. **Conditioning the margin PMF's SHAPE on the spread is legitimate** (spec
   §4.3) — it is knowable before kickoff in the backtest and in production
   alike. Conditioning the MEAN on it is not, and P3 closes that structurally.
2. **P2d's market benchmark is a hard one.** "The market is 0.57 points better
   per game" is measured against a closing line, not a soft opener. It stands.
3. **There is a train/serve skew, and it is bounded.** The backtest conditions
   on a settled close; picks-morning conditions on a line hours-to-days from
   closing. Sub-point — which is why the shape must be smooth in the
   conditioning variable rather than read off hard-edged bands.

Reproduce: `curl -sL https://raw.githubusercontent.com/nflverse/nfldata/master/data/closing_lines.csv`,
join `alt_game_id` → `game_id`, keep the row whose `side` is `home_team`, and
compare against `-line` (a favourite's own line is negative; nflverse's
`spread_line` is positive when home is favoured).

### 2026-08-24 — the key-number table includes POSTSEASON, and \|7\| has since decayed

The 2026-08-15 entry below records "2002–2025, n=6,499" without the condition
that produced it. Measured: **all six percentages reproduce exactly only with
postseason games INCLUDED.** Regular season alone is n=6,223 — |3| 14.82%,
|7| 9.08%. The gate quotes those figures, and the evaluation set
(`backtest.evaluation_games`: REG, weeks 2–18) is a different population again:

| Window | n | \|3\| | \|7\| | \|6\| | \|10\| | \|4\| | \|14\| | sd |
|---|---|---|---|---|---|---|---|---|
| 2002–2025, all game types (the notes' figure) | 6,499 | 14.94% | 9.02% | 6.22% | 5.45% | 4.95% | 4.91% | — |
| 2002–2025 REG only | 6,223 | 14.82% | 9.08% | 6.19% | 5.54% | 4.95% | 4.85% | 14.642 |
| 2002–2020 REG (shape pool) | 4,864 | 14.86% | 9.46% | 6.00% | 5.76% | 4.91% | 5.02% | 14.768 |
| 2016–2020 REG (tune era) | 1,280 | 14.22% | 9.38% | 6.56% | 4.84% | 4.30% | 5.86% | 14.231 |
| **2021–2025 REG wk≥2 — THE BENCHMARK SET** | **1,279** | **15.01%** | **7.82%** | **6.65%** | **5.00%** | **5.00%** | **4.30%** | **14.233** |

**The 7-spike fell 1.6 points, a 17% relative decline**, while |3| did not move.
A shape fitted on a long window (2002–2020, |7| = 9.46%) and checked against the
gate as originally written (9.02%) would **pass the gate while being
miscalibrated on the holdout by 1.6pp.**

So the P3 gate is restated against the window it is scored on. And distribution
shape is NOT uniformly era-stable: dispersion is (14.77 → 14.23), the |7| spike
is not. Any claim that shape tolerates more history than team strength has to be
made per-quantity, and measured.

### 2026-08-24 — σ ≈ 14.2 is the UNCONDITIONAL sd; the PMF's σ is ≈ 13.2

The 2026-08-15 entry below and spec §10.2 both record σ(margin) ≈ 14.21. That is
the sd of the **raw** margin. A PMF's σ is the sd around a **conditional mean**,
and it is smaller: market residuals (`result − spread_line`) over 1999–2020 have
sd **13.3207** (n=5,608, mean −0.0264, excess kurtosis **+0.2466**), and P2d's
own model RMSE is 13.2453.

Importing 14.21 as the PMF's σ makes every distribution **≈7% too wide**, which
understates every edge and misprices every alternate line and teaser. Recorded
because it is exactly the number a later phase lifts out of a notes file without
its conditions.

Two shape facts from the same pass, both on 1999–2020 market residuals:

- **Near-Normal tails.** Excess kurtosis +0.2466, so a Normal base needs no
  apology; a fat-tailed base is a refinement to report, not an assumption.
- **Dispersion barely moves with context; the key numbers move a lot.**
  sd(resid) by |spread| band: 13.507 (0–2.5), 13.400 (3–3.5), 12.890 (4–6.5),
  13.771 (7–9.5), 12.986 (10+) — non-monotone, range 0.88. Raw |3| frequency
  over the same bands: 14.56%, **17.90%**, 15.23%, 14.24%, **11.25%**. Spec
  §4.3's "σ is a function of the total" may not exist — sd by total band is
  13.237 / 13.102 / 13.740 / 13.103, also non-monotone. Its "key numbers matter
  less in blowout spots" plainly does.


### 2026-08-22 — every fixture was a balanced round robin, and three terms hid behind that

A systematic mutation sweep of `hfa_components` — twelve mutations, full suite
each time — found **five survivors**, and three shared one root cause: every
fixture in `tests/test_nfl_margin.py` was a round robin, so every team had the
same number of home games and `nh == na`. **The real NFL schedule gives teams 8
or 9 home games.** Three terms that differ only under an unbalanced schedule
were therefore never exercised:

| mutation | before | after |
|---|---|---|
| pooled noise: drop the `(nh-1)` weights | 1179 passed | fails |
| `sampling`: `noise/na` → `noise/nh` | 1179 passed | fails |
| `thin` guard `< 2` → `< 1` | 1179 passed | fails |
| `teams < 3` guard disabled | 1179 passed | fails |
| drop `.sort("team")` | 1179 passed | **still passes — cosmetic, not a defect** |

The other seven turned the suite red, including the ones that matter most:
dropping the square in `weight`, `/teams` instead of `/teams**2`, dropping the
`-league` centring, `sum` instead of `mean` in `observed`, a `left` join instead
of `inner`, a flipped residual sign, and dropping the away-side negation.

**The lesson generalises past this module.** A fixture that is *regular* —
balanced, symmetric, equal-sized — silently identifies terms that the real data
distinguishes. `nh` and `na` are different columns doing different jobs, and no
test could tell them apart because no test ever made them differ. Closed by one
deliberately lopsided fixture whose expected values are derived by hand in the
docstring rather than taken from the function.

### 2026-08-22 — three "raw margin" rows were quoted beside shipped ones and never reproduced

The plan's headline table carried five rows: three labelled "raw margin"
(−1.61 / −0.61 / −1.07) and two from the shipped estimator. The first three came
from the exploratory probe that motivated the phase, which decomposed the RAW
MARGIN with no finite-league correction, away-side noise, and no `var(mean u)`
term. **They do not reproduce under `hfa_components` and never could** — it
takes a residual by construction.

Nothing about them was false when measured. What was false was the table: five
rows, one header, reading as one comparable measurement. They have been removed
rather than restated, because they were a reason to look and not evidence. **An
exploratory number and a shipped number do not belong in the same table**, and
this is the third time this phase has been caught presenting a figure without
the conditions that produced it.

### 2026-08-22 — the HFA sampling term was biased, and the bias had already been measured and misread

Found by adversarial review of the finished phase, then verified independently
before acting on it.

`hfa_components.observed` is the spread of the per-team values around **their
own mean**, so what it carries is `mean(var(u_T)) − var(mean(u_T))`. `sampling`
subtracted only the first term. One game's noise enters **two** teams'
differences, so the second does not vanish, and `implied_true` came out
systematically too negative — the estimator was reporting agreement between
teams that was really the shared noise cancelling in the average.

Monte Carlo, 600 replications at sd(noise)=14 against a dictated truth of
exactly 0. The bias is `−(2/N) × sampling` at every N and every true variance:

| N | shipped bias | corrected bias |
|---|---|---|
| 6 | −39.36 | +1.83 |
| 12 | −6.63 | +0.57 |
| 32 | **−0.94** | **−0.09** |
| 32, true var 3.92 | −0.81 | +0.03 |

On the real data:

| window | shipped | corrected |
|---|---|---|
| tune | −2.143 | **−1.381** |
| holdout | −1.282 | **−0.698** |

**The decision does not move** — both stay negative, so no dynamic HFA ships
either way. The magnitude moves by 36–46%, and so does the reading: roughly 40%
of the negativity was the estimator, not the teams agreeing.

**The bias had already been measured, and written down as noise.** A probe
recorded "mean −0.708 at N=32", and the circulant test's docstring called it
noise around zero. An unbiased estimator has mean 0 there. That −0.708 *was*
this bias. Measuring with a broken instrument and keeping the conclusion — in
the phase whose entire subject is that failure. **The number that looks like
the centre of a noisy distribution is the first place to look for a bias.**

Two more from the same review:

- **Unsigned subtraction wraps.** `UInt8` predictions `[1,2,3]` against results
  `[3,2,1]` reported `mae=85.33` where the truth is 1.333 — a number, in points,
  off by 64×. An error is a signed quantity; `_errors` now casts to Float64.
  Margins are whole numbers, so an unsigned column reaching a points metric is
  not exotic.
- **`margin.py`'s module docstring cited `+0.3650997432`** for the invariance
  demonstration. That figure came from a run with pbp history from 2014; the
  canonical one is `+0.3654997776`. This phase committed, in a docstring, the
  exact unrecorded-input error it added a test to `qb.py` to prevent.

**Five guards left the entire suite green when deleted**, and now do not:
`margin.HOLDOUT_SEASONS` drifting from `fit.HOLDOUT_SEASONS` — the higher-stakes
constant, and the one that would silently stop guarding a season if P3 moves the
window; the `/2` in `league` and the `teams/(teams−1)` factor, both invisible
because every fixture had a league constant of zero and real-data residuals
average to near zero by construction; `MarginParams`' two validation branches;
and the whole of `format_points_summary`. **A fixture set that never exercises a
term protects nothing about it.**

### 2026-08-22 — the P2d leak guard could be switched off by transposing two arguments

Found by probing the finished phase. `margin.fit_scale` raises if handed a game
from the holdout window — the structural anti-leak guard the whole phase rests
on. Measured, before the fix:

    fit_scale(<games from 2023, 2024, 2025>, holdout=(2025, 2021))
      -> MarginParams(hfa=3.0, points_per_rating=39.99999999999999)

`is_between(2025, 2021)` matches nothing, so `leaked` was empty and the fit ran
on pure holdout data without a word. **`fit.assert_disjoint` already documents
and rejects exactly this** — "a guard that a typo can turn into a no-op is worse
than no guard, because it still reads like one" — and the new module reproduced
the hole one file over. **When copying a guard's shape, copy its preconditions
too.**

Two more from the same probe:

- **A null `season` was dropped by both filters and checked by neither.**
  `is_between` and `is_in` return null on a null input and `filter` drops
  null-predicate rows, so such a game was neither leak-checked nor counted.
  Measured: three games in, one with `season=None` carrying a wild result, and
  the fit returned exactly as if it were absent.
- **`backtest.require_finite` accepted non-numeric columns.** It cast to Float64
  for the *check* but returned the original series, so a Boolean scored
  `mae=1.333` off its 0/1 cast, a Datetime scored against its epoch, and a
  String of digits passed the check then died inside the subtraction with a raw
  polars error instead of this module's own message.

All three now raise, all three mutation-checked. Suite 1171 → 1174.

### 2026-08-22 — the model is 0.57 points per game behind the market

The project's first absolute-scale number. Scale fitted on 2016–2020 excluding
2020, scored once on the held-out 2021–2025 (n=1,279):

    margin = 1.8736 + 49.4637 * edge

| | MAE | RMSE |
|---|---|---|
| model | 10.3339 | 13.2453 |
| market (closing spread) | **9.7658** | **12.6160** |

Correlation reports the same gap as 0.3655 against 0.4647, which is true and
much harder to feel. One rating unit is ~49 points and sd(edge) on the holdout
is 0.1055, so the model's spread of opinion spans about **5.2 points**.

**2020 sits inside the tuning window and moves the constant.** Fitted with it
the HFA is 1.4453; excluded, 1.8736. The exclusion is on a known exogenous fact
about the tuning window — empty stadiums, HFA +0.17 that year — not on anything
seen in the holdout. `margin.EMPTY_STADIUM_SEASONS` names it.

### 2026-08-22 — home advantage does not vary by team, and two estimator defects nearly hid how much

`margin.hfa_components`, on the residual from the fitted map, with team strength
cancelled by home-mean-minus-away-mean:

| window | observed | sampling | implied true |
|---|---|---|---|
| tune 2016–2020 excl 2020 | 10.040 | 11.421 | **−1.381** |
| holdout 2021–2025 | 8.066 | 8.764 | **−0.698** |

> **Corrected later the same day.** These first read −2.143 and −1.282, from a
> `sampling` term that was itself biased. See the entry above; the conclusion
> did not move, the magnitude did.

Negative means the teams differ by **less** than sampling scatter alone would
make them. Corroborating, from probes: per-team HFA on tune predicts holdout at
r=+0.22 (n=32 teams, ~1.2 SE); the **market's own** per-team HFA is r=−0.12
tune-to-holdout, so the books carry none either; and the tune-window table ranks
**NYJ +5.34 top and NYG −7.02 bottom — same stadium.**

**Two defects in the estimator, both caught by dictating a condition rather than
waiting for one, and both of which made the answer look SMALLER than it is:**

1. **No finite-league correction.** A team's opponents average
   `(sum(h) − h_T)/(N − 1)`, not `mean(h)` — a team never plays itself. So
   `diff_T = k·h_T + mean(h)·N/(N−1)` with `k = (N−2)/(N−1)`, and every variance
   built from it is attenuated by `k²`. At N=32 that is 6.3%. On a six-team
   fixture a dictated 6.0 came back 4.8 and a dictated variance of 15.0 came
   back 9.6.
2. **The noise estimate used the away side.** A team's away residuals carry the
   spread of its **opponents'** home edges — the very quantity being measured —
   so the sampling term subtracted the signal from itself. On the zero-noise
   fixture it reported 5.625 where the truth is 0, turning a dictated 15.0 into
   9.375. Noise now comes from the home side only, pooled: a team's own home
   edge is identical across all of its home games, so that side varies by game
   noise alone.

Before the corrections the same two windows read −1.92 and −1.14, and the
holdout candidate table showed the per-team term as a tiny **improvement** at
low weights (−0.021 RMSE) inside a ±0.03 band that two coefficients invented on
the spot also occupied. Corrected, every weight is worse and worse in
proportion. **The decision would have been the same; the reason would have been
false.**

One residual bias remains and runs the safe way: strength the rating *misses*
lands in the residual as within-team scatter, so it is counted as game noise and
inflates the term that gets subtracted. Read a negative answer as conservative.

### 2026-08-22 — a decomposition of 32 team-means is far too noisy to test with a random fixture

Measured while building the test: under pure noise at N=32, single-seed
`implied_true` ranges over roughly ±8 points of variance around a mean of −0.7.
Asserting `implied_true < 0` on a seeded random fixture would be asserting that
an unbiased estimate of zero happened to land below it — a coin toss dressed as
a check, and it passes or fails on the seed. The null case is instead a
**circulant** shock pattern where every team hosts and visits the same multiset,
so `observed` is exactly 0 and `implied_true` exactly −625. Dictate the
condition; do not wait for it.

### 2026-08-22 — `spread == 0.0` cannot detect a degenerate column, and polars is why

The plan specified `sum((edge - mean)**2) == 0.0` to catch a rating that rates
every team identically. It does not fire. polars sums Float64 **pairwise**, so
the mean of three stored `0.1`s is `0.10000000000000002`, every deviation is
`-1.39e-17` rather than 0.0, and the sum of their squares is `5.78e-34`. The
slope then becomes a real division by a denormal — 0.0 when the margins happen
to be constant too, and astronomically large when they are not, either one
multiplying every edge into a price.

**Test degeneracy on the STORED values.** `backtest.correlation` already does
exactly this with `n_unique() < 2`, and it is right for exactly this reason.

### 2026-08-22 — P2c's 0.3655 depends on an input P2c never recorded

The QB layer's score depends on how much play-by-play history was loaded,
because a career average is only as long as the career you fetched. Everything
else held fixed:

| history from | tune | holdout |
|---|---|---|
| 2014 | 0.3608 | 0.3651 |
| 2010 | 0.3618 | 0.3653 |
| 2006 | 0.3615 | 0.3654 |
| **1999** | **0.3613** | **0.3655** ← what P2c recorded |

The tuning-window span, **0.0010, is comparable to the whole layer's headline
gain of +0.0013.** The state filter is history-insensitive by design and
documented as such; nothing said the QB layer was not. Now recorded as
`qb.FITTED["pbp_history_from"]`, asserted by a test, and used by
`scripts/nfl_margin_fit.py`. This is P2a's own lesson — "a measurement whose
dominant input is implicit is not a measurement" — recurring one layer up.

### 2026-08-21 — the P2c review: one latent defect that would have fabricated QB upgrades

The completed adversarial review of the QB layer found **no live correctness defect**
and confirmed point-in-time under truncation on real data — 2016-2020 adjustments
bit-identical with and without the 2021-2025 rows. It killed 27 of 42 mutations. The 15
that survived were the finding.

**The one that mattered.** `team_adjustment` computed its lag columns — the entire "QB
mix that built the rating" — on the result of a left join, **without re-sorting**. Polars
documents join output order as unspecified and free to change "across Polars versions or
even between different runs". Measured on the streaming engine, where the order does
differ: **42.6% of team-weeks got a different adjustment**, the largest by **0.1777** —
bigger than the largest legitimate adjustment in 27 seasons. KC 2023 week 9 went from
exactly 0.0, Mahomes starting as usual, to a fabricated **+0.1777** upgrade, silently.

Latent on today's eager path, armed by a polars upgrade rather than by anything in this
repo. The sort is now in `_lagged`, extracted specifically so it can be tested — inline
it was a no-op today and no test could tell whether it was there.

**The filler fixture was inert at the numerator.** `_league(weeks, qb_epa=0.0)` was never
called with a non-zero EPA, so every filler passer had `epa_sum` of exactly 0.0. That
fixed the league-mean DENOMINATOR — which is why it de-vacuumed the earlier tests — while
leaving the numerator dead. Dropping `.over("passer_player_id")` from the career sum, so
every quarterback's "career" becomes a running total across ALL passers, therefore left
all 19 tests green while taking adjustment std from 0.0106 to **1.0174 (96x)** and max
|adj| from 0.150 to **7.98**. The filler now carries real EPA, and one test pins a
hand-computed value.

**`cpoe_value` was ~4.7x off, so `cpoe_weight` was a scale knob, not a blend — and the
term has since been REBUILT and re-tested, see below.** Measured
std: `epa_value` 0.0342 against `cpoe_value` 0.0073. Raising the weight mostly SHRANK the
layer, which the grid's `scale` axis was simultaneously trying to set — so "the fit did
not want CPOE" was confounded with "the fit reduced scale". Two further unit errors in
the same three lines: `k` is a shrinkage in DROPBACKS but the denominator counted only
CPOE-bearing plays (68.5% of them), and `cpoe_value` shrank toward 0 while `epa_value`
shrank toward the league mean — real league CPOE is **+0.122**, not 0. **Rebuilt rather than dropped**, because "the fit did not want CPOE" was never a
supported finding: shrunk toward a point-in-time league CPOE (+0.1218, not zero),
converted by a measured `CPOE_TO_EPA = 0.03037`, and abstaining where there is no CPOE
at all — it does not exist in pbp before 2006 (coverage 0.000 for 1999-2005) and 35 of
the 232 QBs with 300+ dropbacks have none. That brings the two signals within **1.22x**,
so the weight is a genuine blend, and 55% of CPOE is independent of qb_epa.

Searched as its own axis over {0, 0.15, 0.3, 0.5}, **the tuning window still picks 0.0**
— declining monotonically (0.3613 / 0.3612 / 0.3609 / 0.3606) while the held-out window
rises (0.3655 / 0.3660 / 0.3664 / 0.3668). **We take the tuning window's answer.**
Selecting the weight the holdout prefers is precisely the in-sample mistake this repo has
corrected twice, and the whole spread is ±0.0013. The difference from before is that this
is now a real finding rather than a confounded one, and the axis is declared so a future
refit on more data can revisit it honestly.

Also fixed: three of four `QbParams` were unpinned while the docstring claimed
`fit.py`'s discipline — `mix_window` 8→40 and `scale` 0.5→2.0 each left the suite green.
There is a `FITTED` record and a declared grid now. `apply_to` silently discarded the
real adjustment when `states` already had a `qb_adjustment` column, and fanned the frame
out on duplicate keys. `qb_values` returned a different schema on its empty path, so
concatenating an empty result with a real one raised.

**The docstring gave two different answers to the number the phase is justified on** —
"six sevenths" and "about two thirds", 17 lines apart, from a duplicated paragraph. The
arithmetic says **five sixths** (0.83). Corrected here and in the module.

### 2026-08-21 — three P2c defects the tests caught during construction, two of which moved the number

All three were found because a test **dictated a condition** instead of hoping a fixture
produced one — the lesson this phase has now learned four times.

**1. The league mean was not point-in-time.** `league_epa` averaged the whole frame, so
appending one later week changed a quarterback's value three weeks earlier from 0.0 to
0.87. The shrinkage term `k * mean` is weighted by `1/(pn + k)`, which differs per
quarterback, so the mean does NOT cancel in the difference the adjustment takes.

**2. The mix was valued as of THEN, which made the adjustment a level.** A career average
grows as a quarterback throws, so his old values sit below his current one — and an
UNCHANGED starter drew a persistent +0.06 to +0.08 every week, exactly the double-count
that making this a difference was supposed to prevent. Valuing the trailing starters as
of NOW makes an unchanged starter cancel to exactly 0.0.

**Fixing 1 and 2 moved the honest gain from +0.0025 to +0.0013.** The earlier, better
number was partly the double-counting artefact. Recorded as the correction it is.

**3. A quarterback had a value only in weeks he actually threw**, so the projected
starter's lookup returned null and the adjustment silently became 0.0 in precisely the
benched-or-injured case the layer exists for. Values carry forward now, which is exact:
a career-to-date average over strictly-earlier dropbacks is genuinely unchanged by a week
he sat out.

**Four mutations also survived the first version of the test file** — the leaking
projection, the level-instead-of-difference, an ignored `scale`, and a row-order
tie-break — every one because the fixture had a single quarterback who therefore WAS the
league, making every value 0.0 and every assertion vacuous. The fixtures now assert they
are non-degenerate before asserting behaviour.

### 2026-08-21 — measured NFL quarterback facts

| Fact | Value |
|---|---|
| `qb_epa` nulls on dropbacks | 0.0% (1 of 222,041) |
| `cpoe` nulls on dropbacks | **31.5%** — must be counted separately |
| lead passer's share of team dropbacks | median 1.000, p10 0.939 |
| last game's starter starts again | **89.2%** (n=5,438) |
| QB value spread, p90−p10 | **0.347** EPA/dropback |
| corr(mean qb_epa, mean cpoe) | 0.819 across 175 QBs |
| lead passers with 0 prior career dropbacks | 1.2% (4.4% under 50) |

### 2026-08-21 — fit.py was right; seven mutations of it left the suite green

The completed adversarial review of the fitting module found **no holdout leak
and no live correctness defect**. The guarantee holds under direct attack:
tuning scores computed with the holdout window's observations present are
*bit-identical* to those computed with 2021-2025 deleted, and the tie-break
order the docstring claims is genuinely what happens.

What was thin was the evidence. Seven mutations left all 1,104 tests green:

| mutation | consequence |
|---|---|
| `score()` ignores the params it is handed | all 300 candidates tie; `select()` returns whichever is first in grid order — the script prints the CORRECT tune and holdout numbers **beside completely wrong parameters** |
| `score()` widens its window | the exact leak the module exists to prevent |
| `assert_disjoint` off-by-one at the holdout's LAST season | two windows sharing 2025 pass |
| `chosen = candidates[0]` — selection bypassed entirely | passed even the test named for the guarantee |
| `TUNE_SEASONS = HOLDOUT_SEASONS` | fitting on precisely the games reported |
| burn-in check deleted, or `HISTORY_FROM = 2015` | see below |
| shipped default drifts `0.0003` → `0.0005` | membership in the grid was all that was checked, and 0.0005 IS in the grid |

**The burn-in guard was the one that mattered.** Measured: at zero or one
season of burn-in the search selects `process_var=0.0005` and reports a holdout
of **0.364932** — precisely the hand-picked number this phase disavows as
holdout-peeked. At two or more it selects 0.0003 and reports 0.3642.
`MIN_BURN_IN_SEASONS = 2` sits exactly on that knife edge and is correct — but
it lived as arithmetic on two constants inside a script with **no behavioural
test at all**. It is now `fit.assert_warm()`, checked against the observations'
own earliest season, beside the constant that names it.

**Two vacuous fixtures, in a file already fixed once for exactly that.** The
central-guarantee test used `grid=(a, b)` where `a` was both the tuning winner
and the first candidate, so it could not tell "ranked by tune" from "`select()`
never ran". And every `fit()` call reaching the real `score()` used a
ONE-POINT grid, so no test ever exercised the objective with two different
parameter sets or two different windows.

**Also firing, not latent:** the script printed a line labelled "best so far"
while passing the *current* candidate's score, so the sequence was
non-monotonic and the final line **understated the winner by 0.0137**. In a
report-only script whose whole thesis is honest reporting, that is the one
number a human reads.

Fixed alongside: a degenerate candidate now LOSES rather than aborting a
four-minute search after 299 others have been priced, and `searched` reports
what was actually ranked rather than what was handed in (`FilterParams` is
frozen and value-keyed, so duplicates in a grid collapse).

**The general lesson, third time in this phase: a fixture that has to
*happen* to produce a disagreement is not a test of that disagreement.**
Dictate the condition the test claims to check.

### 2026-08-21 — a "one-time" backfill that silently doubled on its second run

Re-running `nfl_backfill.py --table depth_charts` to pick up the recovered 2001
season **appended a whole second copy beside the first**: 1,386,664 rows became
**2,810,064**, across two `snapshot_date` partitions for every season 2002-2025.
Exit code 0. Nothing failed and nothing said anything.

That is correct behaviour for the store — it is append-only and versioned by
`snapshot_date`, which is exactly what the LIVE capture needs. It is wrong for a
**baseline**, whose whole point is one reconstruction per season, and it is the
same shape as the injury count that summed every capture (693 where the truth
was 2).

Verified before cleaning up: the new snapshot was a strict superset — identical
row counts for all 24 shared seasons, identical 28 columns, plus 2001. The
superseded partitions were removed, leaving **2,745,141 rows** (2,708,405 plus
the 36,736 recovered).

The script now **refuses** to re-run a table that already has a baseline and
says why, unless `--replace` is passed — which writes the new snapshot first and
drops the superseded one only after it lands, so a failed fetch cannot destroy a
good baseline in anticipation of a run that never finished.

**The general lesson: "one-time" is a property of how a script is USED, not of
what it does.** Anything that writes to an append-only store will happily write
twice, and the second write looks exactly like the first.

### 2026-08-21 — the memory warning was not the database, and Supabase would not have fixed it

A "your system has run out of application memory" dialog prompted the question
of whether the whole store should move to Supabase. Measured first:

| | size |
|---|---|
| entire NFL store (`data/nfl`) | **33 MB** |
| `data/bets.db` | 11 MB |
| one `load_pbp(1999-2025)` frame | **2.59 GB** |
| the 8 columns the model actually reads | **0.050 GB** — 52x less |

The store is not the problem and never was. `nflreadpy` defaults to
`cache_mode="memory"`, which holds every loaded frame in a module-level dict
for 24 hours — measured, **0.80 GB of eight-season pbp still pinned after the
caller did `del df`**, against 0.00 GB on filesystem. During P2b as many as six
processes (three of mine plus three review subagents) each held a full-width
pbp frame. Six times 2.6 GB on a 16 GB machine is the whole story.

**Supabase would not have helped**, because the RAM is consumed by nflverse
frames inside the Python process, not by our store. Moving 33 MB to a network
service to fix a 2.6 GB in-process problem would have added a network
dependency, a bill, and the loss of the atomic-write and point-in-time
guarantees P1a-3 was built for — in exchange for nothing.

**The filesystem cache has a second and larger everyday effect.** A memory
cache is per-process, so every run re-downloads. Measured across two processes:
40.2 s then 35.7 s on memory, against 36.4 s then **0.5 s** on disk. Cost is
99 MB of cache for eight seasons, and a *higher* transient peak during the load
itself (1.93 GB vs 1.30 GB) because the frame is written out and read back.
Sustained retention is what compounds across processes, so the trade is right.

Also deleted, after verifying zero live references and that both were
gitignored: `data/kaggle` (1.8 GB of NBA/MLB datasets) and `data/f1_cache`
(25 MB) — both from sports that are retired or deferred, `ENABLED_SPORTS` being
`{"mlb"}`. **`data/` went from 1.9 GB to 60 MB**, with all 2,708,405 backfill
rows intact.

### 2026-08-21 — one global season floor hid a season we could have had

`scripts/nfl_backfill.py` asked every per-season table for history starting at
a single `EARLIEST_SEASON = 2002`, and the comment justifying 2002 listed the
floors of snap_counts (2013), injuries (2009) and rosters_weekly (2002) — none
of which take that code path at all, because they load their whole history in
one `seasons=True` call.

**The only table that walks season by season is `depth_charts`, and its
upstream floor is 2001.** So the constant was one year too high for the single
table it governed, and documented in terms of three tables it did not. Cost:
**36,736 rows** upstream serves and we never asked for. Verified coverage after
the fix: 1,423,400 rows across 2001-2025, up from 1,386,664 across 2002-2025.

Measured floors, nflreadpy 0.1.5, 2026-08-21 — the others are complete:

| table | upstream floor | we hold |
|---|---|---|
| depth_charts | **2001** | 2001-2025 (was 2002-2025) |
| rosters_weekly | 2002 | 2002-2025 |
| injuries | 2009 | 2009-2025 |
| snap_counts | 2012 (returns 0 rows; 2013 is the first real season) | 2013-2025 |

**The lesson is the shape, not the year: a per-table limit expressed as one
global number is only right by coincidence.**

### 2026-08-21 — the test guarding P2b's central honesty guarantee could not fail

`analysis/nfl/fit.py` exists to make it structurally impossible to choose
parameters on the games you then report. Its test for exactly that —
"the fit reports the tune winner even when the holdout prefers another" — built a
toy fixture and *hoped* the two windows would disagree. They did not: both picked
the same parameters, so the assertion compared a thing to itself, and a `fit()`
rewritten to rank by the **holdout** passed the entire 1,078-test suite.

Three more of the same shape in the same module: deleting the disjointness call
from `fit()` was green (the guard was tested directly, but nothing checked that
`fit` used it); `assert_disjoint` accepted a **backwards** window, and since
`range(2025, 2022)` is empty and an empty set overlaps nothing, the two windows
`(2025, 2021)` and `(2021, 2025)` — *the same five seasons* — passed; and a
candidate scoring **NaN won the search outright** when enumerated first, because
`max()` keeps the first element when every comparison is False, while the same
NaN enumerated last lost.

The fix for the first is the general lesson: **when a test asserts that two
things disagree, dictate the disagreement rather than hoping the fixture
produces it.** The scores are now injected, so the test fails if the ranking
ever flips.

Also measured while checking this: the **tuning** score is not as insensitive to
burn-in as the holdout is. Starting pbp at 1999 / 2010 / 2014 gives
0.358147 / 0.358146 / 0.358144, but 2015 — one season of burn-in — gives
0.356911. Two seasons is enough, one is not, and `scripts/fit_nfl_state.py` now
asserts it instead of documenting it.

### 2026-08-21 — the MLB isolation check did not scope where it claimed to

Every NFL plan since P2a has carried this command, described as scoping `analysis/` to
its top-level files:

```
git diff --stat origin/main...HEAD -- ... 'analysis/*.py'
```

It does not scope that way. **A git pathspec matches `*` across `/` by default**, so
`analysis/*.py` also matches `analysis/nfl/state.py` — and the check reports every new
NFL file as an MLB violation. Run on P2b it listed four files that are the phase's own
deliverables.

The fix is pathspec magic, which turns on pathname-aware globbing:

```
git diff --stat origin/main...HEAD -- ... ':(glob)analysis/*.py'
```

With it the check prints nothing, which is the true answer: P2b touches no MLB code.

**A check that always fires is not a check.** It is training to ignore output — the same
lesson P2a learned when its 25-iteration cap turned out to be the exit condition on every
single solve. Both look like guards and neither can fail meaningfully.

### 2026-08-21 — 0.2596 IS reproducible; the input that dominates it was never recorded

P2b began by failing to reproduce P2a's headline. `n=1,279` and the market's `0.4647`
came back exactly; the model's 0.2596 did not, at any history depth tried.

The cause matters more than the number. **`asof.ratings_as_of(df, season, week)` rates
whatever plays it is handed, and it had no production caller** — so nobody had ever
decided how much history to hand it, and that undecided argument dominates the result:

| pbp handed to the batch solve | raw | opponent-adjusted |
|---|---|---|
| full 1999-2025 | — | 0.1643 |
| rolling, current season only | — | 0.3026 |
| rolling, one prior season | — | 0.3047 |
| **fixed 2021-2025 window** | **0.2534** | **0.2596** |

The last row reproduces P2a to four decimals *including the phase table* — 0.1845 /
0.2111 / 0.3212 against the recorded 0.185 / 0.211 / 0.321. **P2a's number was never
wrong. Its window was simply never written down**: the natural thing had happened,
`load_pbp(seasons=range(2021, 2026))`, loading exactly the seasons under test.

The spread between the best and worst caller choice is **0.14 of correlation — more than
twenty times what the opponent adjustment itself bought (+0.006)**. The dominant input to
the headline was an argument nobody had chosen, and the first real caller in P3 could
have handed it full history and scored 0.1643 while believing it had 0.2596.

**The general lesson: an uncommitted measurement is not a measurement.** The number was
right and still unreproducible, because the harness lived in a shell command that was
never saved. `scripts/nfl_walkforward.py` now takes `--history` explicitly.

### 2026-08-21 — `load_schedules()` uses ERA-CORRECT team tags; `load_pbp()` does not

`load_pbp()` normalises all 27 seasons to the current franchise tag — `teams.py` records
this. `load_schedules()` does **not**: OAK appears through 2019, SD through 2016, STL
through 2015, **924 games in total**.

Joining the two therefore drops games **with no error**. It drops **zero** in 2021-2025,
which is exactly why P2a never saw it — the benchmark window dodges the trap entirely,
and any fold before 2020 would have lost a franchise silently.

`teams.canonical()` existed for precisely this and had **zero production callers** — the
same shape as P2a's dead `composite()`. `backtest.evaluation_games` is its first, and an
unrecognised tag now raises rather than shrinking the sample quietly.

### 2026-08-21 — `draft_picks` carries two traps, and the null-rate leak test catches only one

Recorded because the next person to reach for draft capital deserves to start here.

**A third abbreviation dialect.** `draft_picks.team` uses PFR tags — GNB, KAN, LVR, NOR,
NWE, SDG, SFO, TAM — none of which are in `CURRENT_FRANCHISES` or in
`LEGACY_ABBREVIATIONS`. Joining raw silently loses **8 franchises**, a quarter of the
league. So the repo now knows three dialects: pbp (current), schedules (era-correct), and
draft (PFR).

**Career-outcome columns, half of them invisible to the P1b leak test.** A 2015 pick
carries `games=108`, `probowls=1` — his whole career through 2025. P1b's empirical rule
is "100% null on unplayed rows means post-hoc", and it works for `games`, `car_av`,
`w_av` and `to`, which are all null for the 2026 class. It **misses**
`probowls`, `seasons_started`, `allpro` and `hof`, which are **zero-filled rather than
null** and so read as populated-and-safe while being pure hindsight for older classes.

**The general lesson: a null-rate leak test finds columns upstream leaves empty, not
columns upstream zero-fills.** An allowlist for this table has to be reasoned from what
is knowable on draft day, not measured.

### 2026-08-21 — the filter's `rating_var` is real but weak; do not oversell it to P4

The variance reaches steady state within about three weeks — the process noise adds back
what each update removes — and thereafter spans only ~20% across the league
(0.0063-0.0075). It does **not** shrink as the season progresses.

That is correct behaviour for a random-walk model, not a bug. But it means the variance
differentiates teams only slightly, driven by play counts and byes. P4 should size from
it knowing that, and should not expect a strong per-team uncertainty signal from this
layer. Meanwhile the rating spread itself grows through the season (sd 0.064 in week 2 to
0.091 in week 18), which is where the real information accumulates.

### 2026-08-21 — the test baseline was 1009, not the 1006 a phase brief stated

Verified on a clean tree at `main` (0d95cb0): 1009 collected and passing. The raw
`def test_` count is unchanged (895) across the last three merges, so the difference is
parametrisation and the 1006 figure was simply stale. P2b is anchored to 1009 → 1066.

### 2026-08-21 — installing from a worktree installs a STALE plist

The retiming above was not the whole story. The reinstall ALSO failed, twice, for
one reason: `scripts/install_launchd.sh` and any relative `cp scripts/launchd/...`
resolve against whatever directory the shell is in, and this repo runs development
in worktrees under `.claude/worktrees/`, each carrying its own
`scripts/launchd/`. A copy run from a stale worktree reinstalled the superseded
09:00 digest-noon, and com.amilli.nfl-futures silently did not install at all
because that branch predates the file.

Two fixes, both in the installer: it now REFUSES to run from anywhere but the
production checkout, and it DERIVES its label list from the plist files instead of
a hand-maintained array. That array had already drifted again — it omitted both
com.amilli.nfl-capture and com.amilli.nfl-futures, so `--uninstall` would have
orphaned two live NFL jobs. Its own comment warned that this is exactly what
happened to close-capture before 2026-07-17. A list that must be kept in sync
eventually is not.

**Install with one command, from anywhere:**
```
"/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/scripts/install_launchd.sh"
```

### 2026-08-21 — production was running a job the repo had already retimed

`com.amilli.digest-noon` was retimed 09:00 → 11:00 in #21 and merged. The INSTALLED
copy still fired at 09:00. The repo said one thing and the machine did another, and
nothing would have noticed.

`tests/test_launchd_plists.py` validates the plists in the repo — that they parse, that
their log paths dodge the TCC trap, that their entrypoints exist. It says nothing about
what the machine is running. Those are different questions.

Every plist here is deliberately committed-but-not-installed, because installing is a
production change for a human. **That policy only works if the gap is visible**, which
is what `scripts/check_launchd_drift.py` now reports.


### 2026-08-20 — P2a ratings: honest out-of-sample performance, and a headline that was not

**Do not quote 0.903.** The first sanity-check correlated the season-long rating against
season-long point differential over the SAME games — in-sample and near-tautological.
The unadjusted rating scores **0.9002** on that identical metric, so the number could
not distinguish the model from doing nothing.

Walk-forward (rating through week N-1 → week N margin), 2021-2025, n=1,279:

| | r |
|---|---|
| raw, no opponent adjustment | 0.2534 |
| **opponent-adjusted (shipped)** | **0.2596** |
| closing spread — market benchmark | **0.4647** |

The opponent adjustment is worth about **+0.006** over raw. Small, positive, and far
less than the marketing version implied. By phase the model improves as the sample
grows — 0.185 (wk 2-4), 0.211 (wk 5-9), 0.321 (wk 10-18) — while the market runs
0.400 / 0.428 / 0.504.

**We are ~0.20 of correlation behind the market on a pure EPA prior.** That gap is
exactly what P2b (state-space smoothing and a preseason prior), P2c (QB layer) and P2d
(dynamic HFA) exist to close. It is the honest starting line, not a failure.

### 2026-08-20 — P2a: three defects a passing test suite did not catch

**The opponent adjustment only adjusted offense.** It mutated one frame and recomputed
BOTH sides from it, so each defensive rating was derived from EPA its own previous
rating had already adjusted — a per-team self-recursion, not a schedule solve. Measured:
two defenses with identical raw allowed EPA, one having faced only elite offenses and
the other only terrible ones, came out **bit-identical**. Half of every team rating
carried no schedule information while being labelled adjusted. Now both sides are
adjusted against the other side's previous rating applied to the ORIGINAL play EPA.

**The iteration never converged inside its cap.** The 25-iteration limit was ALWAYS the
exit condition, on every season and every walk-forward week — the solve needs 27-28. A
cap that always fires is an undocumented iteration count, not a guard. Cap raised to
100, and an unconverged exit now raises rather than returning a partial answer.

**`composite()` had no production caller.** `_side` carried a copy of the formula, so
every test of `composite()` tested dead code while the live path was unguarded —
deleting the success-rate term from the live formula left the whole suite green.

Also measured: league-average early-down pass/run success rate is **0.4361** (2021-2025),
not the 0.45 originally used. It cancels exactly in `team_rating`, so it changed how an
individual split reads, not what the rating computes.


### 2026-08-20 — two leaks that a self-referential check could not see

Both found by adversarial review of P1b, both firing or near-firing.

**1. Post-game columns reached the feature vector.** `load_schedules()` has 16
columns that are 100% null across the 272 scheduled-but-unplayed games, i.e.
populated only after kickoff:

```
away_score home_score result total overtime
away_qb_id away_qb_name home_qb_id home_qb_name      <- the QB who actually played
temp wind                                            <- realised conditions, the totals leak
referee gsis nfl_detail_id pff ftn
```

The registry listed 5 of them. A vector for `2019_01_GB_CHI` priced on
2019-09-03, two days before kickoff, carried `home_qb_name='Mitch Trubisky'`,
`temp=65`, `referee='Tony Corrente'`. After the fix that vector is 23 keys, down
from 34.

**The verification that missed it was circular:** it asserted "no leaky columns
in the vector", where "leaky" was defined by the same registry the vector was
built from. It confirmed the registry matched itself. The honest check is against
what is *knowable before kickoff*, which is why the boundary is now derived from
null-rates on unplayed games rather than written by hand.

**2. Injury counts summed every capture and every week.** `read_snapshots`
returns every row at or before `ts`, and the capture job rewrites the *whole
season's* injury table daily — so the count summed them all. Measured on real
data: **693 where the truth was 2**, and rising monotonically with
days-since-capture-began, which makes it a calendar-time proxy any fit would
latch onto. Fixed by filtering to the latest snapshot plus the game's season and
week; verified stable at 2 across 1, 3, 5 and 10 daily captures.


### 2026-08-19 — a UTC/local date mismatch silently dropped rows (caught in review)

The `as_of` partition-pruning optimisation compared `snapshot_date` — a **UTC**
calendar date — against `as_of.date()`, which is the **local** date. For any
negative-offset `as_of` the date filter names an earlier day than the timestamp filter
admits, and rows vanish **with no error**.

Measured: a `2026-09-14T00:30Z` capture — Saturday 20:30 ET, exactly the
Sunday-inactives window this store exists for — disappeared when read as-of
`2026-09-13T21:00-04:00`.

Not exotic: this Mac's own local zone is **MST (-07:00)**, so
`datetime.now().astimezone()` triggers it, as does `datetime.fromisoformat` on any
Eastern kickoff time. `as_of` is normalised to UTC before both filters now.

**The general lesson:** an optimisation justified as "strictly coarser, so results are
unchanged" is a *claim about semantics*, and it needs a test that would fail if it were
false. There wasn't one — the mutant that removed the prefilter entirely stayed green.


### 2026-08-19 — two capture bugs review caught that reading did not

**`ff_rankings` was capturing the draft board.** `load_ff_rankings` defaults to
`type="draft"` — season-long fantasy draft data. Registering the zero-argument form
captured that instead of the weekly consensus, and it failed **silently WRONG rather
than silently zero**: the report read `ok ff_rankings 5,849 rows` and would have kept
reading that through Week 1 while the weekly consensus went unrecorded permanently.
`type="week"` gives 809 rows with `start_sit_grade`, `player_opponent`, `pos_rank`,
`player_ecr_delta`, `recommendation` — 19 columns the draft slice lacks.

The general lesson: **a loader default is a silent decision.** Check every default
argument on a loader whose output you are trusting, not just whether it returns rows.

**`nextgen_stats` could not keep its Tier A promise.** 42 of 605 rows carry `week=0`
and are full-season totals (verified: `week=0` attempts equal the sum over `week>0`
for 22 of 40 players exactly, the rest differing only by leaderboard qualification
minimums). A point-in-time filter of the obvious shape — `season == S and week < W` —
includes `week=0` and hands the model totals covering games played *after* the bet.
Now filtered at the loader. Unique to this table; the other six new Tier A tables have
no `week=0` rows.

### 2026-08-19 — expanded daily capture: 5.1 MB/day

Seven Tier B tables, ~9s wall time:

| table | rows | MB |
|---|---|---|
| `players` | 25,046 | 2.10 |
| `contracts` | 51,975 | 1.50 |
| `rosters_weekly` | 46,849 | 0.56 |
| `depth_charts` | 449,396 | 0.55 |
| `snap_counts` | 26,612 | 0.25 |
| `injuries` | 6,068 | 0.08 |
| `ff_rankings` | 809 | 0.08 |
| **total** | | **5.1 MB/day** (~1.9 GB/yr) |

Before dropping the `contracts` history columns this was **21.6 MB/day (7.9 GB/yr)**,
which tripped the plan's own 10 MB/day stop-and-report gate. `contracts` alone was
17.9 MB of it.


### 2026-08-18 — nflverse loader row counts: the P1a plan's storage table was wrong

Measured with the **no-arg** call form (what the capture job actually uses),
nflreadpy 0.1.5:

| Table | Plan said | Actual | Cols |
|---|---|---|---|
| `schedules` | 7,548 | 7,548 | 46 |
| `pbp` | 49,492 | 48,771 | 372 |
| `player_stats` | 18,983 | 19,422 | 150 |
| `snap_counts` | 26,615 | 26,612 | 16 |
| `rosters_weekly` | 46,579 | 46,849 | 36 |
| `depth_charts` | 37,312 | **446,130** | 12 (not 15) |
| `injuries` | (absent) | 6,068 | 16 |
| `teams` | (absent) | 36 | 16 |

Everything except `depth_charts` is within a few percent. **`depth_charts` is off by
~12×** and the plan's figure is wrong for *any* season — a completed cycle,
`load_depth_charts(seasons=[2025])`, is **554,215 rows**. nflverse publishes depth
charts at near-daily granularity (~150–220 timestamped pulls per cycle), not the
coarser cadence 37,312 implies.

**Storage conclusion still holds, though.** Twelve narrow repetitive columns compress
hard: one capture of all four Tier B tables is **1.4 MB**, against the plan's ~1.3
MB/day estimate. ~168 MB/season vs the predicted ~150 MB.

### 2026-08-18 — nflverse has TWO season-rollover rules, and mixed schemas per call form

Three things that will bite anyone touching `pipeline/nfl/`:

1. **Two rollovers.** `get_current_season()` → **2025**; `get_current_season(roster=True)`
   → **2026**. The roster variant flips on **March 15**, not the Thursday after Labor
   Day. `load_depth_charts()` resolves through the roster variant, so today it returns
   the partial, still-accumulating 2026 cycle while `injuries`/`snap_counts`/
   `rosters_weekly` return 2025. The P1a plan's whole Week-1-trap argument is built on
   the Labor Day rule and silently does not apply to depth_charts.
2. **depth_charts dropped its `season` column** from 2025 onward (2009–2024 have it as
   Int32). That is why the live store files it under the *capture* year via
   `write_snapshot()`'s missing-column fallback — the fallback working as designed, but
   it means depth_charts partitions are capture-year, not data-season.
3. **The multi-season and no-arg call forms return incompatible schemas for the same
   table.** Measured: `injuries.week` Int32 vs Float64; `rosters_weekly.jersey_number`
   **Int32 vs String**; depth_charts columns present in one form, absent in the other.
   Polars scan cast options bridge int↔float, but **nothing bridges int↔string**. This
   is why the baseline backfill lives in its own root rather than in `data/nfl/raw/` —
   mixing them made three of four tables unreadable.

### 2026-08-18 — new Odds API key IS a fresh account; production was reading the old one
**Supersedes an earlier entry that claimed the quota had not reset. That was wrong** — it
measured the main checkout, which still held the old key.

Two keys existed simultaneously:

| location | key | used | remaining |
|---|---|---|---|
| main checkout `.env` — **what launchd runs** | `...2183e2` | 479 | 21 |
| worktree `.env` — where the new key was added | `...5e49ab` | 0 | **500** |

The new key is a genuinely fresh account and email, so the leakage is gone AND the quota
is full. But it had only been written to the worktree, and **production runs from the main
checkout**, so the 07:00 job would have kept using the exhausted key. Copied across
2026-08-18; main `.env` backed up first.

Allowance now, from `analysis/budget.py`:

| | credits | days left | calls/day | mlb picks / close |
|---|---|---|---|---|
| Aug 18 | 500 | 14 | **17** | 16 / 1 |
| Sept 1 | 500 | 30 | 8 | 7 / 1 |
| Sept 9 (Week 1, ~400 left) | 400 | 22 | 9 | 8 / 1 |

MLB picks resume on the **next scheduled run** — no waiting for September.

**Gotcha to keep:** `.env` lives in the main checkout AND in each worktree, and they drift.
`config.py` calls `load_dotenv()`, which reads whichever `.env` is in the process's working
directory — so a key updated in a worktree does not reach production. Always update the
main checkout's `.env`; that is the one launchd uses.

**Watch on 2026-09-01:** the old key's quota was observed resetting on the calendar 1st
(481 remaining on Aug 1). A brand-new account may instead reset on its signup anniversary
(~the 17th). `analysis/budget.days_left_in_month()` assumes calendar-month. If remaining
does not jump to 500 on Sept 1, that assumption is wrong for this account and the pacing
math needs an anchor date.


> Numbers established from real data. Prefer these over any draft document.

### 2026-08-15 — nflverse coverage (nflreadpy 0.1.5, `load_schedules()`)
- 7,548 rows, 46 columns, seasons **1999–2026**
- `spread_line` + `total_line`: **7,344 games, 1999–2026**
- `home_moneyline` / `away_moneyline`: **5,363 games, 2006–2026** — *not* 1999
- 2026: all 272 games present, **68 already carry spread/total/ML** including Week 1
- Limitation: one line per game, no opener, no book identity

### 2026-09-08 — NFL TOTALS: the line is a close, the key numbers are weak, and spec §4.3 checks out
**Measured by P3b-1 Task 1.** All rows REG, weeks 2+, unless stated. Window
2002–2025, **n=5,840** — the filter `backtest.evaluation_games` applies. Note
this is NOT the n=6,499 of the margin key-number entry below, which used a
wider filter; the margin figures re-measured on THESE rows are |3| 15.05% and
|7| 9.09%, against 14.94% / 9.02% there, so the two are consistent.

**`total_line` is a CLOSING total.** Joined against nfldata's published
`closing_lines.csv` TOTAL rows on `alt_game_id` (n=3,368, 2006–2018): 61.70%
exact, **95.84% within a half point**, 99.44% within a point. MAE against the
realised total 10.5468 vs the closing series' own 10.5383 — a gap of 0.0085.
Same method that settled `spread_line` in P3; `total_line` was a separate
column and is now separately settled. Guarded by `tests/test_nfl_total_line.py`.

**The total key numbers this repo carried were wrong.** The P3b phase row
asserted "41, 43, 44, 47" from a draft. Measured, the eight most frequent
totals and their LIFT over a Normal of the same mean (44.6127) and sd (14.0459):

| total | 44 | 51 | 43 | 37 | 41 | 40 | 47 | 33 |
|---|---|---|---|---|---|---|---|---|
| freq | 4.01% | 3.78% | 3.66% | 3.66% | 3.65% | 3.32% | 3.24% | 2.96% |
| lift | 1.41× | 1.48× | 1.30× | 1.49× | 1.33× | 1.23× | 1.16× | 1.47× |

So the assertion named four of the top eight and missed the 2nd, 4th, 6th and
8th. **The structure is real but weak**: 1.16×–1.49×, against the margin's
**2.83×** at |3| and 1.88× at |7| on the same rows. A total has no field-goal
analogue piling mass on one value, so the tilt P3b fits should be sized for a
~1.4× effect, not a ~2.8× one.

**σ(total)** = 14.0459 (2002–2025, mean 44.6127); 13.7128 over 2021–2025
(mean 45.1102, n=1,279).

**Spec §4.3 holds only on HINDSIGHT, and P3's choice of conditioner was
right.** σ(margin) by tercile of the REALISED total is **13.1559 / 15.2109 /
15.6449**, cleanly monotone — which is what §4.3 asserts. But the realised
total is not knowable before kickoff. **Measured 2026-09-09, the usable
pre-kickoff version does NOT work**: by tercile of `total_line` σ(margin) is
**14.2951 / 14.9761 / 14.7257** — non-monotone, and a spread of only +0.43
against +2.76 for the realised total. On the holdout window alone it is
13.7955 / 14.4232 / 14.4563, equally flat.

By contrast P3's own conditioner, |`spread_line`|, gives **13.4524 / 13.8318 /
16.0506** on the same rows — monotone, +2.60. **So P3 chose the better usable
conditioner, and an earlier version of this entry saying it "conditioned on the
wrong variable" was wrong.** That claim was made on the realised total with an
explicit caveat that the pre-kickoff version was unmeasured; measuring it
reversed the conclusion. Raw correlations stay small — corr(margin, total) =
0.0184, corr(|margin|, total) = 0.0745.

The lesson is the caveat's, not the finding's: a conditioner measured on the
outcome will beat one measured on the market, every time, and mean nothing.

**PACE WAS TESTED AND REJECTED, and the evidence for it was HINDSIGHT.**
The figure first recorded here — corr(plays, total) = 0.3282, R² = 0.108 over
2015–2020 REG, n=1,536 — used **same-game** plays. That is contemporaneous, not
predictive: a high-scoring game *has* more plays, because scores stop the clock
and create possessions. It is partly reverse causation.

Measured 2026-09-09 with the only version that is knowable before kickoff —
each team's mean offensive plays over its PRIOR weeks in the season —
**corr(prior-week pace, total) = 0.0711**, a 4.6× collapse from 0.3282. Fitted
as a second predictor on the tuning window it takes a sensible +0.1563 points
per play, and on the holdout it makes the model **worse**: MAE 10.6532 against
10.5994 for efficiency alone. So the pace term does not earn its place, and
`state.FilterParams` is not disturbed.

Plays per game itself: mean 126.1, sd 9.0, p10 116, p90 137.

**The total contraction cannot see the QB layer, and now says so.**
`qb.apply_to` adds `qb_adjustment` to the collapsed `rating` column only and
never touches the four splits, which is all `backtest.total_edges` reads.
Measured 2026-09-08 over 961 real games: `total_edge` is **bit-identical** with
and without the QB layer (max |Δ| = 0.0) while the margin edge moves by up to
0.1099; `qb_adjustment` has sd 0.00708 and range [−0.0948, +0.0611], worth
about **0.37 points** of total at the fitted scale for one sd across both
teams and about 2.5 at the extremes. The margin side of this repo is state+QB;
a total built from the splits is state-only. `total_edges` now RAISES on a
table carrying a non-zero adjustment rather than discarding it silently, so
Task 7 cannot compare a state-only total against a state+QB baseline and call
it the phase's honest starting line. Distributing QB value into the splits is
a modelling decision, deferred.

### 2026-09-09 — P3b-1: the total model LOSES to the market, by half the margin model's gap
**Fitted on 2016–2020 excluding 2020, scored ONCE on 2021–2025 (REG, weeks
2–18, n=1,279).** `total = 42.3512 + 25.8638 * total_edge`, where `total_edge`
is the state's four splits contracted in the total direction — both offenses
minus both defenses. **No QB layer**: `qb.apply_to` writes only to the collapsed
`rating` column, so the splits cannot see it, and `backtest.total_edges` now
raises rather than let that asymmetry go unstated.

| | held-out MAE |
|---|---|
| efficiency only | **10.5994** |
| efficiency + pace | 10.6532 |
| **market (`total_line`)** | **10.3127** |
| constant (tuning mean) | 10.9311 |

**The model loses to the market by 0.2867 points per game.** It beats a
constant, and corr(total_edge, total) is +0.1634 held out, so the contraction
carries real signal — and corr(total_edge, `total_line`) is **+0.6912** on
tuning, which is independent evidence the sign and weighting are right, since
the market is not our residual.

**For scale: the margin model loses by 0.57 points. The total loses by 0.29.**
So the total is CLOSER to the market than the margin is — about half the gap —
which is the direction the phase was built to test. It is not a win, and
nothing here is bettable: no threshold, no Kelly, no ledger, nothing scheduled.
That is P4.

**THE SAME METHODOLOGICAL ERROR WAS MADE TWICE IN THIS PHASE, and caught both
times by the same discipline.** Both of the "important findings" that shaped
this plan were measured on the OUTCOME rather than on what is knowable before
kickoff, and both reversed when re-measured properly:

  * σ(margin) conditioned on the REALISED total is monotone (+2.76 across
    terciles); conditioned on `total_line` it is flat and non-monotone
    (+0.43). P3's |`spread_line`| gives +2.60. P3 was right.
  * corr(plays, total) is 0.3282 for SAME-GAME plays and 0.0711 for
    prior-week pace. The pace term then loses on the holdout.

Neither claim shipped, because each was recorded with the condition that
produced it and an explicit note that the usable version was untested. The
lesson is not "be careful" — it is that a predictor measured on the outcome
will beat one measured on the market every time, and mean nothing.

**First real fit, on 961 games over 2016–2019 (NOT the holdout, and NOT the
final number).** `TotalParams(base=42.3604, points_per_rating=+25.8390)`;
corr(total_edge, realised total) **+0.1646**; corr(total_edge, `total_line`)
**+0.7074** — the market agrees strongly with the contraction, which is the
independent check that its sign is right. Model MAE 10.8452 against
`total_line`'s 10.6051. Pass-only and rush-only contractions are +0.1505 and
+0.1213 independently, so no compensating sign error hides inside the sum.

**P(total odd) = P(margin odd) = 0.539384, to 0.00e+00.** Arithmetic, not a
measurement: total + margin = 2·home. Recorded because P3b's joint is built as
P(M)·P(T|M) precisely so it holds by construction — two independently fitted
marginals generically disagree on odd-mass, and then NO joint exists on the
parity-constrained lattice.


### 2026-08-15 — NFL margin key numbers (2002–2025, n=6,499)
| \|margin\| | 3 | 7 | 6 | 10 | 4 | 14 |
|---|---|---|---|---|---|---|
| freq | **14.94%** | **9.02%** | 6.22% | 5.45% | 4.95% | 4.91% |

Never use a Normal for margins. `test_margin_dist.py` must reproduce the 3 and 7 spikes.

### 2026-08-15 — HFA did NOT decline post-2020
| Era | HFA | n | sd |
|---|---|---|---|
| 2002–2010 | +2.55 | 2,386 | 14.91 |
| 2011–2019 | +2.41 | 2,365 | 14.50 |
| **2020** | **+0.17** | 265 | 14.13 |
| 2021–2025 | **+2.25** | 1,392 | 14.21 |

2020 was the anomaly (empty stadiums), not a trend. **Prior = 2.3 pts**, with an explicit
empty-stadium covariate for 2020. Any source quoting 1.5–2.0 is anchored on the poisoned
season.

### 2026-08-15 — σ(margin) ≈ 14.2, not 13.0–13.5
Modern era (2021–25) sd = **14.21**. An 8% variance understatement systematically
overprices model confidence at every line.

### 2026-08-15 — Odds API burn, measured from production logs
351 → 180 credits, Aug 7 → Aug 14. **~21 credits/day for MLB alone** = ~630/month against
a **500/month free cap**. Free tier exhausts ~**Aug 23**.

Three `get_odds()` calls/day (picks-morning, digest-noon, close-capture) ⇒ **~7 credits
per call**. The Odds API's documented `markets × regions` formula predicts 2 for our
config (`h2h,totals` × `us`). **The discrepancy is unexplained — P0a measures it.**

A low-credit **floor** guard exists (`run_daily.ODDS_CREDIT_GUARD_THRESHOLD = 50`), but:
- it is not a monthly budget and does not pace spend
- it lives in `run_daily._fetch_odds()`, so `scripts/capture_closing.py:50` and
  `monitor/line_monitor.py:85` **bypass it entirely** by calling `OddsClient.get_odds()`
  directly. The guard belongs in the client.

### 2026-08-16 — Odds API probe: books returned and true per-call cost
Measured by `scripts/probe_books.py`, one live call.

- **Cost of one `get_odds()` call: 2 credits** (`x-requests-last` header)
- Books returned: fanduel (15 games), betonlineag (15 games), lowvig (15 games),
  draftkings (15 games), betmgm (15 games), pinnacle (15 games) — 15/15 games for every
  book that appeared; caesars and pointsbet returned 0 games this call.
- Sharp books: pinnacle **PRESENT**, lowvig **PRESENT**, betonlineag **PRESENT**

The measured cost matches the documented `markets × regions` formula exactly (2 markets ×
1 region = 2, for `h2h,totals` × `us`), and all three sharp books ARE returned — the
working theory that only fanduel/draftkings appear is wrong for this call shape. The
~7-credits/call figure inferred from production logs (2026-08-15 entry above) is therefore
**not** explained by this call's markets/regions/bookmakers config; the burn must come from
elsewhere (a different call shape at capture time, an extra endpoint, or more calls/day
than assumed). Still open — not this task's scope to chase further.

### ⚠️ 2026-08-16 — at 60 credits, MLB makes NO PICKS (by design)
`60 // 16 days // 2 per call` = **1 call/day**, and `ODDS_CLOSE_RESERVE` takes it for the
CLV close capture. So `picks=0, close=1` for MLB, and the run warns loudly rather than
failing silently.

This is the reserve working as intended — capturing the close on an existing bet beats
adding one nobody can grade — but it means **picks are dark until the balance recovers to
~128 credits** (2 calls/day). Expected to resolve as soon as the second MLB bot moves off
this API key.

### 2026-08-16 — pre-merge review found two blockers I missed
Recorded because both were failures of *my* analysis, not the implementation.

1. **`ODDS_CREDIT_GUARD_THRESHOLD = 50` was NOT harmless.** The P0a plan said so
   explicitly. With pacing at ~1 call/day the balance crosses 50 while ~25 days of
   affordable spend remain, so the floor would have halted all pick generation around
   Aug 22 while `capture_closing` — which never had a floor — kept spending. Priority
   exactly inverted, month ending with credits unspent. **Deleted.**
2. **Close-capture was starved from day one — a regression.** The per-sport allowance was
   one pool taken by whoever called first; picks-morning at 07:00 always won, and
   close-capture at 15:45 got `[]`, printed "0 close snapshots stored", and raised
   nothing. CLV died silently. Before the guard existed, `capture_closing` bypassed it
   and got its odds. **Fixed with a per-phase reserve.**

Lesson worth keeping: a guard that changes *when* a resource runs out invalidates every
threshold calibrated against the old rate. Re-derive the thresholds, do not assume they
still mean what they meant.

### 2026-08-16 — P0a credit guard verified live, at zero cost
Pre-loaded the day's MLB allowance as spent, then ran `run_daily.py --dry-run`:

```
[odds] baseball_mlb <- run_daily.py:186 | call 2/1 today | 63 credits left
[odds] BUDGET REACHED for mlb — skipping fetch
```

Exit 0. Credits **63 before and after** — the blocked path makes no network call.
Weather (15 venues), bullpen (30 teams), and the calibration map all still load. This
verified the launchd entrypoint survives all eight deletions without spending a credit;
the allow-path gets verified free by the next scheduled 07:00 run.

### 2026-08-16 — per-sport apportionment fixed pre-merge (was over- AND under-spending)
Caught in the PR #8 pre-merge scan, prompted by "more sports are coming."

Independent per-sport rounding does not respect the daily total. Measured on live numbers
before the fix:

| sports | credits | affordable | granted | |
|---|---|---|---|---|
| 2 | 63 | 1 | 2 | **2× over** |
| 5 | 63 | 1 | 5 | **5× over** |
| 2 | 200 | 6 | 5 | 1 call wasted |
| 5 | 200 | 6 | 5 | 1 call wasted |

Over-spend came from flooring each allocated sport at 1 call; under-spend from plain
truncation. `apportion_calls()` now uses **largest-remainder (Hamilton) apportionment**,
which sums to exactly the affordable total in both directions. Ties break by sport name so
picks-morning and close-capture — separate processes computing this independently — cannot
disagree about who may fetch.

At very tight budgets the largest allocation wins the only affordable call and smaller
sports get nothing that day. That is correct: splitting the last call between two sports
would spend two.

### 2026-08-15 — MLB test baseline
**785 tests passing in 9.9s.** This was the regression gate for the restructure.
After P0a's additions and deletions the suite stands at **756 passing** — see the P0a
plan for the per-task walk (785 → 814 → 756).

---

## Gotchas

- **A new write inside a function makes every OLD test that calls it a writer.**
  `run_daily.build_mlb_candidates` gained the `model_evaluations` capture on
  2026-09-08. Nineteen pre-existing tests call that function and most never
  redirected `tracker.database.DB_PATH` — correctly, because before the capture
  the function did not write. Running the suite from the production checkout
  then inserted a fixture row ("Detroit Tigers vs Kansas City Royals",
  game_date 2026-08-09) into the LIVE `data/bets.db`, where the model report
  counted it and flagged the dataset as spanning MIXED calibration states.
  It hid because `insert_model_evaluation` is `INSERT OR IGNORE` on
  `(event, game_date)`: the row landed once and every later run was a silent
  no-op — **a pollution bug that only fires on its first run is worse than one
  that fires every time.** Fixed 2026-09-09 with an autouse `isolate_database`
  fixture in `tests/conftest.py`, matching how the calibration maps and credit
  budget were already isolated, plus `tests/test_db_isolation.py` which pins
  that the suite writes nothing to the real file. The lesson generalises:
  **when you add I/O to an existing function, its existing callers' tests
  become I/O tests, and none of them know it.**

- **A restored file with an OLD mtime keeps its MUTATED `.pyc`.** A mutation
  sweep that saves `f.bak`, edits `f`, runs pytest, then `shutil.move`s the
  backup back leaves the source correct but its `__pycache__` entry compiled
  from the mutated text — and CPython trusts mtime+size, so the next run
  silently imports the mutation. Bit us 2026-09-07: after a sweep mutated
  `config.py`'s `ODDS_CLOSE_RESERVE`, the restored file read `2` on disk while
  `import config` gave `1`, and every subsequent mutation was scored against
  an already-red suite — the exact "killed everything against a red baseline"
  noise this file warns about elsewhere. **Any sweep must clear
  `__pycache__` (and bump mtime) between mutations, and must assert the
  baseline is green both before AND after.** The three sweeps of 2026-09-07
  were re-run under that harness; 33/33 killed.

- **Never test a float column for degeneracy with a derived sum.** polars sums
  Float64 **pairwise**, so the mean of three stored `0.1`s is
  `0.10000000000000002` and `sum((x - mean)**2)` is `5.78e-34`, not `0.0`. A
  `spread == 0.0` guard therefore passes on a perfectly degenerate column and
  the division that follows is by a denormal. Test the STORED values —
  `n_unique() < 2` — which is what `backtest.correlation` already does. Full
  numbers under Measured facts 2026-08-22.

- **A variance decomposition over 32 team-means cannot be unit-tested with a
  random fixture.** Measured: under pure noise, single-seed `implied_true`
  spans ±8, so `assert implied_true < 0` passes or fails on the seed.
  `tests/test_nfl_margin.py` dictates a circulant shock pattern instead, giving
  an exact expected answer. **And the −0.7 that range was first reported around
  was not its centre — it was a bias in the estimator.** See Measured facts
  2026-08-22.

- **RULE (enforced, not advisory): NFL code may not read a naive clock.**
  `tests/test_nfl_utc_discipline.py` AST-scans every NFL module and FAILS the build on
  `date.today()`, `datetime.now()` without a tz, or `datetime.utcnow()`. It carries its
  own self-test proving it can fail, because at the time it was written zero modules
  violated it and a vacuous guard is worse than none. MLB is deliberately out of scope —
  its launchd jobs run on the Mac's local clock by design.

- **Why that is a rule and not a note — it had already bitten three
  times.** The store stamps `snapshot_date` from `snapshot_ts` in UTC. Compare it
  against a LOCAL `date.today()` and, in a negative-offset zone like this Mac's MST, an
  evening write stamps tomorrow. Seen in: the `as_of` partition prune (P1a-3, silently
  dropped rows), `write_snapshot`'s own date derivation (P1a-3), and the futures capture
  cadence (P2b-0, would have silently halved the preseason rate). **When a date crosses
  the store boundary, normalise to UTC on both sides.**

- **✅ FIXED — `install_launchd.sh`'s `LABELS` array no longer hand-lists jobs.**
  It once did, while `install_all()` globbed `"$PLIST_SRC_DIR"/*.plist` with no
  filtering — so the glob installed a plist the array could not see, leaving it
  **invisible to status and orphaned on uninstall**. That bit `nfl-capture`
  (measured 2026-08-20) and `close-capture` before it (2026-07-17). `LABELS` is
  now BUILT by globbing the same directory, so install, status and uninstall
  cannot disagree by construction. Verified 2026-08-24: all eight plists are
  loaded and every installed copy is byte-identical to the repo's.
  **The lesson survives the fix** — two code paths enumerating the same set by
  different means will drift, and the drift is silent in the direction that
  matters. Derive the second from the first.

- **A plist being *committed* tells you nothing about whether it is *loaded*.**
  This repo has now been wrong in both directions: notes claiming "not
  installed" for jobs that were running daily (nfl-futures and the retimed
  digest-noon, both corrected 2026-08-24), and notes claiming installed for
  jobs that were not. `launchctl list | grep amilli` is the only answer, and
  `launchctl print gui/$(id -u)/<label>` gives `runs` and `last exit code` when
  a zero-byte log leaves it ambiguous — a job that runs and prints nothing
  looks identical to a job that never fired.

- **`scripts/plan_task_diff.py` will not see a plan written by the `writing-plans`
  skill without two edits.** Its `TASK_HEADING` regex is `^##\s+Task`, so the
  skill's `### Task N` headings parse as **zero tasks** and `--list` exits 2. And
  `FENCED` only matches a code block whose first line is a `# path/to/file.py`
  comment, which the tool strips before comparing — without it, every block is
  invisible and the task reports "no file-declaring code blocks", silently
  losing the byte-for-byte check that makes three-agent review affordable.
  Fix both while writing the plan. Note `.plist` is not in the extension
  allowlist (`py|toml|cfg|ini|txt|json|md`), so plist edits stay hand-verified.

- **`data/nfl/` is gitignored, so the NFL store does NOT travel with the branch.** The
  P1a live snapshots and the 23 MB baseline backfill were written inside the
  **worktree**, not the main checkout. Production runs from the main checkout by
  absolute path, so after merging, the baseline has to be re-run there once:
  `python scripts/nfl_backfill.py`. The daily job rebuilds the live store on its own;
  the baseline will not reappear by itself.
- **Row counts in the P1a plan's storage table were measured per-season, not per-call.**
  `depth_charts` is ~12× the plan's figure. The plan's storage *conclusion* survives
  anyway (see Measured facts 2026-08-18) — but do not trust those row counts.

- **Grep predictions in plans are not evidence.** P0b-1's Task 1 predicted F1 appeared in
  three files; a trial run found **9 test failures** across three more. Task 2 then repeated
  the mistake — its pattern (`OPTIC_ODDS`) missed the lowercase attribute `optic_client` in a
  shared test fixture, costing another 5 failures. **Run the grep while writing the plan, not
  while executing it**, and grep for lowercase attribute names as well as constants.
- **A test asserting against production config is a latent breakage.** Two separate cases hit
  this: the F1 odds-band tests, and `test_active_sports_still_run_in_may` asserting
  `is_sport_in_season("soccer")` — which kept passing **vacuously** after soccer left
  `SPORT_ACTIVE_MONTHS`, because an absent sport defaults to always-in-season.

- **launchd logs must live in `~/Library/Logs/amilli/`.** TCC blocks `~/Documents`, which
  silently kills the jobs — this repo already lost five days to it.
- **Never move `run_daily.py` without a shim.** The plists invoke it by absolute path.
- **`GET /sports/` on The Odds API is FREE** (`x-requests-last: 0`, verified 2026-08-16).
  `get_remaining_credits()` can be called freely — including on every fetch.
- **The Odds API quota resets on the CALENDAR month** (500 remaining on Aug 1). Month
  arithmetic is correct for pacing; a rolling 30-day window would be wrong.
- **`nfl_data_py` is deprecated/archived.** Use `nflreadpy`. Note the old API names differ:
  `pipeline/nfl.py` called `import_schedules`, which does not exist in nflreadpy 0.1.5 —
  wrapped in a bare `except`, so it silently returned `[]` and nobody noticed.
- **`load_participation()` is dead in-season** (source died 2023; FTN provides it only
  post-postseason). Backtest-only, never a production feature.
- **FTN charting data is CC-BY-SA 4.0** and requires attribution to FTN Data via nflverse.
- **Team abbreviation churn:** OAK→LV, SD→LAC, STL→LA. Assert it in a test.
- **Bye weeks break rolling windows.** Rolling features must be game-indexed, not
  date-indexed.
- **Never create `analysis/<sport>_model.py`.** Seven existed, all against the retired LLM
  pricing path, all with zero importers — deleted 2026-08-16. `CLAUDE.md` used to instruct
  the next agent to create one; that instruction is fixed. The live pattern is
  `analysis/<sport>_alpha.py` + `analysis/decision.py`.
- **`monitor/line_monitor.py` fetches under `phase="picks"`**, so it competes with
  picks-morning for the same bucket. No launchd job runs it today, so it is manual-only —
  but scheduling it would silently contend with pick generation.
- **`scripts/calibrate_models.py` regenerated `analysis/calibration.py` from a stale
  template** that would have clobbered the live isotonic loader. Deleted 2026-08-16.
- **`run_daily.build_mlb_payload()` is orphaned** — `main()` routes MLB through
  `build_mlb_candidates()`. Only a test comment still mentions it.
- **Retracted 2026-08-15:** an earlier note claimed `pipeline/odds.py` imports
  `agents/chat_agent.py`. It does not — line 208 is a *comment* naming consumers of the
  legacy facade. There is no layering violation. Kept here because the retraction is
  cheaper than someone re-discovering the false lead.

---

## Open questions

| # | Question | Resolved by | Status |
|---|---|---|---|
| 1 | Does The Odds API free tier actually return Pinnacle? `SHARP_BOOKS` lists it but only fanduel/draftkings appear in production logs. If absent, **both bots' anchors are soft and CLV is graded against a soft close.** | 2-credit probe in **P0** | resolved 2026-08-16 — Pinnacle PRESENT |
| 2 | Is `load_schedules().spread_line` the closing or opening line? | **P3** 2026-08-24 — settled by joining nfldata's own `closing_lines.csv` and `initial_lines.csv`, which it publishes beside the `games.csv` that `load_schedules()` serves. | resolved 2026-08-24 — **CLOSING**, and published before kickoff. Agrees with the closing series 91.1% within a half point at identical accuracy (MAE 10.4374 vs 10.4388); disagrees with Westgate's openers 93.8% of the time and beats them by 0.41 MAE. See Measured facts. |
| 3 | Is `w` fittable for NFL? | Joint fit in **P4** | open — agreed worth testing 2026-08-15 |
| 5 | Is the 1% stake floor's effective 6.4%-at-+160 threshold the intended quality bar for MLB? | Count of `dropped at stake floor` vs `below EV gate` across ~2 weeks of live digests, now that PR #36 records them | open — deliberately deferred 2026-09-07 for want of a sample; see Decisions |
| 4 | Should the pre-2026 Tier B baseline be backfilled? Buys nothing for modelling (still barred from folds) but gives a diff baseline. | **P1a** | resolved 2026-08-18 — **yes, ran it.** 2,708,405 rows across 2002–2025, 23 MB, in `data/nfl/backfill/` |

---

## Phase status

| Phase | Scope | Plan | Status |
|---|---|---|---|
| P0a | Unbypassable credit guard, dead-code purge, book/cost probe | [plan](docs/superpowers/plans/2026-08-15-p0a-credit-guard-and-purge.md) | **merged + deployed** 2026-08-17 (PR #8, `344d350`) |
| P0b-1 | Retire the parked sports and the LLM pick path | [plan](docs/superpowers/plans/2026-08-17-p0b1-retire-parked-sports.md) | **complete** 2026-08-17 (842 → 825 tests) |
| P0b-2 | `src/` restructure, `run_daily.py` → `src/cli.py`, launchd plists | — | **WON'T DO** — closed 2026-08-18, see Decisions |
| P1a | Feature tiering, append-only point-in-time store, Tier B capture + schedule | [plan](docs/superpowers/plans/2026-08-17-p1a-nfl-snapshot-capture.md) | **complete** 2026-08-18 (825 → 852 tests); plist **is installed** — verified 2026-08-20, see Gotchas |
| P1a-2 | Capture surface expansion — 8 → 18 tables, 7 captured daily | [plan](docs/superpowers/plans/2026-08-18-p1a2-capture-surface-expansion.md) | **complete** 2026-08-19 (852 → 862 tests) |
| P1a-3 | Snapshot store hardening — atomic writes, honest staleness, typed empty read, partition pruning, isolated write failures | [plan](docs/superpowers/plans/2026-08-19-p1a3-snapshot-store-hardening.md) | **complete** 2026-08-19 (862 → 877 tests) |
| P1b | Feature store `as_of(game_id, ts)`, column-leak allowlist, leakage/point-in-time/import-boundary gates | [plan](docs/superpowers/plans/2026-08-20-p1b-feature-store.md) | **complete** 2026-08-20 (877 → 916 tests) |
| P1 (rest) | MLB cadence **retiming** (not a trim — see Decisions) — second pass 09:00 → 11:00 local, launchd invariant tests | [spec](docs/superpowers/specs/2026-08-20-mlb-cadence-retiming-design.md) · [plan](docs/superpowers/plans/2026-08-20-mlb-cadence-retiming.md) | **complete** 2026-08-20 (921 → 941 tests); plist **installed and live** — `digest-noon` fires at the retimed 11:00 local, verified 2026-08-24 |
| P2 | State-space team ratings, QB layer, dynamic HFA | not written | P2a–P2d complete; **dynamic HFA measured and rejected**, see Decisions 2026-08-22 |
| P2a | Opponent-adjusted EPA/SR rating core, point-in-time | [plan](docs/superpowers/plans/2026-08-20-p2a-epa-ratings-core.md) | **complete** 2026-08-20 (941 → 963 tests, rebased onto #21) |
| P2b-0 | Preseason market capture — SB futures as a Tier B market prior, + enforced UTC rule | — | **complete** 2026-08-21 (974 → 998 tests); plist **installed and live** — `nfl-futures` fires 08:15 local, verified 2026-08-24 |
| P2b | State-space estimator + preseason prior | [plan](docs/superpowers/plans/2026-08-20-p2b-state-space-ratings.md) | **complete** 2026-08-21 (1009 → 1083 tests); walk-forward **0.3642** held out vs 0.2596 batch, market 0.4647 |
| P2c | QB layer — point-in-time QB value + Tier A starter projection | [plan](docs/superpowers/plans/2026-08-21-p2c-qb-layer.md) | **complete** 2026-08-21 (1113 → 1147 tests); held out **0.3655** vs 0.3642, oracle 0.3720 |
| P2d | **Rescoped** — the points scale (MAE/RMSE + fitted edge→margin), and the measurement that says HFA is a constant | [plan](docs/superpowers/plans/2026-08-21-p2d-points-scale-and-hfa.md) | **merged** 2026-08-24 (PR #31, `5b7ffcd`) — complete 2026-08-22, 1147 → 1182 tests; holdout **10.33 MAE** vs market 9.77; dynamic HFA measured and **rejected**. Verified on `staging` before merge and on the production checkout after |
| P3 | **Rescoped to margin only** 2026-08-24 (totals → P3b) — margin PMF, CRPS/log-loss/PIT metric, and ML / spread / alt lines / teasers derived from it. Inherits P2d's fitted conditional mean (`margin.MarginParams`), which is NOT refitted | [plan](docs/superpowers/plans/2026-08-24-p3-margin-distribution.md) | **merged** 2026-08-24 (PR #33, `4015fd5`) — complete 2026-08-24, 1,182 → 1,354 tests; holdout CRPS **7.3327** vs market 7.0388, honest no-tilt 7.4314. **Gate: \|3\| passes** at 14.42% vs 15.01%; **\|7\| misses** at 9.23% vs 7.82%, inside the 95% CI so not yet a demonstrated break. The gate is a **second-read** number — the holdout was read twice, see Decisions. ML/spread consistency holds by construction |
| P3b-1 | **Total mean + total PMF**, benchmarked against `total_line`. Split out of P3b 2026-09-08 because the joint and team totals have no market to price against until a book feed exists | [plan](docs/superpowers/plans/2026-08-28-p3b-total-distribution.md) | **complete** 2026-09-09 (1,416 → 1,468 tests: 1,461 passed + 7 deselected). `total = 42.3512 + 25.8638 * total_edge`, state-only (no QB layer, enforced). Held out n=1,279: model MAE **10.5994** vs market **10.3127** — the model LOSES by 0.29, against the margin model's 0.57, so the total is closer to the market but does not beat it. **Pace tested and REJECTED** (10.6532 with it). `total_line` settled as a CLOSING total. Installs nothing, schedules nothing |
| P3b-2 | The joint `P(M)·P(T\|M)` + team totals and alt totals — what P8's SGP/correlation needs | [plan](docs/superpowers/plans/2026-09-09-p3b2-score-joint.md) | **complete** 2026-09-10 (**1,514 → 1,645** tests). **NOTE THE BASELINE: 1,514, not the 1,468 P3b-1 left** — PRs #37, #38 and #40 landed in between, and the plan was nearly written against the stale number. Seven tasks. **The joint is calibrated**: held out n=1,279, team-score CRPS **5.4450 home / 5.2373 away** against a tuning-window constant's 5.6750 / 5.5221, paired t = +4.51 / +5.77, PIT flat. **Two fitted terms were BUILT and REJECTED** on pre-registered gates — the `\|M\|`-banded conditional (flat 7.5883 vs fitted 7.5939, P(sign flip) 0.127) and the team-score tilt (P(sign flip) 0.256 / 0.292). **There is NO market benchmark for team totals**, so a constant is the only bar available and "beats a constant" is necessary, not sufficient — P3b-1's total mean, which feeds this joint, still loses to the market by 0.29. `scripts/nfl_joint_fit.py` regenerates every figure. Installs nothing, schedules nothing, prices nothing |
| P3c | **Diagnosis, not a build.** Where the 0.57-point gap to the close lives, and whether ANY subset beats it | [plan](docs/superpowers/plans/2026-09-10-p3c-where-the-gap-lives.md) | **complete** 2026-09-12 (1,645 → 1,703 tests). Fits nothing, ships no parameter. **Q1 the gap is 101.4% DISPERSION** — our \|bias\| 0.2607 beats the market's 0.5383, so there is nothing to recentre. **Q2 no concentration** — 4 of 19 levels cleared breakeven against **3.82 expected from noise**. **Q3 most wrong when disagreeing loudest** — 47.71% at [3,7). **Q4 NO SUBSET BEATS THE CLOSE** — all four frozen candidates failed, permutation p = **0.2424**, and the strongest tuning candidate REVERSED 58.59% → 43.54%. The QB-change Tier B proxy showed 50.69% vs 50.77%. Three candidates registered for 2026 forward scoring in `analysis/nfl/registration.py`; at observed rates they need 59–275 seasons |
| P4 | Devig ×4, sharp consensus, edge, staking, ledger, dashboard | not written | **NOT BUILT — gated by P3c and the gate failed.** No demonstrable edge on any subset. Revisit only if the 2026 registration fires, or if the Tier B archive changes the inputs |
| P5 | Live at 3% unit + continuous CLV grading | not written | not started |
| P6 | News triage, inactives handler, runbook | not written | not started |
| P7 | Props model, one market family at a time | not written | not started |
| P8 | Drive simulator, correlation, SGP, alt lines | not written | not started |
