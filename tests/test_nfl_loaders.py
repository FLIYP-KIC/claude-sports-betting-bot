"""Loader wrappers must ask for CURRENT and record what arrived."""
import polars as pl
import pytest

from pipeline.nfl import nflverse


def test_every_tiered_table_has_a_loader():
    """The tier registry and the loader map must not drift apart."""
    from pipeline.nfl import tiers
    assert set(nflverse.LOADERS) == tiers.ALL_TABLES


def test_load_table_calls_the_loader_with_no_season_argument(monkeypatch):
    """Passing an explicit season breaks in the Week 1 window.

    nflreadpy's get_current_season() only flips to the new year on the
    Thursday after Labor Day — 2026-09-10 — but the Week 1 opener is
    2026-09-09. Requesting [2026] in that window raises
    'Season must be between 2009 and 2025'. The no-arg form dodges it.
    """
    seen = {}

    def fake(*args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        return pl.DataFrame({"season": [2025], "x": [1]})

    monkeypatch.setitem(nflverse.LOADERS, "injuries", fake)
    nflverse.load_table("injuries")
    assert seen["args"] == ()
    assert seen["kwargs"] == {}


def test_load_table_returns_the_frame_unchanged(monkeypatch):
    df = pl.DataFrame({"season": [2025], "x": [1]})
    monkeypatch.setitem(nflverse.LOADERS, "injuries", lambda: df)
    assert nflverse.load_table("injuries").equals(df)


def test_a_failing_loader_returns_empty_rather_than_raising(monkeypatch):
    """One dead source must not abort the whole capture run."""
    def boom():
        raise RuntimeError("nflverse is down")

    monkeypatch.setitem(nflverse.LOADERS, "injuries", boom)
    got = nflverse.load_table("injuries")
    assert isinstance(got, pl.DataFrame)
    assert got.is_empty()


def test_unknown_table_raises():
    with pytest.raises(KeyError):
        nflverse.load_table("not_a_table")
