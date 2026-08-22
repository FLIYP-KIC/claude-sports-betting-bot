# P2d — the points scale, and the HFA that lives in it

**Status:** ready to implement
**Tests:** 1147 → 1182

> **Corrected during execution.** This header first said 1170, which was
> arithmetic error in the plan, not a miscount in the code: Task 5 adds THREE
> tests (two in `test_nfl_margin.py`, one in `test_nfl_qb.py`) and the total was
> written as if it added two. Measured per task: 8 + 7 + 5 + 1 + 3 = 24.
**Branch:** `claude/p2d-dynamic-hfa-dc1314` (off `main` @ `f7bb1bc`)
**Touches:** `analysis/nfl/`, `scripts/`, `tests/`. **No MLB paths.**

---

## Why this phase is not the phase it was named

P2d was scoped as "dynamic home-field advantage". Two things were measured
before planning, and both changed the shape of the work.

**1. The current metric cannot see home advantage at all.** Correlation is
invariant under `x -> a*x + b`, and HFA is exactly the `b`. Measured on the
shipped P2c model over the 1,279 held-out games:

```
corr(edge +    0.0, result) = +0.3650997432
corr(edge +    2.3, result) = +0.3650997432
corr(edge +  100.0, result) = +0.3650997432
corr(edge +  -50.0, result) = +0.3650997432
```

Identical to ten decimal places. Fitting HFA against this metric would select
noise, exactly as `fit.py`'s docstring already warns about week 1.

**2. There is no dynamic HFA in the data to fit.** Once team strength is
cancelled — home mean minus away mean, so a good team's home wins stop
masquerading as home advantage — the implied true between-team variance of HFA
is **negative in every window**, meaning the observed spread between teams is
smaller than pure sampling scatter:

| window | observed | sampling | implied true |
|---|---|---|---|
| **tune 2016-20 excl 2020** | 10.04 | 11.42 | **−1.381** |
| holdout 2021-25 | 8.07 | 8.76 | **−0.698** |

> This table used to carry three more rows, labelled "raw margin", reading
> −1.61 / −0.61 / −1.07. They came from the exploratory probe that motivated
> the phase, which decomposed the raw margin with no finite-league correction,
> away-side noise, and no `var(mean u)` term. **They do not reproduce under the
> shipped estimator and never could** — `hfa_components` takes a residual by
> construction. Sitting in one table with the shipped rows they read as
> comparable measurements, which is the error this whole phase is about. They
> are removed rather than restated: they were a reason to look, not evidence.

> The two residual rows are the shipped `margin.hfa_components`, and they moved
> **three times** before settling. −1.92 / −1.14 naively; −2.143 / −1.282 after
> Task 3's finite-league factor and home-only noise estimate; −1.381 / −0.698
> after Task 7 removed a bias in the sampling term. Negative throughout, which
> is the only part the decision depended on.

Corroborating: per-team HFA measured on tune predicts holdout at r=+0.22 on
n=32 teams (~1.2 SE); the **market's own** per-team HFA is r=−0.12 tune to
holdout, so the books do not carry one either. And the single most legible
number in the phase: on the tuning window the decomposition ranks **NYJ top at
+5.34 points and NYG bottom at −7.02.** They play in the same building. A
12.4-point gap in "home advantage" between two teams sharing a stadium is not
a weak signal, it is a picture of what noise looks like.

And priced in points on the holdout, every dynamic candidate makes the model
**worse**, monotonically in how much of it is applied, while the gap to the
market is an order of magnitude larger than any of them:

```
SHIPPED: constant hfa + scale    MAE 10.3339 (+0.0000)  RMSE 13.2453 (+0.0000)
no HFA at all (hfa = 0)          MAE 10.4317 (+0.0979)  RMSE 13.4136 (+0.1683)
per-team HFA, shrink 0.25        MAE 10.3919 (+0.0580)  RMSE 13.3081 (+0.0628)
per-team HFA, shrink 0.50        MAE 10.5394 (+0.2055)  RMSE 13.4646 (+0.2193)
per-team HFA, shrink 1.00        MAE 11.0199 (+0.6860)  RMSE 14.0446 (+0.7993)
neutral site -> hfa 0            MAE 10.3403 (+0.0064)  RMSE 13.2447 (-0.0006)
MARKET (closing spread)          MAE  9.7658 (-0.5681)  RMSE 12.6160 (-0.6293)
```

That table also first read differently, and the correction matters enough to
state. With the uncorrected decomposition the per-team term looked like a tiny
**improvement** at low weights (−0.021 and −0.024 RMSE), inside a ±0.03 band
that two coefficients invented on the spot and never fitted — a rest
differential at 0.15 pts/day and a divisional adjustment of −0.5 — also
occupied. The reading then was "the measurement cannot separate any of these
from zero." With the estimator corrected, the per-team edges are larger and
unambiguously wrong: **every weight is worse, and worse in proportion.** The
weaker conclusion would still have been the right decision. It would have been
the right decision for a reason that was not true.

Only the neutral-site term is *correct* rather than merely harmless — a
neutral site is not a home game, so the constant should not apply — and it is
worth 0.0006 of RMSE on the 23 holdout games played at one. It is measured and
reported, not shipped, because a term that size cannot be told from nothing.

This is the P2b draft-capital result and the P2c CPOE result a third time.

**So the phase ships the instrument and the constant, and records the negative
result.** A *constant* HFA is worth +0.17 RMSE against having none — real,
free, and the only part of this subject the data supports. A dynamic one is
not built, and the reason is measured rather than asserted.

## What this hands P3

P3 keeps the distribution: the margin PMF with its spikes at |3| and |7|,
σ ≈ 14.2, totals, and deriving every market. It inherits a fitted and tested
conditional mean instead of having to build one, and it inherits a points
metric so its own work is measurable from the first task.

It also inherits the project's first absolute-scale statement of where the
model stands: **10.33 points of MAE against the market's 9.77.**

## Constraints

- venv is in the MAIN checkout:
  `/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv`
- No MLB paths: `run_daily.py`, `:(glob)analysis/*.py`, `pipeline/odds.py`,
  `tracker/`, `config.py`, `scripts/launchd/`. `analysis/nfl/**` is in scope —
  the glob is deliberately non-recursive.
- No launchd plist. Nothing here runs on a schedule.
- NFL code may not read a naive clock (`tests/test_nfl_utc_discipline.py`).
  `analysis/nfl` is already a scanned directory; the new script must be added
  to `NFL_PATHS` explicitly.
- Every NFL entry point loading nflverse must call `nflverse.use_shared_cache()`
  and be listed in `MUST_USE_SHARED_CACHE` — the tuple is explicit, so a script
  that is not added is not governed.

---

## Task 1 — the points metric, so the instrument can see an additive constant

`backtest.py` reports correlation and nothing else. Add mean absolute error and
root mean squared error against the realised margin, in points, with the same
refusal-to-be-vague that `correlation()` already has.

The null guard is the one that matters. polars' `.mean()` **skips** nulls, so
one null prediction reports an error over a smaller sample than the one it
names — the same silently-shrinking-sample failure `rating_edges` already
raises on, arriving one step later, and exactly what a left join against an
incomplete rating table produces.

Append to `analysis/nfl/backtest.py`, after `correlation()` and before
`summarise()`:

```python
# analysis/nfl/backtest.py (fragment — append after the correlation function)
def require_finite(priced: pl.DataFrame, column: str) -> pl.Series:
    """``column`` as a Series, raising unless every row carries a real number.

    polars' ``.mean()`` SKIPS nulls, so a single null prediction shrinks the
    denominator without shrinking the claim: nine games priced out of ten
    reports a mean over nine and calls it the sample. That is the same
    silently-smaller-sample failure `rating_edges` raises on, arriving one step
    later, and a null prediction is exactly what a left join against an
    incomplete rating table produces.

    NaN and infinity are refused for the same reason wearing a different face.
    A NaN propagates through the mean and reads as a number in a report; an
    infinity swamps every other game in an RMSE.
    """
    if column not in priced.columns:
        raise ValueError(
            f"{column!r} is not a column of the priced frame, which carries "
            f"{sorted(priced.columns)}. A points metric scores a prediction in "
            "POINTS — a rating edge is not one until margin.predict() has "
            "converted it."
        )
    if priced.height < 1:
        raise ValueError(
            "a points metric over 0 games averages to NaN, which reads as 'no "
            "error' rather than 'nothing ran'."
        )
    usable = (
        priced[column].cast(pl.Float64, strict=False).is_finite().fill_null(False)
    )
    unusable = priced.height - int(usable.sum())
    if unusable:
        raise ValueError(
            f"{column!r} is null, NaN or infinite in {unusable} of "
            f"{priced.height} games. polars skips nulls when averaging, so the "
            "error would be reported over a smaller sample than the one it "
            "names."
        )
    return priced[column]


def _errors(priced: pl.DataFrame, column: str) -> pl.Series:
    """``column`` minus the realised margin, once both are known to be real."""
    return require_finite(priced, column) - require_finite(priced, "result")


def mae(priced: pl.DataFrame, column: str = "predicted") -> float:
    """Mean absolute error in POINTS against the realised margin.

    The legible number: "the model's margin is off by this much on an average
    game." Robust to the fat tails NFL margins actually have.
    """
    return _errors(priced, column).abs().mean()


def rmse(priced: pl.DataFrame, column: str = "predicted") -> float:
    """Root mean squared error in POINTS against the realised margin.

    THE DECISION METRIC, because it is the sharper detector of the thing this
    phase is about. An additive bias `b` on an unbiased predictor raises the
    mean squared error by exactly `b**2`, so RMSE prices a wrong home-field
    constant directly. MAE's response to the same bias is `f(0) * b**2`, which
    for a margin distribution this wide is several times smaller.
    """
    return float((_errors(priced, column) ** 2).mean() ** 0.5)


def summarise_points(
    priced: pl.DataFrame,
    prediction: str = "predicted",
    market: str = "spread_line",
) -> dict:
    """n, the model's error and the market's, and the same split by phase.

    The points twin of `summarise()`. Both are reported, never one instead of
    the other: correlation is what P2a-P2c were measured on and comparability
    across phases is worth keeping, while points are what a price is made of.
    """
    summary = {
        "n": priced.height,
        "model": {"mae": mae(priced, prediction), "rmse": rmse(priced, prediction)},
        "market": {"mae": mae(priced, market), "rmse": rmse(priced, market)},
        "phases": {},
    }
    for name, lo, hi in PHASES:
        window = priced.filter(pl.col("week").is_between(lo, hi))
        if window.height >= 1:
            summary["phases"][name] = {
                "n": window.height,
                "model": {"mae": mae(window, prediction),
                          "rmse": rmse(window, prediction)},
                "market": {"mae": mae(window, market),
                           "rmse": rmse(window, market)},
            }
    return summary


def format_points_summary(summary: dict, label: str) -> str:
    """One human-readable block, in points, for a script and for a PR body."""
    def row(name: str, n: int, block: dict) -> str:
        return (
            f"  {name:<10}  model MAE {block['model']['mae']:6.3f} "
            f"RMSE {block['model']['rmse']:6.3f}   "
            f"market MAE {block['market']['mae']:6.3f} "
            f"RMSE {block['market']['rmse']:6.3f}   (n={n})"
        )
    lines = [f"{label}  n={summary['n']}  [POINTS]",
             row("overall", summary["n"], summary)]
    for name, phase in summary["phases"].items():
        lines.append(row(name, phase["n"], phase))
    return "\n".join(lines)
```

