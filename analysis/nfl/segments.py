"""The eight segments P3c pre-registered, and nothing else.

THE LIST IS FROZEN AND THIS MODULE IS WHERE IT IS FROZEN. P3c's whole
methodological content is that a search over segments finds a winner by
construction — eight segments at two or three levels each is about twenty
comparisons, and the maximum of twenty noisy rates clears breakeven routinely
with no edge present at all. The defence is that the list was written into
`docs/superpowers/plans/2026-09-10-p3c-where-the-gap-lives.md` before any of it
was measured, and that adding a ninth after results are visible is the
multiple-comparisons failure wearing a lab coat.

**SO DO NOT EXTEND `SEGMENTS` WITHOUT A NEW PRE-REGISTRATION.** A segment added
here later is not a discovery, it is a p-value being shopped for.

EVERY SEGMENT IS PRE-KICKOFF KNOWABLE, and that is checked rather than assumed.
This repo has twice measured a conditioner on the outcome and had the
conclusion reverse — sigma(margin) by tercile of the REALISED total is monotone
and by tercile of `total_line` is flat; corr(plays, total) is 0.3282 same-game
and 0.0711 prior-week. Nothing below reads `result`, `total`, `home_score` or
`away_score`.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import polars as pl

# Columns `backtest.evaluation_games` does not select, because P3 and P2d never
# needed them. Joined by `attach` rather than widening that function, for the
# reason `backtest.total_games` gives for being a sibling: every existing caller
# and fixture would otherwise grow columns it never reads.
SCHEDULE_COLUMNS = ("game_id", "div_game", "roof", "wind", "weekday",
                    "gametime", "home_rest", "away_rest",
                    "home_qb_id", "away_qb_id")

# Outcome columns. Named so the guard below can refuse them by name rather than
# relying on a reviewer noticing one crept into a segment.
FORBIDDEN_COLUMNS = ("result", "total", "home_score", "away_score", "overtime")


@dataclass(frozen=True)
class Segment:
    """One pre-registered split: a name, its levels, and a row assigner.

    ``assign`` returns the level a row belongs to, or ``None`` to DROP the row
    from this segment entirely. Dropping matters: a game with no wind reading
    is not a calm game, and a team with no prior appearance has not kept its
    quarterback — defaulting either would invent data at exactly the point the
    phase is trying to measure.
    """

    name: str
    levels: tuple[str, ...]
    assign: Callable[[dict], str | None]


def _week_phase(row: dict) -> str:
    week = row["week"]
    if week <= 4:
        return "early (2-4)"
    return "mid (5-13)" if week <= 13 else "late (14-18)"


def _divisional(row: dict) -> str | None:
    value = row["div_game"]
    if value is None:
        return None
    return "divisional" if int(value) == 1 else "non-divisional"


def _rest_edge(row: dict) -> str | None:
    home, away = row["home_rest"], row["away_rest"]
    if home is None or away is None:
        return None
    edge = home - away
    if edge <= -3:
        return "away rested"
    return "even" if edge < 3 else "home rested"


def _indoors(row: dict) -> bool | None:
    roof = row["roof"]
    if roof is None:
        return None
    return roof in ("dome", "closed")


def _roof(row: dict) -> str | None:
    inside = _indoors(row)
    if inside is None:
        return None
    return "indoors" if inside else "outdoors"


def _wind(row: dict) -> str | None:
    """OUTDOOR GAMES ONLY. An indoor game is not a calm game.

    `wind` is null or zero under a roof, so folding those in would load the
    'calm' level with every dome in the league and measure the roof twice.
    """
    inside = _indoors(row)
    if inside is None or inside:
        return None
    value = row["wind"]
    if value is None:
        return None
    return "windy (>=15)" if value >= 15 else "calm (<15)"


def _primetime(row: dict) -> str | None:
    """Anything not a Sunday afternoon kickoff. Public money skews these lines.

    Sunday 20:20 is primetime; so is every Thursday, Monday and Saturday night.
    The Sunday 09:30 London window is neither, and is dropped rather than
    filed under a label it does not belong to.
    """
    day, time = row["weekday"], row["gametime"]
    if day is None or time is None:
        return None
    if day == "Sunday":
        if time < "12:00":
            return None                      # London window
        return "primetime" if time >= "19:00" else "sunday afternoon"
    return "primetime"


def _favourite_size(row: dict) -> str | None:
    line = row["spread_line"]
    if line is None:
        return None
    size = abs(line)
    if size < 3.0:
        return "close (<3)"
    return "moderate (3-7)" if size <= 7.0 else "big (>7)"


def _qb_change(row: dict) -> str | None:
    """Either team starting a different quarterback than its own last game.

    THE TIER B PROXY, and the segment with a real prior behind it: the QB layer
    measured that knowing the actual starter is worth +0.0078 held out against
    +0.0013 for projecting one, so five sixths of that value is unrealised. If
    the gap to the close concentrates here, the lever is P6's and not a
    modelling one.

    `attach` computes the flag from each team's PREVIOUS APPEARANCE rather than
    from week minus one, so a bye does not read as a quarterback change.
    """
    flag = row["qb_changed"]
    return None if flag is None else ("qb change" if flag else "same qbs")


SEGMENTS: tuple[Segment, ...] = (
    Segment("week phase", ("early (2-4)", "mid (5-13)", "late (14-18)"), _week_phase),
    Segment("divisional", ("divisional", "non-divisional"), _divisional),
    Segment("rest edge", ("away rested", "even", "home rested"), _rest_edge),
    Segment("roof", ("indoors", "outdoors"), _roof),
    Segment("wind (outdoor only)", ("calm (<15)", "windy (>=15)"), _wind),
    Segment("primetime", ("sunday afternoon", "primetime"), _primetime),
    Segment("favourite size", ("close (<3)", "moderate (3-7)", "big (>7)"), _favourite_size),
    Segment("qb change", ("same qbs", "qb change"), _qb_change),
)


def _previous_starters(schedules: pl.DataFrame) -> dict:
    """``(season, team, week) -> that team's starter in its PREVIOUS game``.

    Built from the full schedule rather than the evaluation frame, because the
    evaluation window opens at week 2 and week 2's predecessor is week 1.
    Ordering is by week within season, so a bye is skipped rather than counted
    as a missing quarterback.
    """
    rows = []
    for side in ("home", "away"):
        rows.append(schedules.select(
            pl.col("season"),
            pl.col("week"),
            pl.col(f"{side}_team").alias("team"),
            pl.col(f"{side}_qb_id").alias("qb_id"),
        ))
    appearances = pl.concat(rows).sort(["season", "team", "week"])
    previous: dict = {}
    last: dict = {}
    for season, week, team, qb_id in appearances.iter_rows():
        key = (season, team)
        if key in last:
            previous[(season, team, week)] = last[key]
        last[key] = qb_id
    return previous


def attach(frame: pl.DataFrame, schedules: pl.DataFrame) -> pl.DataFrame:
    """``frame`` plus the pre-registered segment inputs and `qb_changed`.

    An inner join that must not change the row count — a duplicated or missing
    `game_id` would shrink the analysis without saying so, which is the failure
    `backtest.total_games` raises on for scores and this raises on for segments.
    """
    missing = [c for c in SCHEDULE_COLUMNS if c not in schedules.columns]
    if missing:
        raise ValueError(
            f"schedules is missing {missing}, which the pre-registered segments "
            "read. Carrying on would silently drop a segment rather than fail."
        )
    joined = frame.join(schedules.select(SCHEDULE_COLUMNS), on="game_id",
                        how="inner")
    if joined.height != frame.height:
        raise ValueError(
            f"joining the segment columns turned {frame.height} games into "
            f"{joined.height}."
        )

    previous = _previous_starters(schedules)
    changed = []
    for row in joined.iter_rows(named=True):
        flags = []
        for side in ("home", "away"):
            key = (row["season"], row[f"{side}_team"], row["week"])
            prior = previous.get(key)
            current = row[f"{side}_qb_id"]
            flags.append(None if prior is None or current is None
                         else prior != current)
        changed.append(None if any(f is None for f in flags) else any(flags))
    return joined.with_columns(pl.Series("qb_changed", changed,
                                         dtype=pl.Boolean))


def assign(frame: pl.DataFrame, segment: Segment) -> list[str | None]:
    """The level each row of ``frame`` belongs to, or None where it is dropped.

    THE LEAK GUARD IS AN ABSENT COLUMN, not an assertion. Every outcome field
    is DROPPED from the frame before a single row reaches `segment.assign`, so
    a segment that tried to read `result` raises `KeyError` on the first game
    rather than quietly conditioning on the thing being predicted. That is the
    same structural form `MarginShape` and `TotalShape` use — the field simply
    is not there to read — reached here by deletion rather than by design.

    It is not vacuous: it fires on any future segment that reaches for an
    outcome, which is the error this repo has made twice and had to reverse.
    """
    forbidden = [c for c in FORBIDDEN_COLUMNS if c in frame.columns]
    rows = frame.drop(forbidden).iter_rows(named=True) if forbidden else \
        frame.iter_rows(named=True)
    out = []
    for row in rows:
        level = segment.assign(row)
        if level is not None and level not in segment.levels:
            raise ValueError(
                f"segment {segment.name!r} produced level {level!r}, which is "
                f"not in its declared levels {segment.levels}. A level that is "
                "not declared cannot have been pre-registered."
            )
        out.append(level)
    return out
