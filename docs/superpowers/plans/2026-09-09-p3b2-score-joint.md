# P3b-2 — The score joint, and the dependence that turns out to be arithmetic

**Status:** written 2026-09-09 · **COMPLETE 2026-09-10**, all seven tasks, PR #41

**What actually happened, against what this plan predicted.** Recorded here
rather than by editing the estimates below, because the estimates are the
record of what was believed.

- **Tests: 1,514 → 1,645.** Per task the plan said +10/+28/+18/+14/+12/+6/+4
  (≈ +92); actual was +8/+29/+22/+20/+50/+1/+0. Task 5 ran four times its
  estimate on mutation-resistant fixtures; Task 6 ran one test against six,
  because one discipline tuple is parameterised per script and the other
  iterates internally.
- **Task 5's gate FIRED** (2.0371% unreachable mass against a 0.25% trigger),
  the tilt was built, and it was **REJECTED** on the second limb — the CRPS
  gain is not distinguishable from noise (P(sign flip) 0.256 / 0.292).
- **Task 4's `|M|`-term was also rejected** (flat 7.5883 vs fitted 7.5939).
  So this phase fitted two terms and shipped neither, which is the outcome
  Finding B predicted.
- **Six claims in THIS DOCUMENT were measured false and corrected in place** —
  see the three "Revised 2026-09-09" notes below. Three of them were the
  tautology class: Task 3's consistency assertions hold by linearity of
  expectation whatever the joint does.
- **The plan's own baseline was nearly stale.** It says 1,514 because that was
  verified at the branch point; `MASTER_NOTES` still said 1,468 at the time,
  and writing against that number would have stopped the phase under the
  test-count rule.
**Branch:** `claude/p3b-2-score-joint`
**Baseline:** **1,514 tests**, verified by running the suite at `origin/main`
(`1a3624b`) on 2026-09-09 — *not* the 1,468 the MASTER_NOTES phase-status row
carries. PRs #37, #38 and #40 landed after P3b-1 and that row is stale; Task 7
corrects it. **Re-verify before starting** — a stale baseline STOPS the phase
under the test-count rule, and this plan was nearly written against one.
**Spec:** [§4.3, §5.4](../specs/2026-08-15-nfl-bot-design.md)
**Inherits, and does not refit:** P3's `margin_pmf` + `shape_fit.shipped_shape()`,
P3b-1's `total_pmf` + `total.FITTED`, `scoring.py` (generic), `fit.assert_disjoint`

**Revised 2026-09-09, after Task 2's quality review:** the `ScoreJoint`
docstring fragment below originally claimed its margin-marginal invariant
fails on three failure modes. Measured, it fails on only one — a conditional
renormalised over the wrong axis. Per-row renormalisation makes the margin
marginal correct BY CONSTRUCTION for any reachability rule and any
conditional shape, so a floor applied to the margin instead of the total, and
a parity test written against 0 instead of against the margin, both pass the
invariant unchanged; they are caught by other tests in the same file, not by
this one. The fragment below is the corrected text, so `plan_task_diff.py
--task 2` still MATCHes; the review also added one new test (Task 2's count
below already includes it) pinning `total_pmf` as the source of truth for the
total's tilt — nothing had exercised a non-flat `TotalShape` before.

**Revised 2026-09-09, after Task 3's quality review:** the `team_total_price`
docstring fragment below originally claimed the two team-score marginals are
distinguished because "home scores more" — stated as a blanket fact rather
than a conditional one. Measured, it is false for any game with a road
favourite (roughly half of them), where `E[away] > E[home]`; the true
statement is that the marginals differ whenever `margin_mean != 0`, in the
direction of the favourite, home or away. The surrounding argument — why a
margin-mean-zero fixture cannot catch a `side` swap — did not depend on the
false generalisation and is unchanged. The fragment below is the corrected
text, so `plan_task_diff.py --task 3` still MATCHes.

