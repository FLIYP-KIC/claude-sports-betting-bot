"""RULE: `load_schedules().total_line` is a CLOSING total, and P3b depends on it.

P3 settled `spread_line` (open question 2, 2026-08-24). `total_line` is a
DIFFERENT column and that work did not settle it — inheriting the answer would
have been an assumption wearing a measurement's clothes. Settled here the same
way, by a join rather than an argument: nfldata publishes `data/closing_lines.csv`
beside the `games.csv` that `load_schedules()` serves, and it carries TOTAL rows.

Measured 2026-09-08 (n=3,368, seasons 2006-2018, the overlap of the two
sources): 61.70% exact, **95.84% within a half point**, 99.44% within a point.
MAE against the realised total is 10.5468 for `total_line` against the closing
series' own 10.5383 — a gap of 0.0085 points. `total_line` is a closing total.

FOUR MORE NUMBERS WERE MEASURED IN THE SAME PASS, all on REG games, weeks 2+,
2002-2025, n=5,840 — the filter `backtest.evaluation_games` applies:

  sigma(total)         14.0459   (mean 44.6127); 2021-2025 it is 13.7128
  corr(margin, total)   0.0184   -- essentially nothing
  corr(|margin|, total) 0.0745
  P(total odd)        0.539384 == P(margin odd), to 0.00e+00

THE KEY NUMBERS ARE REAL BUT WEAK, and the figure this repo carried was wrong.
The P3b phase row asserted "41, 43, 44, 47" from a draft. Measured, the eight
most frequent totals are 44, 51, 43, 37, 41, 40, 47, 33 — so the assertion named
four of the top eight and missed the 2nd, 4th, 6th and 8th. More importantly the
LIFT over a Normal of the same mean and sd is 1.16x-1.49x, against the margin's
2.83x at |3| on the same rows. A total has no field-goal analogue piling mass on
one value, and the tilt P3b fits should be sized accordingly.

THE PARITY IDENTITY IS ARITHMETIC, NOT A MEASUREMENT. total + margin = 2*home,
so the two always share parity and P(T odd) == P(M odd) for every possible
input. It is measured above only to confirm the code path agrees with the
theorem. It matters because P3b's joint is built as P(M) * P(T | M) precisely
so that this holds by construction: two INDEPENDENTLY fitted PMFs generically
disagree on odd-mass, and no joint over the parity-constrained lattice exists
when they do.

WHY THIS IS A TEST rather than a note. Two live claims rest on the column:

  P3b       the total model's benchmark IS this column, so "beats the market"
            means one thing against a close and another against an opener
  spec 4.3  sigma(margin) is a function of the TOTAL, and conditioning a shape
            on a pre-kickoff value is only legitimate while the value is one

The two network tests are the alarm if nflverse reseats the column. They are
`network`-marked so they run on the scheduled schema-drift job rather than the
PR gate — upstream changing is not a contributor's fault, but it must be loud.
"""
import io

import polars as pl
import pytest

import nflreadpy as nfl

from pipeline.nfl import nflverse

# Read directly rather than through a loader: the point is to compare the
# column against a source that is NOT the column.
CLOSING_LINES_URL = (
    "https://raw.githubusercontent.com/nflverse/nfldata/master/data/closing_lines.csv"
)

# Measured 2026-09-08: 95.84% of the 3,368 joinable games agree within a half
# point. The floor sits below the measurement, not at it, so ordinary upstream
# churn does not fail the build while a change of SOURCE still does.
MIN_HALF_POINT_AGREEMENT = 0.93