Append these eight tests to `tests/test_nfl_backtest.py`:

```python
# tests/test_nfl_backtest.py (fragment — APPEND, leave existing tests alone)
def _points(rows: list[dict]) -> pl.DataFrame:
    """A priced frame with predictions already in points."""
    base = {"season": 2021, "week": 5, "result": 0.0,
            "predicted": 0.0, "spread_line": 0.0}
    return pl.DataFrame([{**base, **r} for r in rows])


def test_mae_is_the_mean_absolute_error():
    """Dictated errors of 1, 3 and 8 average to 4.0."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 10.0, "predicted": 7.0},
        {"result": -4.0, "predicted": 4.0},
    ])
    assert backtest.mae(frame) == pytest.approx(4.0)


def test_rmse_is_the_root_mean_squared_error():
    """The same errors 1, 3 and 8 -> sqrt((1 + 9 + 64) / 3)."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 10.0, "predicted": 7.0},
        {"result": -4.0, "predicted": 4.0},
    ])
    assert backtest.rmse(frame) == pytest.approx((74.0 / 3.0) ** 0.5)


def test_rmse_sees_the_constant_bias_that_correlation_cannot():
    """The whole reason this phase exists, asserted rather than asserted about.

    Adding a constant to every prediction leaves correlation bit-identical and
    moves RMSE by exactly the square of the constant. A metric that cannot
    move is a metric that cannot fit.
    """
    frame = _points([
        {"result": float(i), "predicted": float(i)} for i in range(-5, 6)
    ])
    shifted = frame.with_columns((pl.col("predicted") + 3.0).alias("predicted"))
    assert backtest.correlation(frame, "predicted") == pytest.approx(
        backtest.correlation(shifted, "predicted"), abs=1e-12)
    assert backtest.rmse(frame) == pytest.approx(0.0)
    assert backtest.rmse(shifted) == pytest.approx(3.0)


def test_a_null_prediction_raises_rather_than_shrinking_the_sample():
    """polars averages over 2 rows and calls it 3 unless something objects."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 0.0, "predicted": 1.0},
        {"result": 0.0, "predicted": None},
    ])
    with pytest.raises(ValueError, match="smaller sample"):
        backtest.mae(frame)


def test_a_non_finite_prediction_raises():
    """A NaN propagates through a mean and still reads as a number."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": 0.0, "predicted": float("nan")},
    ])
    with pytest.raises(ValueError, match="smaller sample"):
        backtest.rmse(frame)


def test_a_null_realised_margin_raises_too():
    """The guard has to cover both sides; an ungraded game is not an error of 0."""
    frame = _points([
        {"result": 0.0, "predicted": 1.0},
        {"result": None, "predicted": 1.0},
    ])
    with pytest.raises(ValueError, match="smaller sample"):
        backtest.mae(frame)


def test_a_missing_prediction_column_raises_and_says_what_to_do():
    """Scoring `edge` in points is a units error, not a small one."""
    frame = _points([{"result": 0.0, "predicted": 1.0}]).drop("predicted")
    with pytest.raises(ValueError, match="margin.predict"):
        backtest.mae(frame)


def test_summarise_points_reports_model_market_and_phases():
    frame = _points(
        [{"week": 3, "result": 7.0, "predicted": 4.0, "spread_line": 6.0}] * 2
        + [{"week": 12, "result": -3.0, "predicted": 0.0, "spread_line": -1.0}] * 2
    )
    summary = backtest.summarise_points(frame)
    assert summary["n"] == 4
    assert summary["model"]["mae"] == pytest.approx(3.0)
    assert summary["market"]["mae"] == pytest.approx(1.5)
    assert set(summary["phases"]) == {"wk 2-4", "wk 10-18"}
    assert summary["phases"]["wk 2-4"]["model"]["rmse"] == pytest.approx(3.0)
```

**Verify:** `python -m pytest tests/test_nfl_backtest.py -q` → 8 new tests pass.
**Mutation-check before review:** delete the `unusable` branch of
`require_finite` and confirm three tests fail; restore it.

**Commit:** `feat: give the backtest an eye for points, not just ordering`

---

## Task 2 — `analysis/nfl/margin.py`: the fitted edge → margin map

The conditional mean, `margin = hfa + points_per_rating * edge`, fitted by
ordinary least squares on the **tuning window only**.

Two guards carry the honesty. `fit_scale` raises if handed a row from the
holdout window — the structural analogue of `fit.assert_disjoint`, so a leak
is impossible rather than merely discouraged. And 2020 is excluded by name:
it was played in empty stadiums, and including it drags the fitted constant
from 1.87 down to 1.45, a 0.43-point error in the one coefficient this phase
exists to get right.

Note what is deliberately NOT done: MASTER_NOTES records a league HFA of
~2.3 points, and that number is **not** imported here. It was measured over
2002-2019 *and* 2021-2025, and 2021-2025 is the holdout. Using it would be a
leak that reads like prudence.

Create `analysis/nfl/margin.py`:

```python
# analysis/nfl/margin.py
"""Rating edge -> expected margin, in POINTS: the scale, and the constant on top.

WHY THIS EXISTS. Every number P2a through P2c reported is a CORRELATION, and
correlation is invariant under ``x -> a*x + b`` for a > 0. That was deliberate
— those phases modelled ordering, not points. But it means the instrument
could not see either of the two quantities this module supplies:

    margin = hfa + points_per_rating * edge

because ``points_per_rating`` is exactly that ``a`` and ``hfa`` is exactly that
``b``. Measured on the shipped model, corr(edge + c, result) is +0.3650997432
for c = 0, 2.3, 100 and -50 — identical to ten decimal places. So P2d's first
job was not to model home advantage but to build the eye that can see it.

WHAT THIS IS NOT. A conditional MEAN, not a distribution. P3 owes the margin
PMF with its spikes at |3| and |7|, sigma ~= 14.2, totals, and the derivation
of every market from them. Nothing here prices a bet.

THE CONSTANT IS FITTED, NEVER IMPORTED. MASTER_NOTES records a league home
advantage of ~2.3 points and that number is deliberately not used here: it was
measured over 2002-2019 AND 2021-2025, and 2021-2025 is the holdout. Importing
it would be a leak that reads like prudence. What ships is fitted on the
tuning window alone, and `fit_scale` raises rather than accept a holdout row.

HOME ADVANTAGE IS A CONSTANT, MEASURED AND NOT ASSUMED. See `hfa_components`.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from . import backtest

# 2020 was played in empty or near-empty stadiums, and it is the only season
# in the modern record that was. Measured 2026-08-15: HFA was +0.17 that year
# against +2.41 in 2011-2019 and +2.25 in 2021-2025. It sits inside the tuning
# window, so leaving it in drags the fitted constant from 1.87 to 1.45 — a
# 0.43-point error in the one coefficient this module exists to get right.
#
# This is an exclusion on a KNOWN exogenous fact about the tuning window, not
# a choice made by looking at the holdout. That distinction is the whole
# difference between a covariate and a peek.
EMPTY_STADIUM_SEASONS = (2020,)

# Mirrors fit.HOLDOUT_SEASONS. Duplicated as a default rather than imported so
# that `fit_scale` has no reason to import the parameter search, and stated
# rather than implied so the guard below is legible at the call site.
HOLDOUT_SEASONS = (2021, 2025)


@dataclass(frozen=True)
class MarginParams:
    """The two coefficients correlation is blind to."""

    hfa: float                # points, when two equally rated teams meet
    points_per_rating: float  # points per unit of rating edge

    def __post_init__(self) -> None:
        for name in ("hfa", "points_per_rating"):
            value = getattr(self, name)
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError(f"{name} must be finite, got {value!r}")
        if self.points_per_rating == 0.0:
            raise ValueError(
                "points_per_rating of 0 predicts the same margin for every "
                "game, which is a rating switched off rather than a scale. A "
                "NEGATIVE value is allowed: it means the rating is "
                "anti-predictive, which is a result worth reporting honestly "
                "rather than a state worth forbidding."
            )


def fit_scale(
    priced: pl.DataFrame,
    holdout: tuple[int, int] = HOLDOUT_SEASONS,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
) -> MarginParams:
    """Least squares of realised margin on rating edge, over TUNING games only.

    The holdout guard is structural, not advisory: a frame carrying even one
    season inside ``holdout`` raises. `fit.py` enforces the same direction for
    the filter's parameters by handing `select` a mapping it cannot widen;
    this is the same idea for a frame, which can be.
    """
    for column in ("season", "edge", "result"):
        if column not in priced.columns:
            raise ValueError(
                f"fit_scale needs a {column!r} column; the frame carries "
                f"{sorted(priced.columns)}. Pass the output of "
                "backtest.rating_edges()."
            )
    lo, hi = holdout
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_scale was handed games from held-out season(s) {leaked}. The "
            "scale and the home-field constant would then be fitted on the "
            "games they are later reported on, which is the P2a mistake in "
            "different clothes."
        )
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    if frame.height < 2:
        raise ValueError(
            f"a line needs at least 2 games, got {frame.height} after "
            f"excluding seasons {exclude_seasons}."
        )
    edge = backtest.require_finite(frame, "edge")
    result = backtest.require_finite(frame, "result")
    # DEGENERACY IS TESTED ON THE STORED VALUES, not on a derived sum, which
    # is the same test `correlation()` makes and for the same reason. Measured
    # 2026-08-21: polars sums Float64 pairwise, so the mean of three stored
    # 0.1s is 0.10000000000000002, every deviation is -1.39e-17 instead of
    # 0.0, and the sum of their squares is 5.78e-34. A `spread == 0.0` guard
    # therefore does not fire on a perfectly degenerate rating, and the slope
    # becomes a real division by a denormal — 0.0 when the margins happen to
    # be constant too, and astronomically large when they are not. Either one
    # then multiplies every edge into a price.
    if edge.n_unique() < 2:
        raise ValueError(
            f"`edge` takes one value across all {frame.height} games, so the "
            "slope is undefined rather than flat. Dividing by the spread here "
            "would produce a number that propagates into every price."
        )
    mean_edge, mean_result = edge.mean(), result.mean()
    spread = float(((edge - mean_edge) ** 2).sum())
    slope = float(((edge - mean_edge) * (result - mean_result)).sum()) / spread
    return MarginParams(
        hfa=float(mean_result) - slope * float(mean_edge),
        points_per_rating=slope,
    )


def predict(
    priced: pl.DataFrame,
    params: MarginParams,
    column: str = "predicted",
) -> pl.DataFrame:
    """``priced`` with a points prediction added, leaving ``edge`` untouched.

    A new column rather than a rewrite, for the reason `qb.apply_to` keeps
    `qb_adjustment`: a price that cannot be decomposed cannot be explained,
    and P4 will ask how much of an edge came from where.
    """
    if column in priced.columns:
        raise ValueError(
            f"{column!r} is already a column of the priced frame. Overwriting "
            "it would silently discard whichever prediction got there first, "
            "and both would keep reading like the current one."
        )
    backtest.require_finite(priced, "edge")
    return priced.with_columns(
        (params.hfa + params.points_per_rating * pl.col("edge")).alias(column)
    )
```

