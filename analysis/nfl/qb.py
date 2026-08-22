"""Layer 1b — QB value, and the seam a starter change comes through.

Spec §4.2 asks for `team_rating = non_qb_rating + qb_value`, and the reason is
that a starter→backup swap is worth roughly 3-7 points of spread while the
market prices headline names instantly and mid-tier ones slowly.

WHAT A BACKTEST CAN AND CANNOT SEE. This layer splits cleanly in two, and only
one half is backtestable:

  QB VALUE      how good is this quarterback -> Tier A. Every dropback is
                anchored to a game with a date, so a strictly-earlier career
                average is a filter, not a snapshot lookup.
  WHO STARTS    -> Tier A gives only "whoever led the last game", which is
                right 89.2% of the time (measured 2015-2025, n=5,438). The
                real answer on a Wednesday comes from depth charts and injury
                reports, which are Tier B and barred from a pre-2026 fold.
                `schedules.home_qb_name` is the QB who ACTUALLY played and is
                in POST_GAME_COLUMNS for exactly that reason.

Measured, and this is the number that justifies the phase:

    projection = last game's lead passer      +0.0013 held out  <- what ships
    projection = the QB who actually started  +0.0078 held out  <- ORACLE, a leak

**Five sixths of this layer's value is locked behind knowing who starts** —
(0.0078 − 0.0013) / 0.0078 = 0.83 — which is precisely what the Tier B capture
running since 2026-08-20 is accumulating and what P6 turns into a live edge.
The seam has to exist before that can be plugged in, which is why the small
backtestable half is worth building now.

The shipped +0.0013 is small, and the aggregate is the wrong way to read it.
Split the held-out games by how large the adjustment is and the shape appears:

    top fifth  (a quarterback changed)   n= 257   +0.3561 -> +0.3639  (+0.0078)
    other four fifths (steady starter)   n=1022   +0.3664 -> +0.3665  (+0.0001)

The layer is **inert where it should be inert** and bites where it was designed
to. That is the shape a real mechanism has and a fitted artefact does not — and
it is only 32.5% of team-weeks that get a non-zero adjustment at all, because
an unchanged starter now cancels to exactly zero.

WHAT THE ADJUSTMENT IS. The team rating already embeds whatever passing its
history contained. So the correction is a DIFFERENCE, never a level:

    adjustment = value(projected starter) - value(the QB mix that built the rating)

When the projected starter is the same quarterback the rating was built on —
89.2% of games — the two terms cancel and the adjustment is ~0. It bites when
a change has already happened and the filter has not fully caught up.

TWO SPEC INPUTS MEASURED AND NOT SHIPPED:

  CPOE — built correctly, measured properly, and the fit still does not want
  it. Worth spelling out, because the FIRST answer here was not a finding at
  all. The original term divided by a bare 100, which left cpoe_value 4.7x
  smaller than epa_value, so raising `cpoe_weight` mostly shrank the whole
  layer — something the grid's `scale` axis was independently setting. The two
  were indistinguishable, and "the fit did not want CPOE" was unsupported.

  Rebuilt: shrunk toward a point-in-time league CPOE (+0.1218, not zero),
  converted by a measured CPOE_TO_EPA, and abstaining where there is no CPOE
  at all. That puts the two signals within 1.22x of each other, so the weight
  is a genuine blend, and 55% of CPOE is independent of qb_epa (corr 0.670
  across the 197 qualifying QBs) — real signal on paper.

  Searched as its own axis over {0, 0.15, 0.3, 0.5}, the tuning window still
  picks **0.0**, declining monotonically as the weight rises (0.3613 / 0.3612 /
  0.3609 / 0.3606). The HELD-OUT window would prefer 0.5 (0.3655 / 0.3660 /
  0.3664 / 0.3668) — and we are not taking it. Selecting the weight the
  holdout likes is the in-sample mistake this repo has already corrected twice,
  and the whole spread is ±0.0013, comfortably inside noise. `cpoe_weight`
  ships at 0.0 on the tuning window's answer, with the axis declared so a
  future refit on more data can revisit it honestly.

  A DRAFT-CAPITAL ROOKIE PRIOR — would serve the 1.2% of lead-passer
  team-weeks whose quarterback has zero prior career dropbacks (4.4% under 50).
  Shrinkage already sends those to the league mean. Buying that 1.2% would mean
  registering `load_draft_picks`, whose zero-filled career columns P1b's
  null-rate leak test cannot catch, to add a signal that measurably HURT the
  team prior in P2b. Not shipped; see MASTER_NOTES.
"""
from __future__ import annotations