**Revised 2026-09-09, after Task 1's quality review:** the `fit_conditional_bands`
docstring fragment in Task 4 originally cited `corr(|M|, T) = +0.0918` as the
lattice-induced dependence — the probe's single-neutral-game number. Task 1
measured this properly across the real game set and a quality review then
corrected it further: the pooled figure is **+0.1150 as shipped** and
**+0.1011 pooled with both marginals calibrated**, against a realised
**+0.0745** (bootstrap sd 0.0127, 95% CI [0.0502, 0.0992]) — a gap of roughly
**1.7-2.1 sigma**, marginal rather than settled. The fragment below is the
corrected text, so `plan_task_diff.py --task 4` still MATCHes. The conclusion
is unchanged and if anything stronger — the lattice over-explains the
dependence either way — but "flat is expected to win" now rests on the real,
honestly-uncertain number rather than the probe's.

---

## What this phase is, in one paragraph

P3 shipped the margin PMF and every margin market. P3b-1 shipped the total mean
and the total PMF, and reported that the total model loses to the market by 0.29
points. P3b-2 builds the **joint over (home_score, away_score)** — the object
team totals, alternate totals and P8's SGP correlation are all integrations of —
as `P(M) · P(T | M)`, and scores its team-score marginals against realised
scores. Neither the margin PMF nor the total PMF is refitted. This phase adds
**no pricing**: no threshold, no Kelly, no ledger, no scheduled job.

---

## What the probe found — read before executing

Built the flat joint from the shipped margin and total PMFs on 2026-09-09,
before any of this was written, because the phase's premise depends on it. Three
results, one of which reverses a decision made when the phase was scoped.

**These are a PROBE, not a measurement.** They use a single neutral game —
margin mean 0.0, the neutral band of `shipped_shape()`, `flat_shape(13.7128)`
and a total mean of 45.1102 — not the game set. Task 1 measures all of it
properly across `total_games`, and **a disagreement between Task 1 and this
section stops the phase and gets reported.** The section exists to shape the
plan, not to be quoted.

### Finding A — there are TWO mechanical constraints, and the P3b plan named one

`home + away = T` and `home − away = M` give `T + M = 2·home`, so T and M share
parity. The P3b plan recorded that. It did **not** record the second constraint,
which is just as mechanical:

> **`T ≥ |M|`.** Both scores are non-negative, so a 30-point win needs a total of
> at least 30.

Both are arithmetic, not modelling choices, and both must hold in any valid
joint. The floor is the one with teeth: parity merely halves the support, while
the floor truncates asymmetrically and therefore **moves** the conditional.

### Finding B — the lattice alone OVER-explains the observed dependence

Imposing parity and the floor on *independent* marginals — that is, a conditional
that adds nothing of its own — induces a correlation between `|M|` and `T`:

| | corr(\|M\|, T) |
|---|---|
| lattice constraint alone (probe) | **+0.0918** |
| realised in the data (2026-09-08, `total_games`) | **+0.0745** |

The flat conditional is already *slightly too dependent*. So the working
hypothesis of this phase is that **the margin–total dependence is a lattice
artifact rather than a signal**, and that a fitted `|M|`-term has nothing left
to capture — or must push in the negative direction to correct an overshoot.

This is the same shape of finding as the pace term, and it gets the same
treatment: **fit the flat conditional first, test whether an `|M|`-term earns
its place on the holdout, and report BOTH numbers.** If flat wins, that is the
phase's result, not its failure.

### Finding C — the floor moves the total marginal, so "cannot disagree" is unachievable

The phase was scoped with the rule that the joint's total marginal cannot
disagree with `total_pmf`, so that one quantity has one implementation. **The
floor makes exact equality impossible**: truncating `T < |M|` and renormalising
necessarily shifts the total upward. Measured in the probe, at a neutral game:

- E[T] drifts from the given **45.1102** to **45.7124** — **+0.6022 points**.
- **0.4195%** of team-score mass lands on **1**, which is not a reachable NFL
  score. **1.9656%** lands on {1, 4, 5}, all of which are rare or impossible.

The intent survives in a form that is actually achievable, and Task 2 implements
this exact rule:

1. `total_pmf` remains the **single source of truth for the total's shape** — the
   conditional is built from it and never reimplements it.
