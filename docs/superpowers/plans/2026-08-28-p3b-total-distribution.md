# P3b — The total distribution, and the joint the derived markets actually need

**Status:** written 2026-08-28 · battle-tested and revised 2026-09-08
**Branch:** `claude/p3b-total-distribution-<suffix>`
**Baseline:** **1,416 tests** on `main` (1,411 passed + 5 deselected, verified from
CI at `35d19f1`, 2026-09-08). *The first draft of this plan said 1,354, read from
`171650f`; PR #36 has since added MLB work. Re-verify before starting — a stale
baseline STOPS the phase under the test-count rule.*
**Spec:** [§4.3, §4.4, §5](../specs/2026-08-15-nfl-bot-design.md)
**Inherits:** P3's `scoring.py` (the metric — generic, NOT rewritten),
`distribution.py`'s `base_probabilities`, `fit.py`'s window discipline

---

## What this phase is, in one paragraph

P3 shipped a margin PMF and every margin-derived market. P3b does the same for
the total, and then builds the **joint over (home_score, away_score)** — the
object team totals, alternate totals and SGP correlation are all integrations
of. The margin PMF is not touched, exactly as P3 did not touch P2d's mean.

---

## What battle-testing this plan found — read before executing

Three findings from adversarially re-reading the first draft. Two change tasks
materially; one changes the phase boundary.

### Finding A — the ratings carry EFFICIENCY but not PACE, and a total needs both

The first draft's headline was that `state.py` already tracks a 4-vector
(`pass_off, rush_off, pass_def, rush_def`) point-in-time, so no new rating
infrastructure is needed. **That is true for the offense/defense separation and
false as a general claim**, because of what the state does *not* carry.

```python
_OBS_SCHEMA = {..., "epa": Float64, "success_rate": Float64, "plays": UInt32}
gain = P[i, k] / (P[i, k] + params.observation_var / plays)   # state.py
```

`plays` enters **only as an update weight** — it tunes how much one week moves
the state. It is never tracked, never predicted. The four state slots are
per-play *efficiency* means. So:

- **Margin ≈ efficiency difference.** Pace very largely cancels: both teams get
  roughly the same number of drives in a game, so a slow game shrinks both
  sides' point totals and leaves the difference alone. This is why P2d's mean
  works from efficiency alone.
- **Total ≈ efficiency × pace.** Pace does *not* cancel here, it multiplies. Two
  efficient, slow teams produce a low total; the efficiency contraction alone
  cannot see that.

**So a total mean probably does need one thing the repo has not built.** Do not
resolve this by assumption in either direction — Task 2 measures it: fit the
efficiency-only contraction first, then test whether a pace term earns its
place, and report both numbers. If efficiency alone is competitive, ship it and
record that pace was tested and rejected. If it is not, the pace term is a
scoped addition, and the cheap form (a per-team rolling plays/drives estimate
computed outside the filter) is tried before anything that would disturb P2b's
fitted `FilterParams`.

**The filter is not refitted in this phase under any branch of that test.**

### Finding B — Task 4 as first drafted can be INFEASIBLE, not merely hard

`home + away = T` and `home − away = M` give `T + M = 2·home`. So T and M
**always share parity** — this is arithmetic, not a modelling choice. Therefore
in any valid joint:

> **P(M odd) = P(T odd), exactly.**

The first draft fitted `margin_pmf` (P3) and `total_pmf` (P3b) **independently**
and then asked Task 4 to build a joint whose marginals equal both to 1e-12.
Nothing in either fit constrains their odd-mass to agree, so generically it will
not, and **no such joint exists**. The task would not merely be inaccurate — it
would be unsatisfiable, and a naive implementation would silently normalise the
contradiction away.

**The fix is to change the decomposition**, not to patch the coupling. Build the
joint as

```
P(home, away)  =  P(M) · P(T | M)
```

fitting the **conditional** total-given-margin, and placing mass only on
parity-compatible T for each M. This:

- makes parity automatic rather than a constraint to satisfy;
- keeps P3's shipped `margin_pmf` as the margin marginal **exactly**, so the two
  phases cannot disagree about the same quantity — the "two implementations of
  one rule" problem `_state_frame`'s own docstring warns about;
- and puts the margin–total dependence spec §4.3 asserts (σ(margin) varies with
  the total) directly in the object being fitted, instead of bolting it on.

The unconditional `total_pmf` remains worth building — it is what the total
market is priced against — but it becomes a **marginal of the joint**, and the
plan must state which of the two is canonical. Canonical: `P(M)·P(T|M)`.

### Finding C — the phase should split, because half of it has no benchmark

Spec §5 marks team totals and alt lines *"Derived free; **needs a book feed to
price against**."* We have no such feed. So the joint and team totals can be
built but **cannot be validated against a market**, while the main total
**can** — `total_line` is in `load_schedules()` for 7,344 games.

Shipping both together buries a measurable result inside an unmeasurable one.
Split it:

| | Scope | Benchmark | Decision it informs |
|---|---|---|---|
| **P3b-1** | Total mean + total PMF (Tasks 1–3, 6, 7) | `total_line`, held out | **Does the total model beat the market?** |
| **P3b-2** | Joint `P(M)·P(T\|M)` + team totals (Tasks 4–5) | none until a book feed | Feeds P8 (SGP/correlation) |

**P3b-1 answers a question that should gate everything after it.** If the total
model loses to the market the way the margin model does, that is the single most
important fact in the project, and it should not wait behind an unbenchmarkable
joint. Run P3b-1, read the number, then decide whether P3b-2 or a
model-improvement phase comes next.

---

## Measure these BEFORE fitting anything

Every figure below is absent from *Measured facts* or present as an unsourced
claim. *A number reported without the conditions that produced it is not a
measurement* — earned three times in this repo.

1. **The total key numbers are UNMEASURED.** The P3b row asserts "41, 43, 44,
   47". *Measured facts* holds margin key numbers (2002–2025, n=6,499) and **no
   total key numbers at all** — inherited from a draft, which is what that
   section exists to stop. Expect them far weaker than the margin's |3|: totals
   have no field-goal analogue concentrating mass on one value. **If they are
   near-flat the tilt is not worth fitting, and that is a finding, not a
   failure.**
2. **Is `total_line` a closing line?** P3 settled `spread_line` as CLOSING.
   `total_line` is a **different column** and was not settled by that work. Same
   nfldata `closing_lines.csv` / `initial_lines.csv` join answers it.
3. **σ(total)**, and **σ(total | total_line band)**.
4. **corr(margin, total)**, and **σ(margin | total)** — spec §4.3's actual
   claim, never tested here (P3 conditioned σ on the *spread*). This is what
   `P(T | M)` has to capture.
5. **Realised P(M odd) and P(T odd)** on the same window — the Finding B
   quantity. They are equal in the data by construction; the number worth
   recording is how far *independently fitted* PMFs drift from it, because that
   drift is what the conditional decomposition removes.
6. **Pace dispersion** — per-team plays and drives per game, and how much of
   total variance it explains beyond efficiency. Decides Finding A.

---

## The metric: already built, and generic — do not rewrite it

`scoring.py` takes `(support, probs, observed)`. It is not margin-specific;
"margin" appears only in docstrings explaining the P2d bridge. `crps`,
`log_loss`, `pit_histogram`, `validated_distribution` all apply unchanged.

**The CRPS ladder does not transfer.** P3's CRPS shared an axis with P2d's MAE
because a point mass' CRPS *is* its MAE. There is no P2d-equivalent total MAE to
bridge to, so the headline must be quoted against the market's total PMF **and**
against a no-tilt baseline whose σ was refit by maximum likelihood — the honest
counterfactual P3 had to be corrected into using. Never quote
CRPS-beats-its-own-mean: that ratio is 0.7071 as arithmetic and means nothing.