Create `tests/test_nfl_margin.py` with these seven tests:

```python
# tests/test_nfl_margin.py
"""The points scale, and the measurement that says home advantage is constant."""
import polars as pl
import pytest

from analysis.nfl import margin


def _priced(rows: list[dict]) -> pl.DataFrame:
    base = {"game_id": "g", "season": 2018, "week": 5,
            "home_team": "KC", "away_team": "BUF",
            "result": 0.0, "spread_line": 0.0, "edge": 0.0}
    return pl.DataFrame([{**base, **r} for r in rows])


def _dictated(hfa: float, slope: float, edges, season: int = 2018,
              per_team_hfa: dict[str, float] | None = None) -> pl.DataFrame:
    """Games whose margin is EXACTLY ``hfa + slope * edge``, by construction.

    Nothing here is left to happen: the answer is dictated and the test asks
    whether the code recovers it.
    """
    per_team_hfa = per_team_hfa or {}
    return _priced([
        {"game_id": f"g{i}", "season": season, "edge": e,
         "result": hfa + slope * e + per_team_hfa.get("KC", 0.0)}
        for i, e in enumerate(edges)
    ])


def test_fit_recovers_a_dictated_slope_and_intercept():
    params = margin.fit_scale(_dictated(3.0, 40.0, [-0.2, -0.05, 0.0, 0.1, 0.3]))
    assert params.hfa == pytest.approx(3.0)
    assert params.points_per_rating == pytest.approx(40.0)


def test_the_intercept_is_the_margin_between_equally_rated_teams():
    """That is what makes the intercept a home-field advantage and not a fudge."""
    params = margin.fit_scale(_dictated(2.5, 50.0, [-0.3, -0.1, 0.1, 0.3]))
    predicted = margin.predict(_priced([{"edge": 0.0}]), params)
    assert predicted["predicted"].to_list() == [pytest.approx(2.5)]


def test_fitting_on_a_holdout_season_raises():
    """The scale may not be fitted on the games it is later reported on."""
    frame = pl.concat([
        _dictated(3.0, 40.0, [-0.2, 0.0, 0.2], season=2018),
        _dictated(3.0, 40.0, [-0.1, 0.1], season=2023),
    ])
    with pytest.raises(ValueError, match="held-out season"):
        margin.fit_scale(frame)


def test_the_empty_stadium_season_is_excluded_from_the_fit():
    """DICTATED, not hoped for: 2020 is given a different intercept on purpose.

    Both seasons carry the same slope, so only the constant can move. If 2020
    were pooled in, the fitted hfa would land between 2.0 and 12.0; excluded,
    it must be exactly 2.0.
    """
    frame = pl.concat([
        _dictated(2.0, 40.0, [-0.2, -0.1, 0.1, 0.2], season=2018),
        _dictated(12.0, 40.0, [-0.2, -0.1, 0.1, 0.2], season=2020),
    ])
    assert margin.fit_scale(frame).hfa == pytest.approx(2.0)
    assert margin.fit_scale(frame, exclude_seasons=()).hfa == pytest.approx(7.0)


def test_a_constant_edge_raises_rather_than_dividing_by_zero():
    """A degenerate rating must lose the fit, not silently win a price.

    THE EXACT-ZERO TEST DOES NOT FIRE HERE, which is why the guard reads
    `n_unique` instead. Measured 2026-08-21: polars sums Float64 pairwise, so
    the mean of three stored 0.1s is 0.10000000000000002, every deviation is
    -1.39e-17 rather than 0.0, and the sum of their squares is 5.78e-34. The
    assertion below pins that artifact so the guard cannot be "simplified"
    back into one that passes on the very input it names.
    """
    frame = _dictated(3.0, 40.0, [0.1, 0.1, 0.1])
    deviations = frame["edge"] - frame["edge"].mean()
    assert float((deviations ** 2).sum()) != 0.0, (
        "polars now sums this exactly; the test no longer pins the artifact "
        "it describes, so re-derive the guard rather than trusting it"
    )
    with pytest.raises(ValueError, match="one value"):
        margin.fit_scale(frame)


def test_predict_adds_points_without_touching_the_edge():
    frame = _priced([{"edge": 0.1}, {"edge": -0.2}])
    out = margin.predict(frame, margin.MarginParams(hfa=2.0, points_per_rating=50.0))
    assert out["predicted"].to_list() == [pytest.approx(7.0), pytest.approx(-8.0)]
    assert out["edge"].to_list() == frame["edge"].to_list()


def test_predict_refuses_to_overwrite_an_existing_prediction_column():
    """Two predictions in one frame both read like the current one."""
    frame = _priced([{"edge": 0.1}]).with_columns(pl.lit(99.0).alias("predicted"))
    with pytest.raises(ValueError, match="already a column"):
        margin.predict(frame, margin.MarginParams(hfa=2.0, points_per_rating=50.0))
```

**Verify:** `python -m pytest tests/test_nfl_margin.py -q` → 7 pass.
**Mutation-check before review:** drop the `leaked` guard and confirm
`test_fitting_on_a_holdout_season_raises` fails; drop the `exclude_seasons`
filter and confirm the 2020 test fails. Restore both.

**Commit:** `feat: fit the rating edge to points, on the tuning window alone`

---

## Task 3 — the measurement that says home advantage is a constant

The question P2d was named for: does home advantage vary by team? Answering it
needs the confound removed first. **A team's home margin is not its home
advantage** — good teams win at home because they are good. Cancel strength by
taking each team's home mean minus its away mean, and decompose what is left
into the part that could be real and the part that is sampling scatter.

Run it on the **residual** from the fitted map rather than on raw margin.
Opponent strength is then already removed, so the sampling term is game noise
rather than game noise plus schedule variation — which would otherwise
over-subtract and bias the answer toward "no signal" for free. The conclusion
has to be earned by the data, not by a conservative estimator.

Append to `analysis/nfl/margin.py`:

```python
# analysis/nfl/margin.py (fragment — append)
def hfa_components(
    priced: pl.DataFrame,
    params: MarginParams,
    exclude_seasons: tuple[int, ...] = EMPTY_STADIUM_SEASONS,
) -> dict:
    """Is home advantage a per-team quantity, or one league constant?

    HOME MINUS AWAY, because a team's home margin is not its home advantage:
    good teams win at home because they are good. Writing the margin as
    ``s_home - s_away + h_home``, a team's mean home margin is
    ``s_T - mean(s_opp) + h_T`` and its mean away margin (from its own side) is
    ``s_T - mean(s_opp) - mean(h_opp)``, so the difference cancels the strength
    term EXACTLY. Skipping this step is not a subtlety: on real data it puts
    NE, GB, BAL and SEA at the top of a "home advantage" table that is
    measuring how good they were.

    ON THE RESIDUAL, not the raw margin, so opponent strength is already
    removed by the fitted map. Otherwise the sampling term absorbs schedule
    variation as well as game noise and over-subtracts, biasing the answer
    toward "no signal" for nothing. The conclusion has to be earned.

    Strength the map MISSES still lands in the residual, and shows up as
    within-team scatter across a team's home games — so it is counted as game
    noise and inflates the term that gets subtracted. The residual bias
    therefore still runs toward "no signal", just far less of it. Read a
    negative answer as conservative, never as overstated.

    THE FINITE-LEAGUE CORRECTION, which is easy to miss and is worth 6.3% of
    the answer at N=32. A team's opponents average ``(sum(h) - h_T)/(N - 1)``,
    NOT ``mean(h)`` — a team never plays itself. Carrying that through,

        diff_T = k * h_T + mean(h) * N/(N - 1),   k = (N - 2)/(N - 1)

    so the raw difference is an ATTENUATED copy of the thing being measured,
    and every variance built from it is attenuated by ``k**2``. Dividing back
    out is what makes ``implied_true`` an estimate of the between-team variance
    itself rather than of 0.937 of it. ``mean(diff)`` is still exactly
    ``2 * mean(h)``, so the league constant needs no correction.

    THE NOISE ESTIMATE COMES FROM THE HOME SIDE ONLY, pooled across teams. A
    team's home residuals vary only by game noise, because its own home edge
    is the same in every one of them. Its AWAY residuals also carry the spread
    of its OPPONENTS' home edges — which is the very quantity being measured,
    so using them would subtract the signal from itself. Measured on the
    six-team fixture with a dictated between-team variance of 15.0 and no noise
    at all, the away side reports a sampling variance of 5.625 where the truth
    is 0, and the answer comes back 9.375 instead of 15.0.

    Returns ``observed``, ``sampling`` and ``implied_true`` between-team
    variances. ``implied_true = observed - sampling``, and a NEGATIVE value is
    the honest signature of no signal at all: the teams differ by less than
    chance alone would make them differ. Reported rather than clamped to zero,
    because "negative" and "small" are different findings.
    """
    frame = priced.filter(~pl.col("season").is_in(exclude_seasons))
    backtest.require_finite(frame, "edge")
    backtest.require_finite(frame, "result")
    residual = frame.with_columns(
        (pl.col("result") - (params.hfa + params.points_per_rating * pl.col("edge")))
        .alias("_residual")
    )
    home = residual.select(pl.col("home_team").alias("team"),
                           pl.col("_residual").alias("m"))
    away = residual.select(pl.col("away_team").alias("team"),
                           (-pl.col("_residual")).alias("m"))
    at_home = home.group_by("team").agg(
        pl.len().alias("nh"), pl.col("m").mean().alias("mh"),
        pl.col("m").std().alias("sh"))
    at_away = away.group_by("team").agg(
        pl.len().alias("na"), pl.col("m").mean().alias("ma"))
    per_team = at_home.join(at_away, on="team", how="inner").sort("team")
    seen = set(home["team"].to_list()) | set(away["team"].to_list())
    missing = sorted(seen - set(per_team["team"].to_list()))
    if missing:
        raise ValueError(
            f"{missing} appear on only one side of the ledger, so strength "
            "cannot be cancelled for them. Dropping them would shrink the "
            "sample without saying so, and would drop exactly the teams whose "
            "schedule is unusual."
        )
    thin = per_team.filter((pl.col("nh") < 2) | (pl.col("na") < 2))
    if thin.height:
        raise ValueError(
            f"{sorted(thin['team'].to_list())} have fewer than 2 games on one "
            "side. Two home games are the minimum for the game-noise variance "
            "this decomposition subtracts, and two away games the minimum for "
            "an away mean that is not a single game."
        )
    teams = per_team.height
    if teams < 3:
        raise ValueError(
            f"the finite-league correction (N - 2)/(N - 1) is 0 at N=2, so a "
            f"{teams}-team league cannot be decomposed: with one opponent, "
            "home-minus-away measures the pair and not either team."
        )
    attenuation = (teams - 2) / (teams - 1)
    per_team = per_team.with_columns((pl.col("mh") - pl.col("ma")).alias("diff"))
    league = float(per_team["diff"].mean()) / 2.0
    per_team = per_team.with_columns(
        ((pl.col("diff") - league * teams / (teams - 1)) / attenuation).alias("hfa")
    )
    observed = float(per_team.select(((pl.col("hfa") - league) ** 2).mean()).item())
    noise = float(per_team.select(
        (pl.col("sh") ** 2 * (pl.col("nh") - 1)).sum() / (pl.col("nh") - 1).sum()
    ).item())
    sampling = float(per_team.select(
        (noise / pl.col("nh") + noise / pl.col("na")).mean()
    ).item()) / attenuation ** 2
    return {
        "teams": teams,
        "league": league,
        "observed": observed,
        "sampling": sampling,
        "implied_true": observed - sampling,
        "per_team": per_team.select("team", "nh", "na", "hfa").sort(
            "hfa", descending=True),
    }
```

Append these five tests to `tests/test_nfl_margin.py`. Every one of them is
deterministic: a decomposition of variances estimated from 32 team-means is far
too noisy for a random fixture to assert anything — measured, the seed-to-seed
range of `implied_true` under pure noise spans ±8 points of variance at N=32
even though its mean is −0.7. So the conditions are dictated, never sampled.

```python
# tests/test_nfl_margin.py (fragment — APPEND, leave existing tests alone)
_RING = ("KC", "BUF", "DEN", "LV", "SEA", "LAC")

# The map `_round_robin` builds its margins from. Handed to hfa_components
# directly rather than refitted, so the residual is EXACTLY the dictated home
# edge and each test isolates the decomposition from the fit. One test below
# deliberately goes through fit_scale instead, to keep the two connected.
_MAP = margin.MarginParams(hfa=2.0, points_per_rating=50.0)


def _round_robin(strength: dict[str, float], home_edge: dict[str, float],
                 noise: dict[tuple[str, str], float] | None = None,
                 hidden: dict[str, float] | None = None,
                 season: int = 2018) -> pl.DataFrame:
    """Every team home and away against every other, margins DICTATED exactly.

        margin = _MAP.hfa + _MAP.points_per_rating * edge
                 + hidden[home] - hidden[away] + home_edge[home] + noise

    with ``edge = (strength[home] - strength[away]) / _MAP.points_per_rating``,
    so the residual against `_MAP` is exactly the hidden strength difference
    plus the home edge plus the noise. Nothing is left to emerge.

    ``hidden`` is STRENGTH THE RATING CANNOT SEE — it enters the margin but not
    the edge, so the fitted map cannot remove it and it survives into the
    residual as a per-team term. That is the realistic case, and it is the only
    one in which the home-minus-away step does any work: when the edge captures
    strength perfectly the residual is already clean, and a raw home mean would
    pass a test that this fixture must fail.
    """
    noise, hidden = noise or {}, hidden or {}
    rows = []
    for home in _RING:
        for away in _RING:
            if home == away:
                continue
            edge = (strength[home] - strength[away]) / _MAP.points_per_rating
            rows.append({
                "game_id": f"{season}_{home}_{away}", "season": season, "week": 5,
                "home_team": home, "away_team": away, "edge": edge,
                "spread_line": 0.0,
                "result": (_MAP.hfa + _MAP.points_per_rating * edge
                           + hidden.get(home, 0.0) - hidden.get(away, 0.0)
                           + home_edge[home] + noise.get((home, away), 0.0)),
            })
    return pl.DataFrame(rows)


def test_a_dictated_per_team_advantage_is_recovered_exactly():
    """No noise, so `sampling` must be 0 and `implied_true` the dictated variance.

    EXACTLY, not approximately, because this one test pins BOTH corrections the
    naive decomposition is missing. Without the finite-league factor the six
    teams return 0.8 * 6.0 = 4.8 for KC and 9.6 for the variance; without the
    home-only noise estimate `sampling` comes back 5.625 instead of 0 and the
    answer 9.375 instead of 15.0. At the real N=32 those errors are quieter —
    6.3% and a fraction of the away-side spread — and would simply have made
    every number this phase reports a little too small.
    """
    edges = {"KC": 6.0, "BUF": -6.0, "DEN": 3.0,
             "LV": -3.0, "SEA": 0.0, "LAC": 0.0}
    out = margin.hfa_components(
        _round_robin({t: 0.0 for t in _RING}, edges), _MAP)
    assert out["sampling"] == pytest.approx(0.0, abs=1e-9)
    assert out["observed"] == pytest.approx(15.0)
    assert out["implied_true"] == pytest.approx(15.0)
    recovered = dict(zip(out["per_team"]["team"], out["per_team"]["hfa"]))
    assert recovered["KC"] == pytest.approx(6.0)
    assert recovered["BUF"] == pytest.approx(-6.0)


def test_team_strength_does_not_masquerade_as_home_advantage():
    """The defect this decomposition exists to avoid, asserted where it bites.

    DEN is 14 points better than LV in a way the RATING CANNOT SEE, and neither
    has any home advantage. The strength therefore survives the fitted map and
    lands in the residual, where a per-team mean reports it as a 33.6-point
    spread of "home advantage" and home-minus-away must report zero.

    Putting the strength somewhere the edge captures it would make this test
    decorative: the fit would remove it, the residual would be zero, and a raw
    home mean would pass too. Measured — that is exactly what the first version
    of this test did.

    It is also the one test that goes through `fit_scale`, so a sign or scale
    disagreement between the fit and the decomposition cannot hide behind
    dictated parameters everywhere. `strength` and `hidden` are put on
    different teams with zero covariance so the fit still recovers `_MAP`
    exactly.
    """
    strength = {"KC": 10.0, "BUF": -10.0, "DEN": 0.0,
                "LV": 0.0, "SEA": 0.0, "LAC": 0.0}
    hidden = {"KC": 0.0, "BUF": 0.0, "DEN": 14.0,
              "LV": -14.0, "SEA": 0.0, "LAC": 0.0}
    frame = _round_robin(strength, {t: 0.0 for t in _RING}, hidden=hidden)
    fitted = margin.fit_scale(frame)
    assert fitted.points_per_rating == pytest.approx(_MAP.points_per_rating)
    assert fitted.hfa == pytest.approx(_MAP.hfa)

    residual = frame.with_columns(
        (pl.col("result")
         - (fitted.hfa + fitted.points_per_rating * pl.col("edge"))).alias("r"))
    naive = (residual.filter(pl.col("home_team") == "DEN")["r"].mean()
             - residual.filter(pl.col("home_team") == "LV")["r"].mean())
    assert naive > 30.0, "the naive statistic must be badly wrong, or the test is vacuous"

    out = margin.hfa_components(frame, fitted)
    assert out["observed"] == pytest.approx(0.0, abs=1e-9)
    # `sampling` is POSITIVE here and that is correct, not a leak: DEN's home
    # residuals differ across opponents because the rating cannot see their
    # strength either, and from this model's point of view that variation is
    # unpredictable — which is what game noise means. It inflates the term
    # that gets SUBTRACTED, so the bias runs toward "no signal". That is the
    # safe direction, and it is why the negative answer on real data is a
    # conservative reading rather than an overstated one.
    assert out["sampling"] > 0.0
    assert out["implied_true"] < 0.0


def test_identical_teams_return_a_negative_implied_variance():
    """Noise that no team gets more of than another — dictated, not sampled.

    The residual depends only on how far the visitor sits around the ring, so
    every team hosts the same multiset of shocks and visits the same one. Their
    means are therefore identical, `observed` is exactly 0, and `implied_true`
    is exactly minus the sampling variance. That is what the real data's
    negative answer means: the teams differ by LESS than chance alone would
    make them differ.

    Asserting this on random noise instead would be asserting that a single
    draw happened to land below zero — measured at N=32, single-seed
    `implied_true` ranges over +/-8 points of variance, so that test would pass
    or fail on the seed.

    A NOTE ON A NUMBER THIS DOCSTRING USED TO CARRY. It said that range sat
    "around a mean of -0.7" and called it noise. It was not noise. It was a
    systematic bias in `sampling`, worth exactly -(2/N) of it, and correcting
    that is what moved the expected value below from 625.0 to 1250/3. A
    measurement taken with a broken instrument reads like a measurement.
    """
    ladder = (-40.0, -20.0, 0.0, 20.0, 40.0)
    circulant = {
        (home, away): ladder[(j - i) % len(_RING) - 1]
        for i, home in enumerate(_RING)
        for j, away in enumerate(_RING) if home != away
    }
    out = margin.hfa_components(
        _round_robin({t: 0.0 for t in _RING}, {t: 0.0 for t in _RING},
                     noise=circulant), _MAP)
    assert out["observed"] == pytest.approx(0.0, abs=1e-9)
    # var(ladder, ddof=1) = 1000; sampling = 1000 * (1/5 + 1/5) / 0.8**2
    assert out["sampling"] == pytest.approx(625.0)
    assert out["implied_true"] == pytest.approx(-625.0)


def test_a_team_seen_on_only_one_side_raises():
    frame = _round_robin({t: 0.0 for t in _RING}, {t: 0.0 for t in _RING})
    only_home = frame.filter(
        (pl.col("home_team") != "LAC") | (pl.col("away_team") == "SEA")
    ).filter(pl.col("away_team") != "LAC")
    with pytest.raises(ValueError, match="only one side"):
        margin.hfa_components(only_home, _MAP)


def test_the_empty_stadium_season_is_excluded_from_the_components():
    """2020 is given a huge dictated per-team advantage that must not appear."""
    frame = pl.concat([
        _round_robin({t: 0.0 for t in _RING}, {t: 0.0 for t in _RING},
                     season=2018),
        _round_robin({t: 0.0 for t in _RING},
                     {t: 30.0 if t == "KC" else -6.0 for t in _RING},
                     season=2020),
    ])
    assert margin.hfa_components(frame, _MAP)["observed"] == pytest.approx(
        0.0, abs=1e-9)
    assert margin.hfa_components(frame, _MAP, exclude_seasons=())[
        "observed"] > 1.0
```

