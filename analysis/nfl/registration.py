"""What P3c commits to scoring forward, written down before the games are played.

A PRE-REGISTRATION IS ONLY WORTH ANYTHING IF IT IS FIXED IN ADVANCE, so this is
a module with a test pinning it rather than a paragraph in a document. A future
season scores these definitions mechanically; it does not get to choose them
after seeing the results.

WHAT P3c ACTUALLY FOUND, so nobody reads this file as optimism: the model loses
to the closing line on every benchmark, the gap is 101% dispersion, no segment
concentrates it, the model is MOST wrong when it disagrees loudest, and all four
frozen candidates failed the holdout — one of them reversing from 58.59% to
43.54%. The permutation null on a nineteen-level search came back p = 0.2424.
**Nothing here is an edge claim.**

THE UNCOMFORTABLE ARITHMETIC, measured 2026-09-12 against a 2025 reference
season of 256 graded games. At the rates actually observed on the holdout, the
three candidates that cleared breakeven need:

    week phase / early (2-4)    48 games/season   4,171 needed    87 seasons
    favourite size / big (>7)   62 games/season   3,649 needed    59 seasons
    wind / windy (>=15)         19 games/season   5,219 needed   275 seasons

So forward scoring these to significance is not a plan, it is a gesture. They
are registered anyway because the cost is zero — the driver already computes
them — and because `games_needed` scales with the SQUARE of the edge: if a true
rate were 60% rather than the observed 54.7%, `big (>7)` would need 339 games
and resolve in about five seasons. That is the only scenario in which any of
this pays off inside a decade, and the holdout gives no reason to expect it.

**THE WIND CANDIDATE CANNOT BE BET PROSPECTIVELY AT ALL.** Measured the same
day: of 168 outdoor 2026 games, `wind` was populated for **zero**. The field is
filled in at or after kickoff, so it can evaluate a bet afterwards but cannot
select one beforehand without an external forecast. It is registered as an
EVALUATION-ONLY hypothesis and flagged so, rather than quietly dropped.
"""
from __future__ import annotations

from dataclasses import dataclass

# The season this registration is scored against for the first time. 2026 was
# being played when it was written and had never been read, which is what makes
# it the only clean test available — tuning was the discovery window and the
# holdout had already been read at least three times by the end of P3c.
REGISTERED_ON = "2026-09-12"
FIRST_SCORED_SEASON = 2026

# A reference season's graded games, used only to turn `games_needed` into
# seasons. 2025 REG weeks 2-18.
REFERENCE_SEASON_GAMES = 256


@dataclass(frozen=True)
class Registered:
    """One hypothesis, fixed before the games it will be judged on were played.

    ``prospective`` is False when the selecting field is not knowable before
    kickoff. Such a hypothesis can be evaluated after the fact but never bet, and
    conflating the two is how a backtest becomes a strategy it cannot support.
    """

    segment: str
    level: str
    tune_rate: float
    holdout_rate: float
    holdout_n: int
    games_per_season: int
    prospective: bool


REGISTERED: tuple[Registered, ...] = (
    Registered("week phase", "early (2-4)", 0.5608, 0.5455, 231, 48, True),
    Registered("favourite size", "big (>7)", 0.5253, 0.5470, 298, 62, True),
    Registered("wind (outdoor only)", "windy (>=15)", 0.5342, 0.5432, 81, 19,
               False),
)

# DELIBERATELY NOT REGISTERED, and the reason is the point. `rest edge /
# away rested` was the STRONGEST tuning candidate — 58.59%, the closest of the
# four to resolvable — and on the holdout it came back 43.54% with p = 0.9871
# against breakeven. It did not merely fail to confirm; it reversed by fifteen
# points. Registering it now would be chasing a number that has already been
# measured twice and moved the wrong way the one time it mattered.
NOT_REGISTERED = (("rest edge", "away rested", 0.5859, 0.4354),)

# The model's own ATS rate over every graded game, which is not an edge
# hypothesis and is not registered as one. It is here because at ~256 games a
# season it resolves faster than anything else available, so it is the only
# quantity that can detect DRIFT — the model's relationship to the close
# changing — inside a useful timeframe.
TRACK_OVERALL_ATS = True

# The rule, fixed in advance so a season cannot be reinterpreted after it is
# played. Revisiting P4 requires ALL THREE:
#
#   1. a registered candidate's CUMULATIVE rate across every scored season
#      clears the 52.3810% breakeven, and
#   2. its Bonferroni-corrected interval (0.05 / 3 registered) excludes
#      breakeven, and
#   3. the cumulative n meets `market_scoring.games_needed` at the cumulative
#      rate.
#
# A SINGLE SEASON NEVER SATISFIES THIS AND IS NOT MEANT TO. 48 to 62 games is
# noise at this effect size, and a rule that could fire on one season would be
# the search this phase spent its whole budget avoiding.
DECISION_ALPHA = 0.05 / len(REGISTERED)
MINIMUM_SEASONS = 3