---

## The leak surface, and why P3's guard cannot be copied

P3's guard was reflection equivariance: `MarginShape` carries only `sigma` and a
`|margin|`-indexed profile, so a shape handed the spread has **no field** in
which to express direction — and direction is the whole content of a spread's
location.

**That assertion form is vacuous for a total.** There is no direction to mirror,
so the test would pass trivially and check nothing — the decorative-guard failure
mode P2d ran 45 mutations to catch. Copying it across would be worse than having
no test, because it would look like coverage.

The leak is the same in substance: **the total's location must come from the
rating contraction, never from `total_line`.** Conditioning the *shape* on the
line is legitimate — dispersion is knowable pre-kickoff. Conditioning the *mean*
on it makes the model a market echo and makes "beats the market" meaningless.

Structural enforcement, the way `fit_scale` refuses a holdout row:

- `TotalShape` carries `sigma` and a profile indexed by the **total's own
  value** — no additive term, no offset field, no line.
- `total_pmf(mean, shape, …)` takes the mean as its own argument, sourced only
  from `total.predict()`.
- **Assertion form:** translation equivariance of the base — shifting the mean by
  δ shifts the base by exactly δ — **plus** invariance of the PMF to the market
  line under a fixed mean and band. Dictate both conditions and derive the
  expected values by hand; do not let a fixture *happen* to produce them.

---

## Windows — state them, do not inherit them silently

P3 fitted its shape on 2006–2020 and its mean on 2016–2020, both strictly before
the 2021–2025 holdout, on the argument that distribution *shape* is more stable
across eras than team strength. **The same argument applies to the total's shape
and should be re-stated, not assumed**: measure whether the total's key-number
profile is stable across that window before borrowing P3's split. Both windows
stay strictly before the holdout; `fit.assert_disjoint` is reused, not
reimplemented.

---

## Tasks

Estimates are per task and **re-verified at each**; a disagreement STOPS the
phase and gets reported. P2d's plan was wrong about its own arithmetic; P3's
target of 1,267 finished at 1,354.

Code blocks below are `(fragment)` contracts — the body must appear verbatim in
the named file, and `scripts/plan_task_diff.py --task N` checks it. Docstrings
are part of the contract: they carry the reasoning a later reader needs.

---

## Task 1 — Settle `total_line`, and measure the six numbers

Report-only plus one new network-marked test file. Nothing is fitted here.

Mirror `tests/test_nfl_closing_line.py`, which settled `spread_line` the same
way — by joining nfldata's own published `closing_lines.csv` and
`initial_lines.csv` beside the `games.csv` that `load_schedules()` serves.

```python
# tests/test_nfl_total_line.py (fragment)
@pytest.mark.network
def test_total_line_tracks_the_published_closing_series() -> None:
    """`total_line` is a CLOSING total, or this test says which it is.

    P3 settled `spread_line` (open question 2, 2026-08-24). `total_line` is a
    DIFFERENT column and that work did not settle it. It decides what the P3b
    benchmark means, so it is measured rather than inherited.
    """
```

Record every result in MASTER_NOTES *Measured facts* **with its window,
game-type filter and n** — the six numbers named in "Measure these BEFORE
fitting anything" above, including the pace dispersion that decides Finding A.

**Expected: 1,416 → ~1,428.**

---

## Task 2 — The total mean, the contraction, and the pace question

Two files. First the contraction, which needs the four splits that
`rating_edges` does not read — it reads only the collapsed `rating` scalar and
hardcodes `home − away`.

The guards in `rating_edges` (unknown team raises, duplicated team raises,
empty result raises) must not be copied into a second function. Two copies is
how one of them quietly loses a check. Factor them out and make both callers
thin wrappers, leaving `rating_edges`' signature and behaviour **exactly** as
P3 left it — its existing tests must pass unchanged.