2. Equality with `total_pmf` is asserted only on the sub-case where **the floor
   does not bind** (every margin in the support satisfies `|M| ≤ min(T)`), where
   it must hold to 1e-12.
3. Where the floor does bind, the drift is a **named, measured quantity**
   (`total_marginal_drift`), reported in Task 4 — not an unexplained discrepancy
   discovered later by someone comparing two numbers that were never the same.

The impossible-score mass in Finding C is what team totals pay for directly, so
it gets a pre-registered gate rather than a footnote — see Task 5.

---

## Measure these BEFORE fitting anything

Every figure below is either absent from *Measured facts* or present only as the
probe above. *A number reported without the conditions that produced it is not a
measurement* — earned four times in this repo now.

1. **corr(|M|, T) implied by the lattice alone**, across `total_games` rather
   than at one neutral game, against the realised +0.0745. Finding B.
2. **The team-score key numbers, which this repo has NEVER measured.** Frequency
   and lift over a Normal for every team score. Expect them strong — 0, 3, 7,
   10, 14, 17, 20, 21, 24 are structural in a way totals are not — and expect a
   hard zero at 1. The margin's |3| lift is 2.83× and the total's best is 1.49×;
   this sits somewhere, and where decides Task 5.
3. **The mass the flat joint puts on unreachable scores** — team-score values
   with zero occurrences in the tuning window. Gate input for Task 5.
4. **`total_marginal_drift`** — E[T] under the joint minus the mean handed to it,
   across the game set. Finding C.
5. **σ(T | |M| band), pre-kickoff-knowably.** The conditioner must be the
   *model's* |M| or the market spread, never the realised margin. This repo has
   twice measured a conditioner on the outcome and had the conclusion reverse;
   see MASTER_NOTES 2026-09-09.
6. **Realised P(M odd) and P(T odd)** on the evaluation rows, and what P3's and
   P3b-1's *independently fitted* marginals give for each. They are equal in the
   data by theorem (0.539384, to 0.00e+00); the number worth recording is the
   drift between the two fitted marginals, because removing it is the whole
   reason the decomposition is conditional.

---

## The metric: already built and generic — do not rewrite it

`scoring.py` takes `(support, probs, observed)` and is not margin-specific.
`crps`, `log_loss`, `pit_histogram`, `cdf_bracket` and `validated_distribution`
all apply to a team-score marginal unchanged.

**What this phase can and cannot claim.** Realised `home_score` and `away_score`
are in `backtest.total_games`, so team-score distributions are fully scoreable
against **reality**. They are not scoreable against a **market** — no free feed
carries team-total lines, which is what spec §5.4's "needs a book feed to price
against" actually means. Those are different claims and the phase must not blur
them: **calibration is measurable here; edge is not.**

**The honest baseline is the tuning-window empirical team-score PMF**, the way
P3b-1 quoted "constant (tuning mean) 10.9311". Never quote CRPS against the
model's own mean: that ratio is 0.7071 as arithmetic and means nothing.

---

## The leak surface, and why neither previous guard transfers

P3's guard was reflection equivariance — a `MarginShape` has no field for
direction. P3b-1's was translation equivariance plus line-invariance — a
`TotalShape` has no field for level. **Neither is the live risk here**, because
this phase fits no location at all: both means arrive from `margin.predict()`
and `total.predict()`, already guarded upstream.

The risk specific to this phase is that the joint **silently stops being a
joint** — that its margin marginal drifts from the margin PMF it was built from,
which would mean the moneyline priced off `markets.py` and the moneyline implied
by the score joint disagree, and nothing would say so.

**Structural enforcement:**

- `ScoreJoint` carries cells and probabilities and **no line field of any kind**,
  so a joint handed a market number has nowhere to put it.
- `score_joint(...)` takes both means as its own arguments, sourced only from
  `margin.predict()` / `total.predict()`.
