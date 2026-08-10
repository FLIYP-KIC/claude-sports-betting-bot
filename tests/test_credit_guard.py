"""T3.4 — Odds API credit guard in run_daily.main().

When OddsClient.get_remaining_credits() reports fewer than
ODDS_CREDIT_GUARD_THRESHOLD credits remaining, main() must skip every
odds_client.get_odds() call for the rest of that run (routed through the
module-level _fetch_odds() helper) rather than risk erroring out mid-slate
on an exhausted Odds API key. Payload builders still execute — schedules,
news, and weather keep flowing — they just see zero books, which drains
cleanly to zero candidates through the existing no-market/abstain paths.

Two layers of coverage:
  (a) unit tests on _fetch_odds() itself — the single choke point every
      odds_client.get_odds() call site is routed through
  (b) full run_daily.main() runs with every other network dependency
      stubbed, proving the guard actually wires up end-to-end and that a
      RunReport note lands on every in-season odds-dependent sport
"""
from __future__ import annotations

from datetime import date
from unittest.mock import Mock

import pytest

import analysis.mlb_alpha as mlb_alpha_module
import run_daily
import tracker.database as db_module

# October: NBA, MLB, NFL, and soccer are all in-season simultaneously per
# run_daily.SPORT_ACTIVE_MONTHS — maximizes "every fetched sport" coverage.
IN_SEASON_DATE = date(2026, 10, 15)


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    # Repo convention (see tests/test_orchestrator_funnel.py): main() calls
    # init_db()/get_performance_summary(), which need real tables to query.
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "credit_guard.db")


@pytest.fixture(autouse=True)
def reset_guard_flag(monkeypatch):
    # _ODDS_FETCH_DISABLED is plain module-global state mutated by main()
    # via a bare assignment, not through monkeypatch. Recording it here
    # guarantees teardown restores False regardless of what main() sets it
    # to during the test — monkeypatch.setattr's teardown restores whatever
    # value was recorded at setattr-time, independent of later mutation.
    monkeypatch.setattr(run_daily, "_ODDS_FETCH_DISABLED", False)


def _wire_common(monkeypatch, credits: int | None):
    """Stub every non-odds network dependency main() touches so a full
    run_daily.main() call is hermetic; only odds_client.get_odds is left
    as the thing under test."""
    monkeypatch.setattr(run_daily, "DRY_RUN", True)  # stdout digest, no Telegram send
    monkeypatch.setattr(run_daily, "today_et", lambda: IN_SEASON_DATE)
    monkeypatch.setattr(run_daily, "nba_games", lambda: [])
    monkeypatch.setattr(run_daily, "mlb_games", lambda: [])
    monkeypatch.setattr(run_daily, "get_schedule", lambda *a, **k: [])
    monkeypatch.setattr(run_daily, "get_news_headlines", lambda *a, **k: [])
    monkeypatch.setattr(run_daily, "optic_client", None)
    monkeypatch.setattr(run_daily, "build_f1_payload", lambda: {})
    monkeypatch.setattr(mlb_alpha_module, "fetch_mlb_team_records", lambda: {})
    monkeypatch.setattr(run_daily.odds_client, "get_remaining_credits", lambda: credits)

    get_odds_spy = Mock(return_value=[])
    monkeypatch.setattr(run_daily.odds_client, "get_odds", get_odds_spy)

    # Spy on RunReport construction so the test can inspect the exact
    # instance main() built (main() doesn't return it).
    captured: dict = {}
    original_run_report = run_daily.RunReport

    def spy_run_report(*args, **kwargs):
        report = original_run_report(*args, **kwargs)
        captured["report"] = report
        return report

    monkeypatch.setattr(run_daily, "RunReport", spy_run_report)
    return get_odds_spy, captured


# ── _fetch_odds() unit tests ────────────────────────────────────────────────

def test_fetch_odds_helper_returns_empty_when_disabled(monkeypatch):
    monkeypatch.setattr(run_daily, "_ODDS_FETCH_DISABLED", True)
    spy = Mock(return_value=["should never surface"])
    monkeypatch.setattr(run_daily.odds_client, "get_odds", spy)

    result = run_daily._fetch_odds("baseball_mlb")

    assert result == []
    spy.assert_not_called()


def test_fetch_odds_helper_delegates_when_enabled(monkeypatch):
    monkeypatch.setattr(run_daily, "_ODDS_FETCH_DISABLED", False)
    spy = Mock(return_value=["games"])
    monkeypatch.setattr(run_daily.odds_client, "get_odds", spy)

    result = run_daily._fetch_odds("baseball_mlb")

    assert result == ["games"]
    spy.assert_called_once_with("baseball_mlb")


# ── main() integration tests ────────────────────────────────────────────────

def test_low_credits_skips_every_odds_fetch(monkeypatch):
    get_odds_spy, _ = _wire_common(monkeypatch, credits=10)

    run_daily.main()

    assert get_odds_spy.call_count == 0
    assert run_daily._ODDS_FETCH_DISABLED is True


def test_low_credits_notes_every_enabled_in_season_odds_dependent_sport(monkeypatch):
    _, captured = _wire_common(monkeypatch, credits=10)

    run_daily.main()

    report = captured["report"]
    expected_note = "odds fetch skipped: credits low (10)"
    # Only ENABLED sports (config.ENABLED_SPORTS) reach the report at all now.
    # mlb is enabled + in-season in October, so it carries the guard note.
    assert expected_note in report.sport("mlb").notes, "mlb missing guard note"
    # Disabled sports are fully suppressed — no report entry, so no guard note.
    for sport in ("nba", "nfl", "soccer"):
        assert expected_note not in report.sport(sport).notes, (
            f"{sport} is disabled and must not appear in the digest"
        )


def test_healthy_credits_do_not_skip_odds_fetch(monkeypatch):
    get_odds_spy, captured = _wire_common(monkeypatch, credits=200)

    run_daily.main()

    assert get_odds_spy.call_count > 0
    assert run_daily._ODDS_FETCH_DISABLED is False
    report = captured["report"]
    for sport in ("nba", "mlb", "nfl", "soccer"):
        assert not any("credits low" in n for n in report.sport(sport).notes)


def test_unknown_credits_fail_open_and_do_not_skip(monkeypatch):
    # credits is None (the Odds API errored answering the credits probe
    # itself) -> guard must NOT trip. Matches the pipeline's existing
    # "never guess, only act on positive evidence" posture (e.g. alpha
    # abstention on missing data, not on merely-unknown data).
    get_odds_spy, _ = _wire_common(monkeypatch, credits=None)

    run_daily.main()

    assert get_odds_spy.call_count > 0
    assert run_daily._ODDS_FETCH_DISABLED is False


def test_credits_exactly_at_threshold_does_not_trip_guard(monkeypatch):
    get_odds_spy, _ = _wire_common(
        monkeypatch, credits=run_daily.ODDS_CREDIT_GUARD_THRESHOLD
    )

    run_daily.main()

    assert run_daily._ODDS_FETCH_DISABLED is False
    assert get_odds_spy.call_count > 0


def test_credits_one_below_threshold_trips_guard(monkeypatch):
    get_odds_spy, _ = _wire_common(
        monkeypatch, credits=run_daily.ODDS_CREDIT_GUARD_THRESHOLD - 1
    )

    run_daily.main()

    assert run_daily._ODDS_FETCH_DISABLED is True
    assert get_odds_spy.call_count == 0