```python
# analysis/nfl/backtest.py (fragment)
def priced_edges(
    games: pl.DataFrame,
    ratings_for,
    columns: Sequence[str],
    combine,
    name: str = "edge",
) -> pl.DataFrame:
    """``games`` with one derived column, priced before each week.

    The guards live HERE rather than in each caller: an unknown team raises, a
    team listed twice raises, a rating table missing a column raises, and a run
    that priced nothing raises. Both `rating_edges` and `total_edges` are thin
    wrappers over this, because two copies of these guards is how one of them
    quietly loses a check — the same argument `_state_frame` makes for not
    restating `team_rating`.

    ``combine(home, away)`` receives two dicts of the requested columns and
    returns one float. It is a callable rather than a column expression so the
    TOTAL contraction, which mixes both teams' offense against both teams'
    defense, can be written the way it reads.
    """
```

```python
# analysis/nfl/backtest.py (fragment)
def total_edges(games: pl.DataFrame, ratings_for) -> pl.DataFrame:
    """Add ``total_edge`` = both offenses, minus both defenses.

    NOTE THE SIGN, because it is the likeliest real bug in this phase.
    `ratings.team_rating` ADDS a team's own defense — a good defense helps that
    team WIN, and margin is what that rating feeds. For a TOTAL a good defense
    LOWERS the points, so defense enters NEGATED here. `state.run_filter`
    already stores the defensive slots negated so that positive means good, so
    what changes between the two contractions is only whether the two teams'
    defensive strength is added to the number or taken off it.

    The two contractions are NUMERICALLY IDENTICAL on a fixture whose teams
    have equal offense and defense, so any fixture for this must be lopsided on
    both axes at once — see tests.

    ``ratings_for(season, week)`` must return the four split columns, which
    `state._state_frame` already exposes point-in-time alongside `rating`.

    IT REFUSES A QB-ADJUSTED TABLE, and the refusal is the point. `qb.apply_to`
    adds `qb_adjustment` to the collapsed `rating` column ONLY — it never
    touches the four splits. So this contraction cannot see the QB layer at
    all: measured 2026-09-08 over 961 real games, `total_edge` is bit-identical
    with and without it (max |delta| = 0.0) while the margin edge moves by up
    to 0.1099. One sd of `qb_adjustment` across both teams is about 0.37 points
    at the fitted total scale, and about 2.5 at the extremes.

    That silence is the danger, not the size. The margin side of this repo is
    state+QB; a total built from the splits is state-only, and comparing the
    two as though they were the same model would misreport the phase's headline.
    So a table carrying a non-zero adjustment raises rather than quietly
    discarding it. Distributing QB value into the splits is a modelling
    decision that belongs to a task, not to this guard.
    """
```

Then the mean, mirroring `margin.py` — including its structural holdout
refusal, which is the part that must not be softened.

```python
# analysis/nfl/total.py (fragment)
@dataclass(frozen=True)
class TotalParams:
    """``total = base + points_per_rating * total_edge``.

    A conditional MEAN, not a distribution — Task 3 owes the PMF. Fitted on the
    tuning window alone; `fit_scale` raises rather than accept a holdout row,
    exactly as `margin.fit_scale` does, because a scale fitted on the games it
    is later reported on is the P2a mistake in different clothes.

    `base` rather than `hfa`: the constant here is the league's baseline
    scoring level, not a home-field term. Home advantage moves the MARGIN and
    very nearly cancels out of the total, which is the whole reason these are
    two modules and not one with a flag.
    """

    base: float
    points_per_rating: float
```

**The pace measurement is part of this task, not an afterthought.** Fit the
efficiency-only contraction, then test whether a pace term earns its place, and
**report both**. The state carries no pace — `plays` enters only as the Kalman
update weight — so if pace is needed it is computed OUTSIDE the filter as a
per-team rolling plays/drives estimate. **`FilterParams` is not refitted under
either branch.**

