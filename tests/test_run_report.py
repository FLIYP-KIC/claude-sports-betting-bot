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
        "MLB: 12 games, 11 odds, 3 candidates, 1 dropped $0-stake, "
        "0 dropped band, 2 picks (best rejected EV +1.9%)"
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

    assert "NBA: 8 games, 8 odds, 2 candidates, 2 dropped $0-stake, 0 dropped band, 0 picks" in text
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
    sr.note("OPTIC_ODDS_API_KEY not set")

    text = report.to_text()
    lines = text.splitlines()
    bullet_lines = [l for l in lines if "OPTIC_ODDS_API_KEY not set" in l]

    assert len(bullet_lines) == 1
    bullet = bullet_lines[0]
    assert bullet != bullet.lstrip()  # indented relative to the sport line
    assert bullet.strip() == "- OPTIC_ODDS_API_KEY not set"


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