from dataclasses import dataclass

import polars as pl

# nflverse tags a dropback's play_type as "pass" whether it ended in a throw,
# a sack or a scramble. qb_epa is populated on all of them; cpoe only on
# actual throws, which is where its 31.5% of nulls comes from.
DROPBACK = "pass"

# The grid searched on 2016-2020, and what it chose. Recorded as constants for
# the same reason analysis/nfl/fit.py records its own: a default that drifts
# outside what was searched should be a test failure, not a footnote. Scored
# once afterwards on 2021-2025 — tuning r=0.3613, held out r=0.3655 against a
# 0.3642 baseline.
SHRINKAGE_GRID = (100.0, 200.0, 400.0, 800.0)
MIX_WINDOW_GRID = (3, 4, 6, 8)
SCALE_GRID = (0.25, 0.5, 0.75, 1.0)
CPOE_WEIGHT_GRID = (0.0, 0.15, 0.3, 0.5)

# CPOE is a completion percentage; qb_epa is points per dropback. Blending
# them needs a conversion, and the first attempt used a bare /100, which is a
# unit change rather than a measured one. Across the 197 quarterbacks with 300+
# dropbacks AND any CPOE data, sd(career qb_epa) is 0.1176 and sd(career CPOE)
# is 3.8725, so the factor that puts them on the same footing is 0.03037 —
# three times the /100 that shipped first. With the wrong factor `cpoe_weight`
# was not a blend at all, it was a way of shrinking the whole layer, which the
# `scale` axis of the grid was independently setting. The fit could not tell
# the two apart, so "the fit did not want CPOE" was never a real finding.
CPOE_TO_EPA = 0.03037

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


@dataclass(frozen=True)
class QbParams:
    """FITTED, not chosen: a 192-point grid searched on 2016-2020 and scored
    once on 2021-2025. Tuning r=0.3613, held-out r=0.3655 against a 0.3642
    baseline — the same discipline, and the same disjoint windows, as
    analysis/nfl/fit.py enforces for the filter's own parameters.

    ``cpoe_weight`` came back 0.0 from that search. It is a real knob and the
    grid included 0.25 and 0.5; the fit simply did not want it, which is the
    honest outcome for a signal sharing 67% of its variance with qb_epa and
    missing on 31.5% of dropbacks.
    """

    shrinkage: float = FITTED["shrinkage"]     # dropbacks of prior a QB carries
    mix_window: int = FITTED["mix_window"]     # team-games of trailing QB mix
    scale: float = FITTED["scale"]             # how much of the delta lands
    cpoe_weight: float = FITTED["cpoe_weight"]  # share of the blend CPOE takes

    def __post_init__(self) -> None:
        if self.shrinkage <= 0:
            raise ValueError(
                f"shrinkage must be > 0, got {self.shrinkage}. At 0 a QB with a "
                "single dropback carries his full career average."
            )
        if self.mix_window < 1:
            raise ValueError(f"mix_window must be >= 1, got {self.mix_window}")
        if not 0.0 <= self.cpoe_weight <= 1.0:
            raise ValueError(
                f"cpoe_weight must be in [0, 1], got {self.cpoe_weight}"
            )
        if not 0.0 < self.scale <= 4.0:
            raise ValueError(
                f"scale must be in (0, 4], got {self.scale}. At 0 the layer is "
                "switched off silently rather than removed."
            )


def dropbacks(pbp: pl.DataFrame) -> pl.DataFrame:
    """Per (passer, season, week): dropbacks, EPA total, and completion-over-expected.

    Rows with a null passer or a non-finite qb_epa are dropped — a NaN here
    propagates into a career average and then into every price downstream,
    looking exactly like a number.

    ON REPRODUCIBILITY, because "deterministic" is worth being precise about.
    Play COUNTS are exact and identical however the input is ordered. The EPA
    and CPOE SUMS are not bit-identical under a row shuffle: floating-point
    addition is not associative, and summing the same values in a different
    order differs by ~7e-15. That is inherent to summing floats, not a defect
    here, and it is thirteen orders of magnitude below anything this module
    reports. It does not affect production runs, which read pbp in nflverse's
    own stable order. `lead_passers` IS bit-identical under a shuffle, because
    its tie-break is on identity rather than on an accumulated float.
    """
    # A frame with no rows AND no columns — what an unfilled DataFrame looks
    # like — cannot be filtered by name, so it is answered before the filter.
    # The schema matches what real pbp produces, which is the only source this
    # branch can be reached from in production.
    if not pbp.columns:
        return pl.DataFrame(schema={
            "passer_player_id": pl.String, "season": pl.Int32, "week": pl.Int32,
            "epa_sum": pl.Float64, "plays": pl.UInt32,
            "cpoe_sum": pl.Float64, "cpoe_plays": pl.UInt32,
        })
    plays = pbp.filter(
        (pl.col("play_type") == DROPBACK)
        & pl.col("passer_player_id").is_not_null()
        & pl.col("qb_epa").is_finite()
    )
    return (
        plays.group_by(["passer_player_id", "season", "week"])
        .agg(
            pl.col("qb_epa").sum().alias("epa_sum"),
            pl.len().alias("plays"),
            pl.col("cpoe").sum().alias("cpoe_sum"),
            pl.col("cpoe").is_not_null().sum().cast(pl.UInt32).alias("cpoe_plays"),
        )
        .sort(["passer_player_id", "season", "week"])
    )