def odd_fraction(values) -> float:
    """Fraction of ``values`` that are odd. One job, so it can be falsified.

    An earlier version of this file exposed `parity_split(home, away)` returning
    the total's and the margin's odd-fraction as a pair, and claimed a lopsided
    fixture would catch a helper that computed one and reported it twice. It
    does not, and a mutation sweep on 2026-09-08 proved it: total + margin =
    2*home is a THEOREM, so the two are equal for EVERY possible (home, away)
    input, and no fixture built from scores can separate "computed both" from
    "computed one twice". The pair was untestable by construction.

    Split into one function over one list, the mutation dies: the tests below
    hand it lists whose answers DIFFER, which a constant cannot fake.
    """
    if not values:
        raise ValueError(
            "parity over 0 games is 0/0. An empty result reads as 'the two "
            "agree' rather than 'nothing was measured', which is the one "
            "failure this helper exists to make loud."
        )
    return sum(v % 2 != 0 for v in values) / len(values)


def key_number_lift(totals, expected) -> dict[int, float]:
    """Measured rate over expected rate, per total. 1.0 means no tilt at all.

    A RATIO, not a rate, because the rate alone cannot say whether a total is
    common for a football reason or merely because it sits near the mean. 44 is
    the most frequent total in the modern record AND the closest to the mean;
    only the lift separates those.
    """
    if not totals:
        raise ValueError(
            "lift over 0 games is 0/0, which reads as 'no tilt' rather than "
            "'nothing was measured'."
        )
    n = len(totals)
    lift = {}
    for value, rate in expected.items():
        if rate <= 0.0:
            raise ValueError(
                f"expected rate for total {value} is {rate}, so the lift is a "
                "division by zero that would propagate into the fitted tilt as "
                "an infinity rather than failing here."
            )
        lift[value] = (totals.count(value) / n) / rate
    return lift


@pytest.mark.network
def test_total_line_tracks_the_published_closing_total():
    """A DRIFT GUARD, not a re-derivation of the 2026-09-08 measurement.

    Unlike SPREAD rows, a TOTAL row's `line` carries the same magnitude on both
    the over and the under side, so there is no sign convention to invert —
    the two sides are aggregated by max(|line|) and the prediction is direct
    equality with `total_line`.
    """
    nflverse.use_shared_cache()
    schedules = nfl.load_schedules().select("game_id", "total_line")

    import urllib.request
    with urllib.request.urlopen(CLOSING_LINES_URL, timeout=60) as response:
        closing = pl.read_csv(io.BytesIO(response.read()), infer_schema_length=50_000)

    closing_totals = (
        closing.filter(pl.col("type") == "TOTAL")
        .group_by("alt_game_id")
        .agg(pl.col("line").cast(pl.Float64).abs().max().alias("closing_total"))
        .rename({"alt_game_id": "game_id"})
    )
    joined = (
        schedules.join(closing_totals, on="game_id", how="inner")
        .filter(pl.col("total_line").is_not_null())
        .with_columns((pl.col("total_line") - pl.col("closing_total")).alias("gap"))
    )
    assert joined.height > 3_000, (
        f"only {joined.height} games joined; measured 2026-09-08 was 3,368. A "
        "collapsed join makes the agreement rate below meaningless rather than "
        "failing it."
    )
    agreement = float((joined["gap"].abs() <= 0.5).mean())
    assert agreement >= MIN_HALF_POINT_AGREEMENT, (
        f"total_line agrees with nfldata's published CLOSING total on only "
        f"{agreement:.2%} of {joined.height} games, against 95.84% measured "
        "2026-09-08. Either the column moved to a different source or it is no "
        "longer a close. P3b's entire market benchmark is this column, so "
        "re-measure before trusting any 'beats the market' claim built on it."
    )


@pytest.mark.network
def test_total_line_is_populated_before_kickoff():
    """The property that makes conditioning a SHAPE on the total legitimate.

    Spec 4.3 says sigma(margin) is a function of the total. That is a usable
    feature only while the value exists before the game does; if the column
    were populated after the fact it would be a leak wearing a covariate's
    clothes.
    """
    nflverse.use_shared_cache()
    unplayed = nfl.load_schedules().filter(pl.col("result").is_null())
    assert unplayed.height > 0, (
        "no unplayed games in load_schedules(), so this test proves nothing "
        "about the pre-kickoff availability it names. It is vacuous between "
        "the last game of a season and the release of the next schedule."
    )
    priced = unplayed.filter(pl.col("total_line").is_not_null())
    assert priced.height > 0, (
        f"none of {unplayed.height} unplayed games carries a total_line. The "
        "column would then be populated only after the fact, and conditioning "
        "any shape on it would be a leak rather than a pre-kickoff feature."
    )


