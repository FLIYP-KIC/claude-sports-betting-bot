"""The preseason prior — what a team is in September, before it has played.

WITHOUT ONE THERE IS NO WEEK 1. Set the carryover to zero and every team opens
identical: the edge is 0.000 for every game and the correlation is *undefined*,
not merely poor. Measured — `carryover=0.0` returns NaN on week 1 while every
positive value returns a real number. The prior is not a refinement of the
estimator, it is the only reason a week-1 price exists at all.

WHAT IT IS. Last season's filtered end-state, regressed toward the league mean.
Because that end-state was itself opened from the season before it, the weight
on season S-k is carryover**k — an exponential decay over seasons rather than a
window with an edge. At carryover 0.70 that is 0.70 / 0.49 / 0.34 on the three
prior seasons, which is spec 4.1's "regressed prior-2-season adjusted EPA" in
recursive form, with no cutoff to choose arbitrarily.

This is the deliberate answer to "multi-season history is currently included
whole and unweighted." Measured on the batch solve it replaces, pooling raw
plays across seasons costs 0.14 of correlation between its best and worst
window; this decays instead of pooling, and the held-out score does not move
whether the filter is started in 1999, 2015 or 2020.

WHAT IT IS NOT — four candidates from spec 4.1, each rejected on evidence
rather than left unbuilt. Recorded here because the next person to reach for
them deserves to start where this finished.

  DRAFT CAPITAL — built and measured 2026-08-20, HURTS monotonically at every
  weight tried, on both the tuning and held-out windows, at week 1 and weeks
  2-4 alike (holdout week 1: 0.3203 with no draft term, 0.2968 at weight 0.02,
  0.2394 at 0.05, 0.1083 at 0.10). The reason is structural, not a bad curve:
  bad teams pick early, so draft capital is largely a restatement of "you were
  bad last year" — which the carryover already encodes, and already corrects
  for by regressing toward the mean. Adding it positively double-counts in the
  wrong direction. `load_draft_picks` is therefore deliberately NOT registered;
  see MASTER_NOTES for the two traps it carries.

  COACH CONTINUITY — built and measured, neutral to slightly negative (holdout
  week 1: 0.3203 unpenalised, 0.3090 / 0.2953 / 0.2727 at penalties of
  0.15 / 0.30 / 0.50). It is genuinely Tier A and genuinely knowable before
  kickoff, which is why it was worth testing; it simply carries no signal this
  layer does not already have.

  ROSTER CONTINUITY — not usable, on two independent grounds. `rosters_weekly`
  is Tier B, so it is barred from every pre-2026 fold; and its weeks start at
  1, so a strictly point-in-time read returns nothing for season S at the
  moment a preseason prior is needed. Deferred to the live path.

  VEGAS WIN TOTALS — The Odds API has no NFL season win-totals market (every
  candidate key 422s). The Super Bowl futures board is Tier B and cannot enter
  a pre-2026 fold; it is for forward CLV attribution only.

A NOTE ON FITTING THE MAGNITUDE. Correlation is scale-invariant, and a week-1
rating is exactly the previous end-state times the carryover — so at week 1 the
coefficient barely moves the metric at all (measured spread across carryover
0.3 to 1.0 on the tuning window: 0.0008). Its magnitude is therefore fitted on
weeks 2-18, where it genuinely bites, and week 1 is reported rather than
optimised. Fitting a parameter on a metric that cannot see it is how a number
gets chosen by noise.
"""
from __future__ import annotations

import polars as pl


def season_weight(carryover: float, seasons_back: int) -> float:
    """Effective weight on a season ``seasons_back`` before the current one.

    The recursion made explicit: opening season S at ``carryover`` times the
    end of S-1, which itself opened at ``carryover`` times the end of S-2,
    puts weight carryover**k on season S-k.
    """
    if seasons_back < 0:
        raise ValueError(f"seasons_back must be >= 0, got {seasons_back}")
    return carryover ** seasons_back


def regress(previous: pl.DataFrame, columns, carryover: float) -> pl.DataFrame:
    """Regress a filtered end-of-season state toward the league mean.

    The league mean is 0.0 by construction: every split is centred, offense
    and defense against each other, so "no information" and "average" are the
    same point. A team with no prior state therefore opens at average, which
    is the honest position for an expansion or relocated franchise.
    """
    if not 0.0 <= carryover <= 1.0:
        raise ValueError(
            f"carryover must be in [0, 1], got {carryover}. Above 1 amplifies "
            "last season instead of regressing it; below 0 flips its sign."
        )
    return previous.with_columns(
        [(pl.col(name) * carryover).alias(name) for name in columns]
    )
