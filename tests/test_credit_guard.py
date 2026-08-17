"""run_daily's odds fetching is NOT gated on the remaining-credit reading.

There used to be a floor here: below ODDS_CREDIT_GUARD_THRESHOLD (50) credits,
main() flipped a module global and every odds fetch returned []. That floor
predated the month-pacing budget and inverted priority once pacing landed —
at ~1 call/day the balance crosses 50 with ~25 days of affordable spend left,
so it halted ALL pick generation for the rest of the month while
scripts/capture_closing.py, which never had a floor, kept spending.

The client-side budget in OddsClient.get_odds() supersedes it entirely and,
unlike the floor, cannot be bypassed by a caller. These tests pin the removal:
whatever the credit reading says, main() still reaches the client and lets the
budget decide.

Two layers of coverage:
  (a) a unit test on _fetch_odds() — the choke point every odds_client
      .get_odds() call site in run_daily is routed through
  (b) full run_daily.main() runs with every other network dependency stubbed
"""
from __future__ import annotations

from datetime import date
from unittest.mock import Mock

import pytest

import analysis.mlb_alpha as mlb_alpha_module
import run_daily
import tracker.database as db_module

# October: NBA, MLB, NFL, and soccer are all in-season simultaneously per
# config.SPORT_ACTIVE_MONTHS — maximizes "every fetched sport" coverage.
IN_SEASON_DATE = date(2026, 10, 15)


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    # Repo convention (see tests/test_orchestrator_funnel.py): main() calls
    # init_db()/get_performance_summary(), which need real tables to query.
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "credit_guard.db")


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


# ── _fetch_odds() unit test ─────────────────────────────────────────────────

def test_fetch_odds_delegates_to_the_client(monkeypatch):
    """_fetch_odds is a plain passthrough — it holds no gate of its own.

    The budget decision belongs to OddsClient.get_odds(), where no caller can
    route around it.
    """
    spy = Mock(return_value=["games"])
    monkeypatch.setattr(run_daily.odds_client, "get_odds", spy)

    result = run_daily._fetch_odds("baseball_mlb")

    assert result == ["games"]
    spy.assert_called_once_with("baseball_mlb")


# ── main() integration tests ────────────────────────────────────────────────

def test_low_credits_no_longer_skip_odds_fetch(monkeypatch):
    """The regression pin for the floor's removal.

    10 credits is far below the old threshold of 50. main() must still reach
    the client and let the per-sport pacing budget decide, rather than
    unilaterally halting picks while close-capture keeps spending.
    """
    get_odds_spy, _ = _wire_common(monkeypatch, credits=10)

    run_daily.main()

    assert get_odds_spy.call_count > 0


def test_low_credits_add_no_guard_note_to_the_report(monkeypatch):
    """The floor used to write "odds fetch skipped: credits low (N)" into the
    digest. With no floor there is nothing to narrate."""
    _, captured = _wire_common(monkeypatch, credits=10)

    run_daily.main()

    report = captured["report"]
    for sport_report in report.sports.values():
        assert not any("credits low" in n for n in sport_report.notes)


def test_disabled_sports_are_absent_from_the_report_entirely(monkeypatch):
    """config.ENABLED_SPORTS is the single suppression knob: a disabled sport
    is never fetched, never scored, and gets no digest entry at all — not even
    a "skipped" line. Only mlb is enabled today."""
    _, captured = _wire_common(monkeypatch, credits=10)

    run_daily.main()

    report = captured["report"]
    for sport in ("nba", "nfl", "soccer"):
        assert sport not in report.sports, (
            f"{sport} is disabled and must not appear in the digest"
        )


def test_healthy_credits_fetch_odds(monkeypatch):
    get_odds_spy, _ = _wire_common(monkeypatch, credits=200)

    run_daily.main()

    assert get_odds_spy.call_count > 0


def test_unknown_credits_fail_open_and_still_fetch(monkeypatch):
    # credits is None (the Odds API errored answering the credits probe
    # itself) -> main() must not treat "unknown" as "broke". Matches the
    # pipeline's existing "never guess, only act on positive evidence"
    # posture (e.g. alpha abstention on missing data, not on merely-unknown
    # data), and matches OddsClient._budget_allowance's own fail-open.
    get_odds_spy, _ = _wire_common(monkeypatch, credits=None)

    run_daily.main()

    assert get_odds_spy.call_count > 0
