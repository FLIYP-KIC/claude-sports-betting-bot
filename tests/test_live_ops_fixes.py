"""Fixes from the first unattended launchd run (2026-07-17 09:00) — all four
failure modes that run surfaced, locked as regressions:

1. Telegram send died on the PTB-20.7/httpx-0.28 `proxies=` conflict → sender
   now POSTs the Bot API directly via requests.
2. Non-MLB picks crashed the snapshot write with an empty commence_time →
   ctx-less picks are skipped, not warned per-pick.
3. Both daily jobs run live → save_picks is now idempotent per
   (sport, event, selection, game_date).
4. Digest fallback: send_message signals failure by returning False (never
   raises) — _emit_digest must print the digest on a False return.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import run_daily
import notifications.sender as sender_module
from notifications.sender import send_message
from tracker import database
from tracker.models import OddsSnapshot


# ── 1. Direct Bot API sender ─────────────────────────────────────────────────

def _fake_response(status_code=200, ok=True, text="ok"):
    return SimpleNamespace(
        status_code=status_code,
        text=text,
        json=lambda: {"ok": ok},
    )


def _wire_sender(monkeypatch, responses: list, calls: list):
    monkeypatch.setattr(sender_module, "TELEGRAM_BOT_TOKEN", "test-token")
    monkeypatch.setattr(sender_module, "TELEGRAM_CHAT_ID", "12345")

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "payload": json, "timeout": timeout})
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(sender_module.requests, "post", fake_post)


def test_send_success_returns_true_and_uses_bot_api(monkeypatch):
    calls: list = []
    _wire_sender(monkeypatch, [_fake_response()], calls)

    assert send_message("hello *world*") is True
    assert len(calls) == 1
    assert "api.telegram.org/bottest-token/sendMessage" in calls[0]["url"]
    assert calls[0]["payload"]["chat_id"] == "12345"
    assert calls[0]["payload"]["parse_mode"] == "Markdown"


def test_markdown_rejection_retries_as_plain_text(monkeypatch):
    calls: list = []
    _wire_sender(
        monkeypatch,
        [_fake_response(status_code=400, ok=False, text="can't parse entities"),
         _fake_response()],
        calls,
    )

    assert send_message("bad_markdown_") is True
    assert len(calls) == 2
    assert "parse_mode" not in calls[1]["payload"]


def test_network_exception_returns_false_never_raises(monkeypatch):
    calls: list = []
    _wire_sender(monkeypatch, [ConnectionError("net down")], calls)

    assert send_message("hello") is False


def test_non_400_error_returns_false_without_retry(monkeypatch):
    calls: list = []
    _wire_sender(monkeypatch, [_fake_response(status_code=500, ok=False)], calls)

    assert send_message("hello") is False
    assert len(calls) == 1


def test_missing_token_returns_false_without_network(monkeypatch):
    monkeypatch.setattr(sender_module, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(
        sender_module.requests, "post",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network allowed")),
    )
    assert send_message("hello") is False


def test_over_4096_chars_truncated_not_rejected(monkeypatch):
    calls: list = []
    _wire_sender(monkeypatch, [_fake_response()], calls)

    assert send_message("x" * 6000) is True
    sent = calls[0]["payload"]["text"]
    assert len(sent) <= 4096
    assert sent.endswith("…[truncated]")


# ── 2. Snapshot write skips ctx-less (legacy-path) picks ─────────────────────

def test_snapshot_write_skips_picks_without_ctx(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    run_daily._SNAPSHOT_CTX.clear()
    run_daily._SNAPSHOT_CTX["MLB Game"] = {
        "home_team": "Home",
        "anchor_home": 0.5,
        "commence_time": datetime.now(timezone.utc) + timedelta(hours=2),
    }
    picks = [
        {"sport": "soccer", "event": "LAFC at LA Galaxy", "bet_type": "moneyline",
         "selection": "LA Galaxy", "american_odds": 190, "sportsbook": "unknown"},
        {"sport": "mlb", "event": "MLB Game", "bet_type": "moneyline",
         "selection": "Home ML", "american_odds": -110, "sportsbook": "fanduel"},
    ]

    written = run_daily._write_pick_snapshots(picks)  # must not raise

    assert written == 1  # only the MLB pick with ctx
    assert database.latest_snapshot("MLB Game", "Home ML", "pick") is not None
    assert database.latest_snapshot("LAFC at LA Galaxy", "LA Galaxy", "pick") is None


# ── 3. save_picks idempotency ────────────────────────────────────────────────

def _pick_dict(event="A vs B", selection="A ML", sport="mlb"):
    return {
        "sport": sport, "event": event, "bet_type": "moneyline",
        "selection": selection, "american_odds": -110, "model_win_prob": 0.55,
        "ev": 0.04, "recommended_unit_pct": 0.02, "recommended_dollars": 10.0,
        "sportsbook": "fanduel", "reasoning": "facts",
    }


def test_save_picks_second_run_skips_existing(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    monkeypatch.setattr(run_daily, "insert_pick", database.insert_pick)
    monkeypatch.setattr(run_daily, "insert_bet", database.insert_bet)
    database.init_db()
    picks = [_pick_dict(), _pick_dict(event="C vs D", selection="D ML")]

    assert run_daily.save_picks(picks, 500.0) == (2, 0)   # morning job
    assert run_daily.save_picks(picks, 500.0) == (0, 2)   # noon job re-run

    count = database.get_connection().execute("SELECT COUNT(*) FROM picks").fetchone()[0]
    assert count == 2  # no duplicates


def test_save_picks_intra_run_duplicate_also_skipped(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    monkeypatch.setattr(run_daily, "insert_pick", database.insert_pick)
    monkeypatch.setattr(run_daily, "insert_bet", database.insert_bet)
    database.init_db()

    assert run_daily.save_picks([_pick_dict(), _pick_dict()], 500.0) == (1, 1)


# ── 4. digest falls back to stdout when send returns False ───────────────────

def test_emit_digest_prints_when_send_returns_false(monkeypatch, capsys):
    from pipeline.run_report import RunReport

    monkeypatch.setattr(run_daily, "DRY_RUN", False)
    monkeypatch.setattr(run_daily, "TELEGRAM_BOT_TOKEN", "token-present")
    monkeypatch.setattr(sender_module, "send_message", lambda text: False)

    report = RunReport(run_date=date.today(), mode="live")
    run_daily._emit_digest(report)

    out = capsys.readouterr().out
    assert "Pipeline Digest" in out  # digest survived to the launchd log