**Verify:** `python -m pytest tests/test_nfl_margin.py -q` → 12 pass (7 + 5).
**Mutation-check before review:** replace the home-minus-away difference with
the raw home mean and confirm `test_team_strength_does_not_masquerade...`
fails; remove the `missing` guard and confirm the one-sided test fails.

**Commit:** `feat: measure whether home advantage varies by team, with strength cancelled`

---

## Task 4 — `scripts/nfl_margin_fit.py`, and the two discipline tuples

The report that produces every number this phase claims. Report-only: it prints
and writes nothing, the same contract as `scripts/fit_nfl_state.py`, because a
fit that silently rewrites the model's defaults is a fit nobody reviews.

`HISTORY_FROM = 1999` and it matters — see the finding recorded in Task 5.

Create `scripts/nfl_margin_fit.py`:

```python
# scripts/nfl_margin_fit.py
"""Fit the rating edge to POINTS on 2016-2020, score it once on 2021-2025.

    python scripts/nfl_margin_fit.py

Report-only: it prints and writes nothing. Promoting a result means editing
margin.FITTED and MarginParams by hand, which is deliberate — the same
contract as scripts/fit_nfl_state.py.

WHAT IT ANSWERS, which correlation could not. corr(edge + c, result) is
identical for every c, so P2a-P2c could not see the home-field constant at all.
This prints the model's error in POINTS beside the market's, and then asks
whether home advantage varies by team once team strength is cancelled.

HISTORY_FROM IS 1999 AND IT MATTERS. The state filter is insensitive to it by
design, but the QB layer is not: a quarterback's career average depends on how
much of his career was loaded. Measured 2026-08-21, holding everything else
fixed — 2014: tune 0.3608 / holdout 0.3651. 1999: tune 0.3613 / holdout 0.3655,
which is what P2c recorded. Naming it here is how that stops being an
unrecorded input.
"""
from __future__ import annotations

import sys
from pathlib import Path

import nflreadpy as nfl
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from analysis.nfl import backtest, fit, margin, qb, state  # noqa: E402
from pipeline.nfl import nflverse  # noqa: E402

HISTORY_FROM = 1999

# The columns the QB layer reads. Selected explicitly because load_pbp returns
# 372 and carrying them all through two passes is what made a walk-forward
# take 48 minutes instead of 5.
QB_COLUMNS = ("season", "week", "posteam", "play_type",
              "passer_player_id", "qb_epa", "cpoe")

# Rejected candidates, priced so the rejection is reproducible rather than a
# claim in a notes file. The SELECTION was made on the tuning window by
# hfa_components; this table is a REPORT of what the holdout would have said,
# printed after the fact and never fed back into a choice.
PER_TEAM_SHRINKAGE = (0.25, 0.50, 1.00)


def _rated(pbp: pl.DataFrame, qb_pbp: pl.DataFrame) -> pl.DataFrame:
    """The shipped P2c model: state-space rating plus the QB adjustment."""
    return qb.apply_to(
        state.run_filter(state.weekly_observations(pbp)),
        qb.team_adjustment(qb_pbp),
    )


def _price(rated: pl.DataFrame, schedules: pl.DataFrame,
           seasons: tuple[int, int]) -> pl.DataFrame:
    games = backtest.evaluation_games(schedules, seasons=seasons)
    priced = backtest.rating_edges(games, lambda s, w: rated.filter(
        (pl.col("season") == s) & (pl.col("week") == w)
    ))
    # `location` is not something evaluation_games carries, and the neutral-site
    # candidate below needs it. Joined here rather than widening the harness,
    # because it is a property of the venue and not of the rating.
    return priced.join(schedules.select("game_id", "location"),
                       on="game_id", how="left", validate="1:1")


def _per_team_table(priced: pl.DataFrame, params: margin.MarginParams,
                    components: dict) -> pl.DataFrame:
    """Each team's fitted home edge, joined onto a frame by home and away."""
    edges = components["per_team"].select("team", "hfa")
    return (
        priced
        .join(edges.rename({"team": "home_team", "hfa": "_home_edge"}),
              on="home_team", how="left")
        .join(edges.rename({"team": "away_team", "hfa": "_away_edge"}),
              on="away_team", how="left")
    )


def main() -> None:
    nflverse.use_shared_cache()   # disk cache: see its docstring
    fit.assert_disjoint(fit.TUNE_SEASONS, fit.HOLDOUT_SEASONS)

    last = fit.HOLDOUT_SEASONS[1]
    print(f"loading pbp {HISTORY_FROM}-{last} ...", flush=True)
    raw = nfl.load_pbp(seasons=list(range(HISTORY_FROM, last + 1)))
    rated = _rated(backtest.narrow(raw), raw.select(list(QB_COLUMNS)))
    del raw
    schedules = nfl.load_schedules()

    tune = _price(rated, schedules, fit.TUNE_SEASONS)
    holdout = _price(rated, schedules, fit.HOLDOUT_SEASONS)
    print(f"\ncorrelation   tune {backtest.correlation(tune):+.4f}   "
          f"holdout {backtest.correlation(holdout):+.4f}   "
          "(the metric that cannot see any of what follows)")

    params = margin.fit_scale(tune)
    print(f"\nFITTED on {fit.TUNE_SEASONS}, excluding "
          f"{margin.EMPTY_STADIUM_SEASONS}:")
    print(f"  hfa                {params.hfa:.4f}")
    print(f"  points_per_rating  {params.points_per_rating:.4f}\n")
    for label, priced in (("tune   ", tune), ("HOLDOUT", holdout)):
        print(backtest.format_points_summary(
            backtest.summarise_points(margin.predict(priced, params)), label))
        print()

    print("home advantage, with team strength cancelled "
          "(negative implied_true = no signal at all):")
    for label, priced in (("tune   ", tune), ("HOLDOUT", holdout)):
        c = margin.hfa_components(priced, params)
        print(f"  {label}  teams {c['teams']}  league {c['league']:+.3f}  "
              f"observed {c['observed']:6.3f}  sampling {c['sampling']:6.3f}  "
              f"implied_true {c['implied_true']:+7.3f}")

    print("\nrejected candidates on the HOLDOUT — a REPORT, not a selection.")
    print("The choice was made on the tuning window above, before this ran.")
    components = margin.hfa_components(tune, params)
    joined = _per_team_table(margin.predict(holdout, params), params, components)
    base_mae = backtest.mae(joined)
    base_rmse = backtest.rmse(joined)
    candidates = {
        "SHIPPED: constant hfa + scale": pl.col("predicted"),
        "no HFA at all (hfa = 0)": pl.col("predicted") - params.hfa,
    }
    for weight in PER_TEAM_SHRINKAGE:
        candidates[f"per-team HFA, shrink {weight:.2f}"] = (
            pl.col("predicted")
            + weight * (pl.col("_home_edge").fill_null(0.0)
                        - pl.col("_away_edge").fill_null(0.0))
        )
    # The one structurally certain dynamic term: a neutral site is not a home
    # game, so the constant should not apply. It is correct in principle and
    # worth 0.0006 of RMSE on the 23 holdout games that are played at one.
    candidates["neutral site -> hfa 0"] = (
        pl.when(pl.col("location") == "Neutral")
        .then(pl.col("predicted") - params.hfa)
        .otherwise(pl.col("predicted"))
    )
    candidates["MARKET (closing spread)"] = pl.col("spread_line")
    for label, expression in candidates.items():
        scored = joined.with_columns(expression.alias("_candidate"))
        m = backtest.mae(scored, "_candidate")
        r = backtest.rmse(scored, "_candidate")
        print(f"  {label:<32} MAE {m:7.4f} ({m - base_mae:+.4f})  "
              f"RMSE {r:7.4f} ({r - base_rmse:+.4f})")

    # Compared at the precision margin.FITTED actually records. The shipped
    # constants are rounded to four decimals — 1e-4 of a point, far below
    # anything a price can mean — while fit_scale returns full precision, so an
    # exact comparison can never be equal and the note would fire on every run.
    # A promotion note that always prints is a promotion note nobody reads.
    places = 4
    shipped = margin.MarginParams()
    if (shipped.hfa, shipped.points_per_rating) != (
            round(params.hfa, places), round(params.points_per_rating, places)):
        print(f"\nNOTE: the fit differs from the shipped defaults ({shipped}).")
        print("Promote it by editing analysis/nfl/margin.py, not from here.")


if __name__ == "__main__":
    main()
```

