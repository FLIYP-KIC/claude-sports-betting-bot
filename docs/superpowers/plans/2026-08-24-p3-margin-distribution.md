# P3 — The margin distribution, and every market derived from it

**Status:** written 2026-08-24 · **Branch:** `claude/p3-margin-distribution-market-d03f8c`
**Baseline:** 1,182 tests on `main` (verified, not assumed) · **Target:** 1,267
**Spec:** [§4.3, §5, §11](../specs/2026-08-15-nfl-bot-design.md) · **Inherits:** P2d's
`analysis/nfl/margin.py` (the conditional mean — DONE, not refitted here)

---

## What this phase is, in one paragraph

P2d shipped `margin = 1.8736 + 49.4637 * edge`, a POINT ESTIMATE that prices no
bet. P3 wraps a distribution around it, and derives moneyline, spread at any
line, alternate spreads and teasers as integrations of that one distribution —
so they cannot disagree with each other. The conditional mean is not touched.

## Scope, decided 2026-08-24

**Margin only. Totals move to a new P3b.** MASTER_NOTES' P3 row said "margin
PMF, total distribution, derive all markets", but the promotion gate names only
margin-derived markets. P2 never built a total mean, so a total distribution
would be centred on `total_line` and price zero edge by construction, and it
needs its own key numbers (41, 43, 44, 47) — a second modelling exercise
wearing a corollary's clothes. P3b gets its own plan and its own mean model.

---

## The three measurements that were made BEFORE this plan was written

Everything below was measured on real data on 2026-08-24. Nothing here is
inherited from a draft.

### 1. Open question 2 is CLOSED: `spread_line` is a CLOSING line

This blocked task 1 and it is settled, not by inference. `nflverse/nfldata` —
the repository that publishes the very `games.csv` that `load_schedules()`
serves — publishes **both** `data/closing_lines.csv` and
`data/initial_lines.csv` alongside it. So the question is a join, not a debate.

| Comparison | n | exact | mean \|diff\| | MAE vs realised margin |
|---|---|---|---|---|
| `spread_line` vs `closing_lines.csv` (2006–2018) | 3,368 | 67.31% | 0.2295 | **10.4374** vs 10.4388 |
| `spread_line` vs `initial_lines.csv` (WSGT openers, 2021) | 272 | 6.25% | 3.3989 | **10.7812** vs 11.1949 |

Against the closing series the disagreement is a **rounding** signature —
0 (n=2,267), +0.5 (443), −0.5 (359); 91.12% within a half point, 97.15% within
a point — and predictive accuracy is identical to **0.0015 points of MAE**.
Against the opening series it disagrees 93.75% of the time by a mean of 3.40
points and is **0.41 MAE / 0.51 RMSE better**. An opening line is measurably
worse than a closing line; `spread_line` is not measurably worse than one.

**And it is populated before kickoff.** Of 272 unplayed 2026 games, 112 already
carry a `spread_line` — weeks 1–13 fully, plus four week-16 games, which is
exactly the horizon books have posted. 27 of 28 seasons carry zero nulls; only
the in-progress 2026 does.

Three consequences, all of which this plan depends on:

1. **Conditioning PMF SHAPE on the spread is legitimate.** It is knowable
   before kickoff in both the backtest and production.
2. **P2d's market benchmark is a hard one.** "The market is 0.57 points better"
   is measured against a closing line, not a soft opener. The figure stands.
3. **There is a train/serve skew and it is bounded.** The backtest conditions
   on a settled close; production at 07:00 local conditions on a line that is
   hours-to-days from closing. The difference is sub-point, which is precisely
   why the shape must be smooth in the conditioning variable rather than
   read off a lookup table with hard edges.

### 2. The gate's key numbers are a 2002–2025 ALL-GAME-TYPES figure, and \|7\| has decayed

MASTER_NOTES records "Margin key numbers 2002-2025, n=6,499: |3| 14.94%, |7|
9.02%, |6| 6.22%, |10| 5.45%, |4| 4.95%, |14| 4.91%" without recording the
condition that produced them. Measured: **all six figures reproduce exactly at
n=6,499 only when postseason games are INCLUDED.** Regular season alone is
n=6,223 and gives |3| 14.82%, |7| 9.08%.

That matters because the evaluation set is REG, weeks 2–18 — which is a
different population:

| Window (REG, wk≥2 where noted) | n | \|3\| | \|7\| | \|6\| | \|10\| | \|4\| | \|14\| | sd |
|---|---|---|---|---|---|---|---|---|
| 2002–2025 all game types (the notes' figure) | 6,499 | 14.94% | 9.02% | 6.22% | 5.45% | 4.95% | 4.91% | — |
| 2001–2015 (shape pool candidates live here) | — | — | ~9.4% | — | — | — | — | ~14.7 |
| 2016–2020 REG | 1,280 | 14.22% | 9.38% | 6.56% | 4.84% | 4.30% | 5.86% | 14.231 |
| **2021–2025 REG wk≥2 — THE BENCHMARK SET** | **1,279** | **15.01%** | **7.82%** | **6.65%** | **5.00%** | **5.00%** | **4.30%** | **14.233** |

**The 7-spike fell 1.6 points, a 17% relative decline.** A shape fitted on
1999–2020 (|7| = 9.43%) and checked against the gate as literally written
(9.02%) would **pass the gate while being miscalibrated on the holdout by
1.6pp.** That is this project's recurring failure in a new costume.

**Gate restated, decided 2026-08-24:** the averaged PMF must reproduce the
key-number frequencies **of the games it is scored on**, within a stated
tolerance. On the holdout that means |3| ≈ 15.01% and |7| ≈ 7.82%, n=1,279.

### 3. σ ≈ 14.2 is the UNCONDITIONAL sd. The conditional σ is ≈ 13.2

MASTER_NOTES records σ(margin) ≈ 14.21 for 2021–25 and the spec repeats it.
That is the sd of the raw margin. The PMF's σ is the sd **around a conditional
mean**, and it is smaller: market residuals 1999–2020 have sd **13.3207**
(n=5,608, mean −0.0264), and P2d's own model RMSE is 13.2453.

Importing 14.21 as the PMF's σ would make every distribution **≈7% too wide**,
which understates every edge and misprices every alternate line. Recorded here
because it is exactly the kind of number a later phase picks up from a notes
file without its conditions.

Two more shape facts, both measured on 1999–2020 market residuals:

- **Excess kurtosis +0.2466.** Near-Normal. A Normal base is defensible; a
  fat-tailed base is a refinement to report, not an assumption to start from.
- **Dispersion barely moves with context, but the KEY NUMBERS move a lot.**
  sd(resid) by |spread| band: 13.507 (0–2.5), 13.400 (3–3.5), 12.890 (4–6.5),
  13.771 (7–9.5), 12.986 (10+) — non-monotone, range 0.88. But raw |3|
  frequency runs 14.56% → 17.90% → 15.23% → 14.24% → **11.25%**. The spec's
  "variance model" may not exist; its "key numbers matter less in blowout
  spots" plainly does. Build the machinery for both; let the measurement pick.

---

## The metric, decided before anything is fitted

P2d's instrument scores a point estimate. Two distributions with the same mean
score identically under MAE and RMSE, so **the current instrument is blind to
everything this phase builds.** Deciding the metric first is task 2, before a
single distribution exists.

**CRPS is the headline.** Defined on a finite-support distribution by the exact
step-CDF integral

    CRPS(F, y) = ∫ (F(x) − 1{x ≥ y})² dx

For a point mass at μ this is exactly `|μ − y|`, so **CRPS reduces to MAE and
the ladder stays continuous**: P2d's 10.3339 is literally the CRPS of the
degenerate forecast, and any distribution scoring below it is strictly better
than the point estimate it replaces. This is why CRPS and not log score.

Implemented **twice, independently**, and cross-checked: the step integral
above, and the energy form `CRPS = E|X − y| − ½·E|X − X'|`. Agreement to 1e-12
on a dictated PMF is a test. Two implementations that agree are evidence; one
implementation is a hope.

**Log-loss on the derived binary markets.** `does home cover` at the actual
`spread_line`, and `does home win` at 0. These score what we would actually
bet, and they are sensitive to the part of the distribution near the line,
which CRPS averages over. Pushes (`result == spread_line`, only reachable on an
integer line) are **excluded from the log-loss and counted separately** — a
push is not a loss, and silently scoring it as one would penalise exactly the
key-number mass this phase exists to model.

**PIT histogram, NON-randomized.** This is a trap worth naming. The ordinary
PIT of a DISCRETE forecast is non-uniform even when the forecast is perfect, so
a naive PIT would report miscalibration on a flawless model. Use the
non-randomized PIT of Czado, Gneiting and Held:

    ψ_i(u) = 0                                       if u ≤ F_i(y_i − 1)
             (u − F_i(y_i−1)) / (F_i(y_i) − F_i(y_i−1))  if F_i(y_i−1) < u < F_i(y_i)
             1                                       if u ≥ F_i(y_i)

    F̄(u) = mean_i ψ_i(u);  bin_j = J · (F̄(j/J) − F̄((j−1)/J))

Deterministic — no seed, therefore no unrecorded input. Under a correct
forecast every bin is 1.0. Over-dispersed gives ∩; under-dispersed gives ∪.
Both directions are dictated tests.

**The spike check is structural, not a fit metric.** It compares the
population-averaged PMF against realised key-number frequency on the same
games. It is the gate, not the objective.

---

## The leak surface, and how it is closed STRUCTURALLY

Spec §4.3 says condition the margin PMF on the spread. Legitimate for SHAPE.
Illegitimate for the MEAN — the mean must keep coming from the rating edge or
the model becomes a market echo and "beats the market" means nothing.

Being careful is not a guard. The guard is this:

> **The shape object is symmetric by construction and has no location field.**

`MarginShape` carries `sigma` and a key profile `kappa` indexed by **|m|**. A
symmetric tilt around zero cannot express *direction* — which team is favoured
— and direction is the entire content of a spread's location. There is no field
to put a location in and no asymmetry available to smuggle one through. The
conditioning variable is `abs_spread`, itself direction-free, and a negative
value raises.

This is the same move `margin.fit_scale` makes when it refuses a holdout row:
the illegitimate input has nowhere to go, rather than being trusted not to.

Two consequences to state honestly rather than paper over:

1. A symmetric tilt applied to a base that is *not* centred at zero **does**
   move the distribution's mean, slightly and toward zero. That is a shrinkage,
   not an echo. It is measured and reported, never assumed small.
2. `E[M]` must track `mean` one-for-one: `E[M](μ+δ) − E[M](μ) ≈ δ`. That is the
   invariant a test asserts, and it is what "the shape cannot control the
   location" means operationally.

---

## The model

    P(M = m | game) ∝ base(m; μ, σ) · κ(|m|)         for integer m ∈ [−80, 80]

    base(m; μ, σ) = Φ((m + 0.5 − μ)/σ) − Φ((m − 0.5 − μ)/σ)

- **μ** comes ONLY from `margin.predict()` — the P2d conditional mean. Not
  refitted, not blended, not touched.
- **σ** is the conditional dispersion, ≈13.2 and NOT the 14.2 in the notes.
  Optionally banded on `abs_spread`.
- **κ(a)** for a = 0..28 is the key-number tilt, κ(a) = 1 for a > 28. It is a
  multiplier on the **absolute margin**, not on the residual, because that is
  where the physics is: 3 is a field goal and 7 is a touchdown regardless of
  who was favoured. A tilt on the residual would slide the spikes around with μ
  and would price a buy-point wrong at every line.
- Truncation at ±80 (max |margin| ever observed: **59**) drops ~2e-9 of mass,
  which renormalisation redistributes. An observation outside the support
  RAISES rather than scoring against a zero-probability atom.

**Fitting κ** — multiplicative EM, which is the exact M-step for this
exponential tilt and is monotone in log-likelihood:

    E_a  = Σ_i P_i(|M| = a)          expected count at |m| = a
    n_a  = #{i : |m_i| = a}          observed count
    κ(a) ← κ(a) · (n_a + α·E_a) / ((1 + α)·E_a)

α is a shrinkage pseudo-count pulling toward "no tilt at all"; α → ∞ leaves κ
unchanged, α = 0 is the raw EM step. When bands are fitted, the shrinkage
target is the POOLED κ rather than 1 — which is what smooths across bands
without introducing a kernel bandwidth as yet another unrecorded knob.

**Fitting σ** — golden-section on σ ∈ [8, 20] maximising the same likelihood,
alternated with the κ EM until both converge. Coordinate ascent; monotone
likelihood is asserted.

---

## The window discipline, and the inner split that keeps it honest

The tuning window is ~1,200 games, thin for a full PMF. Distribution shape
plausibly tolerates more history than team strength does — but measurement 2
above shows the |7| spike is NOT era-stable, so this must be measured, not
assumed.

**The trap to avoid:** if candidate shape windows are scored on games those
windows contain, longer windows win by construction. So:

- **Inner fit** ends 2015. **Inner score** is 2016–2019 (2020 excluded), which
  is out-of-sample for every candidate.
- Candidate lookbacks, expressed in seasons so they translate: **5** (2011–15),
  **10** (2006–15), **15** (2001–15). Earliest usable season is 2001, because
  `fit.MIN_BURN_IN_SEASONS = 2` and history starts 1999.
- Candidate κ conditioning: `none`, `abs_mean`, `abs_spread`.
- Candidate σ form: `constant`, `banded`.
- Select the FORM on the inner score. Then refit that form on the same lookback
  ending 2020, and score **ONCE** on 2021–2025.

`fit_shape` refuses any holdout row structurally, exactly as `fit_scale` does.

---

## Task 1: record the closing-line answer, and correct the key-number conditions

Open question 2 has blocked P3 since P1 closed without answering it. It is
answered above. This task writes the answer down and turns it into an enforced
claim rather than a note.

**Edit `MASTER_NOTES.md`:**

- **Open questions** table, row 2: status becomes
  `resolved 2026-08-24 — CLOSING line, verified against nfldata's own
  closing_lines.csv and initial_lines.csv`. Do not delete the row; this repo
  keeps resolved questions with their reasoning trail.
- **Measured facts**, three new entries dated 2026-08-24, newest first:
  1. `spread_line is a closing line, and it is published before kickoff` —
     both comparison tables above, the 2026 coverage figures, and the three
     consequences.
  2. `the key-number table was measured over ALL game types, and |7| has since
     decayed` — that n=6,499 reproduces all six figures only with postseason
     included; the per-window table above; and that the benchmark set's own
     |7| is 7.82%, not 9.02%.
  3. `sigma 14.2 is unconditional; the PMF's sigma is 13.2` — with the market
     residual sd 13.3207 (n=5,608) and P2d's RMSE 13.2453, and the ≈7%
     over-width a naive import would cause.
- **Phase status**: P3's gate text is restated against the evaluation window,
  and a **P3b** row is added for the total distribution, `not started`.

**New test file `tests/test_nfl_closing_line.py`**, three tests:

- `test_spread_line_tracks_the_published_closing_series` — `@pytest.mark.network`.
  Downloads `closing_lines.csv` from nfldata, joins the home SPREAD side onto
  `load_schedules()`, and asserts ≥ 90% of the 2006–2018 games agree within a
  half point. Measured today: 91.12%. This is a drift guard, not a
  re-derivation — if nflverse ever reseats the column on a different source,
  this is what says so, and it runs on the scheduled job rather than the PR
  gate.
- `test_spread_line_is_populated_before_kickoff` — `@pytest.mark.network`.
  Asserts at least one game with a null `result` carries a non-null
  `spread_line`. This is the property the whole conditioning argument rests on.
- `test_the_benchmark_windows_key_numbers_are_not_the_notes_figure` — no
  network. A dictated fixture of margins whose |3| and |7| rates are set by
  construction, asserting the helper that computes key-number frequency reads
  the ABSOLUTE margin and reads it off the games it was handed. Deliberately
  **lopsided**: +3 appears three times as often as −3, so a helper that folded
  the sign wrongly, or that counted signed margins, fails.

**Expected: 1,182 → 1,185.**

```
docs: record that spread_line is a closing line, and correct two figures

Open question 2 had blocked P3 since P1 closed without answering it. It is
answered by a join, not an argument: nflverse/nfldata publishes both
closing_lines.csv and initial_lines.csv beside the games.csv that
load_schedules() serves.

Against the closing series (2006-2018, n=3,368) spread_line agrees exactly
67.31% of the time, within a half point 91.12%, and scores MAE 10.4374
against the closing series' 10.4388 - a gap of 0.0015 points. Against
Westgate's season openers (2021, n=272) it agrees 6.25% of the time, differs
by a mean of 3.40 points, and is 0.41 MAE better. An opening line is
measurably worse than a closing line. This one is not.

It is also populated before kickoff: 112 of 272 unplayed 2026 games carry a
line. So conditioning PMF shape on it is legitimate, and P2d's market
benchmark is a genuinely hard one.

Two figures corrected while here. The key-number table's n=6,499 reproduces
all six percentages only with POSTSEASON INCLUDED - regular season alone is
n=6,223 - and on the benchmark set itself |7| is 7.82%, not 9.02%. And the
sigma of 14.2 in the notes is the UNCONDITIONAL sd; the PMF's sigma is 13.2,
so importing 14.2 would make every distribution 7% too wide.
```

## Task 2: the distributional metric, built before anything is fitted

New module `analysis/nfl/scoring.py`. Nothing in this task knows what a margin
model looks like; it scores an arbitrary finite-support distribution. That
ordering is deliberate — a metric written after the model it scores tends to
be a metric the model passes.

**API, verbatim:**

```python
# analysis/nfl/scoring.py (fragment)
def crps(support: Sequence[float], probs: Sequence[float], observed: float) -> float:
    """Continuous ranked probability score, by the exact step-CDF integral."""


def crps_energy(support: Sequence[float], probs: Sequence[float],
                observed: float) -> float:
    """The same quantity via ``E|X - y| - 0.5 * E|X - X'|``, for cross-checking."""


def log_loss(probabilities: Sequence[float], outcomes: Sequence[int]) -> float:
    """Mean negative log likelihood of a binary market, in nats."""


def pit_histogram(cdf_below: Sequence[float], cdf_at: Sequence[float],
                  bins: int = 10) -> list[float]:
    """Non-randomized PIT (Czado, Gneiting, Held). 1.0 per bin is calibrated."""
```

**Required behaviour and the tests that dictate it:**

- `crps` handles an observation OUTSIDE the support exactly (the tails
  contribute), and atoms at arbitrary — not necessarily integer — locations. A
  single atom at fractional μ must return exactly `|μ − y|`; that identity is
  the bridge to P2d's 10.3339 and is a test.
- `crps` and `crps_energy` agree to 1e-12 on a dictated **asymmetric** PMF and
  on a point mass. The fixture is asymmetric on purpose: a symmetric PMF with
  the observation at its centre would let a sign error through both.
- Probabilities that do not sum to 1 within 1e-9 **raise**. A silently
  unnormalised PMF scores as a number and reads like a good one.
- A negative probability, a NaN, an empty support, a support that is not
  strictly increasing, and a length mismatch between support and probs each
  raise with a distinct message.
- `log_loss` clamps probabilities away from 0 and 1 by a named constant
  (`LOG_LOSS_EPS = 1e-15`) so a confident miss is a large finite number rather
  than `inf`; an `inf` would swamp a mean and read as "one bad game" instead of
  a number. Outcomes outside {0, 1} raise.
- `pit_histogram` returns all-1.0 (to 1e-9) for a dictated correct forecast,
  a ∩ shape for a dictated over-dispersed one, and a ∪ shape for an
  under-dispersed one. `cdf_at <= cdf_below` for any row raises — that is an
  impossible forecast and it silently yields a negative bin.
- Bins must divide evenly and `bins < 2` raises.

Include a docstring paragraph, in this module, stating why the PIT is
non-randomized: that the ordinary PIT of a discrete forecast is non-uniform
even when the forecast is perfect, so the naive version would report
miscalibration on a flawless model and a seeded randomized version would
introduce an input nobody records.

**Expected: 1,185 → 1,207 (22 tests).**

```
feat: the distributional metric, written before the distribution

P2d's instrument scores a point estimate, so MAE and RMSE are blind to
everything P3 builds: two distributions with the same mean score identically.
This is the eye.

CRPS is the headline because it reduces to MAE for a point mass, which keeps
the ladder continuous - P2d's 10.3339 is literally the CRPS of the degenerate
forecast, so anything scoring below it is strictly better than the point
estimate it replaces. It is implemented twice, by the step-CDF integral and by
the energy identity, and the two must agree to 1e-12 on an asymmetric fixture.

The PIT is the NON-randomized one. The ordinary PIT of a discrete forecast is
non-uniform even when the forecast is perfect, so the naive version reports
miscalibration on a flawless model, and the randomized version would fix that
by introducing a seed nobody records.
```

## Task 3: the margin PMF, with the location structurally separated from the shape

New module `analysis/nfl/distribution.py`.

```python
# analysis/nfl/distribution.py (fragment)
SUPPORT = 80          # max |margin| ever observed is 59
KEY_MAX = 28          # kappa is 1.0 beyond this


@dataclass(frozen=True)
class MarginShape:
    """Everything about the distribution EXCEPT where it sits.

    THE LEAK GUARD IS THE ABSENCE OF A FIELD. There is no location here and
    the key profile is indexed by ABSOLUTE margin, so the shape is symmetric
    by construction. Direction - which team is favoured, which is the entire
    content of a spread's location - has nowhere to live. A spread reaching
    this object can only ever change dispersion and key-number mass.
    """

    sigma: float
    kappa: tuple[float, ...]      # kappa[a] multiplies |m| = a, a = 0..KEY_MAX


def margin_pmf(mean: float, shape: MarginShape,
               support: int = SUPPORT) -> tuple[list[int], list[float]]:
    """Integer margins and their probabilities: base(m; mean, sigma) * kappa(|m|)."""
```

**Required behaviour:**

- `base(m) = Φ((m+0.5−μ)/σ) − Φ((m−0.5−μ)/σ)` — the interval mass, not the
  density at a point. The two differ by ~1e-4 relative at σ=13, but the
  interval version is a proper discretisation and does not need an apology.
  Use `math.erf`; do not add a dependency.
- The result sums to 1.0 within 1e-12 after renormalisation.
- `MarginShape.__post_init__` raises on: a non-positive or non-finite `sigma`;
  a `kappa` of the wrong length; any non-finite, negative, or all-zero `kappa`.
- `margin_pmf` raises on a non-finite `mean` and on `support < KEY_MAX`.

**The tests that matter, all with DICTATED conditions:**

- **`test_a_symmetric_shape_cannot_move_the_location`** — the leak test. With
  `mean` fixed, sweep `sigma` from 8 to 20 and sweep `kappa` across every
  fitted-looking profile, and assert `E[M]` stays within a **measured, stated**
  tolerance of `mean`. The tolerance is not guessed: compute the worst drift
  over the sweep and pin it, so a change that widens it fails.
- **`test_the_mean_moves_one_for_one_with_the_argument`** — for any shape,
  `E[M](μ+δ) − E[M](μ)` equals δ within 1e-9 across δ ∈ {−20, −3, 3, 20}. This
  is what "the shape cannot control the location" means operationally, and it
  holds even though the tilt perturbs the mean, because the perturbation is a
  function of the shape and not of δ.
- **`test_a_key_tilt_lands_on_the_absolute_margin_not_the_residual`** — DICTATE
  a κ that is 5.0 at |m| = 3 and 1.0 everywhere else, then evaluate at μ = 0
  and at μ = 10. The elevated atoms must be **+3 and −3 in both cases**. If the
  tilt were applied to the residual, the second case would light up +13 and +7.
  This is the single test that pins the modelling decision the whole phase
  turns on.
- **`test_the_pmf_is_lopsided_when_the_mean_is`** — a deliberately asymmetric
  case: μ = +9.5 must put strictly more mass on every m > 0 than on its
  negation, and `P(M > 0)` must exceed 0.7. A symmetric fixture here would let
  a home/away sign inversion through, which is exactly the trap P2d's balanced
  round robins set for themselves.
- **`test_a_kappa_of_all_ones_is_exactly_the_discretised_normal`** — the tilt
  must be an *addition* to a clean base, so switching it off must return the
  base exactly (1e-12), not approximately.
- Guard tests for every raise listed above, one each.

**Expected: 1,207 → 1,227 (20 tests).**

```
feat: the margin PMF, with location structurally separated from shape

Spec 4.3 says condition the margin distribution on the spread. That is
legitimate for SHAPE and illegitimate for the MEAN, and the difference cannot
be maintained by being careful about it.

So the guard is the absence of a field. MarginShape carries sigma and a key
profile indexed by ABSOLUTE margin, and nothing else. A tilt symmetric about
zero cannot express direction, and direction is the entire content of a
spread's location, so a spread reaching this object has nowhere to put one.

The key tilt multiplies the ABSOLUTE MARGIN, not the residual, because that
is where the physics is: 3 is a field goal and 7 is a touchdown regardless of
who was favoured. A tilt on the residual would slide the spikes around with
the mean and misprice every buy-point.
```

## Task 4: every market, derived from the one distribution

New module `analysis/nfl/markets.py`. Spec §11 invariant 2: ML, spread and alt
lines are integrations of the same distribution and are never separate models.

```python
# analysis/nfl/markets.py (fragment)
@dataclass(frozen=True)
class SpreadPrice:
    """A three-way price. A push is not a loss and is not folded into one."""

    cover: float
    push: float
    fail: float


def moneyline(support: Sequence[int], probs: Sequence[float]) -> tuple[float, float]:
    """(home win, away win). Ties are reported, never silently split."""


def spread_price(support: Sequence[int], probs: Sequence[float],
                 line: float) -> SpreadPrice:
    """P(home covers), P(push), P(home fails) at ``line``, home-favoured positive."""


def teaser_gain(support: Sequence[int], probs: Sequence[float],
                line: float, points: float) -> float:
    """The cover probability gained by moving ``line`` by ``points``."""
```

**Required behaviour:**

- `spread_price` uses the nflverse convention throughout: `line` positive means
  home favoured by that many, and home covers iff `margin > line`. A push is
  possible only at an integer line and gets its own field.
- `cover + push + fail == 1.0` to 1e-12, asserted in the code and in a test.
- `moneyline` returns `(P(M > 0), P(M < 0))` and exposes `P(M == 0)` — the tie
  — rather than folding it into either side. Ties are ~0.2% of games and
  folding them is a silent 0.2% price error on every moneyline.
- **Consistency by construction** is what the gate asks for, so it is asserted
  three ways: `moneyline`'s home price equals `spread_price(..., line=0).cover`
  exactly; `spread_price` at a half-point line has `push == 0.0` exactly; and
  the cover probability is **monotonically non-increasing in the line** across
  the whole support.
- `teaser_gain` is `spread_price(line − points).cover − spread_price(line).cover`
  for a home teaser, and is where the key numbers pay: teasing +2.5 through 3
  must gain measurably more than teasing +8.5 through 9. That comparison is a
  test with a DICTATED κ, so the expected direction is derivable by hand.
- A line outside the support raises; so does a non-finite line, and `points <= 0`.

**Tests: the three consistency assertions, the monotonicity sweep, the teaser
key-number comparison, the push arithmetic at integer and half-point lines,
the tie handling, and one guard test per raise.**

**Expected: 1,227 → 1,243 (16 tests).**

```
feat: derive moneyline, spread and teasers from the one distribution

Spec invariant 2: every market is an integration of Layer 2, never a separate
model. The consistency is therefore not something to check afterwards - it is
what the code is. Asserted three ways anyway, because "by construction" is a
claim until something fails when it stops being true.

A push gets its own field rather than being folded into a loss. It is only
reachable at an integer line, it is exactly the key-number mass this phase
exists to model, and scoring it as a loss would penalise the model for the
thing it got right.
```

## Task 5: fit the shape, on tuning games only, refusing the holdout structurally

Adds `fit_shape` and its helpers to `analysis/nfl/distribution.py`.

```python
# analysis/nfl/distribution.py (fragment)
KAPPA_SHRINKAGE = 0.10        # pseudo-counts pulling kappa toward no tilt
MAX_EM_ITERATIONS = 200
CONVERGENCE_TOL = 1e-10
SIGMA_BOUNDS = (8.0, 20.0)


def fit_shape(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = margin.HOLDOUT_SEASONS,
    exclude_seasons: tuple[int, ...] = margin.EMPTY_STADIUM_SEASONS,
    shrinkage: float = KAPPA_SHRINKAGE,
) -> MarginShape:
    """Coordinate ascent on sigma and kappa over TUNING games only.

    The holdout guard is structural, not advisory, and it is the same guard
    margin.fit_scale makes for the same reason: a frame carrying even one
    season inside ``holdout`` raises, and a backwards window raises first
    because is_between on a reversed range matches nothing and would make
    the check pass vacuously.
    """
```

**Required behaviour:**

- Requires columns `season`, `predicted`, `result`; raises naming the missing
  one, in `fit_scale`'s voice.
- Null `season` raises — the same reasoning `fit_scale` records: a null
  comparison is null, so those rows are neither excluded nor checked.
- A backwards `holdout` raises **before** the membership test.
- κ is fitted by the multiplicative EM above, σ by golden-section, alternated.
- **Log-likelihood is monotonically non-decreasing across iterations**, checked
  in the code (raise on a decrease beyond 1e-9) and asserted in a test. A
  coordinate ascent that goes downhill is a bug, and it is invisible without
  this.
- Convergence at `max |Δ log κ| < CONVERGENCE_TOL` or `MAX_EM_ITERATIONS`;
  hitting the cap prints a warning rather than silently returning a
  half-converged shape.

**Tests, every one with a dictated answer:**

- **`test_it_recovers_a_dictated_sigma_from_a_untilted_sample`** — generate
  margins from a known discretised Normal with κ ≡ 1 and assert the recovered
  σ is within a stated tolerance of the truth. Sample size chosen so the
  tolerance is derived from the sampling sd, not picked to pass.
- **`test_it_recovers_a_dictated_key_tilt`** — inject a κ that triples |m| = 3
  and assert the fit recovers ≈3.0 there and ≈1.0 at an untouched value.
- **`test_fitting_on_a_holdout_season_raises`** and
  **`test_a_backwards_holdout_window_raises_before_the_membership_test`** —
  the second is the P2d lesson: a guard a transposition can turn into a no-op
  is worse than no guard.
- **`test_the_empty_stadium_season_is_excluded`** — dictated with 2020 given a
  visibly different σ, so pooling it is detectable.
- **`test_shrinkage_pulls_kappa_toward_one`** — at a large shrinkage the fitted
  κ must be strictly closer to 1 than at zero shrinkage, on the same data.
- **`test_the_likelihood_never_decreases`** — instrumented over the real
  iteration sequence, not a claim in a docstring.
- **`test_a_lopsided_sample_does_not_produce_a_lopsided_shape`** — feed
  margins whose mean is +9 and assert the fitted κ is still indexed by |m|,
  i.e. that the fit did not absorb the location into the tilt. This is the
  lopsided-fixture lesson applied where it bites.

**Expected: 1,243 → 1,259 (16 tests).**

```
feat: fit the margin shape on tuning games, refusing the holdout structurally

Same guard as margin.fit_scale, for the same reason and in the same voice: a
frame carrying a held-out season raises, and a backwards window raises first
because is_between on a reversed range matches nothing and would let the
check pass while reading exactly like a check.

kappa is fitted by the multiplicative EM update, which is the exact M-step
for this exponential tilt and is monotone in log-likelihood. That monotonicity
is checked in the code and asserted in a test rather than claimed in a
docstring, because a coordinate ascent that goes downhill is invisible.
```

## Task 6: the report-only driver, and both discipline tuples

New script `scripts/nfl_distribution_fit.py`, modelled on
`scripts/nfl_margin_fit.py`: report-only, prints and writes nothing, promotion
is a hand edit.

**It must:**

- Call `nflverse.use_shared_cache()` — and be added to **BOTH** discipline
  tuples, because a script missing from either is silently ungoverned:
  `tests/test_nfl_cache_discipline.py::MUST_USE_SHARED_CACHE` and
  `tests/test_nfl_utc_discipline.py::NFL_PATHS`.
- Declare `HISTORY_FROM = 1999` and say in its docstring why, the way
  `nfl_margin_fit.py` does — an unrecorded input is not a measurement.
- Run the **inner split**: fit each candidate form on seasons ≤ 2015 at
  lookbacks 5/10/15, score every candidate on 2016–2019 by CRPS, and print the
  full table. Selection happens here and only here.
- Refit the chosen form at the same lookback ending 2020, then score **ONCE**
  on 2021–2025 wk≥2 (n=1,279), printing:
  - CRPS for the fitted PMF, and the two point-mass reference rows (model
    10.3339, market 9.7658) so the ladder is visible on one screen;
  - the **market's distribution** — `spread_line` as the mean wrapped in the
    same fitted shape — which is the apples-to-apples comparison: same
    distribution, different mean, so the number isolates exactly whether the
    rating beats the market at locating the game;
  - log-loss on ATS cover and on the moneyline, with the push count;
  - the non-randomized PIT histogram;
  - **the gate check**: population-averaged P(|M| = 3) and P(|M| = 7) beside
    the realised 15.01% and 7.82% on those same 1,279 games.
- Print a promotion NOTE, compared at the precision `FITTED` records, when the
  fit differs from the shipped defaults — the same four-decimal comparison
  `nfl_margin_fit.py` uses, and for the same reason: a note that always prints
  is a note nobody reads.
- **Report both conditioning variants in the headline table regardless of which
  wins.** If shape conditions on the market spread then part of any
  distributional win is borrowed from the market, and the reader must be able
  to see how much without re-running anything.

**Tests:** the two discipline tuples now cover the new script (parametrised, so
this is +2), plus a test asserting the script's module-level constants match
what the plan and `FITTED` record.

**Expected: 1,259 → 1,263 (4 tests).**

```
feat: the P3 driver, with the window choice made on an inner split

The trap this avoids: score candidate shape windows on games those windows
contain and the longest window wins by construction. So the form - lookback
length, kappa conditioning, sigma form - is chosen on an inner split that
ends in 2015 and is scored on 2016-2019, out of sample for every candidate.
Only then is the chosen form refitted ending 2020 and scored once on the
holdout.

Registered in BOTH discipline tuples. A script missing from either is
silently ungoverned, and both are explicit lists precisely so that is a test
failure rather than a discovery.
```

## Task 7: run it for real, and promote the numbers

Run `python scripts/nfl_distribution_fit.py` end to end on real nflverse data,
then hand-edit `distribution.FITTED` with what it chose, exactly as P2d did.

`FITTED` records the chosen form AND the conditions that produced it: lookback,
κ conditioning, σ form, shrinkage, the inner-split score that won, the holdout
CRPS, the holdout log-losses, and the gate's two spike figures. A number
without its conditions is not a measurement — this repo has now paid for that
sentence three times.

**Tests:** `MarginShape()`'s shipped default matches `FITTED` to the recorded
precision; the fitted σ is inside `SIGMA_BOUNDS` and is nearer 13.2 than 14.2
(a direct guard against the unconditional-sd import); the fitted κ is elevated
at 3 and 7 relative to their neighbours; and the shipped κ has length
`KEY_MAX + 1`.

**Expected: 1,263 → 1,267 (4 tests).**

```
feat: promote the fitted margin shape, with the conditions that produced it

FITTED records the form and the window as well as the numbers, because the
alternative is what this repo has already paid for three times: P2a's 0.2596
could not be reproduced, P2c's 0.3655 depended on a history window nobody
wrote down, and P2d's HFA bias was measured and then misread as noise.
```

---

## Finishing

1. **Full suite hits 1,267 exactly.** If it does not, STOP and report the
   arithmetic — P2d's plan was wrong about its own count and that is not a
   thing to absorb quietly.
2. **MLB isolation, both halves.** Note the glob: `':(glob)analysis/*.py'`, not
   a plain glob, which matches recursively and would flag every NFL file.
   ```bash
   python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
   git diff --stat origin/main...HEAD -- run_daily.py ':(glob)analysis/*.py' pipeline/odds.py tracker/ config.py scripts/launchd/
   ```
   The diff must print nothing.
3. **Mutation sweep.** Delete each guard, run the FULL suite, confirm it goes
   red, restore. P2d ran 45 mutations and found four decorative guards that way.
   Every `raise` added in tasks 2–5 is in scope, plus the leak guard.
4. **The driver runs for real**, and its output goes in the PR body.
5. **MASTER_NOTES**: a Decisions entry, the corrected Measured facts from task
   1, deferred review findings under Deferred / Owed, the P3 status row, and a
   new P3b row for totals.
6. **No launchd plist.** P3 installs nothing and schedules nothing; it prices
   no bet on its own until P4's edge engine exists.
7. **Verify the merge product on `staging` before merging to main.**

## What this phase does NOT deliver, stated so nobody assumes otherwise

- **No total distribution.** P3b. Needs its own mean model and its own key
  numbers (41, 43, 44, 47).
- **No bets.** P4 owns devig, sharp consensus, edge and staking. A PMF that
  beats the market on CRPS still has no threshold, no Kelly, and no ledger.
- **No team totals or same-game correlation.** Those need the joint over
  (home_score, away_score), which needs the total. P3b and P8.
