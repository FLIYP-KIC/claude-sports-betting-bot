"""scripts/model_report.py — the reader for the per-game evaluation capture.

The capture (model_evaluations) was write-only until this existed. This is the
half of the loop that turns it into an answer.

Every figure here is derived by hand in the test, never observed from a run,
and every statistic is reported WITH its sample size and interval — a number
without the conditions that produced it is not a measurement, and this repo
has been burned by that three times.
"""
from __future__ import annotations

import pytest

from datetime import date

from scripts.model_report import (
    brier_vs_market,
    calibration_buckets,
    closing_line_agreement,
    render_report,
    summarize_coverage,
    wilson_interval,
)


def _section(text: str, heading: str) -> str:
    """The body of one `## heading` section — assertions about a guard must
    read only the text that guard produces."""
    parts = text.split(f"## {heading}")
    assert len(parts) == 2, f"section {heading!r} not found exactly once"
    return parts[1].split("\n## ")[0]


def _row(**kw) -> dict:
    base = dict(
        sport="mlb", event="H vs A", game_date="2026-09-08",
        home_team="H", away_team="A", commence_time="2026-09-08T23:00:00Z",
        anchor_home=0.50, alpha_raw_home=0.60, alpha_cal_home=0.55,
        p_final_home=0.52, blend_weight=0.25,
        calibration_method="platt", calibration_a=0.51, calibration_b=0.03,
        became_pick=0, home_win=None, graded_at=None,
        captured_at="2026-09-08T14:00:00Z",
        closing_anchor_home=None, closing_captured_at=None,
    )
    base.update(kw)
    return base


# ── Wilson interval ─────────────────────────────────────────────────────────

def test_wilson_interval_matches_hand_computation():
    # p=0.6, n=100, z=1.96:
    #   denom  = 1 + 3.8416/100                       = 1.038416
    #   centre = (0.6 + 3.8416/200)/denom             = 0.596301
    #   half   = 1.96/denom * sqrt(.24/100 + 3.8416/40000) = 0.094298
    lo, hi = wilson_interval(60, 100)
    assert lo == pytest.approx(0.502003, abs=1e-5)
    assert hi == pytest.approx(0.690599, abs=1e-5)


def test_wilson_interval_of_an_empty_sample_is_the_whole_line():
    assert wilson_interval(0, 0) == (0.0, 1.0)


def test_wilson_interval_never_leaves_the_unit_interval():
    for k, n in ((0, 5), (5, 5), (1, 1), (0, 1)):
        lo, hi = wilson_interval(k, n)
        assert 0.0 <= lo <= hi <= 1.0


# ── Coverage ────────────────────────────────────────────────────────────────

def test_coverage_counts_the_funnel():
    rows = [
        _row(alpha_raw_home=None),                       # abstained
        _row(closing_anchor_home=0.55),                  # closed
        _row(closing_anchor_home=0.55, home_win=1),      # closed + graded
    ]
    c = summarize_coverage(rows)
    assert c["n"] == 3
    assert c["abstained"] == 1
    assert c["priced"] == 2
    assert c["closed"] == 2
    assert c["graded"] == 1


def test_coverage_of_nothing_does_not_divide_by_zero():
    c = summarize_coverage([])
    assert c["n"] == 0 and c["priced_pct"] is None


# ── Closing-line agreement: the sample-efficient question ───────────────────

def test_agreement_counts_only_rows_with_both_an_opinion_and_a_move():
    rows = [
        # opinion +0.02, market moved +0.03  -> AGREE
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53),
        # opinion -0.02, market moved -0.04  -> AGREE
        _row(anchor_home=0.50, p_final_home=0.48, closing_anchor_home=0.46),
        # opinion +0.02, market moved -0.01  -> DISAGREE
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.49),
        # no opinion (alpha abstained -> p_final == anchor) -> EXCLUDED
        _row(anchor_home=0.50, p_final_home=0.50, closing_anchor_home=0.55),
        # market did not move -> EXCLUDED
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.50),
        # never closed -> EXCLUDED
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=None),
    ]
    a = closing_line_agreement(rows)
    assert a["n"] == 3
    assert a["agreed"] == 2
    assert a["hit_rate"] == pytest.approx(2 / 3)


