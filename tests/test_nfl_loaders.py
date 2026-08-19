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


def test_ff_rankings_captures_the_WEEKLY_slice_not_the_draft_board(monkeypatch):
    """load_ff_rankings defaults to type="draft" — season-long draft data.

    Registering the zero-argument form silently captured that instead of the
    weekly consensus this table exists to preserve, and reported "ok" with
    5,849 plausible rows while the thing we needed went unrecorded. Found in
    review 2026-08-18. A silent-wrong is worse than a silent-zero, so pin it.
    """
    seen = {}
    monkeypatch.setattr(
        nflverse.nfl, "load_ff_rankings",
        lambda **kw: seen.update(kw) or pl.DataFrame({"x": [1]}),
    )
    nflverse.load_table("ff_rankings")
    assert seen == {"type": "week"}


def test_nextgen_stats_drops_the_season_aggregate_rows(monkeypatch):
    """week=0 rows are FULL-SEASON totals, not a week.

    Left in, a point-in-time filter of the obvious shape (season == S and
    week < W) includes them and hands the model totals covering games played
    after the bet — breaking this table's Tier A promise.
    """
    monkeypatch.setattr(
        nflverse.nfl, "load_nextgen_stats",
        lambda: pl.DataFrame({"week": [0, 1, 2], "yards": [999, 10, 20]}),
    )
    got = nflverse.load_table("nextgen_stats")
    assert got["week"].to_list() == [1, 2], "week=0 season aggregates must be dropped"


def test_contracts_drops_upstream_embedded_history(monkeypatch):
    """season_history/contract_history are 91% of the contracts payload.

    They are upstream's OWN history, and re-snapshotting a full history every
    day is what Tier B capture exists to replace — our snapshot series already
    carries the change record. Current deal state is retained.
    """
    monkeypatch.setattr(
        nflverse.nfl, "load_contracts",
        lambda: pl.DataFrame({
            "player": ["p"], "apy": [1.0], "is_active": [True],
            "season_history": [[1]], "contract_history": [[2]],
        }),
    )
    got = nflverse.load_table("contracts")
    assert "season_history" not in got.columns
    assert "contract_history" not in got.columns
    assert got["apy"].to_list() == [1.0], "current deal state must survive"


def test_contracts_survives_upstream_dropping_those_columns(monkeypatch):
    """Tolerant drop — a renamed column must not fail the whole table."""
    monkeypatch.setattr(
        nflverse.nfl, "load_contracts",
        lambda: pl.DataFrame({"player": ["p"], "apy": [2.0]}),
    )
    assert nflverse.load_table("contracts")["apy"].to_list() == [2.0]
