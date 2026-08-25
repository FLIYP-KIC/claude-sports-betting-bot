"""RULE: `load_schedules().spread_line` is a CLOSING line, and P3 depends on it.

Open question 2 blocked P3 from 2026-08-15 until 2026-08-24, and it was settled
by a join rather than an argument: `nflverse/nfldata` publishes
`data/closing_lines.csv` and `data/initial_lines.csv` beside the very
`games.csv` that `load_schedules()` serves.

Measured 2026-08-24 against the closing series (2006-2018, n=3,368 home SPREAD
rows): 67.31% exact, 91.12% within a half point, 97.15% within a point, and
MAE 10.4374 against the closing series' own 10.4388 — a gap of 0.0015 points.
Against Westgate's season openers (2021, n=272): 6.25% exact, mean |diff| 3.40,
and `spread_line` is 0.41 MAE better. An opening line is measurably worse than
a closing line; this one is not.

WHY THAT IS WORTH A TEST rather than a note. Two live claims rest on it:

  spec 4.3   the margin PMF conditions its SHAPE on the spread, which is only
             legitimate because the value is knowable before kickoff
  P2d        "the market is 0.57 points better per game" is a comparison
             against this column, and against an opener it would be softer
             than claimed

If nflverse ever reseats the column on a different source, both claims change
and nothing else in this repo would say so. The two network tests below are
that alarm. They are `network`-marked, so they run on the scheduled
schema-drift job rather than on the PR gate — upstream changing is not a
contributor's fault, but it still has to be loud.
"""
import io

import polars as pl
import pytest

import nflreadpy as nfl

from pipeline.nfl import nflverse

# The closing series nfldata publishes beside games.csv. Read directly rather
# than through a loader: the point of the test is to compare the column against
# a source that is NOT the column.
CLOSING_LINES_URL = (
    "https://raw.githubusercontent.com/nflverse/nfldata/master/data/closing_lines.csv"
)

# Measured 2026-08-24: 91.12% of 2006-2018 games agree within a half point.
# The floor is set below the measurement, not at it, so ordinary upstream
# churn does not fail the build while a change of SOURCE still does — a
# different book's opener would score around 6%.
MIN_HALF_POINT_AGREEMENT = 0.90


def key_number_rates(margins: list[float]) -> dict[int, float]:
    """Frequency of each |margin| among ``margins``.

    Split out of the test so the arithmetic is exercised by a fixture whose
    answer is dictated, rather than only by live data whose answer nobody
    knows independently.
    """
    if not margins:
        raise ValueError(
            "key-number rates over 0 games are 0/0. An empty result reads as "
            "'no spikes' rather than 'nothing was measured'."
        )
    absolute = [abs(m) for m in margins]
    return {k: absolute.count(k) / len(absolute) for k in set(absolute)}


@pytest.mark.network
def test_spread_line_tracks_the_published_closing_series():
    """A DRIFT GUARD, not a re-derivation of the 2026-08-24 measurement.

    nfldata's closing_lines.csv states a favourite's own line as NEGATIVE,
    while nflverse's spread_line is POSITIVE when the home team is favoured.
    So the prediction is `spread_line == -line` on the home side, and the
    check below would fail on a sign convention change as readily as on a
    source change — which is correct, because both would break the callers.
    """
    nflverse.use_shared_cache()
    schedules = nfl.load_schedules().select("game_id", "home_team", "spread_line")

    import urllib.request
    with urllib.request.urlopen(CLOSING_LINES_URL, timeout=60) as response:
        closing = pl.read_csv(io.BytesIO(response.read()), infer_schema_length=20_000)

    home_spreads = (
        closing.filter(pl.col("type") == "SPREAD")
        .select(
            pl.col("alt_game_id").alias("game_id"),
            "side",
            pl.col("line").cast(pl.Float64).alias("closing_line"),
        )
    )
    joined = (
        schedules.join(home_spreads, on="game_id", how="inner")
        .filter(pl.col("side") == pl.col("home_team"))
        .with_columns((pl.col("spread_line") + pl.col("closing_line")).alias("gap"))
    )
    assert joined.height > 3_000, (
        f"only {joined.height} games joined; measured 2026-08-24 was 3,368. A "
        "collapsed join makes the agreement rate below meaningless rather than "
        "failing it."
    )
    agreement = float((joined["gap"].abs() <= 0.5).mean())
    assert agreement >= MIN_HALF_POINT_AGREEMENT, (
        f"spread_line agrees with nfldata's published CLOSING line on only "
        f"{agreement:.2%} of {joined.height} games, against 91.12% measured "
        "2026-08-24. Either the column moved to a different source or the sign "
        "convention changed. Both invalidate spec 4.3's conditioning argument "
        "and P2d's market benchmark — re-measure before trusting either."
    )


@pytest.mark.network
def test_spread_line_is_populated_before_kickoff():
    """The property the whole conditioning argument rests on.

    Conditioning the PMF's shape on the spread is legitimate only because the
    value exists before the game does. Measured 2026-08-24: 112 of 272 unplayed
    2026 games already carried one.
    """
    nflverse.use_shared_cache()
    unplayed = nfl.load_schedules().filter(pl.col("result").is_null())
    assert unplayed.height > 0, (
        "no unplayed games in load_schedules(), so this test proves nothing "
        "about the pre-kickoff availability it names. It is vacuous between "
        "the last game of a season and the release of the next schedule; "
        "if that window is now permanent, the claim needs a different check."
    )
    priced = unplayed.filter(pl.col("spread_line").is_not_null())
    assert priced.height > 0, (
        f"none of {unplayed.height} unplayed games carries a spread_line. The "
        "column would then be populated only after the fact, and conditioning "
        "the margin PMF on it would be a leak rather than a legitimate "
        "pre-kickoff feature."
    )


def test_key_number_rates_read_the_absolute_margin_of_the_games_handed_in():
    """DELIBERATELY LOPSIDED: +3 appears three times as often as -3.

    A symmetric fixture is the trap here. It would pass whether the helper
    folded the sign correctly, folded it backwards, or counted signed margins
    and happened to be handed a balanced sample. This one does not: a helper
    reading signed margins reports 0.30 at +3 and 0.10 at -3 instead of 0.40
    at |3|, and every one of those numbers is a plausible-looking frequency.
    """
    margins = [3.0, 3.0, 3.0, -3.0, 7.0, 7.0, -7.0, -10.0, 14.0, 1.0]
    rates = key_number_rates(margins)
    assert rates[3] == pytest.approx(0.40)
    assert rates[7] == pytest.approx(0.30)
    assert rates[10] == pytest.approx(0.10)
    assert 0 not in rates, "no game in the fixture was a tie"


def test_key_number_rates_over_no_games_raises():
    """0/0 reads as 'no spikes' rather than 'nothing was measured'."""
    with pytest.raises(ValueError, match="0 games"):
        key_number_rates([])
