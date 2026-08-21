"""The preseason market prior: Tier B, capped, and never silently partial."""
from datetime import date, datetime, timezone

import polars as pl
import pytest

from pipeline.nfl import market, snapshot, tiers


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(snapshot, "RAW_ROOT", tmp_path / "raw")


def _payload(prices: dict[str, float]) -> list[dict]:
    return [{"bookmakers": [{"key": "fanduel", "last_update": "x", "markets": [
        {"key": "outrights",
         "outcomes": [{"name": n, "price": p} for n, p in prices.items()]}
    ]}]}]


def _ts() -> datetime:
    return datetime(2026, 8, 20, 12, tzinfo=timezone.utc)


def test_the_futures_board_is_tier_b():
    """Current state with no historical archive — same as an injury report.

    There is no 2021-2025 preseason board to buy at any price, so this can
    never enter a pre-capture-era backtest fold.
    """
    assert tiers.tier_of("futures_super_bowl") == tiers.TIER_B


def test_registering_market_data_did_not_break_the_nflverse_drift_guard():
    """nflverse.LOADERS must still equal TIER_MAP exactly.

    Market data comes from The Odds API and has no nflverse loader, which is
    why it lives in a separate registry rather than being bolted into TIER_MAP.
    """
    from pipeline.nfl import nflverse
    assert set(nflverse.LOADERS) == tiers.ALL_TABLES
    assert "futures_super_bowl" not in tiers.ALL_TABLES


@pytest.mark.network
def test_team_names_are_resolved_to_canonical_franchises():
    out = market.parse_outrights(
        _payload({"Las Vegas Raiders": 40.0, "Los Angeles Rams": 6.0}), _ts()
    )
    assert sorted(out["team"].to_list()) == ["LA", "LV"]


def test_an_unmappable_team_name_raises_rather_than_dropping_a_franchise():
    """A silently missing team looks exactly like one nobody is quoting.

    The prior would then be wrong for that franchise with nothing to show it.
    """
    with pytest.raises(ValueError, match="Sacramento Raiders"):
        market.parse_outrights(_payload({"Sacramento Raiders": 40.0}), _ts())


def test_implied_strength_removes_each_book_s_overround():
    """Two books with different vig must not tilt the consensus."""
    quotes = pl.DataFrame({
        "team": ["AAA", "BBB", "AAA", "BBB"],
        "book": ["b1", "b1", "b2", "b2"],
        "decimal_odds": [2.0, 2.0, 1.5, 1.5],   # b2 carries far more vig
    })
    out = market.implied_strength(quotes)
    assert out["market_prob"].sum() == pytest.approx(1.0)
    assert out.filter(pl.col("team") == "AAA")["market_prob"][0] == pytest.approx(0.5)


def test_implied_strength_orders_the_favourite_first():
    quotes = pl.DataFrame({
        "team": ["FAV", "DOG"], "book": ["b1", "b1"], "decimal_odds": [2.0, 10.0],
    })
    assert market.implied_strength(quotes)["team"][0] == "FAV"


def test_an_empty_board_returns_no_strengths_rather_than_raising():
    assert market.implied_strength(pl.DataFrame()).height == 0


def test_capture_reports_a_blocked_fetch_instead_of_looking_like_success():
    """A budget block and an API outage both return []. They must not read the
    same in the report — that ambiguity already cost this repo five days."""
    class Blocked:
        last_block_reason = "futures budget spent"
        def get_outrights(self, *a, **k): return []

    result = market.capture(now=_ts(), client=Blocked())
    assert result["written"] is False
    assert result["reason"] == "futures budget spent"


def test_capture_writes_the_board_to_the_snapshot_store():
    class Fake:
        last_block_reason = None
        def get_outrights(self, *a, **k):
            return _payload({"Las Vegas Raiders": 40.0, "Los Angeles Rams": 6.0})

    result = market.capture(now=_ts(), client=Fake())
    assert result["written"] is True and result["teams"] == 2
    assert snapshot.read_snapshots("futures_super_bowl").collect().height == 2


def test_a_second_capture_appends_rather_than_replacing():
    """Append-only, same as every other Tier B table."""
    class Fake:
        last_block_reason = None
        def get_outrights(self, *a, **k):
            return _payload({"Los Angeles Rams": 6.0})

    market.capture(now=_ts(), client=Fake())
    market.capture(now=datetime(2026, 8, 21, 12, tzinfo=timezone.utc), client=Fake())
    got = snapshot.read_snapshots("futures_super_bowl").collect()
    assert got.height == 2 and got["snapshot_ts"].n_unique() == 2


# ── cadence ───────────────────────────────────────────────────────────────
OPENER = date(2026, 9, 9)


def test_first_ever_run_always_captures():
    assert market.should_capture_today(date(2026, 8, 20), OPENER, None)


def test_preseason_captures_daily():
    assert market.should_capture_today(date(2026, 8, 21), OPENER, date(2026, 8, 20))


def test_preseason_does_not_capture_twice_in_one_day():
    assert not market.should_capture_today(date(2026, 8, 20), OPENER, date(2026, 8, 20))


def test_in_season_captures_weekly_not_daily():
    assert not market.should_capture_today(date(2026, 9, 12), OPENER, date(2026, 9, 10))
    assert market.should_capture_today(date(2026, 9, 17), OPENER, date(2026, 9, 10))


def test_the_cadence_compares_utc_dates_not_local_ones():
    """An evening capture in a negative-offset zone stamps tomorrow's UTC date.

    Comparing that against a LOCAL today makes `last < today` read False, and
    the next day's capture is silently skipped — halving the preseason
    cadence. Same class of bug as the as_of partition prune in P1a-3.
    """
    # Captured 2026-08-20 21:00 MST == 2026-08-21 04:00 UTC.
    captured_utc = datetime(2026, 8, 21, 4, 0, tzinfo=timezone.utc).date()
    # The next UTC day must still be due.
    assert market.should_capture_today(date(2026, 8, 22), OPENER, captured_utc)
    # And the same UTC day must not double-capture.
    assert not market.should_capture_today(date(2026, 8, 21), OPENER, captured_utc)