- **Assertion form, and it is not vacuous:** the joint's margin marginal equals
  `margin_pmf` to **1e-12**. The probe reaches **1.08e-19**, so the tolerance is
  generous by seven orders of magnitude and the test still fails on a conditional
  renormalised over the wrong axis, a floor applied to the margin instead of the
  total, or a parity test written against 0 instead of against M.
- **Second assertion:** every cell satisfies `home ≥ 0`, `away ≥ 0` and
  `home + away = T`, `home − away = M`, by reconstruction rather than by
  construction — derive the scores back out and check them.

Dictate the conditions and derive the expected values by hand. Do not let a
fixture *happen* to produce them.

---

## Windows — state them, do not inherit them silently

Any fitting in this phase (Task 4's `|M|`-term, Task 5's tilt if it is built)
uses **the same windows P3b-1 used** — tuning 2016–2020 excluding 2020, holdout
2021–2025 — and calls `fit.assert_disjoint`, which is reused and not
reimplemented. The reason is that the objects being conditioned are P3's and
P3b-1's, and conditioning on a different window would make the comparison to
their reported numbers meaningless.

`EMPTY_STADIUM_SEASONS = (2020,)` is excluded for the reason `total.py` already
records.

---

## Tasks

Estimates are per task and **re-verified at each**; a disagreement STOPS the
phase and gets reported. P2d's plan was wrong about its own arithmetic, P3
targeted 1,267 and finished at 1,354, and this plan's own baseline was wrong by
46 before it was checked.

Code blocks are `(fragment)` contracts — the body must appear verbatim in the
named file, and `scripts/plan_task_diff.py --task N` checks it. Docstrings are
part of the contract: they carry the reasoning a later reader needs.

---

## Task 1 — Measure the lattice, before building anything

Report-only plus one new test file. Nothing is fitted here.

Measure the six numbers named above across `backtest.total_games`, not at a
single game. Record every result in MASTER_NOTES *Measured facts* **with its
window, game-type filter and n**.

```python
# analysis/nfl/joint.py (fragment)
def lattice_cells(margin: int, totals: Sequence[int]) -> list[int]:
    """The totals reachable alongside ``margin``: same parity, and at least |margin|.

    BOTH CONDITIONS ARE ARITHMETIC, NOT MODELLING. ``total + margin = 2*home``
    forces shared parity, and both scores being non-negative forces
    ``total >= abs(margin)`` — a 30-point win cannot happen in a 20-point game.
    The P3b plan recorded the first and missed the second, and the second is the
    one with teeth: parity merely halves the support, while the floor truncates
    ASYMMETRICALLY and therefore MOVES the conditional. Measured in the probe of
    2026-09-09, that shift is +0.6022 points of expected total at a neutral game.

    One function, called by the fitter and the pricing path alike, for the reason
    `total_distribution.key_index` is a function: two implementations of one
    rule drift, and the drift is silent in the direction that matters.
    """
```

```python
# tests/test_nfl_score_lattice.py (fragment)
def test_the_floor_is_what_creates_the_dependence() -> None:
    """Parity alone induces NO correlation between |margin| and total; the floor does.

    This separates the two constraints, which is the claim Finding B rests on.
    Applying parity alone to independent marginals leaves corr(|M|, T) at zero
    because it removes exactly half the support at every margin, symmetrically.
    Adding the floor removes low totals at large |M| ONLY, which is a
    correlation by construction.

    If this test ever fails the phase's headline is wrong, so it is dictated
    rather than fitted: the fixture's expected values are derived by hand below.
    """
```

Report, side by side: lattice-implied corr(|M|, T) vs the realised +0.0745; the
team-score key-number table with lifts; the unreachable-score mass; the total
marginal drift; σ(T | |M| band) with its pre-kickoff conditioner named; and the
two parity fractions.

**Expected: 1,514 → ~1,524.**

---

## Task 2 — `ScoreJoint`, and the flat conditional

The core of the phase. `P(T | M)` is P3b-1's `total_pmf` restricted to
`lattice_cells(M, …)` and renormalised — nothing else. It adds no shape of its
own, which is the null model Task 4 tests against.