def league_epa(frame: pl.DataFrame) -> pl.DataFrame:
    """League mean qb_epa per dropback, as of each week, from EARLIER weeks only.

    This is the point every quarterback is shrunk toward, so a mean taken over
    the whole frame would let a week-17 blowout move a week-3 rating. Caught by
    `test_a_later_week_cannot_change_an_earlier_value`: with a full-sample mean,
    appending one bad week changed a value three weeks earlier from 0.0 to
    0.87. The shrinkage term `k * mean` is weighted by `1/(pn + k)`, which
    differs per quarterback, so the mean does NOT cancel in the difference
    `team_adjustment` takes — it has to be right, not merely consistent.

    Before any dropback has been thrown the mean is 0.0, which makes every
    quarterback exactly neutral. That is what no information should look like.
    """
    weekly = (
        frame.group_by(["season", "week"])
        .agg(pl.col("epa_sum").sum().alias("s"), pl.col("plays").sum().alias("n"),
             pl.col("cpoe_sum").sum().alias("cs"),
             pl.col("cpoe_plays").sum().alias("cn"))
        .sort(["season", "week"])
    )
    return weekly.with_columns([
        (pl.col("s").cum_sum() - pl.col("s")).alias("prior_s"),
        (pl.col("n").cum_sum() - pl.col("n")).alias("prior_n"),
        (pl.col("cs").cum_sum() - pl.col("cs")).alias("prior_cs"),
        (pl.col("cn").cum_sum() - pl.col("cn")).alias("prior_cn"),
    ]).with_columns(
        pl.when(pl.col("prior_n") > 0)
        .then(pl.col("prior_s") / pl.col("prior_n"))
        .otherwise(0.0).alias("league"),
        # Shrunk toward the league's OWN completion rate, not toward zero. The
        # measured league mean CPOE is +0.1218, so shrinking to 0 was pulling
        # every quarterback below average rather than toward it.
        pl.when(pl.col("prior_cn") > 0)
        .then(pl.col("prior_cs") / pl.col("prior_cn"))
        .otherwise(0.0).alias("league_cpoe"),
    ).select("season", "week", "league", "league_cpoe")