The script is governed by neither discipline guard until it is named in them.
Both tuples are explicit, so a script that is not added is not checked — and
the failure is silent in both cases.

```python
# tests/test_nfl_cache_discipline.py (fragment — replace the tuple)
MUST_USE_SHARED_CACHE = (
    "scripts/nfl_capture.py",
    "scripts/nfl_backfill.py",
    "scripts/nfl_walkforward.py",
    "scripts/fit_nfl_state.py",
    "scripts/nfl_margin_fit.py",
)
```

```python
# tests/test_nfl_utc_discipline.py (fragment — replace the tuple)
NFL_PATHS = (
    "pipeline/nfl",
    "analysis/nfl",
    "scripts/nfl_capture.py",
    "scripts/nfl_backfill.py",
    "scripts/nfl_futures_capture.py",
    "scripts/nfl_walkforward.py",
    "scripts/fit_nfl_state.py",
    "scripts/nfl_margin_fit.py",
)
```

**Note:** `MarginParams()` is called with no arguments at the end of the
script. It has no defaults until Task 5, so **Task 4 leaves the script
importable but not yet runnable to completion**; Task 5 makes it run. Verify
imports and the discipline tests here, and run the script end to end in Task 5.

**Verify:**
```
python -c "import ast,pathlib; ast.parse(pathlib.Path('scripts/nfl_margin_fit.py').read_text())"
python -m pytest tests/test_nfl_cache_discipline.py tests/test_nfl_utc_discipline.py -q
```
→ 21 pass (was 20).

**Commit:** `feat: report the model's error in points, and price every HFA candidate`

---

## Task 5 — promote the fit, and record what the QB layer never wrote down

Two things land together because both are "a measured number that was not
recorded is not a measurement."

**The fit.** Task 4's script produces the coefficients; freeze them, with a
test that the shipped defaults cannot drift from what was fitted — the same
guard `tests/test_nfl_state_fit.py:61` and `tests/test_nfl_qb.py:149` place on
their own layers.

**The QB layer's unrecorded input.** P2c recorded holdout r=0.3655. Measured
2026-08-21, that number is only reachable with pbp loaded from **1999**; from
2014 the same code gives 0.3651. The state filter is history-insensitive by
design and documented as such, but the QB layer is not — a career average
depends on how much career was loaded. The tuning-window span (0.3608 to
0.3618) is **larger than the entire QB layer's headline gain of +0.0013.**
This is the P2a failure — "the input that dominates it was never recorded" —
recurring one layer up, and it is fixed by writing it down.

Add to `analysis/nfl/margin.py`, after `HOLDOUT_SEASONS`:

```python
# analysis/nfl/margin.py (fragment — append after HOLDOUT_SEASONS)
# What scripts/nfl_margin_fit.py chose on 2026-08-21, recorded so a shipped
# default cannot drift away from the fit without a test failing. Fitted on
# 2016-2020 excluding 2020, then scored ONCE on 2021-2025.
#
# The holdout numbers are the project's first statement of where the model
# stands on an absolute scale, and they are not flattering: the market is
# 0.57 points better per game. Correlation put the same gap at 0.3655 against
# 0.4647, which is true and much harder to feel.
FITTED = {
    "hfa": 1.8736,
    "points_per_rating": 49.4637,
    "tune_mae": 10.2733,       # 2016-2019, the games actually fitted on
    "tune_rmse": 13.1897,
    "holdout_mae": 10.3339,    # market 9.7658
    "holdout_rmse": 13.2453,   # market 12.6160
    # Between-team variance of home advantage, strength cancelled. NEGATIVE on
    # both windows: teams differ by LESS than chance alone would make them.
    # This is why no dynamic term ships. The selection was made on the tuning
    # window; the holdout agreed afterwards and was never consulted first.
    #
    # If a number is wanted for how empty that table is: on the tuning window
    # it ranks NYJ top at +5.34 points and NYG bottom at -7.02. They play in
    # the same building.
    "tune_hfa_implied_true": -1.381,      # observed 10.040, sampling 11.421
    "holdout_hfa_implied_true": -0.698,   # observed  8.066, sampling  8.764
}
```

Change `MarginParams`' fields to take those defaults:

```python
# analysis/nfl/margin.py (fragment — replace the two field declarations)
    hfa: float = FITTED["hfa"]                              # points, level teams
    points_per_rating: float = FITTED["points_per_rating"]  # points per edge unit
```

Record the history dependence in `analysis/nfl/qb.py`, extending `FITTED`:

```python
# analysis/nfl/qb.py (fragment — replace the FITTED dict)
FITTED = {
    "shrinkage": 800.0,
    "mix_window": 8,
    "scale": 0.5,
    "cpoe_weight": 0.0,
    "tune": 0.3613,
    "holdout": 0.3655,
    # THE INPUT THAT WAS NEVER RECORDED. Unlike the state filter, whose score
    # is identical whether it starts in 1999, 2015 or 2020, this layer depends
    # on how much play-by-play history was loaded — a career average is only
    # as long as the career you fetched. Measured 2026-08-21, everything else
    # held fixed:
    #
    #     history from   tune      holdout
    #       2014        0.3608     0.3651
    #       2010        0.3618     0.3653
    #       2006        0.3615     0.3654
    #       1999        0.3613     0.3655   <- what the numbers above are
    #
    # The tuning span, 0.0010, is comparable to this layer's entire headline
    # gain of +0.0013. That is exactly the P2a failure — "a measurement whose
    # dominant input is implicit is not a measurement" — one layer up.
    "pbp_history_from": 1999,
}
```

Add these three tests:

```python
# tests/test_nfl_margin.py (fragment — APPEND, leave existing tests alone)
def test_the_shipped_scale_is_what_the_fit_chose():
    """A default that drifts from the recorded fit is a silent model change."""
    shipped = margin.MarginParams()
    assert shipped.hfa == margin.FITTED["hfa"]
    assert shipped.points_per_rating == margin.FITTED["points_per_rating"]


def test_the_measured_home_advantage_is_not_dynamic():
    """The phase's finding, pinned so a future session does not re-litigate it.

    Negative on BOTH windows, and the tuning one is what the decision was made
    on — the holdout merely agreed afterwards.
    """
    assert margin.FITTED["tune_hfa_implied_true"] < 0.0
    assert margin.FITTED["holdout_hfa_implied_true"] < 0.0
```

```python
# tests/test_nfl_qb.py (fragment — APPEND, leave existing tests alone)
def test_the_pbp_history_the_fit_used_is_recorded():
    """This layer's score depends on it, and P2c did not write it down.

    2014 gives 0.3651 where 1999 gives 0.3655, a span comparable to the
    layer's whole reported gain. scripts/nfl_margin_fit.py must load from the
    season named here or its numbers describe a different model.
    """
    assert qb.FITTED["pbp_history_from"] == 1999
```

**Verify — run the script end to end for real:**
```
python scripts/nfl_margin_fit.py
```
It must print `hfa 1.8736`, `points_per_rating 49.4637`, holdout model
MAE 10.334 / market 9.766, both `implied_true` negative, and **no** "the fit
differs from the shipped defaults" note. If any number disagrees with `FITTED`,
STOP and report it rather than editing the constant to match.

**Commit:** `feat: promote the fitted points scale, and record what P2c left implicit`

---

---

## Task 6 — three defects found by probing the finished phase

Added after Tasks 1-5 shipped. Two of them are in `fit_scale`'s holdout guard,
which is the highest-stakes line in the phase: if it can be bypassed, every
number P2d reports is a leak.

**1. A backwards holdout window disables the guard entirely.** Measured:

```
fit_scale(<games from 2023, 2024, 2025>, holdout=(2025, 2021))
  -> MarginParams(hfa=3.0, points_per_rating=39.99999999999999)
```

`is_between(2025, 2021)` matches nothing, so `leaked` is empty and the fit
proceeds on pure holdout data without a word. This is verbatim the hole
`fit.assert_disjoint` already documents and rejects — *"a guard that a typo can
turn into a no-op is worse than no guard, because it still reads like one"* —
reproduced one module over.