```python
# analysis/nfl/joint.py (fragment)
@dataclass(frozen=True)
class ScoreJoint:
    """P(home_score, away_score), as P(M) * P(T | M) on the parity lattice.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD, again, but the field that is
    absent is different from P3's and P3b-1's. Both means arrive already fitted
    from `margin.predict()` and `total.predict()`, so location is guarded
    upstream and there is nothing here for a shape to smuggle. What this object
    can silently lose instead is its own IDENTITY as a joint: if the margin
    marginal drifts from the `margin_pmf` it was built from, then the moneyline
    priced through `markets.py` and the moneyline implied by these scores
    disagree, and nothing anywhere says so.

    So the invariant that is TESTED is `margin_marginal()` reproducing
    `margin_pmf` to 1e-12. REVISED 2026-09-09: an earlier version of this
    docstring claimed the invariant also fails on the floor applied to the
    margin rather than the total, and on a parity test written against 0
    rather than against the margin. Measured, it does not — it PASSES both
    unchanged. The reason is general: per-row renormalisation forces every
    margin row to sum to exactly `p_margin` BY CONSTRUCTION, for ANY
    reachability rule that leaves the row with positive mass, so the
    invariant is blind to the reachability rule and to the conditional's
    shape entirely. It sees only two classes of bug — normalisation that is
    not per-row, and a home/away derivation that does not invert to the
    margin. Measured 2026-09-09: a conditional renormalised over the wrong
    axis moves the margin marginal by 0.04-0.07, against a baseline of
    1e-18 / 1e-19 — the one failure mode this invariant actually catches.
    The other two are caught elsewhere, by
    `test_score_joint_every_cell_total_is_a_lattice_cell_of_its_own_margin`
    and the odd-margin trap, not by this one. The probe of 2026-09-09 reached
    1.08e-19 on the correct implementation, so the tolerance is seven orders
    of magnitude looser than the achievable error — for the mode it does
    catch.

    THERE IS NO LINE FIELD AND NO MARKET FIELD. A joint handed a book's number
    has nowhere to put it.
    """

    home: tuple[int, ...]
    away: tuple[int, ...]
    probs: tuple[float, ...]
```

```python
# analysis/nfl/joint.py (fragment)
def score_joint(
    margin_mean: float,
    margin_shape: MarginShape,
    total_mean: float,
    total_shape: TotalShape,
) -> ScoreJoint:
    """The joint, built as P(M) * P(T | M) — NOT by coupling two marginals.

    THE DECOMPOSITION IS THE POINT, and the alternative is not merely worse but
    INFEASIBLE. Fitting `margin_pmf` and `total_pmf` independently and then
    asking for a joint with both as its marginals is unsatisfiable: T and M
    share parity as a theorem, so any valid joint has P(M odd) = P(T odd)
    exactly, and two independently fitted PMFs generically disagree about that.
    A naive coupling would normalise the contradiction away and return something
    that reads like a distribution.

    Conditioning makes parity automatic instead of a constraint to satisfy, and
    keeps P3's margin PMF as the margin marginal EXACTLY, so the two phases
    cannot disagree about the same quantity.

    THE TOTAL MARGINAL IS NOT `total_pmf`, and it cannot be. The floor truncates
    low totals at large |margin| and renormalisation pushes the rest up, so the
    total marginal is `total_pmf` SHIFTED — by +0.6022 points at a neutral game
    in the probe of 2026-09-09. `total_pmf` remains the single source of truth
    for the total's SHAPE; the drift is a measured quantity with a name, not a
    discrepancy for a later reader to trip over. See `total_marginal_drift`.
    """
```

Also ship `margin_marginal()`, `total_marginal()`, `team_marginal(side)` and
`total_marginal_drift(joint, given_mean)`.

**Expected: ~1,524 → ~1,552.**

---

## Task 3 — Team totals and alternate totals, off the one joint

Spec invariant 2: *"ML / spread / total / team totals are integrations of the
same distribution. Never separate models."* An alternate total is the same cut
at a different number, so there is **one** cut function and no second
implementation — `markets.teaser_gain` records what a second one cost when it
was tried, and why it derives from `spread_price` instead.