def qb_values(frame: pl.DataFrame, params: QbParams | None = None) -> pl.DataFrame:
    """Each QB's value as of each week, from STRICTLY EARLIER dropbacks only.

    The cumulative sum minus the current week is what makes it point-in-time:
    a value attached to week W contains nothing from week W, so reading this
    frame for a game in week W cannot see that game.
    """
    params = params or QbParams()
    if frame.is_empty():
        # The SAME five columns as the populated path, with the SAME dtypes,
        # derived from the input rather than hardcoded — pbp arrives Int32 and
        # a hand-built fixture Int64, and a concat across the two paths raised
        # on both counts. A public function contradicting itself.
        return frame.select("passer_player_id", "season", "week", "plays").with_columns(
            pl.lit(None, dtype=pl.Float64).alias("value")
        )

    prior = frame.join(league_epa(frame), on=["season", "week"], how="left")
    prior = prior.with_columns([
        (pl.col("epa_sum").cum_sum().over("passer_player_id") - pl.col("epa_sum")).alias("ps"),
        (pl.col("plays").cum_sum().over("passer_player_id") - pl.col("plays")).alias("pn"),
        (pl.col("cpoe_sum").cum_sum().over("passer_player_id") - pl.col("cpoe_sum")).alias("cs"),
        (pl.col("cpoe_plays").cum_sum().over("passer_player_id") - pl.col("cpoe_plays")).alias("cn"),
    ])
    k = params.shrinkage
    mean = pl.col("league")
    epa_value = (pl.col("ps") + k * mean) / (pl.col("pn") + k) - mean

    # Structurally identical to epa_value — shrunk toward a point-in-time
    # league mean in the metric's own observation units — then converted to
    # EPA-per-dropback footing so `cpoe_weight` is a genuine blend.
    cpoe_mean = pl.col("league_cpoe")
    cpoe_value = (
        (pl.col("cs") + k * cpoe_mean) / (pl.col("cn") + k) - cpoe_mean
    ) * CPOE_TO_EPA

    # ABSTENTION, not a zero. CPOE does not exist in pbp before 2006 —
    # measured coverage is 0.000 for 1999-2005 and ~0.90 after — and 35 of the
    # 232 quarterbacks with 300+ career dropbacks have none at all. Blending a
    # 0.0 in for them would read as "exactly league average" and dilute the EPA
    # signal we do have, which is the flattery the abstention contract exists
    # to prevent. With no CPOE evidence the value is pure EPA.
    w = params.cpoe_weight
    blended = (
        pl.when(pl.col("cn") > 0)
        .then((1.0 - w) * epa_value + w * cpoe_value)
        .otherwise(epa_value)
    )
    played = prior.with_columns(
        blended.alias("value")
    ).select("passer_player_id", "season", "week", "plays", "value")
    return _carry_forward(played, frame)


def _carry_forward(played: pl.DataFrame, frame: pl.DataFrame) -> pl.DataFrame:
    """Give every quarterback a value in every week AFTER his debut.

    Without this a quarterback has a value only in weeks he actually threw,
    and the whole layer goes inert in precisely the situation it exists for:
    the projected starter is looked up for the week being priced, a benched or
    injured quarterback has no row that week, the join yields null, and the
    adjustment silently becomes 0.0. Found by the test that asserts a
    projection reads the PREVIOUS game — it returned 0.0 where it should have
    been positive.

    Carrying forward is not an approximation. `value` is a career-to-date
    average over strictly-earlier dropbacks, so a week he did not play leaves
    it genuinely unchanged.
    """
    if played.is_empty():
        return played
    weeks = frame.select("season", "week").unique().sort(["season", "week"])
    grid = weeks.join(played.select("passer_player_id").unique(), how="cross")
    return (
        grid.join(played, on=["passer_player_id", "season", "week"], how="left")
        .sort(["passer_player_id", "season", "week"])
        .with_columns(
            pl.col("value").forward_fill().over("passer_player_id"),
            pl.col("plays").fill_null(0),
        )
        # Weeks before a quarterback's debut stay null and are dropped: he did
        # not exist yet, and inventing a league-average value for him would let
        # a projection resolve to somebody with no history at all.
        .filter(pl.col("value").is_not_null())
        .select("passer_player_id", "season", "week", "plays", "value")
    )


def lead_passers(pbp: pl.DataFrame) -> pl.DataFrame:
    """The quarterback who took the most dropbacks for each team, each week.

    Measured: the lead passer takes a median 100% of his team's dropbacks and
    93.9% at the tenth percentile, so "the starter" is rarely ambiguous.
    """
    if pbp.is_empty():
        return pl.DataFrame(schema={
            "team": pl.String, "season": pl.Int32, "week": pl.Int32,
            "passer_player_id": pl.String,
        })
    plays = pbp.filter(
        (pl.col("play_type") == DROPBACK)
        & pl.col("passer_player_id").is_not_null()
        & pl.col("qb_epa").is_finite()
    )
    if plays.is_empty():
        return pl.DataFrame(schema={
            "team": pl.String, "season": pl.Int32, "week": pl.Int32,
            "passer_player_id": pl.String,
        })
    return (
        plays.group_by(["posteam", "season", "week", "passer_player_id"])
        .agg(pl.len().alias("n"))
        # Ties break on the passer id so the answer cannot depend on row order.
        .sort(["n", "passer_player_id"], descending=[True, False])
        .group_by(["posteam", "season", "week"]).first()
        .rename({"posteam": "team"})
        .select("team", "season", "week", "passer_player_id")
        .sort(["team", "season", "week"])
    )


