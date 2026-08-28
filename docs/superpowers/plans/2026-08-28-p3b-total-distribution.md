# P3b — The total distribution, and the joint the derived markets actually need

**Status:** written 2026-08-28 · **Branch:** `claude/p3b-total-distribution-<suffix>`
**Baseline:** 1,354 tests on `main` (verified from CI at `171650f`, not assumed)
**Target:** 1,354 → ~1,470 (per-task estimates below; the contract is that the
number is re-verified at each task, not that this estimate is right)
**Spec:** [§4.3, §4.4, §5](../specs/2026-08-15-nfl-bot-design.md)
**Inherits:** P3's `scoring.py` (the metric — generic, NOT rewritten),
`distribution.py`'s `base_probabilities`, `fit.py`'s window discipline

---

## What this phase is, in one paragraph

P3 shipped a margin PMF and every margin-derived market. P3b does the same for
the total, and then builds the **joint over (home_score, away_score)** — which
is the object team totals, alternate totals, and SGP correlation are all
integrations of. The margin PMF is not touched, exactly as P3 did not touch
P2d's conditional mean.

---

## The finding that changes this phase's premise — verify it first, then act on it

MASTER_NOTES' P3b row says: *"P2 built no total MEAN, so a total distribution
today would be centred on `total_line` and price zero edge by construction."*

**The first clause is true. The implication drawn from it is wrong**, and the
plan is cheaper than the row assumes. `analysis/nfl/state.py` does not track one
number per team. It tracks **four**:

```python
x = np.zeros((len(teams), 4))        # state.py:213
_OFF, _DEF = (0, 1), (2, 3)          # state.py:67
SPLITS = pass_off, rush_off, pass_def, rush_def
```

`_state_frame` already returns all four splits **and their variances**, per
team, per week, point-in-time, alongside the collapsed `rating`. The offense /
defense separation a total needs is *already filtered and already exposed* —
`ratings.team_rating` merely contracts it to one number, and it contracts it in
the margin-relevant direction:

```python
rating = W_pass*(pass_off + pass_def) + W_rush*(rush_off + rush_def)   # ratings.py:237
```

Summing a team's own offense and defense is what makes a team's **margin**
strength. A total wants the other contraction — the two teams' offenses against
each other's defenses, **added** rather than differenced. Same state, same
filter, same fitted `FilterParams`, different linear read.

**So P3b does not need new rating infrastructure, and must not refit the
filter.** It needs a new *contraction*, a fitted edge→points scale for it, a
PMF shape, and the joint. Task 2 states this as a testable claim rather than an
assumption: if the contraction carries no signal on the tuning window, the phase
stops there and reports that, rather than proceeding to dress up a null.

---

## Measure these BEFORE fitting anything — five numbers this repo does not have

Lesson 5, earned three times: *a number reported without the conditions that
produced it is not a measurement.* Every figure below is currently either absent
from MASTER_NOTES or present as an unsourced claim.

1. **The total key numbers are UNMEASURED.** The P3b row asserts "41, 43, 44,
   47". MASTER_NOTES' *Measured facts* contains margin key numbers (2002–2025,
   n=6,499) and **no total key numbers at all**. That 41/43/44/47 is inherited
   from a draft, which is precisely what the Measured-facts section exists to
   stop. Measure them on the same window and game-type filter the margin
   numbers used, and expect them to be *far weaker* than the margin's |3| —
   totals have no field-goal analogue concentrating mass on one value.
   **If they turn out to be nearly flat, the tilt is not worth fitting, and
   that is a finding, not a failure.**

2. **Is `total_line` a closing line?** Open question 2 settled `spread_line` as
   CLOSING (P3, 2026-08-24). `total_line` is a **different column** and was not
   settled by that work. It decides what the benchmark means, and the same
   nfldata `closing_lines.csv` / `initial_lines.csv` join that answered it for
   spreads answers it here. Do not assume it inherits.

3. **σ(total).** The margin's 14.21 is recorded; the total's dispersion is not.

4. **corr(margin, total)** — and this one is load-bearing. Spec §4.3 says
   *"σ(margin) is a function of the total, not a constant."* If that is true,
   **margin and total are not independent** and the joint cannot be built by
   multiplying two marginals. P3 shipped σ conditioned on the **spread**, not
   the total, so §4.3's actual claim has never been tested in this repo.

5. **Parity.** `home + away = T` and `home − away = M` force `T` and `M` to
   share parity. Any joint that ignores this puts mass on impossible score
   pairs. Measure the realised parity split before designing around it.

---

## The metric: already built, and generic — do not rewrite it

`analysis/nfl/scoring.py` takes `(support, probs, observed)`. It is not
margin-specific; the word "margin" appears only in its docstrings explaining the
P2d bridge. `crps`, `log_loss`, `pit_histogram` and `validated_distribution` all
apply to a total PMF unchanged.