```python
# analysis/nfl/joint_markets.py (fragment)
def team_total_price(joint: ScoreJoint, side: str, line: float) -> SpreadPrice:
    """P(over), P(push), P(under) for one team's score at ``line``.

    REUSES `SpreadPrice` rather than defining a parallel three-way type. A push
    is not a loss here either — it is reachable at every integer line, team
    totals are quoted at integers constantly, and folding it into a loss would
    charge the model for the thing it got right.

    ``side`` is "home" or "away" and is validated rather than defaulted. A
    silent default would price the wrong team on a caller's typo, and the two
    marginals are NOT interchangeable: they differ whenever ``margin_mean !=
    0``, in the direction of the favourite — home OR away, roughly half of
    NFL games have a road favourite. That asymmetry is the only thing
    distinguishing them, which is exactly why a fixture with a margin mean of
    zero cannot catch a swap — see the fixture note.
    """
```

Consistency assertions, which hold by construction and are tested anyway because
"by construction" is a claim until something fails when it stops being true:

- `E[home] + E[away] == E[T]` and `E[home] − E[away] == E[M]`, to 1e-12.
- `total_price(joint, line)` at every line equals the cut of `total_marginal()`.
- The moneyline off `markets.moneyline(margin_marginal())` equals the moneyline
  off the joint, to 1e-12 — the cross-phase check Task 2's guard exists for.

**Expected: ~1,552 → ~1,570.**

---

## Task 4 — Score it against realised scores, and test the |M|-term

Two questions, both answered on the holdout, read **once**.

**Question 1: is the joint calibrated?** CRPS and PIT on `home_score` and
`away_score` against the tuning-window empirical team-score PMF as the baseline.
Report the total marginal drift and the unreachable-score mass measured across
the game set.

**Question 2: does an `|M|`-dependent conditional earn its place?** Finding B
says probably not — the lattice already over-explains the dependence. Fit a
banded conditional on tuning, score once on holdout, and **report both numbers
whichever way it goes.**

```python
# analysis/nfl/joint_fit.py (fragment)
def fit_conditional_bands(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
) -> BandedConditional:
    """Sigma multipliers for P(T | M), banded by |predicted margin|.

    THE NULL MODEL IS FLAT, AND FLAT IS EXPECTED TO WIN. The lattice constraint
    alone induces corr(|M|, T) = +0.1150 pooled as shipped (+0.1011 pooled,
    both marginals calibrated) in Task 1's measurement across the real game
    set, against a realised +0.0745 (bootstrap sd 0.0127) — a gap of roughly
    1.7-2.1 sigma, so a fitted term has little left to capture, and may have
    to push NEGATIVE to correct an overshoot. Anything this finds that is
    large and positive is a bug or an overfit, not a discovery.

    THE CONDITIONER IS THE PREDICTED MARGIN, NEVER THE REALISED ONE. This repo
    has twice reversed a conclusion on exactly this: sigma(margin) by tercile of
    the REALISED total is monotone (+2.76) and by tercile of `total_line` is
    flat (+0.43); corr(plays, total) is 0.3282 same-game and 0.0711 prior-week.
    A conditioner measured on the outcome beats one measured on the market every
    time, and means nothing.

    Refuses a holdout row, exactly as `margin.fit_scale` and `total.fit_scale`
    do — the structural refusal, not a filter a caller can forget.
    """
```

**Expected: ~1,570 → ~1,584.**

---

## Task 5 — The team-score tilt, GATED — build only if Task 1 says so

**Pre-registered, so it cannot be rationalised after the fact.**

**Build the tilt iff** the flat joint places **≥ 0.25%** of team-score mass on
values that occurred **zero times** in the tuning window. The probe found 0.4195%
on the score 1 alone, so this is expected to fire — but it is Task 1's
game-set measurement that decides, not the probe.

**Ship it iff** it improves held-out team-score CRPS. Built-and-rejected is a
result, recorded the way the pace term was.