Report held-out MAE against `total_line`, the way P2d reported 10.3339 vs
9.7658. That number is the phase's honest starting line.

**Expected: ~1,428 → ~1,456.**

---

## Task 3 — The total PMF

```python
# analysis/nfl/total_distribution.py (fragment)
@dataclass(frozen=True)
class TotalShape:
    """Dispersion and key-number tilt for a total. Carries NO location.

    THE LEAK GUARD IS AN ABSENT FIELD, as it was in P3 — but the assertion form
    differs, and copying P3's would be worse than having no test. P3 asserted
    reflection equivariance, which for a total is VACUOUS: there is no direction
    to mirror, so it passes trivially and checks nothing.

    What must hold instead is that the LOCATION comes from `total.predict()`
    and never from `total_line`. Conditioning the SHAPE on the line is
    legitimate — dispersion is knowable before kickoff. Conditioning the MEAN
    on it makes the model a market echo, and "beats the market" then means
    nothing.

    Assertion form: translation equivariance of the base (shifting the mean by
    delta shifts the base by exactly delta), plus invariance of the PMF to the
    market line at a fixed mean and band.
    """

    sigma: float
    key_profile: tuple[float, ...]
```

Support is `0 … TOTAL_SUPPORT`, non-negative and right-skewed — **not** a
shifted copy of the margin's symmetric ±80. Reuse
`distribution.base_probabilities`; do not reimplement it.

**Expected: ~1,456 → ~1,481.**

---

## Task 6 — The driver, and both discipline tuples

`scripts/nfl_total_fit.py`, report-only, modelled on
`scripts/nfl_distribution_fit.py`. It must call `nflverse.use_shared_cache()`
and be added to **BOTH** tuples:

```python
# tests/test_nfl_cache_discipline.py (fragment)
    "scripts/nfl_total_fit.py",
```

```python
# tests/test_nfl_utc_discipline.py (fragment)
    "scripts/nfl_total_fit.py",
```

Both lists are explicit precisely so a script missing from either is a test
failure rather than a silent gap.

**Expected: ~1,481 → ~1,487.**

---

## Task 7 — Run it for real, and promote the numbers

Run the driver, promote the fitted constants into a `FITTED` dict the way
`margin.FITTED` and `distribution.FITTED` are pinned, correct every downstream
figure, and write the Decisions entry.

**Then STOP and read the result before starting P3b-2.** If the total model
loses to the market the way the margin model does, that is the most important
fact in the project and it should change what happens next.

## Fixture design — the trap specific to this phase

P3's lesson: a *symmetric* fixture hides a home/away swap. P3b's equivalent is
sharper. A fixture where both teams have **equal offense and equal defense**
makes the margin contraction and the total contraction numerically identical, so
a test passes with the two wired backwards. Worse, a fixture where offense and
defense are equal *within* a team hides the defense **sign flip** in Task 2,
which is the single most likely real bug in this phase.

Make the fixture lopsided on **both axes at once** — a high-offense/low-defense
team against a low-offense/high-defense team — so margin and total are
distinguishable numbers, and both a swapped contraction and a wrong defense sign
fail loudly. Dictate the condition; derive the expected value by hand.

Mutation-test every guard: delete the behaviour, run the FULL suite, and if it
stays green the test is decorative.

---

## What this phase does NOT deliver

No pricing. No threshold, no Kelly, no ledger, no scheduled job, no plist —
those are P4. P3b ends, as P3 did, with a distribution and a measurement.

And it does not address the finding that should govern whether P4 is ever built:
**on the margin the model loses to the market on every distributional metric** —
CRPS 7.3327 vs 7.0388, ATS log-loss 0.7117 against a coin flip's 0.6931, so the
spread price is anti-informative. P3b-1 is worth running because the totals
market is plausibly less efficient than the spread market — but **that is a
hypothesis this phase tests, not a premise it assumes**, and the honest outcome
may be that the total model also loses. Design the run so that answer is
reportable rather than embarrassing.
