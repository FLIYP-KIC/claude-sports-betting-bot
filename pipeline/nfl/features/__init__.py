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

from datetime import datetime

import polars as pl

from .. import tiers
from . import _raw

__all__ = ["as_of"]


def as_of(game_id: str, ts: datetime) -> dict:
    """The feature vector for ``game_id`` as it was observable at ``ts``.

    Raises:
        KeyError: ``game_id`` is not in the schedule.
        ValueError: ``ts`` is naive, or the game predates the capture era and
            would need Tier B data that only exists as final state.
    """
    if ts.tzinfo is None:
        raise ValueError(
            f"ts must be timezone-aware, got naive {ts!r}. A naive instant "
            "cannot be compared against snapshot_ts, which is UTC."
        )

    vec = _raw.game_context(game_id)
    season = int(vec["season"])

    # Tier B is barred before we hold our own snapshots. Raising here rather
    # than silently serving zeros is the point: a quiet zero looks like "no
    # injuries" and would be indistinguishable from real information.
    tiers.assert_backtestable("injuries", season)

    injuries = _raw.injuries_as_of(ts)
    vec["injuries_snapshot_ts"] = (
        injuries["snapshot_ts"].max() if injuries.height else None
    )
    for side in ("home", "away"):
        team = vec[f"{side}_team"]
        vec[f"{side}_injuries_out"] = (
            injuries.filter(
                (pl.col("team") == team) & (pl.col("report_status") == "Out")
            ).height
            if injuries.height
            else 0
        )
    return vec
