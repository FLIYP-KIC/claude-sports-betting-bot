"""The ONLY supported way to obtain an NFL feature vector.

    from pipeline.nfl import features
    vec = features.as_of(game_id, ts)

Every value in the returned vector was observable at ``ts``. Two distinct leaks
are closed here, and they are not the same problem:

  TIME    a row observed after the bet -> snapshot_ts <= ts
  COLUMN  a value nobody could know pre-game -> tiers.leaky_columns()

The second is the one that looks safe. `schedules` is legitimately Tier A, and
it carries the final score and the closing line.

Raw, unfiltered reads live in the private `_raw` module. Nothing outside this
package may import it, which tests/test_nfl_import_boundary.py enforces by
AST-scanning the repo.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl

from .. import tiers
from . import _raw

__all__ = ["as_of"]

# Keys that exist only when Tier B data was genuinely available.
_TIER_B_KEYS = frozenset(
    {"injuries_snapshot_ts", "home_injuries_out", "away_injuries_out"}
)


class FeatureVector(dict):
    """A dict that refuses to fabricate an absent Tier B value.

    ``vec.get("home_injuries_out", 0)`` is the natural line a feature-assembly
    consumer writes, and on a pre-capture-era fold it would quietly return 0
    for every game — reintroducing exactly the flattery that omitting the key
    was meant to prevent, and teaching the model that "0 injuries" identifies
    the older era. Omission is only a real guarantee if reading it is loud.
    """

    def __missing__(self, key):
        if key in _TIER_B_KEYS:
            raise KeyError(
                f"{key!r} is unavailable for this game: tier_b_available is "
                f"{self.get('tier_b_available')!r}. Do not default it to zero — "
                "a zero reads as 'no injuries' and is indistinguishable from "
                "real information. Branch on vec['tier_b_available'] instead."
            )
        raise KeyError(key)

    def get(self, key, default=None):
        if key in _TIER_B_KEYS and key not in self:
            raise self.__missing__(key)
        return super().get(key, default)


# NFL kickoff times are published in US Eastern, without a zone marker.
_LEAGUE_TZ = ZoneInfo("America/New_York")


def _kickoff(vec: dict) -> datetime | None:
    """Kickoff instant in UTC, or None when the schedule does not give one.

    `gametime` is null for 259 of 7,548 rows (measured), mostly far-future
    games with no slot assigned yet. Those fall back to the END of gameday,
    which is the latest instant that is still defensibly pre-kickoff.
    """
    day = vec.get("gameday")
    if not day:
        return None
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None

    clock = vec.get("gametime")
    if clock:
        try:
            h, m = (int(x) for x in str(clock).split(":")[:2])
            return datetime.combine(d, time(h, m), _LEAGUE_TZ).astimezone(timezone.utc)
        except (TypeError, ValueError):
            pass
    return datetime.combine(d, time(0, 0), _LEAGUE_TZ).astimezone(
        timezone.utc
    ) + timedelta(days=1)


def as_of(game_id: str, ts: datetime, allow_post_kickoff: bool = False) -> dict:
    """The feature vector for ``game_id`` as it was observable at ``ts``.

    Tier A values are always present. Tier B values are present only when the
    game is in the capture era; ``tier_b_available`` reports which, and the
    Tier B keys are absent rather than zeroed when it is False.

    ``ts`` after kickoff is refused unless ``allow_post_kickoff`` is set. Every
    value here is still honestly as-of ``ts``, so a post-kickoff read is not a
    leak in itself — but it is almost always a harness bug (passing the close
    time, or an off-by-one on the week), and that bug produces a vector nobody
    could have acted on. CLV grading legitimately reads after kickoff and is
    what the flag is for.

    Raises:
        KeyError: ``game_id`` is not in the schedule.
        ValueError: ``ts`` is naive, or is after kickoff without the flag.
    """
    if ts.tzinfo is None:
        raise ValueError(
            f"ts must be timezone-aware, got naive {ts!r}. A naive instant "
            "cannot be compared against snapshot_ts, which is UTC."
        )

    vec = _raw.game_context(game_id)
    season = int(vec["season"])

    if not allow_post_kickoff:
        kickoff = _kickoff(vec)
        if kickoff is not None and ts > kickoff:
            raise ValueError(
                f"ts {ts.isoformat()} is after kickoff "
                f"({kickoff.isoformat()}) for {game_id!r}. Nobody could have "
                "acted on this vector. Pass allow_post_kickoff=True if you "
                "genuinely mean a post-game read, such as CLV grading."
            )

    # Tier A is always served. Tier B is served only from the capture era,
    # because before that it exists upstream ONLY as final state.
    #
    # The Tier B fields are OMITTED for an older game rather than zeroed, and
    # `tier_b_available` says so explicitly. Zeroing would read as "no injuries"
    # and be indistinguishable from real information — the exact flattery the
    # tier split exists to prevent.
    #
    # Note this deliberately does NOT refuse the whole game. An earlier draft
    # called assert_backtestable() here, which raised for every pre-2026 game
    # and so made the store unable to serve a historical Tier A vector at all —
    # i.e. it made the backtest P2-P4 depend on impossible. The rule is "no
    # Tier B in a pre-capture-era fold", not "no historical games".
    vec = FeatureVector(vec)

    injuries = (
        _raw.injuries_as_of(ts)
        if season >= tiers.CAPTURE_ERA_START
        else pl.DataFrame()
    )

    # Availability is a fact about the DATA, not about the calendar. Being in
    # the capture era does not mean a capture exists — the job could have gone
    # live mid-season or died. Reporting available-with-zero there fabricates
    # "no injuries" inside the era, the same lie the pre-era omission prevents.
    vec["tier_b_available"] = injuries.height > 0
    if not vec["tier_b_available"]:
        return vec

    # ONE capture, not every capture ever taken. read_snapshots returns every
    # row at or before ts, and the job writes the WHOLE season's injury table
    # daily — so counting across the raw frame summed every capture and every
    # week at once. Measured on real data: 693 where the truth was 2, and
    # rising monotonically with days-since-capture-began, which is a
    # calendar-time proxy any fit would happily latch onto.
    latest = injuries["snapshot_ts"].max()
    injuries = injuries.filter(
        (pl.col("snapshot_ts") == latest)
        & (pl.col("season") == season)
        & (pl.col("week") == vec["week"])
    )

    vec["injuries_snapshot_ts"] = latest
    for side in ("home", "away"):
        team = vec[f"{side}_team"]
        vec[f"{side}_injuries_out"] = injuries.filter(
            (pl.col("team") == team) & (pl.col("report_status") == "Out")
        ).height
    return vec