def test_agreement_reports_the_size_of_the_move_not_just_its_sign():
    """A coin-flip sign with a large favourable move still means something."""
    rows = [
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.54),
        _row(anchor_home=0.50, p_final_home=0.48, closing_anchor_home=0.46),
    ]
    a = closing_line_agreement(rows)
    # Signed move IN OUR DIRECTION: +0.04 and +0.04 -> mean +0.04
    assert a["mean_move_toward_us"] == pytest.approx(0.04)


def test_agreement_verdict_is_withheld_while_the_interval_spans_the_null():
    rows = [
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53),
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.49),
    ]
    a = closing_line_agreement(rows)
    assert a["verdict"] == "INSUFFICIENT"
    assert a["ci"][0] < 0.5 < a["ci"][1]


def test_agreement_calls_a_signal_only_when_the_interval_clears_the_null():
    # 90 of 100 agreeing: Wilson low bound is far above 0.5.
    rows = ([_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53)] * 90
            + [_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.47)] * 10)
    a = closing_line_agreement(rows)
    assert a["verdict"] == "SIGNAL"
    assert a["ci"][0] > 0.5


def test_agreement_of_an_empty_sample_is_insufficient_not_a_crash():
    a = closing_line_agreement([])
    assert a["n"] == 0 and a["verdict"] == "INSUFFICIENT"
    assert a["hit_rate"] is None


# ── Calibration ─────────────────────────────────────────────────────────────

def test_calibration_buckets_compare_stated_probability_to_realised_rate():
    rows = ([_row(p_final_home=0.55, home_win=1)] * 6
            + [_row(p_final_home=0.55, home_win=0)] * 4)
    buckets = [b for b in calibration_buckets(rows, n_buckets=10) if b["n"]]
    assert len(buckets) == 1
    assert buckets[0]["mean_predicted"] == pytest.approx(0.55)
    assert buckets[0]["realised"] == pytest.approx(0.6)
    assert buckets[0]["n"] == 10


def test_calibration_ignores_ungraded_rows():
    rows = [_row(p_final_home=0.55, home_win=1), _row(p_final_home=0.55)]
    assert sum(b["n"] for b in calibration_buckets(rows, n_buckets=10)) == 1


# ── Skill against the closing line ──────────────────────────────────────────

def test_brier_compares_our_price_to_the_closing_price_on_the_same_games():
    # Our 0.60 vs close 0.50, home won:
    #   ours  = (1-0.60)^2 = 0.16
    #   close = (1-0.50)^2 = 0.25   -> we beat the close on this game
    rows = [_row(p_final_home=0.60, closing_anchor_home=0.50, home_win=1)]
    b = brier_vs_market(rows)
    assert b["n"] == 1
    assert b["model_brier"] == pytest.approx(0.16)
    assert b["market_brier"] == pytest.approx(0.25)
    assert b["edge"] == pytest.approx(0.09)   # positive = model better


def test_brier_needs_both_a_close_and_an_outcome():
    rows = [
        _row(p_final_home=0.6, closing_anchor_home=None, home_win=1),
        _row(p_final_home=0.6, closing_anchor_home=0.5, home_win=None),
    ]
    assert brier_vs_market(rows)["n"] == 0


def test_brier_verdict_is_withheld_on_a_sample_this_small():
    """One game cannot say the model beats the market, however good it looks."""
    rows = [_row(p_final_home=0.60, closing_anchor_home=0.50, home_win=1)]
    assert brier_vs_market(rows)["verdict"] == "INSUFFICIENT"


# ── Rendering: the report must not read confidently off a thin sample ───────