**The one thing that does not transfer is the CRPS ladder.** P3's CRPS sat on
one axis with P2d's MAE because a point mass' CRPS *is* its MAE. There is no
P2d-equivalent total MAE to bridge to, so **the total's headline CRPS must be
quoted against the market's total PMF and against a no-tilt baseline whose σ was
refit by maximum likelihood** — the honest counterfactual P3 had to be corrected
into using. Quote the model-vs-market gap. Never quote CRPS-beats-its-own-mean:
that ratio is 0.7071 as arithmetic and means nothing.

---

## The leak surface, which is NOT the same as P3's

P3's guard was reflection equivariance: `MarginShape` carries only `sigma` and a
`|margin|`-indexed profile, so a shape handed the spread has **no field** in
which to express direction, and direction is the whole content of a spread's
location. That assertion form **does not transfer to totals** — a total has no
direction to mirror, so reflection equivariance is vacuous here and would be a
decorative test.

The leak is the same in substance and needs a new structural form: **the total's
LOCATION must come from the rating contraction, never from `total_line`.**
Conditioning the *shape* on the line is legitimate (dispersion is knowable
pre-kickoff); conditioning the *mean* on it makes the model a market echo and
makes "beats the market" meaningless.

Enforce it the way `fit_scale` refuses a holdout row — structurally, not
carefully:

- `TotalShape` carries `sigma` and a **key profile indexed by the total's own
  value**, and nothing else. No additive term, no offset field, no line.
- `total_pmf(mean, shape, ...)` takes the mean as its own argument, sourced only
  from `total.predict()`.
- **The assertion form:** translation equivariance of the base — shifting the
  mean by δ shifts the base distribution by exactly δ — plus a test that
  `total_pmf` is invariant to the market line under a fixed mean and band.
  Dictate both conditions; derive the expected values by hand.

---

## Tasks

Estimates are per task and re-verified at each; a disagreement STOPS the phase
and gets reported (P2d's plan was wrong about its own arithmetic; P3's target of
1,267 finished at 1,354).

**Task 1 — Settle `total_line`, and measure the five numbers.** Report-only plus
`tests/test_nfl_total_line.py` (network-marked, mirroring
`test_nfl_closing_line.py`). Record every result in MASTER_NOTES *Measured
facts* **with its window, game-type filter and n**. **+~10.**

**Task 2 — The total mean.** `analysis/nfl/total.py`: the total-direction
contraction of the existing 4-vector, and `TotalParams` fitted on the tuning
window alone via the existing `fit.py` discipline. Mirrors `margin.py`'s shape
and its `fit_scale` holdout refusal. **The filter is not refitted.** Report the
held-out MAE against the market's `total_line` — the honest starting line, the
way P2d reported 10.3339 vs 9.7658. **+~25.**

**Task 3 — The total PMF.** `TotalShape` + `total_pmf`, leak guard as above,
support 0…~100 (a total is non-negative and right-skewed — *not* a shifted copy
of the symmetric margin support). **+~25.**

**Task 4 — The joint over (home_score, away_score).** On the parity-consistent
lattice, using the margin–total dependence **measured in Task 1**, not assumed
independent. The consistency requirement is exact and testable: the joint's
margin marginal must equal `margin_pmf` and its total marginal must equal
`total_pmf`, to 1e-12. **+~30.**

**Task 5 — Team totals and alternate totals**, derived from the joint so they
cannot disagree with each other or with P3's margin markets. **+~20.**

**Task 6 — Driver + both discipline tuples.** `scripts/nfl_total_fit.py`, added
to **both** `test_nfl_cache_discipline.MUST_USE_SHARED_CACHE` and
`test_nfl_utc_discipline.NFL_PATHS`. A script missing from either is silently
ungoverned. **+~6.**

**Task 7 — Run it for real, promote the numbers, correct every downstream
figure.**

---

## Fixture design — the trap specific to this phase

P3's lesson was that a *symmetric* fixture hides a home/away swap. P3b's
equivalent: **a fixture where both teams have equal offense and equal defense
makes the margin contraction and the total contraction numerically identical**,
so a test could pass with the two wired backwards. Make the fixture lopsided on
**both axes at once** — a high-offense/low-defense team against a
low-offense/high-defense team, so margin and total are distinguishable numbers
and a swapped contraction fails loudly.

Mutation-test every guard: delete the behaviour, run the FULL suite, and if it
stays green the test is decorative.

---

## What this phase does NOT deliver

No pricing. No threshold, no Kelly, no ledger, no scheduled job, no plist —
those are P4. P3b ends, as P3 did, with a distribution and a measurement.

And it does not address the finding that should govern whether P4 ever gets
built: **on the margin the model loses to the market on every distributional
metric** (CRPS 7.3327 vs 7.0388; ATS log-loss 0.7117 against a coin flip's
0.6931). P3b is worth doing partly because the totals market is plausibly less
efficient than the spread market — but that is a hypothesis this phase will
*test*, and the honest outcome may be that the total model also loses. Design
the run so that answer is reportable rather than embarrassing.