**2. A null season is dropped by both filters, silently.** `is_between` and
`is_in` both return null for a null input and `filter` drops null-predicate
rows, so such a game is checked for a leak by neither guard and contributes to
neither fit. Measured: three games in, one with `season=None` and a wild
result, and the fit came back exactly as if that row did not exist.

**3. `require_finite` accepts non-numeric columns.** It casts to Float64 only
for the *check* and returns the original series, so: a Boolean scores
`mae=1.333` from 0/1; a Datetime scores against its epoch; and a String of
digits passes the finiteness check and then dies inside the subtraction with a
raw polars `InvalidOperationError` rather than this module's own message. All
three turn a units error into a plausible number, or nearly one.

```python
# analysis/nfl/margin.py (fragment — replace the holdout guard)
    if priced["season"].null_count():
        raise ValueError(
            f"`season` is null in {priced['season'].null_count()} of "
            f"{priced.height} games. Both filters below compare against it and "
            "a null comparison is null, so those rows would be dropped from the "
            "fit by the season exclusion AND skipped by the leak check — "
            "neither counted nor checked, and silent either way."
        )
    lo, hi = holdout
    if lo > hi:
        raise ValueError(
            f"the holdout window {holdout} runs backwards, so is_between({lo}, "
            f"{hi}) matches nothing and the leak check below passes vacuously. "
            "Measured: fitting 2023-2025 games under holdout=(2025, 2021) "
            "returned coefficients from pure holdout data without complaint. "
            "fit.assert_disjoint rejects a backwards window first, for exactly "
            "this reason."
        )
    leaked = sorted(
        priced.filter(pl.col("season").is_between(lo, hi))["season"].unique()
    )
    if leaked:
        raise ValueError(
            f"fit_scale was handed games from held-out season(s) {leaked}. The "
            "scale and the home-field constant would then be fitted on the "
            "games they are later reported on, which is the P2a mistake in "
            "different clothes."
        )
```

```python
# analysis/nfl/backtest.py (fragment — insert before the finiteness check)
    if not priced[column].dtype.is_numeric():
        raise ValueError(
            f"{column!r} has dtype {priced[column].dtype}, which is not a "
            "number. A points metric needs points, and every non-numeric dtype "
            "fails in a way that looks like an answer: a Boolean casts to 0/1 "
            "and scores, a Datetime scores against its epoch, and a String of "
            "digits passes the finiteness check below and then dies inside the "
            "subtraction with a polars error instead of this one."
        )
```

```python
# tests/test_nfl_margin.py (fragment — APPEND, leave existing tests alone)
def test_a_backwards_holdout_window_raises_rather_than_matching_nothing():
    """The guard must not be switchable off by transposing two arguments.

    Measured before the fix: 2023-2025 games under holdout=(2025, 2021) fitted
    on pure holdout data and returned coefficients. `is_between(2025, 2021)`
    matches nothing, so the leak check passed vacuously while still reading
    like a leak check. `fit.assert_disjoint` rejects backwards windows first
    for the same reason.
    """
    frame = _dictated(3.0, 40.0, [-0.2, 0.0, 0.2], season=2023)
    with pytest.raises(ValueError, match="runs backwards"):
        margin.fit_scale(frame, holdout=(2025, 2021))


def test_a_null_season_raises_rather_than_being_silently_dropped():
    """`is_between` and `is_in` are both null on a null, and filter drops those.

    So the row is checked for a leak by neither guard and counted by neither
    fit. Measured before the fix: three games in, one with season=None carrying
    a wild result, and the fit came back exactly as if it were not there.
    """
    frame = pl.concat([
        _dictated(3.0, 40.0, [-0.2, 0.2], season=2018),
        _dictated(3.0, 40.0, [5.0], season=2018).with_columns(
            pl.lit(None, dtype=pl.Int64).alias("season")),
    ])
    with pytest.raises(ValueError, match="`season` is null"):
        margin.fit_scale(frame)
```

```python
# tests/test_nfl_backtest.py (fragment — APPEND, leave existing tests alone)
def test_a_non_numeric_prediction_column_raises():
    """Measured: a Boolean column scored mae=1.333 from its 0/1 cast.

    A Datetime scores against its epoch, and a String of digits passes the
    finiteness check and then dies inside the subtraction with a raw polars
    error. Each turns a units mistake into something that reads like a result.
    """
    for values in ([True, False, True], ["1.0", "2.0", "3.0"]):
        frame = pl.DataFrame({"predicted": values, "result": [1.0, 2.0, 3.0]})
        with pytest.raises(ValueError, match="not a\\s+number"):
            backtest.mae(frame)
```

**Verify:** full suite → 1174.
**Mutation-check:** remove the backwards-window branch and confirm the
backwards test fails; remove the null-season branch and confirm its test fails;
remove the dtype branch and confirm the Boolean case scores 1.333 again.

**Commit:** `fix: three ways the leak guard and the points metric could be fooled`

---

## Task 7 — the sampling term was biased, and five guards had no coverage

From an adversarial review of the finished phase. One finding is substantive:
**`implied_true` was systematically too negative**, so the headline "teams
differ by less than chance" was partly the estimator rather than the teams.

`observed` is the spread of the per-team values around **their own mean**, so
what it carries is `mean(var(u_T)) − var(mean(u_T))`. `sampling` subtracted only
the first term. One game's noise enters two teams' differences, so the second
does not vanish. Verified independently by Monte Carlo, 600 replications at
sd(noise)=14 with a dictated true variance:

```
  N  true_sd   truth   SHIPPED    bias |     FIXED    bias
  6      0.0   0.000   -39.357 -39.357 |     1.832   1.832
 12      0.0   0.000    -6.625  -6.625 |     0.569   0.569
 32      0.0   0.000    -0.938  -0.938 |    -0.093  -0.093
 32      2.0   3.923     3.112  -0.811 |     3.957   0.034
```

The bias is `−(2/N) × sampling` at every N and every true variance. On the real
32-team data:

| window | implied_true, shipped | corrected |
|---|---|---|
| tune | −2.143 | **−1.381** |
| holdout | −1.282 | **−0.698** |

**The decision does not move** — both stay negative, so no dynamic HFA still
ships. What moves is the magnitude, by 36–46%, and the reading.

**It had already been measured, and misread.** A probe recorded "mean −0.708 at
N=32" and `test_identical_teams_return_a_negative_implied_variance` wrote that
into its docstring as noise around zero. An unbiased estimator has mean 0 there.
That −0.708 was this bias.

Also fixed: `_errors` now casts to Float64, because unsigned integer
subtraction wraps — measured, `UInt8 [1,2,3]` against `[3,2,1]` reports
`mae=85.33` where the truth is 1.333. And `margin.py`'s module docstring cited
`+0.3650997432` for the invariance demonstration, which came from a run with
pbp history from 2014; the canonical figure is `+0.3654997776`. That is this
phase committing, in a docstring, the exact unrecorded-input error it added a
test to `qb.py` to prevent.

```python
# analysis/nfl/margin.py (fragment — replace the FITTED variance entries)
    "tune_hfa_implied_true": -1.381,      # observed 10.040, sampling 11.421
    "holdout_hfa_implied_true": -0.698,   # observed  8.066, sampling  8.764
```

Five guards left the whole suite green when deleted. These are the two worth
the most and three cheap ones:

```python
# tests/test_nfl_margin.py (fragment — APPEND, leave existing tests alone)
def test_the_holdout_window_matches_the_parameter_search():
    """`margin.HOLDOUT_SEASONS` is a hand-copy of `fit.HOLDOUT_SEASONS`.

    Nothing pinned them together, so drifting margin's copy to (2022, 2025)
    left all 1174 tests green — and `fit_scale` would then have stopped
    guarding 2021 while still reading like it guarded everything. The phase
    applied exactly this discipline to MarginParams against FITTED and not to
    the higher-stakes constant.
    """
    assert margin.HOLDOUT_SEASONS == fit.HOLDOUT_SEASONS


def test_a_dictated_league_constant_is_recovered_alongside_the_spread():
    """Every other fixture here has a league constant of zero.

    So both league-dependent terms were unprotected: dropping the `/2` from
    `league`, or the `teams/(teams - 1)` factor from the per-team expression,
    left the suite green. `league` is a REPORTED output — the driver prints it
    — and on real data the residual's mean is near zero by construction, so a
    factor-of-two error would have been invisible in the report as well.
    """
    edges = {"KC": 10.0, "BUF": -2.0, "DEN": 7.0,
             "LV": 1.0, "SEA": 4.0, "LAC": 4.0}          # mean exactly 4.0
    out = margin.hfa_components(
        _round_robin({t: 0.0 for t in _RING}, edges), _MAP)
    assert out["league"] == pytest.approx(4.0)
    assert out["observed"] == pytest.approx(15.0)
    assert out["implied_true"] == pytest.approx(15.0)
    recovered = dict(zip(out["per_team"]["team"], out["per_team"]["hfa"]))
    assert recovered["KC"] == pytest.approx(10.0)
    assert recovered["BUF"] == pytest.approx(-2.0)


def test_degenerate_margin_params_are_refused():
    """Both validation branches carried a rationale and no coverage."""
    with pytest.raises(ValueError, match="switched off"):
        margin.MarginParams(hfa=2.0, points_per_rating=0.0)
    with pytest.raises(ValueError, match="must be finite"):
        margin.MarginParams(hfa=float("nan"), points_per_rating=50.0)
    with pytest.raises(ValueError, match="must be finite"):
        margin.MarginParams(hfa=2.0, points_per_rating=float("inf"))
    # negative is DELIBERATELY allowed: an anti-predictive rating is a result
    assert margin.MarginParams(hfa=2.0, points_per_rating=-50.0).points_per_rating < 0
```