def _lagged(projected: pl.DataFrame, window: int) -> pl.DataFrame:
    """Attach the previous ``window`` lead passers to each team-week.

    SORTS FIRST, and that is load-bearing. Callers hand this the result of a
    left join, and polars documents join output order as unspecified — "might
    differ across Polars versions or even between different runs". These lag
    columns ARE the QB mix the adjustment is measured against, so an order
    change silently rewrites it. Measured on the streaming engine: 42.6% of
    team-weeks got a different adjustment, the largest by 0.1777 — bigger than
    the largest legitimate adjustment in 27 seasons. KC 2023 week 9 went from
    exactly 0.0, Mahomes starting as usual, to a fabricated +0.1777 upgrade,
    with no error anywhere.

    Extracted so the sort can be tested. Inline it was a no-op on today's eager
    path, so no test could tell whether it was there.
    """
    lags = [
        pl.col("passer_player_id").shift(i).over(["team", "season"]).alias(f"lag{i}")
        for i in range(1, window + 1)
    ]
    return projected.sort(["team", "season", "week"]).with_columns(lags)


def team_adjustment(pbp: pl.DataFrame, params: QbParams | None = None) -> pl.DataFrame:
    """Per (team, season, week): how much the projected starter moves the rating.

    A DIFFERENCE, never a level — the rating already contains whatever passing
    its history held, so adding a QB's value outright would double-count him.
    """
    params = params or QbParams()
    values = qb_values(dropbacks(pbp), params)
    leads = lead_passers(pbp)
    if leads.is_empty():
        return pl.DataFrame(schema={
            "team": pl.String, "season": pl.Int32, "week": pl.Int32,
            "qb_adjustment": pl.Float64,
        })

    v = values.select("passer_player_id", "season", "week", "value")
    # The projection: whoever led the previous game. Within a season, because
    # an offseason is exactly where this assumption stops holding.
    projected = leads.with_columns(
        pl.col("passer_player_id").shift(1).over(["team", "season"]).alias("projected")
    )
    projected = (
        projected
        .join(v.rename({"passer_player_id": "projected", "value": "projected_value"}),
              on=["projected", "season", "week"], how="left")
    )
    # The mix the rating was built on: WHICH quarterbacks played the trailing
    # games, each valued AS OF NOW rather than as of back then.
    #
    # Valuing them as of back then was wrong, and a test caught it. A career
    # average grows as a quarterback throws, so his old values sit below his
    # current one, and an UNCHANGED starter drew a persistent +0.06 to +0.08
    # every week — a level, which is exactly the double-count this being a
    # difference was supposed to prevent. Valuing the same names at the same
    # instant makes an unchanged starter cancel to exactly 0.0, and leaves only
    # the part that is genuinely about a change of quarterback.
    mixed = (
        _lagged(projected, params.mix_window)         .unpivot(
            index=["team", "season", "week", "projected_value"],
            on=[f"lag{i}" for i in range(1, params.mix_window + 1)],
            variable_name="which", value_name="past_id",
        )
        .drop_nulls("past_id")
        .join(v.rename({"passer_player_id": "past_id", "value": "past_value"}),
              on=["past_id", "season", "week"], how="left")
        .group_by(["team", "season", "week", "projected_value"])
        .agg(pl.col("past_value").mean().alias("mix_value"))
    )
    return mixed.select(
        "team", "season", "week",
        ((pl.col("projected_value") - pl.col("mix_value")) * params.scale)
        .fill_null(0.0).alias("qb_adjustment"),
    ).sort(["team", "season", "week"])


def apply_to(states: pl.DataFrame, adjustment: pl.DataFrame) -> pl.DataFrame:
    """`team_rating = non_qb_rating + qb_value`, spec §4.2, as a composition.

    Keeps `qb_adjustment` as its own column so a price can always be explained
    — how much of an edge came from the QB layer is a question P4 will ask, and
    a rating that has silently absorbed it cannot answer.
    """
    if "qb_adjustment" in states.columns:
        raise ValueError(
            "states already carries a qb_adjustment column. The join would "
            "suffix the incoming one and fill_null would operate on the stale "
            "column, silently discarding the real adjustment."
        )
    if states.is_empty():
        return states.with_columns(pl.lit(0.0).alias("qb_adjustment"))
    # validate="m:1": duplicate (team, season, week) rows in `adjustment` would
    # fan the states frame out and silently duplicate ratings. team_adjustment
    # cannot produce duplicates, but a caller that concatenates two runs can.
    joined = states.join(adjustment, on=["team", "season", "week"],
                         how="left", validate="m:1")
    return joined.with_columns(
        pl.col("qb_adjustment").fill_null(0.0)
    ).with_columns(
        (pl.col("rating") + pl.col("qb_adjustment")).alias("rating")
    )