def test_report_on_a_thin_sample_says_so_rather_than_quoting_a_rate():
    rows = [
        _row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53, home_win=1),
        _row(anchor_home=0.50, p_final_home=0.48, closing_anchor_home=0.47, home_win=0),
    ]
    text = render_report(rows, as_of=date(2026, 9, 8))
    section = _section(text, "Closing-line agreement")

    assert "INSUFFICIENT" in section
    # 2 of 2 agreeing is 100%. That must never appear as a RATE in the
    # inferential section — the raw counts are fine, a percentage is not.
    # (A 100.0% in Coverage is legitimate: "2 of 2 games priced" is
    # descriptive, not a claim about the model, so this assertion is scoped
    # to the section whose guard is under test.)
    assert "%" not in section.split("Verdict")[0].replace("50%", "")
    assert "2 of 2" in section
    assert "n=2" in section


def test_report_states_the_sample_size_beside_every_statistic():
    rows = [_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53)] * 40
    text = render_report(rows, as_of=date(2026, 9, 8))
    assert "n=40" in text
    assert "95% CI" in text


def test_report_on_no_data_at_all_is_still_a_valid_document():
    text = render_report([], as_of=date(2026, 9, 8))
    assert "No captured evaluations" in text
    assert "INSUFFICIENT" not in text  # nothing to be insufficient ABOUT


def test_report_names_the_config_the_rows_were_captured_under():
    """A figure without the conditions that produced it is not a measurement."""
    rows = [_row(blend_weight=0.25, calibration_method="platt", calibration_a=0.51)]
    text = render_report(rows, as_of=date(2026, 9, 8))
    assert "0.25" in text and "platt" in text


def test_report_flags_when_rows_span_more_than_one_configuration():
    """Pooling rows priced under different w would average two models."""
    rows = [_row(blend_weight=0.25), _row(blend_weight=0.40)]
    text = render_report(rows, as_of=date(2026, 9, 8))
    assert "MIXED" in text


# ── Each withholding guard must be able to fail ON ITS OWN ──────────────────
#
# A mutation sweep found the original pair of verdict tests decorative: both
# used samples where the sample floor AND the interval withheld at the same
# time, so deleting either one left the suite green. These separate them.

def test_a_small_sample_is_withheld_even_when_its_interval_clears_the_null():
    """20 of 20 agreeing has a CI of [0.839, 1.0] — it excludes 50% outright.
    Only the n>=30 floor stands between that and a spurious SIGNAL."""
    rows = [_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53)] * 20
    a = closing_line_agreement(rows)
    assert a["n"] == 20 and a["ci"][0] > 0.5
    assert a["verdict"] == "INSUFFICIENT"


def test_a_large_sample_is_withheld_when_its_interval_spans_the_null():
    """16 of 30 clears the sample floor but its CI is [0.361, 0.698].
    Only the interval check stands between that and a spurious SIGNAL."""
    rows = ([_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53)] * 16
            + [_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.47)] * 14)
    a = closing_line_agreement(rows)
    assert a["n"] == 30 and a["ci"][0] < 0.5 < a["ci"][1]
    assert a["verdict"] == "INSUFFICIENT"


def test_a_move_against_us_is_reported_as_a_signal_against_us():
    """The report must be able to say the market moves AWAY from our number."""
    rows = ([_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.47)] * 45
            + [_row(anchor_home=0.50, p_final_home=0.52, closing_anchor_home=0.53)] * 5)
    a = closing_line_agreement(rows)
    assert a["verdict"] == "SIGNAL (against us)"
    assert a["mean_move_toward_us"] < 0


def test_wilson_bounds_stay_inside_the_unit_interval_across_the_range():
    """Property check, not a clamp check — Wilson is self-limiting."""
    for n in (1, 2, 5, 20, 100):
        for k in range(n + 1):
            lo, hi = wilson_interval(k, n)
            assert 0.0 <= lo <= hi <= 1.0, f"escaped at {k}/{n}: {lo},{hi}"
