"""scripts/weekly_summary.py — the weekly CLV/ROI Telegram digest job.

format_weekly_summary() itself is covered in test_odds_snapshots.py; this file
covers the *job* around it: that it pulls the right data, sends exactly once,
falls back to stdout when Telegram is unreachable, and never raises (a summary
job that crashes would take down the launchd slot silently, which is the
failure mode this project has already been bitten by once).
"""
from __future__ import annotations

import scripts.weekly_summary as ws


PERF = {"total_bets": 6, "wins": 5, "losses": 1, "roi_pct": 12.5}
BETS = [
    {"clv_points": 0.161, "selection": "Brewers ML"},
    {"clv_points": -0.031, "selection": "Brewers ML"},
    {"clv_points": None, "selection": "ungraded"},
]


def _wire(monkeypatch, *, sent_ok=True, perf=None, bets=None):
    calls: dict = {"sent": []}
    monkeypatch.setattr(ws, "init_db", lambda: None)
    monkeypatch.setattr(ws, "get_performance_summary", lambda: perf if perf is not None else PERF)
    monkeypatch.setattr(ws, "get_all_bets", lambda limit=200: bets if bets is not None else BETS)

    def fake_send(text: str) -> bool:
        calls["sent"].append(text)
        return sent_ok

    monkeypatch.setattr(ws, "send_message", fake_send)
    return calls


def test_sends_summary_containing_roi_and_avg_clv(monkeypatch):
    calls = _wire(monkeypatch)

    ok = ws.send_weekly_summary()

    assert ok is True
    assert len(calls["sent"]) == 1, "must send exactly once, not per-bet"
    body = calls["sent"][0]
    assert "Weekly Summary" in body
    assert "5W-1L" in body
    assert "+12.5%" in body
    # avg of 0.161 and -0.031 = 0.065; the None row must not drag it down
    assert "+0.065" in body


def test_reports_no_clv_gracefully_when_none_captured(monkeypatch):
    calls = _wire(monkeypatch, bets=[{"clv_points": None}])

    ws.send_weekly_summary()

    assert "no closing lines captured yet" in calls["sent"][0]


def test_falls_back_to_stdout_when_telegram_fails(monkeypatch, capsys):
    calls = _wire(monkeypatch, sent_ok=False)

    ok = ws.send_weekly_summary()

    assert ok is False
    assert len(calls["sent"]) == 1
    # The digest must still reach the launchd log so a delivery outage is not
    # also a data outage (same contract as run_daily._emit_digest).
    assert "Weekly Summary" in capsys.readouterr().out


def test_never_raises_when_database_errors(monkeypatch, capsys):
    _wire(monkeypatch)

    def boom():
        raise RuntimeError("db gone")

    monkeypatch.setattr(ws, "get_performance_summary", boom)

    # Must not propagate — a crash here would silently kill the launchd slot.
    assert ws.send_weekly_summary() is False
    assert "weekly-summary" in capsys.readouterr().out
