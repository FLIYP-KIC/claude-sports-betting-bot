"""Tests for pipeline/run_report.py (RunReport / SportReport) and the
notifications.sender.format_pipeline_digest formatter built on top of it.

RunReport is Phase 0 instrumentation: every `run_daily.py` execution builds
one and threads it through the pipeline so a run that produces zero picks
still explains why (per-sport funnel counts + best rejected EV + notes).
"""
from __future__ import annotations

from datetime import date

import pytest

from pipeline.run_report import RunReport, SportReport


# ── SportReport ──────────────────────────────────────────────────────────────

def test_sport_report_defaults():
    sr = SportReport(sport="mlb")
    assert sr.sport == "mlb"
    assert sr.games_found == 0
    assert sr.odds_matched == 0
    assert sr.candidates == 0
    assert sr.dropped_zero_stake == 0
    assert sr.dropped_odds_band == 0
    assert sr.vetoed == 0
    assert sr.final_picks == 0
    assert sr.best_rejected_ev is None
    assert sr.notes == []


def test_sport_report_note_appends_message():
    sr = SportReport(sport="mlb")
    sr.note("off-season")
    sr.note("no odds match")
    assert sr.notes == ["off-season", "no odds match"]


def test_sport_report_notes_default_factory_is_independent_per_instance():
    # Regression guard: dataclass mutable defaults must not be shared.
    a = SportReport(sport="mlb")
    b = SportReport(sport="nba")
    a.note("only a")
    assert b.notes == []


# ── RunReport.sport() get-or-create ─────────────────────────────────────────

def test_run_report_sport_creates_new_entry():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    sr = report.sport("mlb")
    assert isinstance(sr, SportReport)
    assert sr.sport == "mlb"
    assert "mlb" in report.sports


def test_run_report_sport_get_or_create_returns_same_instance():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    first = report.sport("mlb")
    first.games_found = 12
    second = report.sport("mlb")
    assert second is first
    assert second.games_found == 12


def test_run_report_sport_is_case_insensitive():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    a = report.sport("MLB")
    b = report.sport("mlb")
    assert a is b
    assert list(report.sports.keys()) == ["mlb"]


def test_run_report_sport_creates_distinct_entries_per_sport():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    mlb = report.sport("mlb")
    nba = report.sport("nba")
    assert mlb is not nba
    assert set(report.sports.keys()) == {"mlb", "nba"}


# ── RunReport defaults ───────────────────────────────────────────────────────

def test_run_report_defaults():
    report = RunReport(run_date=date(2026, 7, 12), mode="live")
    assert report.sports == {}
    assert report.bankroll == 0.0
    assert report.credits_remaining is None
    assert report.final_picks_total == 0


# ── to_text() — header ───────────────────────────────────────────────────────

def test_to_text_includes_date_mode_and_bankroll():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run", bankroll=512.34)
    text = report.to_text()
    assert "2026-07-12" in text
    assert "dry-run" in text
    assert "512.34" in text


def test_to_text_includes_credits_when_present():
    report = RunReport(run_date=date(2026, 7, 12), mode="live", credits_remaining=423)
    text = report.to_text()
    assert "423" in text


def test_to_text_handles_missing_credits_gracefully():
    report = RunReport(run_date=date(2026, 7, 12), mode="live")
    text = report.to_text()
    assert "unknown" in text.lower()


# ── to_text() — per-sport line ──────────────────────────────────────────────

def test_to_text_renders_full_sport_line_with_counts_and_best_rejected_ev():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    sr = report.sport("mlb")
    sr.games_found = 12
    sr.odds_matched = 11
    sr.candidates = 3
    sr.dropped_zero_stake = 1
    sr.dropped_odds_band = 0
    sr.final_picks = 2
    sr.best_rejected_ev = 0.019

    text = report.to_text()

    assert (
        "MLB: 12 games, 11 odds, 3 candidates, 0 dropped EV-floor, "
        "1 dropped $0-stake, 0 dropped band, 2 picks (best rejected EV +1.9%)"
    ) in text


def test_to_text_zero_picks_still_conveys_why():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    sr = report.sport("nba")
    sr.games_found = 8
    sr.odds_matched = 8
    sr.candidates = 2
    sr.dropped_zero_stake = 2
    sr.dropped_odds_band = 0
    sr.final_picks = 0
    sr.best_rejected_ev = -0.012

    text = report.to_text()

    assert (
        "NBA: 8 games, 8 odds, 2 candidates, 0 dropped EV-floor, "
        "2 dropped $0-stake, 0 dropped band, 0 picks"
    ) in text
    assert "-1.2%" in text


