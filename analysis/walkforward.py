"""Chronological walk-forward validation helpers — Phase 4 (T4.1) of the
Anchor + Alpha + Gate rebuild (see
docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §4 Phase 4).

Pure math, no I/O, no sport-specific knowledge. ``season_folds`` splits any
list of date-stamped row dicts into chronological train/held-out-season folds
("season" is whatever the caller's rows use it for — MLB backtest seasons,
NBA seasons, or any other yearly grouping); ``log_loss`` and ``brier`` score
a set of predicted probabilities against binary outcomes. Reused by
scripts/backtest_mlb.py and intended for any future sport's backtest harness
(plan T4.4 — NBA alpha) so the walk-forward machinery is written once.

Why walk-forward (not k-fold cross-validation): the alpha models predict
using state that accumulates WITHIN a season (team win% to date). Ordinary
k-fold CV would let a model "trained" on late-season rows see data from
before early-season rows in a different fold, which is not how the live
system will ever be run. Walk-forward folds always train on seasons that are
STRICTLY earlier than the held-out test season, matching production.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

# log_loss clips predicted probabilities into [_LOG_LOSS_EPS, 1 - _LOG_LOSS_EPS]
# so a confidently-wrong prediction (p=0.0 or p=1.0) produces a large finite
# penalty instead of -inf/nan blowing up the whole metric.
_LOG_LOSS_EPS = 1e-9


@dataclass(frozen=True)
class Fold:
    """One walk-forward split: contiguous train seasons -> one held-out test season.

    ``train_seasons`` lists the season identifiers actually used (ascending),
    which may be fewer than requested if the data doesn't go back that far.
    ``train_rows``/``test_rows`` are each sorted ascending by date.
    """

    test_season: int
    train_seasons: tuple[int, ...]
    train_rows: list[dict]
    test_rows: list[dict]


def _row_date(row: dict) -> date:
    """Coerce a row's ``"date"`` field (date/datetime/ISO-8601 string) to a date.

    Raises ValueError (via the underlying str()/fromisoformat() failure) on a
    missing or unparseable date rather than silently mis-sorting — a walk-
    forward splitter that got the order wrong would defeat its own purpose.
    """
    value = row.get("date")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        return date.fromisoformat(value[:10])
    raise ValueError(f"row is missing a parseable 'date' field: {row!r}")


def _row_season(row: dict) -> int:
    """Season identifier for a row: explicit ``"season"`` key if present,
    otherwise the year of its date. An explicit key matters for sports whose
    season spans a calendar-year boundary (e.g. NBA October-June)."""
    season = row.get("season")
    if season is not None:
        return int(season)
    return _row_date(row).year


def season_folds(rows: list[dict], train_seasons: int, embargo_days: int) -> list[Fold]:
    """Chronological walk-forward folds over season-stamped rows.

    Every row must carry a ``"date"`` key (date/datetime/ISO-8601 string); an
    optional ``"season"`` key overrides the inferred (date.year) season.

    For every season with at least ``train_seasons`` distinct earlier seasons
    present in the data, emits one fold:

      - ``test_rows``  = every row in the held-out season, ascending by date.
      - ``train_rows``  = rows from the ``train_seasons`` seasons immediately
        before it, EXCLUDING any row whose date falls within
        ``embargo_days`` days of the held-out season's first date.

    The embargo exists to guard against boundary leakage — e.g. a
    mis-dated or clock-skewed row landing on the wrong side of the
    train/test line — even though season-based data (whole calendar years
    apart) rarely triggers it in practice. Folds are returned in ascending
    test-season order; the list is empty when fewer than
    ``train_seasons + 1`` distinct seasons are present.

    Raises ValueError for train_seasons < 1 or embargo_days < 0 — both would
    silently produce a meaningless or leaky split otherwise.
    """
    if train_seasons < 1:
        raise ValueError("train_seasons must be >= 1")
    if embargo_days < 0:
        raise ValueError("embargo_days must be >= 0")

    by_season: dict[int, list[dict]] = {}
    for row in rows:
        by_season.setdefault(_row_season(row), []).append(row)

    seasons = sorted(by_season)
    folds: list[Fold] = []
    for idx in range(train_seasons, len(seasons)):
        test_season = seasons[idx]
        test_rows = sorted(by_season[test_season], key=_row_date)
        if not test_rows:
            continue

        train_season_ids = tuple(seasons[idx - train_seasons: idx])
        embargo_cutoff = _row_date(test_rows[0]) - timedelta(days=embargo_days)
        train_rows = [
            row
            for season_id in train_season_ids
            for row in by_season[season_id]
            if _row_date(row) < embargo_cutoff
        ]
        train_rows.sort(key=_row_date)

        folds.append(Fold(
            test_season=test_season,
            train_seasons=train_season_ids,
            train_rows=train_rows,
            test_rows=test_rows,
        ))
    return folds


def _check_scoring_inputs(probs: list[float], outcomes: list[int]) -> None:
    if len(probs) != len(outcomes):
        raise ValueError(
            f"probs and outcomes must be the same length, got {len(probs)} and {len(outcomes)}"
        )
    if not probs:
        raise ValueError("probs/outcomes must not be empty")


def log_loss(probs: list[float], outcomes: list[int]) -> float:
    """Mean binary log loss (cross-entropy) of ``probs`` against ``outcomes``.

    ``outcomes`` are 0/1 (or falsy/truthy). Each probability is clipped into
    [1e-9, 1 - 1e-9] before taking a log, so a confidently-wrong prediction
    (p=0.0 predicting a win, or p=1.0 predicting a loss) yields a large but
    finite penalty instead of raising or returning nan/-inf. Lower is better;
    a model that always predicts 0.5 scores log(2) ~= 0.6931.
    """
    _check_scoring_inputs(probs, outcomes)
    total = 0.0
    for p, y in zip(probs, outcomes):
        clipped = min(max(p, _LOG_LOSS_EPS), 1.0 - _LOG_LOSS_EPS)
        total += -(y * math.log(clipped) + (1 - y) * math.log(1.0 - clipped))
    return total / len(probs)


def brier(probs: list[float], outcomes: list[int]) -> float:
    """Mean Brier score (mean squared error) of ``probs`` against ``outcomes``.

    No clipping needed — squared error is already finite and bounded on
    [0, 1] inputs. Lower is better; a model that always predicts 0.5 scores
    0.25 against any outcome mix.
    """
    _check_scoring_inputs(probs, outcomes)
    return sum((p - y) ** 2 for p, y in zip(probs, outcomes)) / len(probs)