def test_odd_fraction_reads_the_list_it_is_handed():
    """Two dictated lists with DIFFERENT answers, so a constant cannot pass.

    All-even is 0.0 and all-odd is 1.0; a helper returning a hardcoded 0.5, or
    ignoring its argument, fails both. The mixed list pins the arithmetic at a
    value that is neither endpoint.
    """
    assert odd_fraction([2, 4, 6, 44]) == pytest.approx(0.0)
    assert odd_fraction([1, 3, 5, 51]) == pytest.approx(1.0)
    assert odd_fraction([35, 44, 27, 31]) == pytest.approx(0.75)


def test_odd_fraction_treats_a_negative_margin_as_python_does():
    """A losing home team gives a negative margin, and -7 % 2 is 1 in Python.

    Worth pinning because the identity below is asserted over margins that are
    negative half the time. It is NOT worth claiming, as an earlier version of
    this file did, that a C-style `%` would break it: there -7 % 2 is -1, and
    `!= 0` is still True. The convention does not matter here, and saying it
    did was a rationale nobody had checked.
    """
    assert odd_fraction([-7, -25]) == pytest.approx(1.0)
    assert odd_fraction([-4, -20]) == pytest.approx(0.0)


def test_total_and_margin_always_share_parity_on_real_shaped_scores():
    """CONFIRMS A THEOREM AGAINST THE CODE PATH — it cannot falsify one.

    total + margin = 2*home, so this holds for every possible input and no
    fixture can make it fail. It is here because P3b's joint is built as
    P(M) * P(T | M) precisely so the identity holds by construction, and a
    reader arriving at that decision should find the reason executable rather
    than only asserted in a docstring.

    Stated plainly so nobody mistakes it for evidence: this test passing is
    arithmetic, not a measurement.
    """
    home, away = [21, 24, 17, 28, 10], [14, 20, 10, 3, 17]
    totals = [h + a for h, a in zip(home, away)]
    margins = [h - a for h, a in zip(home, away)]
    assert odd_fraction(totals) == odd_fraction(margins)
    assert odd_fraction(totals) == pytest.approx(0.8)


def test_odd_fraction_over_no_games_raises():
    """0/0 reads as 'the two agree' rather than 'nothing was measured'."""
    with pytest.raises(ValueError, match="0 games"):
        odd_fraction([])


def test_key_number_lift_is_a_ratio_not_a_rate():
    """DICTATED: 44 appears at twice its expected rate, 37 at half.

    Hand-derived. Ten games, four of them 44, so the measured rate is 0.40
    against an expected 0.20 — a lift of 2.0. One is 37, measured 0.10 against
    an expected 0.20 — a lift of 0.5. A helper returning the RATE would report
    0.40 and 0.10, both plausible-looking, and neither would reveal that 37 is
    under-represented rather than merely rare.
    """
    totals = [44, 44, 44, 44, 37, 51, 51, 33, 20, 60]
    lift = key_number_lift(totals, {44: 0.20, 37: 0.20, 51: 0.10})
    assert lift[44] == pytest.approx(2.0)
    assert lift[37] == pytest.approx(0.5)
    assert lift[51] == pytest.approx(2.0)


def test_key_number_lift_rejects_a_zero_expected_rate():
    """A division by zero would reach the fitted tilt as an infinity."""
    with pytest.raises(ValueError, match="division by zero"):
        key_number_lift([44], {44: 0.0})


def test_key_number_lift_over_no_games_raises():
    """0/0 reads as 'no tilt' rather than 'nothing was measured'."""
    with pytest.raises(ValueError, match="0 games"):
        key_number_lift([], {44: 0.2})