The tilt is a multiplier on **team score**, indexed by the score's own value,
carrying no location and no line — the same structural form as `TotalShape`. It
is applied to the joint's cells and renormalised, which necessarily perturbs the
margin marginal; **if it does, the tilt is wrong.** The margin marginal invariant
from Task 2 is not relaxed for this task under any circumstance. A tilt that
cannot hold it is a tilt that must be applied to the conditional instead.

**If the gate does not fire, this task is skipped**, the plan records that it did
not fire, and the count below is subtracted from Task 6's baseline.

**Expected if built: ~1,584 → ~1,596. If skipped: no change.**

---

## Task 6 — The driver, and both discipline tuples

`scripts/nfl_joint_fit.py`, report-only, modelled on `scripts/nfl_total_fit.py`.
It must call `nflverse.use_shared_cache()` and be added to **BOTH** tuples:

```python
# tests/test_nfl_cache_discipline.py (fragment)
    "scripts/nfl_joint_fit.py",
```

```python
# tests/test_nfl_utc_discipline.py (fragment)
    "scripts/nfl_joint_fit.py",
```

Both lists are explicit precisely so a script missing from either is a test
failure rather than a silent gap.

**Expected: ~1,596 → ~1,602** (or ~1,584 → ~1,590 if Task 5 was skipped).

---

## Task 7 — Run it for real, promote, and correct the stale row

Run the driver. Promote fitted constants into a `FITTED` dict the way
`margin.FITTED`, `distribution.FITTED` and `total.FITTED` are pinned, with the
conditions that produced them in the comment above.

Then correct what this plan already found wrong:

- **The MASTER_NOTES phase-status row says the baseline is 1,468. It is 1,514.**
  PRs #37, #38 and #40 landed after P3b-1. Fix the row.
- Add the Decisions entry, the Measured facts from Task 1, and any review
  findings under Deferred / Owed.
- Update the P3b-2 phase-status row from "not started" with the real result.

**Expected: ~1,602 → ~1,606.**

---

## Fixture design — three traps, each specific to this phase

P3's lesson was that a symmetric fixture hides a home/away swap. P3b-1's was
that a fixture with equal offense and defense makes the margin and total
contractions numerically identical. This phase has three of its own, and every
fixture must break all three at once:

1. **A margin mean of zero makes the home and away marginals IDENTICAL**, so
   `team_total_price(joint, "home", …)` and `"away"` return the same numbers and
   a swapped side passes. Use a **lopsided margin mean**.
2. **A margin support that never reaches the total's low tail means the FLOOR
   NEVER BINDS**, so deleting `total >= abs(margin)` leaves the suite green —
   and the floor is Finding A's whole contribution. Include a fixture with a
   **large margin mean against a small total mean**, where the floor bites hard,
   and assert the drift it produces by hand.
3. **An even margin makes `t % 2 == m % 2` and `t % 2 == 0` agree**, so a parity
   test written against the wrong operand passes. The fixture must carry an
   **odd margin holding real mass**.

Note that `(t + m) % 2` and `(t - m) % 2` are *always* equal, so no fixture can
separate them — do not write a test claiming to. `scoring.odd_fraction`'s
docstring records the identical trap being caught by a mutation sweep on
2026-09-08, where a fixture could not separate "computed both" from "computed
one and reported it twice" because the equality is a theorem.

Mutation-test every guard: delete the behaviour, run the FULL suite, and if it
stays green the test is decorative.

---

## What this phase does NOT deliver

**No pricing.** No threshold, no Kelly, no ledger, no scheduled job, no plist —
those are P4. This phase ends, as P3 and P3b-1 did, with a distribution and a
measurement.

**No market edge claim on team totals or alternate totals.** Spec §5.4 marks them
"needs a book feed to price against", and there is no such feed. What this phase
*can* say is whether the joint is **calibrated against realised scores**, which
is a different and weaker claim, and it must be stated as the weaker one.

**And it does not change the finding that governs whether P4 is ever built:** the
margin model loses to the market on every distributional metric (CRPS 7.3327 vs
7.0388), and the total model loses by 0.29 points. Nothing here is a licence to
stake anything. A joint built from two models that lose to the market is a joint
that loses to the market.