def test_to_text_omits_best_rejected_ev_parenthetical_when_none():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    sr = report.sport("mlb")
    sr.games_found = 5
    text = report.to_text()
    assert "best rejected" not in text.lower()


def test_to_text_uses_singular_pick_for_exactly_one():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    sr = report.sport("mlb")
    sr.final_picks = 1
    text = report.to_text()
    assert "1 pick" in text
    assert "1 picks" not in text


def test_to_text_renders_notes_as_indented_bullets():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    sr = report.sport("ufc")
    sr.note("skipped: off-season")

    text = report.to_text()
    lines = text.splitlines()
    bullet_lines = [l for l in lines if "skipped: off-season" in l]

    assert len(bullet_lines) == 1
    bullet = bullet_lines[0]
    assert bullet != bullet.lstrip()  # indented relative to the sport line
    assert bullet.strip() == "- skipped: off-season"


def test_to_text_renders_multiple_sports():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    report.sport("mlb").games_found = 12
    report.sport("nba").games_found = 5
    text = report.to_text()
    assert "MLB:" in text
    assert "NBA:" in text


# ── to_text() — footer ───────────────────────────────────────────────────────

def test_to_text_includes_footer_total_picks():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run", final_picks_total=4)
    text = report.to_text()
    assert "Total picks: 4" in text


# ── to_text() — purity / no crash on empty report ───────────────────────────

def test_to_text_is_pure_and_returns_string_for_empty_report():
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    text = report.to_text()
    assert isinstance(text, str)
    assert "2026-07-12" in text


# ── notifications.sender.format_pipeline_digest ─────────────────────────────

def test_format_pipeline_digest_prefixes_title_with_date():
    from notifications.sender import format_pipeline_digest

    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run", bankroll=500.0)
    text = format_pipeline_digest(report)

    assert "Pipeline Digest" in text
    assert "2026-07-12" in text


def test_format_pipeline_digest_includes_underlying_report_body():
    from notifications.sender import format_pipeline_digest

    report = RunReport(run_date=date(2026, 7, 12), mode="live", bankroll=777.0, credits_remaining=42)
    sr = report.sport("mlb")
    sr.games_found = 9
    sr.final_picks = 1

    text = format_pipeline_digest(report)

    assert "live" in text
    assert "777.00" in text
    assert "42" in text
    assert "MLB:" in text


def test_format_pipeline_digest_matches_to_text_body():
    from notifications.sender import format_pipeline_digest

    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    report.sport("nba").note("test note")

    digest = format_pipeline_digest(report)
    body = report.to_text()

    assert body in digest


# ── run_daily digest-emission wiring (T0.2) — tests the helper, not main() ──

def _wired_report() -> RunReport:
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run", bankroll=500.0)
    report.sport("mlb").games_found = 3
    return report


def test_emit_digest_dry_run_prints_to_stdout(monkeypatch, capsys):
    import run_daily

    monkeypatch.setattr(run_daily, "DRY_RUN", True)

    run_daily._emit_digest(_wired_report())

    out = capsys.readouterr().out
    assert "Pipeline Digest" in out
    assert "2026-07-12" in out


def test_emit_digest_live_sends_via_telegram(monkeypatch):
    import run_daily
    import notifications.sender as sender

    sent: list[str] = []
    monkeypatch.setattr(run_daily, "DRY_RUN", False)
    monkeypatch.setattr(run_daily, "TELEGRAM_BOT_TOKEN", "fake-token")
    monkeypatch.setattr(sender, "send_message", lambda text: sent.append(text))

    run_daily._emit_digest(_wired_report())

    assert len(sent) == 1
    assert "Pipeline Digest" in sent[0]
    assert "MLB:" in sent[0]


def test_emit_digest_live_send_failure_falls_back_to_print(monkeypatch, capsys):
    import run_daily
    import notifications.sender as sender

    def boom(text: str) -> None:
        raise RuntimeError("telegram down")

    monkeypatch.setattr(run_daily, "DRY_RUN", False)
    monkeypatch.setattr(run_daily, "TELEGRAM_BOT_TOKEN", "fake-token")
    monkeypatch.setattr(sender, "send_message", boom)

    run_daily._emit_digest(_wired_report())  # must not raise

    out = capsys.readouterr().out
    assert "Pipeline Digest" in out  # digest still emitted via stdout fallback


