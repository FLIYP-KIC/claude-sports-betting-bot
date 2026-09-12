# P3c — Where the 0.57 lives, and whether any subset beats the close

**Status:** written 2026-09-10 · **COMPLETE 2026-09-12**, all five tasks

**The gate failed, and P4 is not built.** Tests 1,645 → 1,703 (+58 against an
estimated +58 — the per-task split was +14/+14/+14/+10/+6 against a planned
+8/+12/+14/+16/+4). What actually happened, recorded here rather than by
editing the estimates below:

- **Q1 is 101.4% dispersion**, and our |bias| (0.2607) is SMALLER than the
  market's (0.5383) — there is no location error to correct.
- **Q2 found 4 of 19 levels above breakeven against 3.82 expected from noise.**
- **Q3 the model is most wrong when it disagrees loudest** — 47.71% at [3,7).
- **Q4 all four frozen candidates failed the holdout**, permutation p = 0.2424,
  and `rest edge / away rested` REVERSED from 58.59% to 43.54%.
- **The QB-change Tier B proxy showed nothing** — 50.69% vs 50.77%.

**Three corrections this plan needed, all measured rather than argued:** Task 2
asked for "MAE decomposed into bias² and variance" and no such identity exists
for an absolute loss (MSE decomposes); Task 4's fragment declared
`best_segment_null(rates, sizes, ...)` and a permutation test cannot run from
summary statistics; and the null needed to be two-sided, which Task 3's
primetime cell exposed.
**Branch:** `claude/p3c-where-the-gap-lives`
**Baseline:** **1,645 tests — CONFIRMED at the real branch point** `6fb4cc5`
(the PR #41 merge) on 2026-09-11, after the prediction was written. The earlier
figure was measured on the unmerged branch and flagged as not-a-branch-point;
re-measuring after the merge gave the same number, so nothing moved in between.
This repo has been bitten twice — the P3b-1 plan was written against 1,354 when
main held 1,416, and the P3b-2 plan was nearly written against 1,468 when main
held 1,514 — so the check is run even when it is expected to pass.
**Spec:** [§4.3, §5.3, §5.4, §10.3](../specs/2026-08-15-nfl-bot-design.md)
**Inherits, and refits NOTHING:** every shipped model — `state`, `qb`, `margin`,
`total`, `distribution`, `shape_fit`, `total_distribution`, `joint`, `markets`

---

## What this phase is, in one paragraph

Every benchmark the NFL model has a market for, it loses: margin MAE 10.33 vs
9.77, total MAE 10.60 vs 10.31, margin CRPS 7.3327 vs 7.0388, and — the one
that matters for betting — **ATS log-loss 0.7117 against a coin flip's 0.6931**.
We know the gap exists. **We have never once asked where it lives.** P3c asks,
using only measurements on models already shipped. It fits nothing, ships no
new parameter, and exists to answer one question: *is there any subset of games
where this model beats the closing line?* The answer decides whether P4 is built
at all.

---

## Read this before executing: the phase cannot see a small edge

**Computed 2026-09-10, and it caps what any honest result here can claim.** At
−110 both sides the breakeven ATS rate is **52.3810%**. To demonstrate an edge
at 80% power and a two-sided 5% test:

| true ATS rate | edge over breakeven | games needed |
|---|---|---|
| 53% | +0.62% | **51,204** |
| 54% | +1.62% | **7,486** |
| 55% | +2.62% | **2,861** |
| 56% | +3.62% | **1,499** |
| 57% | +4.62% | **920** |
| 60% | +7.62% | **339** |

**The entire holdout is 1,279 games. The tuning window is 961. A full NFL
regular season is ~270.**

Three consequences, and they are the phase's honest terms of trade:

1. **Only edges of roughly 57% or better are demonstrable here, and only in
   large subsets.** A 150-game slice hitting 58% is *not* evidence; it is what
   a search over segments produces from noise.
2. **A null result does NOT mean no edge exists.** It means no edge large enough
   for this sample to see. Write it that way or it will be misread.
3. **A positive result is a HYPOTHESIS, not a licence.** Its proper destination
   is pre-registered forward scoring on 2026, not P4.

This table goes in the write-up whatever the outcome. The phase that skips it
is the phase that finds a 58% subset and believes it.

---

## The holdout is spent, and this phase is the one where that finally bites

2021–2025 has been read at least twice already — P3's shape selection, then
P3b-2's flat-vs-banded and flat-vs-tilted choices. Both were pre-registered, so
neither is a leak. But **a diagnosis phase is exactly the kind of work that
destroys a holdout**: it searches. Testing twenty segments on a sample you have
already read twice will find a winner by construction.

**So the windows have three roles here, and they are not interchangeable:**

| window | n | role |
|---|---|---|
| **TUNE** 2016–2020 excl. 2020 | 961 | **SEARCH.** Look at anything. Form every hypothesis here |
| **HOLDOUT** 2021–2025 | 1,279 | **CONFIRM ONLY**, multiplicity-corrected, and already twice-read — so a survivor here is suggestive, never decisive |
| **2026, being played now** | ~270/season | **THE ONLY CLEAN TEST.** Never read. Pre-register against it and score forward |

The 2026 season is the reason this phase is worth running *now* rather than in
January: a hypothesis registered in September gets a full season of honest
out-of-sample scoring, and one registered in February does not.

---

## The four questions

**Q1 — Is the gap LOCATION or DISPERSION?** Is `predicted` biased against the
close, or unbiased and noisier? Different failures, different fixes: a bias is
correctable arithmetic, noise is a modelling limit. Measure `mean(predicted −
spread_line)` and `sd(predicted − spread_line)`, and decompose MAE into the two.

**Q2 — Does the gap CONCENTRATE anywhere?** Per the pre-registered segment list
below. If it lives in early-season games the cause is filter burn-in; if it
lives in games where a starter changed, the cause is Tier B and the answer is
P6 plus patience.

**Q3 — When we DISAGREE with the close, are we ever right?** Bucket by
`|predicted − spread_line|`. A model that loses overall can still be right when
it disagrees loudly — or, far more likely here, be *most* wrong exactly then,
which would be the cleanest possible evidence that the market holds information
we do not.

**Q4 — IS THERE ANY SUBSET THAT BEATS THE CLOSE? This is the gate.** Pre-
registered segments only, multiplicity-corrected, judged against the power table
above.

---

## The pre-registered segment list — fixed HERE, before anything is looked at

Every column below was verified present in `load_schedules()` on 2026-09-10.
**This list may not be extended after the first measurement is taken.** Adding a
segment once results are visible is the multiple-comparisons failure wearing a
lab coat.

| # | segment | split | why it might matter |
|---|---|---|---|
| 1 | Week in season | 2–4 / 5–13 / 14–18 | Filter burn-in early; resting starters late |
| 2 | Divisional | `div_game` 0/1 | Familiarity is the classic "market knows more" case |
| 3 | Rest advantage | `home_rest − away_rest` ≤ −3 / −2..2 / ≥ 3 | A known market inefficiency claim |
| 4 | Roof | `roof` dome/closed vs outdoors | Weather is in the model only via nothing |
| 5 | Wind | `wind` ≥ 15 mph vs below | Totals especially |
| 6 | Primetime | `weekday`/`gametime` vs Sunday afternoon | Public money skews these lines |
| 7 | Favourite size | `\|spread_line\|` < 3 / 3–7 / > 7 | The band structure the margin shape already uses |
| 8 | QB change | `home_qb_id`/`away_qb_id` differs from that team's prior week | **The Tier B proxy, and the most likely place for a real effect** |

Segment 8 is the one with a prior behind it: the QB layer measured that knowing
the actual starter is worth **+0.0078** held out against **+0.0013** for
projecting one, so five-sixths of that value is unrealised. If the gap
concentrates here, the phase has found the lever and it is P6's.

---

## Controlling the search — the part that makes Q4 honest

Eight segments with two or three levels each is ~20 comparisons. The best of 20
noisy bins looks impressive by construction.

**Three controls, all of them mandatory:**

1. **Discovery on TUNE only.** Nothing on the holdout is examined until the
   candidate list is frozen and written into the phase's own notes.
2. **A permutation null for the best-of-k statistic.** Do not compare the best
   segment against 52.38%. Shuffle the model-versus-market assignment within
   each segment, recompute the best-of-k ATS rate, repeat ≥2,000 times, and
   compare the observed best against **that** distribution. The question is not
   "is this bin good" but "is the best bin better than the best bin of pure
   noise". This is the only form that survives the search.
3. **Report the CI on every rate, always.** This phase has three recorded
   instances of a difference quoted without an interval, each of which softened
   or reversed when one was attached. A bare percentage is not a result.

---

## The metric: it already exists, and a second copy would be a defect

`scripts/nfl_distribution_fit.py::_score` already computes `ats_logloss`,
`ats_pushes`, `ml_logloss` and `crps`, with pushes correctly excluded rather
than folded into a loss. **Do not write a second one.** `markets.teaser_gain`,
`total_distribution.key_index` and `install_launchd.sh`'s LABELS array all
record what a second implementation of one rule has cost this repo.

**Task 1 promotes that scoring core into `analysis/nfl/` and makes the existing
driver a thin caller**, with a test pinning that `nfl_distribution_fit.py`'s
reported numbers are **bit-identical** before and after. If they move, the
refactor is wrong and the phase stops.

The bettable metric is the one a bet settles against: **ATS rate and ATS
log-loss at the closing line**, plus the O/U equivalent for totals. MAE and CRPS
are diagnostic here, never the gate — a model can improve CRPS while getting
worse at the only question that pays.

---

## Tasks

Estimates are per task and re-verified at each; a disagreement STOPS the phase
and gets reported. Every prior plan in this family has been wrong about its own
counts — P3 targeted 1,267 and finished at 1,354; P3b-2 estimated +92 and
delivered +131.

Code blocks are `(fragment)` contracts checked by `scripts/plan_task_diff.py`.

---

## Task 1 — Promote the market scorer, and prove nothing moved

Move the ATS/ML/CRPS scoring core out of `nfl_distribution_fit.py` into
`analysis/nfl/market_scoring.py`. The driver becomes a thin caller.

```python
# analysis/nfl/market_scoring.py (fragment)
def ats_record(frame: pl.DataFrame, probabilities: Sequence[float],
               line_column: str = "spread_line") -> dict:
    """ATS rate, log loss and push count against ``line_column``.

    THE PUSH IS EXCLUDED, NEVER FOLDED INTO A LOSS. It is reachable at every
    integer line, it is precisely the key-number mass P3 exists to model, and
    charging the model for the thing it got right would flatter the market by
    the same amount it penalises us. `markets.SpreadPrice` makes the same
    argument one level down and `scoring.log_loss` refuses an outcome outside
    {0, 1} so a caller cannot quietly forget.

    BREAKEVEN IS 52.3810% AT -110, not 50%. A rate between the two is a losing
    bet that reads like a winning model, which is the single easiest way to
    misreport this phase.
    """
```

**THE ORDER OF OPERATIONS IS THE WHOLE SAFEGUARD, settled 2026-09-11.** A test
that re-runs the driver and compares it against the driver is the tautology
class this project shipped three separate times in P3b-2 — it compares code
against itself and cannot fail. So:

1. **FIRST**, before touching anything, run `nfl_distribution_fit.py` and freeze
   its reported `ats_logloss`, `ml_logloss`, `crps` and `n` as **literal
   constants in the test file**, with the commit they were produced at.
2. **THEN** refactor.
3. The test compares the refactored driver against **those frozen literals**,
   never against a fresh call to the thing under test.

Mutation-check it: change one digit of the promoted scorer and confirm the test
goes red. If it does not, the pin is decorative and the refactor is unguarded.

**Expected: +8, and `nfl_distribution_fit.py`'s output BIT-IDENTICAL against
frozen literals.**

---

## Task 2 — Q1 and Q3: location, dispersion, and disagreement

Report-only, on TUNE and HOLDOUT separately, both reported.

- `mean(predicted − spread_line)` and its CI; same for totals.
- MAE decomposed into bias² and variance.
- ATS rate bucketed by `|predicted − spread_line|` at 0–1 / 1–3 / 3–7 / 7+,
  **with the CI on every bucket and the n that would be needed to resolve it.**

**Expected: +12.**

---

## Task 3 — Q2 and Q4: the segments, on TUNE only

The eight pre-registered segments, measured on TUNE. Freeze the candidate list
and write it into MASTER_NOTES **before Task 4 touches the holdout.**

**Expected: +14.**

---

## Task 4 — The permutation null, and the holdout confirmation

Implement the best-of-k permutation test, run the frozen candidates against the
holdout once, and report every rate with its interval against the power table.

```python
# analysis/nfl/market_scoring.py (fragment)
def best_segment_null(outcomes: Sequence[int], groups: Sequence[Sequence[int]],
                      draws: int = 2000, seed: int = 20260910,
                      two_sided: bool = True) -> dict:
    """The distribution of the BEST segment's ATS rate under no true effect.

    WHY A BARE BINOMIAL TEST IS WRONG HERE. Eight segments at two or three
    levels is about twenty comparisons, and the maximum of twenty noisy rates
    exceeds breakeven routinely with no edge present at all — measured on P3c's
    own tuning window, 3.82 levels were EXPECTED above breakeven under a true
    50% everywhere and exactly 4 were observed. Comparing the winner against
    52.3810% therefore answers a question nobody asked. This shuffles the
    per-game ATS outcomes, keeps the segment memberships and sizes fixed, and
    recomputes the best-of-k — so the reference distribution is the one the
    search itself generates.

    IT TAKES OUTCOMES, NOT RATES, AND THE PLAN'S SIGNATURE WAS WRONG. P3c's plan
    declared `best_segment_null(rates, sizes, ...)`; a permutation test cannot
    be run from summary statistics, because there is nothing to permute. The
    signature was corrected here and the plan synced to it rather than the
    reverse — see the phase's own deviation note.

    ``two_sided`` prices |rate − breakeven| rather than the raw rate, because a
    segment extreme in the LOSING direction is equally a product of the search.
    P3c Task 3 found exactly that: primetime at 45.41% was the only interval in
    nineteen that excluded breakeven, and it excluded it on the wrong side. A
    one-sided null would have called that unremarkable while flagging a weaker
    winner as notable.
    """
```

**Expected: +16.**

---

## Task 5 — Pre-register for 2026, and write it up

Whatever Task 4 finds, the deliverable is a **registration**: the exact subset
definition, the exact metric, the decision rule, and the sample size it needs —
written down before the 2026 games it will be scored on are played. Plus the
MASTER_NOTES entry, the power table, and the phase-status row.

**Expected: +4.**

---

## The gate this phase exists to settle

**P4 is built iff** a pre-registered subset beats the closing line on TUNE,
survives the permutation-corrected holdout test, and is large enough that the
power table says the result is resolvable rather than decorative.

**If no subset survives, P4 is NOT built**, and the recorded finding is that the
model has no demonstrable edge at this sample size — which is not the same as no
edge, and must not be written as though it were. The follow-on is then P6 plus
the Tier B archive, and the honest statement is that the NFL build is waiting on
data rather than on modelling.

**A subset that survives is still not a licence to stake.** It is a hypothesis
with a registration date, and 2026 scores it forward.

---

## Traps specific to this phase

1. **Breakeven is 52.3810%, not 50%.** A 51% subset is a losing bet. This is the
   easiest possible misreport and it would survive casual review.
2. **The best-of-k bias is the whole methodological content.** A segment
   analysis without a permutation null is a random-number generator with a
   table.
3. **`spread_line` is a CLOSING line** (settled 2026-08-24) and so is
   `total_line` (2026-09-08). Beating a close is the hard version of this
   question; do not quietly substitute an opener, and none is available anyway.
4. **Do not fit anything.** The moment this phase adjusts a parameter it becomes
   P2e, on a twice-read holdout, with twenty comparisons in flight.
5. **A conditioner measured on the outcome beats one measured on the market
   every time, and means nothing.** Recorded twice in this repo. Every segment
   above is pre-kickoff knowable; keep it that way.
6. **Segment 8 needs a prior-week lookup** and the first week of a season has no
   prior. Drop those games rather than defaulting them, and say how many.

---

## What this phase does NOT deliver

No model change, no refit, no new parameter, no pricing, no staking, nothing
scheduled or installed. It ends with a measurement, a registration, and a
go/no-go on P4.

And it does not make the model better. **The most likely outcome is that it
tells us precisely where the model is worse, and that the answer is Tier B —
which no amount of modelling reaches before our own archive matures.** That
would be a real result and the phase should be designed to report it without
embarrassment.