```python
# tests/test_nfl_backtest.py (fragment — APPEND, leave existing tests alone)
def test_an_unsigned_prediction_column_does_not_wrap():
    """Measured before the cast: UInt8 [1,2,3] vs [3,2,1] reported mae=85.33.

    Unsigned subtraction wraps, and an error is a signed quantity. Margins are
    whole numbers, so an unsigned column reaching a points metric is not exotic
    — and the wrapped answer is still a number, in points, off by 64x.
    """
    frame = pl.DataFrame({
        "predicted": pl.Series([1, 2, 3], dtype=pl.UInt8),
        "result": pl.Series([3, 2, 1], dtype=pl.UInt8),
    })
    assert backtest.mae(frame) == pytest.approx(4.0 / 3.0)
    assert backtest.rmse(frame) == pytest.approx((8.0 / 3.0) ** 0.5)


def test_format_points_summary_puts_the_market_under_the_market_label():
    """The whole formatter had no test: swapping the two labels stayed green."""
    frame = _points([
        {"week": 5, "result": 0.0, "predicted": 8.0, "spread_line": 1.0},
        {"week": 5, "result": 0.0, "predicted": 8.0, "spread_line": 1.0},
    ])
    line = backtest.format_points_summary(
        backtest.summarise_points(frame), "label").splitlines()[1]
    assert "model MAE  8.000" in line
    assert "market MAE  1.000" in line
```

**Verify:** full suite → 1179, then `python scripts/nfl_margin_fit.py` for real;
both `implied_true` values must match `FITTED`.

**Mutation-check:** delete `var_league` and confirm the circulant test's
expected `1250/3` fails; drop the `/2` from `league` and confirm the new league
test fails; drop `teams/(teams - 1)` and confirm it fails too.

**Commit:** `fix: the HFA sampling term was biased, so the answer was too negative`

---

## Task 8 — every fixture was a balanced round robin, and the real schedule is not

A systematic mutation sweep of `hfa_components` — twelve mutations, full suite
each time — found **five survivors**. Three share one root cause: every fixture
in the file gives all teams the same number of home games and `nh == na`. The
real NFL schedule gives teams 8 **or** 9 home games, so three terms that differ
only under an unbalanced schedule were never exercised:

| mutation | suite | why it survived |
|---|---|---|
| `noise` pooling: drop the `(nh-1)` weights | **1179 passed** | weighted and unweighted pooling coincide when every `nh` is equal |
| `sampling`: `noise/na` → `noise/nh` | **1179 passed** | identical when `nh == na` |
| `thin` guard `< 2` → `< 1` | **1179 passed** | no fixture has a team with one game on a side |
| `teams < 3` guard disabled | **1179 passed** | no fixture has fewer than three teams |
| drop `.sort("team")` | **1179 passed** | **cosmetic** — every statistic downstream is order-invariant, and the returned frame is re-sorted by `hfa`. Not closed, and not a defect. |

The other seven mutations all turned the suite red, including the ones that
matter most: dropping the square in `weight`, `/teams` instead of `/teams**2`,
dropping the `-league` centring, `sum` instead of `mean` in `observed`, a `left`
join instead of `inner`, a flipped residual sign, and dropping the negation on
the away side.

One fixture with a deliberately lopsided schedule closes the first three at
once. Its expected values are derived by hand in the docstring rather than
taken from the function, so it is a check and not a snapshot.

```python
# tests/test_nfl_margin.py (fragment — APPEND, leave existing tests alone)
# (home, away, dictated residual). Deliberately LOPSIDED: A hosts four games
# and visits three, B hosts two and visits three, C and D host and visit two.
# Every other fixture in this file is a balanced round robin, which makes
# `nh == na` for every team and hides any term that distinguishes them.
_UNBALANCED = (
    ("A", "B", 10.0), ("A", "C", -10.0), ("A", "D", 4.0), ("A", "B", -4.0),
    ("B", "A", 0.0), ("B", "C", 0.0),
    ("C", "A", 6.0), ("C", "D", -6.0),
    ("D", "A", 2.0), ("D", "B", -2.0),
)


def test_an_unbalanced_schedule_is_decomposed_correctly():
    """The real schedule gives teams 8 or 9 home games. Fixtures gave them all 5.

    Three terms are invisible under a balanced schedule and were each mutated
    away with the whole suite still green: the `(nh - 1)` weights in the pooled
    noise, the `noise/na` half of the per-team sampling variance, and the
    `nh < 2` half of the thin-team guard.

    EVERY EXPECTED VALUE BELOW IS DERIVED BY HAND, so this is a check rather
    than a snapshot of whatever the function currently returns:

        nh = A 4, B 2, C 2, D 2      na = A 3, B 3, C 2, D 2
        mh = 0 for all four          ma = A -8/3, B -4/3, C 5, D 1
        diff = A 8/3, B 4/3, C -5, D -1   ->  mean -1/2, league -1/4
        k = (4-2)/(4-1) = 2/3
        hfa = 1.5 * (diff + 1/3)     ->  A 4.5, B 2.5, C -7, D -1
        observed = mean((hfa - league)^2)
                 = (4.75^2 + 2.75^2 + 6.75^2 + 0.75^2)/4 = 76.25/4 = 19.0625

        sh^2 = A 232/3, B 0, C 72, D 8
        noise = sum(sh^2 (nh-1)) / sum(nh-1) = 312/6 = 52
                (unweighted it would be 39.33 — this is the weighting)
        weight = sum over games of (1/nh_home + 1/na_away)^2 = 79/12
        var_league = 52 * (79/12) / 16 = 21.395833...
        mean(noise/nh + noise/na) = (91/3 + 130/3 + 52 + 52)/4 = 44.416666...
        sampling = (44.416666... - 21.395833...) / (2/3)^2 = 51.796875
        implied_true = 19.0625 - 51.796875 = -32.734375
    """
    frame = pl.DataFrame([
        {"game_id": f"g{i}", "season": 2018, "week": 5, "home_team": home,
         "away_team": away, "edge": 0.0, "spread_line": 0.0,
         "result": _MAP.hfa + residual}
        for i, (home, away, residual) in enumerate(_UNBALANCED)
    ])
    out = margin.hfa_components(frame, _MAP)
    assert out["teams"] == 4
    assert out["league"] == pytest.approx(-0.25)
    assert out["observed"] == pytest.approx(19.0625)
    assert out["sampling"] == pytest.approx(51.796875)
    assert out["implied_true"] == pytest.approx(-32.734375)
    recovered = dict(zip(out["per_team"]["team"], out["per_team"]["hfa"]))
    assert recovered == {"A": pytest.approx(4.5), "B": pytest.approx(2.5),
                         "C": pytest.approx(-7.0), "D": pytest.approx(-1.0)}
    counts = dict(zip(out["per_team"]["team"],
                      zip(out["per_team"]["nh"], out["per_team"]["na"])))
    assert counts["A"] == (4, 3), "the fixture must stay lopsided or it tests nothing"


def test_a_team_with_a_single_game_on_one_side_raises():
    """One home game gives a `std` of null and a mean that is just that game.

    The guard says so and had no coverage: relaxing it from `< 2` to `< 1` left
    all 1181 tests green, because even the lopsided fixture above gives every
    team two games a side. D hosts once here and visits three times.
    """
    games = (("A", "B"), ("A", "C"), ("A", "D"), ("B", "A"), ("B", "C"),
             ("B", "D"), ("C", "A"), ("C", "B"), ("C", "D"), ("D", "A"))
    frame = pl.DataFrame([
        {"game_id": f"g{i}", "season": 2018, "week": 5, "home_team": home,
         "away_team": away, "edge": 0.0, "spread_line": 0.0,
         "result": _MAP.hfa + float(i)}
        for i, (home, away) in enumerate(games)
    ])
    with pytest.raises(ValueError, match="fewer than 2 games"):
        margin.hfa_components(frame, _MAP)


def test_a_two_team_league_raises():
    """`k = (N-2)/(N-1)` is 0 at N=2, so the de-attenuation divides by zero.

    Unreachable with 32 NFL teams, and the guard still had no coverage: turning
    it off left all 1179 tests green.
    """
    frame = pl.DataFrame([
        {"game_id": f"g{i}", "season": 2018, "week": 5, "home_team": home,
         "away_team": away, "edge": 0.0, "spread_line": 0.0, "result": 2.0 + i}
        for i, (home, away) in enumerate(
            [("A", "B"), ("B", "A"), ("A", "B"), ("B", "A")])
    ])
    with pytest.raises(ValueError, match="cannot be decomposed"):
        margin.hfa_components(frame, _MAP)
```

**Verify:** full suite → 1182.
**Mutation-check:** re-run all five survivors; the first three and the
`teams < 3` one must now turn the suite red, and `.sort("team")` must still
survive because it is cosmetic.

**Commit:** `test: the fixtures were all balanced, so three terms went unchecked`

## Finishing

1. `python -m pytest tests/ -q` → **exactly 1182**.
2. MLB isolation, both halves:
   ```
   python -c "import run_daily, scripts.capture_closing, scripts.auto_grade, scripts.weekly_summary; print('entrypoints OK')"
   git diff --stat origin/main...HEAD -- run_daily.py ':(glob)analysis/*.py' pipeline/odds.py tracker/ config.py scripts/launchd/
   ```
   The diff must print nothing. Note the `:(glob)` — a plain `analysis/`
   pathspec matches recursively and would flag every file this phase adds.
3. `python scripts/nfl_margin_fit.py` run for real, output pasted into the PR.
4. MASTER_NOTES: a Decisions entry for the rescope and the negative result;
   Measured facts for the points-scale numbers, the HFA decomposition, and the
   QB history dependence; the P2d Phase status row; and the "Rating edge →
   points" Deferred entry updated — the scale is no longer owed by P3.
5. PR stating what shipped, what was measured and rejected, and that nothing
   is installed or scheduled.

## Not in scope

- The margin **distribution** — PMF, the |3| and |7| spikes, σ ≈ 14.2. P3.
- Totals, and deriving any market. P3.
- `scripts/nfl_walkforward.py` is left alone: it has no tuning window, so it
  has no scale to predict with, and giving it one would mean teaching it the
  tune/holdout split it deliberately does not have.
- Any per-team, venue, travel, rest or divisional HFA term. Measured, rejected,
  recorded. Re-opening it needs new evidence, not a new grid.
