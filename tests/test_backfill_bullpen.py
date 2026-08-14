"""scripts/backfill_bullpen.py — throttled, resumable historical capture.

The failure this file guards is a re-run hammering Baseball Reference. BR has
already rate-limited this project once, and pybaseball hides a 429 as an
IndexError, so the backfill must skip work it has already done and stop on the
first sign of throttling rather than pushing through.
"""
from __future__ import annotations

from datetime import date

import pytest

import scripts.backfill_bullpen as bf


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(bf.time, "sleep", lambda s: None)


def test_snapshot_dates_are_weekly_and_bounded():
    dates = bf.snapshot_dates(2024, step_days=7)

    assert dates[0] == date(2024, 4, 15)
    assert all((b - a).days == 7 for a, b in zip(dates, dates[1:]))
    assert dates[-1] <= date(2024, 10, 1)


def test_snapshot_dates_never_ask_for_the_future():
    """A current-season run must stop at yesterday, not run to October."""
    dates = bf.snapshot_dates(date.today().year, step_days=7)

    assert all(d < date.today() for d in dates)


def test_already_stored_dates_are_skipped(monkeypatch):
    """Resumability: a re-run must not re-fetch what it already has."""
    monkeypatch.setattr(bf, "get_bullpen_stats", lambda d: {"X": {"fip": 3.0}})
    called = {"n": 0}
    monkeypatch.setattr(bf, "fetch_bullpen_stats",
                        lambda *a, **k: called.__setitem__("n", called["n"] + 1) or {})

    out = bf.backfill_season(2024, delay=0)

    assert called["n"] == 0
    assert out["skipped_existing"] == out["planned"]


def test_stops_on_suspected_rate_limit_mid_season(monkeypatch):
    """An empty mid-season result is far likelier throttling than a real empty
    slate — pushing on would earn a longer ban."""
    monkeypatch.setattr(bf, "get_bullpen_stats", lambda d: {})
    monkeypatch.setattr(bf, "fetch_bullpen_stats", lambda *a, **k: {})

    out = bf.backfill_season(2024, delay=0)

    assert out["rate_limited"] is True
    assert out["fetched"] == 0


def test_writes_and_counts_successful_captures(monkeypatch):
    monkeypatch.setattr(bf, "get_bullpen_stats", lambda d: {})
    monkeypatch.setattr(bf, "fetch_bullpen_stats",
                        lambda *a, **k: {"Boston Red Sox": {"fip": 3.5, "innings": 100.0}})
    written = []
    monkeypatch.setattr(bf, "upsert_bullpen_stats",
                        lambda d, s, w, t: written.append(d) or len(t))

    out = bf.backfill_season(2024, delay=0)

    assert out["fetched"] == out["planned"] > 0
    assert len(written) == out["fetched"]


def test_dry_run_never_fetches_or_writes(monkeypatch):
    monkeypatch.setattr(bf, "get_bullpen_stats", lambda d: {})
    monkeypatch.setattr(bf, "fetch_bullpen_stats",
                        lambda *a, **k: pytest.fail("dry run must not fetch"))
    monkeypatch.setattr(bf, "upsert_bullpen_stats",
                        lambda *a: pytest.fail("dry run must not write"))

    out = bf.backfill_season(2024, delay=0, dry_run=True)

    assert out["fetched"] == 0