def test_emit_digest_live_without_token_prints_instead_of_sending(monkeypatch, capsys):
    import run_daily
    import notifications.sender as sender

    sent: list[str] = []
    monkeypatch.setattr(run_daily, "DRY_RUN", False)
    monkeypatch.setattr(run_daily, "TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setattr(sender, "send_message", lambda text: sent.append(text))

    run_daily._emit_digest(_wired_report())

    out = capsys.readouterr().out
    assert sent == []                     # nothing attempted over Telegram
    assert "Pipeline Digest" in out       # ALWAYS-emit rule: digest hits stdout


# ── run_daily payload-count recording (T0.2) — tests the helper, not main() ─

def test_record_payload_counts_home_ml_style_payload():
    import run_daily

    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    payload = {
        "games": [
            {"event": "A vs B", "home_ml": -120},
            {"event": "C vs D", "home_ml": None},   # game found, no odds match
            {"event": "E vs F", "home_ml": 105},
        ]
    }

    run_daily._record_payload_counts(report, "mlb", payload)

    assert report.sport("mlb").games_found == 3
    assert report.sport("mlb").odds_matched == 2


def test_record_payload_counts_separate_odds_list_payload():
    import run_daily

    # nfl/soccer-fallback shape: schedule dicts without home_ml + top-level odds list
    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")
    payload = {
        "games": [{"name": "X at Y"}, {"name": "Z at W"}],
        "odds": [{"home_team": "Y", "away_team": "X"}],
    }

    run_daily._record_payload_counts(report, "nfl", payload)

    sr = report.sport("nfl")
    assert sr.games_found == 2
    assert sr.odds_matched == 1
    assert any("odds" in n for n in sr.notes)


def test_record_payload_counts_empty_payload_notes_no_games():
    import run_daily

    report = RunReport(run_date=date(2026, 7, 12), mode="dry-run")

    run_daily._record_payload_counts(report, "ufc", {})

    sr = report.sport("ufc")
    assert sr.games_found == 0
    assert sr.odds_matched == 0
    assert any("no games" in n for n in sr.notes)


# ── no_picks_reason (drought fix) ────────────────────────────────────────────
#
# A run that ends with zero picks used to print
#     "[INFO] No sport data available today. Exiting."
# on a day with 10 games, 6 priced anchors and a +4.36% EV candidate that the
# stake floor had just killed. That single line sent a real investigation into
# the fetchers for an hour. The message must be derived from the funnel the
# run actually observed, never asserted.

def _mlb(**kw) -> RunReport:
    r = RunReport(run_date=date(2026, 8, 24), mode="live")
    sr = r.sport("mlb")
    for k, v in kw.items():
        setattr(sr, k, v)
    return r


def test_no_picks_reason_says_no_data_only_when_there_is_no_data():
    assert "no sport data" in RunReport(
        run_date=date(2026, 8, 24), mode="live"
    ).no_picks_reason().lower()


def test_no_picks_reason_distinguishes_an_empty_schedule_from_missing_data():
    reason = _mlb(games_found=0).no_picks_reason().lower()
    assert "no games" in reason
    assert "no sport data" not in reason


def test_no_picks_reason_names_the_stake_floor_when_the_stake_floor_did_it():
    # The measured 2026-08-24 shape: games present, anchors priced, a
    # candidate that cleared EV and died at the 1% floor.
    reason = _mlb(
        games_found=10, odds_matched=6,
        dropped_zero_stake=1, best_rejected_ev=0.0436,
    ).no_picks_reason()

    assert "10 games" in reason
    assert "6 priced" in reason
    assert "1 dropped at stake floor" in reason
    assert "+4.4%" in reason
    # The line that cost an hour must not be reachable in this state.
    assert "no sport data" not in reason.lower()
    assert "no games" not in reason.lower()


def test_no_picks_reason_reports_the_ev_gate_separately_from_the_floor():
    reason = _mlb(
        games_found=11, odds_matched=7,
        dropped_ev_floor=8, best_rejected_ev=-0.0026,
    ).no_picks_reason()
    assert "8 below EV gate" in reason
    assert "stake floor" not in reason  # nothing died there; do not imply it
    assert "-0.3%" in reason


def test_no_picks_reason_covers_every_sport_that_ran():
    r = _mlb(games_found=10, odds_matched=6, dropped_zero_stake=1)
    nba = r.sport("nba")
    nba.games_found = 3
    reason = r.no_picks_reason()
    assert "MLB" in reason and "NBA" in reason
