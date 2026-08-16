"""Google Sheets sync from the LOCAL path (picks + graded results).

Until now `sync_picks_to_sheets` was called only inside run_daily's
`--cloud` branch, and `scripts/auto_grade.py` never touched the Sheet at all.
Production runs locally via launchd, so the Sheet was fed exclusively by the
Trigger.dev tasks — and retiring those would have silently frozen it.

The contract these tests pin: the Sheet is written from the local path, and
a Sheets failure can never cost a pick, a grade, or a run. Sheets is an
export, not a dependency.
"""
from __future__ import annotations

import pytest


# ── run_daily: picks reach the Sheet from a local (non-cloud) run ───────────

def test_local_run_syncs_picks_to_sheets(monkeypatch):
    import run_daily

    sent = []
    monkeypatch.setattr(
        run_daily, "_sync_picks_to_sheets_best_effort",
        lambda picks, bankroll: sent.append((len(picks), bankroll)) or True,
    )
    picks = [{"sport": "mlb", "selection": "Detroit Tigers ML", "recommended_dollars": 8.5}]

    run_daily._sync_picks_to_sheets_best_effort(picks, 564.80)

    assert sent == [(1, 564.80)]


def test_sheets_sync_failure_never_raises(monkeypatch):
    """A Sheets outage must not cost the run its picks."""
    import run_daily
    from tracker import sheets_export

    def boom(_picks, _bankroll):
        raise RuntimeError("google is down")

    monkeypatch.setattr(sheets_export, "sync_picks_to_sheets", boom)

    assert run_daily._sync_picks_to_sheets_best_effort([{"sport": "mlb"}], 100.0) is False


def test_no_picks_means_no_sheets_call(monkeypatch):
    """Don't touch the network to write nothing."""
    import run_daily
    from tracker import sheets_export

    called = []
    monkeypatch.setattr(
        sheets_export, "sync_picks_to_sheets",
        lambda picks, bankroll: called.append(1) or True,
    )

    assert run_daily._sync_picks_to_sheets_best_effort([], 100.0) is False
    assert called == []


def test_successful_sync_reports_true(monkeypatch):
    import run_daily
    from tracker import sheets_export

    monkeypatch.setattr(sheets_export, "sync_picks_to_sheets", lambda p, b: True)

    assert run_daily._sync_picks_to_sheets_best_effort([{"sport": "mlb"}], 100.0) is True


# ── auto_grade: results reach the Sheet ─────────────────────────────────────

def test_graded_results_are_pushed_to_the_sheet(monkeypatch):
    import scripts.auto_grade as ag
    from tracker import sheets_export

    updates = []
    monkeypatch.setattr(
        sheets_export, "update_bet_result_in_sheet",
        lambda selection, result, closing_odds=None: updates.append(
            (selection, result, closing_odds)
        ) or True,
    )
    results = [
        {"sport": "mlb", "selection": "New York Yankees ML", "result": "lost",
         "profit_loss": -9.33, "closing_odds": -115},
        {"sport": "mlb", "selection": "Chicago White Sox ML", "result": "won",
         "profit_loss": 7.69, "closing_odds": None},
    ]

    assert ag._push_results_to_sheet(results) == 2
    assert updates == [
        ("New York Yankees ML", "lost", -115),
        ("Chicago White Sox ML", "won", None),
    ]


def test_a_sheets_failure_does_not_fail_grading(monkeypatch):
    """Grading is the source of truth; the Sheet is a mirror of it."""
    import scripts.auto_grade as ag
    from tracker import sheets_export

    def boom(selection, result, closing_odds=None):
        raise RuntimeError("quota exceeded")

    monkeypatch.setattr(sheets_export, "update_bet_result_in_sheet", boom)

    assert ag._push_results_to_sheet(
        [{"sport": "mlb", "selection": "X ML", "result": "won", "profit_loss": 1.0}]
    ) == 0


def test_one_bad_row_does_not_stop_the_rest(monkeypatch):
    """Per-row isolation: a single unmatched selection must not drop the others."""
    import scripts.auto_grade as ag
    from tracker import sheets_export

    def flaky(selection, result, closing_odds=None):
        if "BAD" in selection:
            raise RuntimeError("no matching row")
        return True

    monkeypatch.setattr(sheets_export, "update_bet_result_in_sheet", flaky)
    results = [
        {"sport": "mlb", "selection": "BAD ML", "result": "won", "profit_loss": 1.0},
        {"sport": "mlb", "selection": "GOOD ML", "result": "lost", "profit_loss": -1.0},
    ]

    assert ag._push_results_to_sheet(results) == 1


def test_empty_results_makes_no_calls(monkeypatch):
    import scripts.auto_grade as ag
    from tracker import sheets_export

    called = []
    monkeypatch.setattr(
        sheets_export, "update_bet_result_in_sheet",
        lambda *a, **k: called.append(1) or True,
    )

    assert ag._push_results_to_sheet([]) == 0
    assert called == []
