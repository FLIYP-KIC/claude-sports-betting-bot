"""T2.4 — run_daily's deterministic MLB path (no LLM, no network)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import run_daily
from pipeline.odds import BookQuote, OddsGame
from pipeline.run_report import RunReport


# Both the game stub and the odds stub must land on the SAME ET calendar day,
# because build_mlb_candidates() runs each list through filter_games_for_date().
# These used to be wall-clock derived (game_date=today_et(), commence=now+6h),
# which silently broke after ~18:00 ET: now+6h rolled past ET midnight, the
# odds game was filtered to "tomorrow", no game matched, and the tests failed
# with an empty candidate list. Pinning both to one fixed instant makes the
# suite deterministic at any hour. 23:00 UTC = 19:00 EDT, safely mid-evening
# on FIXED_ET_DATE. Nothing downstream gates on commence_time being future.
FIXED_ET_DATE = date(2026, 8, 9)
FIXED_COMMENCE_UTC = datetime(2026, 8, 9, 23, 0, tzinfo=timezone.utc)


def _mlb_game_stub() -> SimpleNamespace:
    return SimpleNamespace(
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        home_pitcher="Ace Starter",
        away_pitcher="Weak Starter",
        venue="Comerica Park",
        game_date=FIXED_ET_DATE,
    )


def _odds_game() -> OddsGame:
    return OddsGame(
        game_id="t24-1",
        sport_key="baseball_mlb",
        commence_time=FIXED_COMMENCE_UTC,
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        h2h=[
            BookQuote(book="draftkings", home_odds=-102, away_odds=-108),
            BookQuote(book="fanduel", home_odds=100, away_odds=-110),
        ],
    )


RECORDS = {
    "Detroit Tigers": {"w_pct": 0.58, "gp": 90},
    "Kansas City Royals": {"w_pct": 0.42, "gp": 90},
}
PITCHERS = {
    "Ace Starter": {"fip": 3.10, "innings": 100.0},
    "Weak Starter": {"fip": 4.60, "innings": 95.0},
}


# The shipped calibration map is neutralised suite-wide by the
# isolate_calibration_maps fixture in conftest.py, so everything below prices
# uncalibrated unless it installs a map itself.

def _wire(monkeypatch, records, pitchers):
    # Pin "today" so filter_games_for_date() agrees with the pinned stubs above
    # no matter what hour the suite runs at.
    monkeypatch.setattr(run_daily, "today_et", lambda: FIXED_ET_DATE)
    monkeypatch.setattr(run_daily, "mlb_games", lambda: [_mlb_game_stub()])
    monkeypatch.setattr(
        run_daily.odds_client, "get_odds", lambda sport_key: [_odds_game()]
    )
    monkeypatch.setattr(
        run_daily, "get_pitcher_stats", lambda name: pitchers.get(name, {})
    )
    import analysis.mlb_alpha as mlb_alpha
    monkeypatch.setattr(mlb_alpha, "fetch_mlb_team_records", lambda: records)


def test_planted_edge_produces_one_candidate_with_counters(monkeypatch):
    _wire(monkeypatch, RECORDS, PITCHERS)
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert len(cands) == 1
    assert cands[0]["selection"] == "Detroit Tigers ML"
    assert cands[0]["sport"] == "mlb"
    assert cands[0]["ev"] >= 0.03
    sr = report.sport("mlb")
    assert sr.games_found == 1 and sr.odds_matched == 1


def test_missing_pitchers_abstain_no_candidates_with_note(monkeypatch):
    _wire(monkeypatch, RECORDS, {})  # pitcher lookups all miss -> {}
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert cands == []
    notes = " ".join(report.sport("mlb").notes)
    assert "alpha abstained" in notes


def test_standings_failure_abstains_everywhere(monkeypatch):
    _wire(monkeypatch, {}, PITCHERS)  # standings fetch failed -> {}
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert cands == []
    assert "standings fetch failed" in " ".join(report.sport("mlb").notes)


# ── Calibration stage sits between alpha and the blend ───────────────────────

def _use_map(monkeypatch, breakpoints):
    """Install a real map file in the isolated dir conftest already provides.

    Writes an artifact rather than stubbing load_isotonic, so the genuine
    load -> validate -> status path runs. Stubbing the loader let
    calibration_status() and the live breakpoints disagree — the digest
    reported UNCALIBRATED while pricing was in fact calibrated, which is
    precisely the divergence these tests exist to catch.

    An empty ``breakpoints`` writes no file at all: the true no-map case.
    """
    import json

    from analysis import calibration
    calibration._clear_isotonic_cache()
    path = calibration.CALIBRATION_MAP_DIR / "mlb.json"
    if not breakpoints:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "method": "test-fixture",
        "breakpoints": [[x, v] for x, v in breakpoints],
    }))


# A mild map (0.718 -> 0.65) leaves the planted edge alive but smaller; the
# heavy one (0.718 -> 0.52) shrinks it past the EV gate entirely. Both are
# behaviours worth pinning — the second is the safety property that makes
# calibration worth shipping at all.
MILD_MAP = [(0.5, 0.48), (1.0, 0.65)]
HEAVY_MAP = [(0.5, 0.48), (1.0, 0.52)]


def test_calibration_shrinks_the_alpha_before_blending(monkeypatch):
    """A map that pulls the alpha toward 0.5 must shrink the pick's EV.

    The planted edge here comes from a strong alpha. Calibrating it down has
    to move the blend toward the market anchor, which is the whole mechanism:
    less divergence -> less EV.
    """
    _wire(monkeypatch, RECORDS, PITCHERS)
    uncalibrated = run_daily.build_mlb_candidates()
    assert len(uncalibrated) == 1

    _use_map(monkeypatch, MILD_MAP)
    calibrated = run_daily.build_mlb_candidates()

    assert len(calibrated) == 1
    assert calibrated[0]["ev"] < uncalibrated[0]["ev"]
    assert calibrated[0]["model_win_prob"] < uncalibrated[0]["model_win_prob"]


def test_heavy_calibration_drops_the_pick_entirely(monkeypatch):
    """Shrinking an over-confident alpha far enough removes the bet.

    This is the point of the whole exercise: an edge that only existed because
    the model was over-confident should stop clearing the gate, not merely get
    repriced.
    """
    _wire(monkeypatch, RECORDS, PITCHERS)
    assert len(run_daily.build_mlb_candidates()) == 1

    _use_map(monkeypatch, HEAVY_MAP)
    assert run_daily.build_mlb_candidates() == []


def test_calibrated_pick_reasoning_shows_both_numbers(monkeypatch):
    _wire(monkeypatch, RECORDS, PITCHERS)
    _use_map(monkeypatch, MILD_MAP)

    cands = run_daily.build_mlb_candidates()

    assert len(cands) == 1
    assert "alpha 71.8%->65.0%" in cands[0]["reasoning"]


def test_no_map_leaves_pricing_byte_identical(monkeypatch):
    """The shipped-nothing case must not perturb a single number.

    Compares an empty map against the calibration stage bypassed ENTIRELY, so
    this still means something if the identity path is ever changed.
    """
    _wire(monkeypatch, RECORDS, PITCHERS)
    _use_map(monkeypatch, [])
    empty_map = run_daily.build_mlb_candidates()

    from analysis import calibration
    monkeypatch.setattr(calibration, "calibrate_alpha", lambda sport, a: a)
    bypassed = run_daily.build_mlb_candidates()

    assert empty_map == bypassed


# ── Calibration state is narrated in the run digest ─────────────────────────
#
# pipeline/run_report.py exists because "a silent zero-picks run is a bug; a
# narrated zero-picks run is just Tuesday". Silently-uncalibrated pricing is
# the same class of bug, and the digest is what actually gets read — the
# [calibration] stdout line only reaches a log file.

def test_digest_reports_which_calibration_is_live(monkeypatch):
    _wire(monkeypatch, RECORDS, PITCHERS)
    _use_map(monkeypatch, MILD_MAP)
    report = RunReport(run_date=date.today(), mode="dry-run")

    run_daily.build_mlb_candidates(report)

    notes = " ".join(report.sport("mlb").notes)
    assert "calibration" in notes.lower()
    assert "uncalibrated" not in notes.lower()


def test_digest_flags_an_uncalibrated_run(monkeypatch):
    """The dangerous state must be visible in the message the user reads."""
    _wire(monkeypatch, RECORDS, PITCHERS)
    _use_map(monkeypatch, [])
    report = RunReport(run_date=date.today(), mode="dry-run")

    run_daily.build_mlb_candidates(report)

    assert "UNCALIBRATED" in " ".join(report.sport("mlb").notes)
    assert "UNCALIBRATED" in report.to_text()


# ── The number that actually prices bets is w * a, governed by two knobs ────

# Range within which the available evidence cannot distinguish one effective
# weight from another (docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md
# §2: recovering a planted 0.15 needs thousands of graded games; at any sample
# size this project will have soon, the interval spans roughly this band).
# Leaving it is a claim the data does not support, so it requires new evidence
# and a doc update — not a config edit.
EFFECTIVE_WEIGHT_BAND = (0.05, 0.25)


def _repo_calibration_dir():
    """The COMMITTED map directory, not the tmp one conftest isolates to."""
    from pathlib import Path

    from analysis import calibration
    return Path(calibration.__file__).resolve().parent / "calibration_maps"


def test_effective_blend_weight_stays_in_the_defensible_band():
    """Guards the PRODUCT of BLEND_WEIGHTS['mlb'] and the calibration slope.

    Pinning w alone is not enough. Production multiplies it by the shipped
    map's slope, and scripts/fit_calibration.py is meant to re-fit that map
    every season — so the number that prices bets can drift without anyone
    touching config.py. This fires on either knob moving the product out of
    the range the evidence supports.

    Reads the artifact directly rather than going through the loader: this is
    a statement about the committed file, and there is no reason to mutate
    module state for it.
    """
    import json

    from config import BLEND_WEIGHTS

    map_path = _repo_calibration_dir() / "mlb.json"
    assert map_path.exists(), f"no shipped MLB calibration map at {map_path}"

    a = float((json.loads(map_path.read_text()).get("params") or {}).get("a", 1.0))
    effective = BLEND_WEIGHTS["mlb"] * a
    lo, hi = EFFECTIVE_WEIGHT_BAND

    assert lo <= effective <= hi, (
        f"effective blend weight w*a = {BLEND_WEIGHTS['mlb']} * {a:.4f} = "
        f"{effective:.4f} is outside [{lo}, {hi}]. That is a claim the "
        f"evidence does not support — see the blend-weight plan doc before "
        f"widening this band."
    )


def test_shipped_map_is_loadable_and_shrinking(monkeypatch):
    """The map actually committed to analysis/calibration_maps must be real.

    Guards the failure conftest's isolate_calibration_maps would otherwise
    hide: a map that is missing, malformed, or accidentally the identity would
    leave every other test green while production quietly ran uncalibrated.
    Points the loader back at the REPO directory rather than undoing the
    fixture, so it does not depend on monkeypatch teardown ordering.
    """
    from analysis import calibration
    monkeypatch.setattr(
        calibration, "CALIBRATION_MAP_DIR", _repo_calibration_dir()
    )
    calibration._clear_isotonic_cache()

    breakpoints = calibration.load_isotonic("mlb")
    assert breakpoints, "no shipped MLB calibration map — or it failed validation"

    # An over-confidence correction pulls both tails toward the middle.
    assert 0.5 > calibration.calibrate_alpha("mlb", 0.30) > 0.30
    assert 0.5 < calibration.calibrate_alpha("mlb", 0.75) < 0.75
    assert calibration.calibrate_alpha("mlb", None) is None


def test_calibration_never_resurrects_an_abstaining_alpha(monkeypatch):
    """Abstention is not a probability, so a map cannot turn it into a bet."""
    _wire(monkeypatch, RECORDS, {})           # no pitcher data -> alpha None
    _use_map(monkeypatch, [(0.5, 0.48), (1.0, 0.52)])

    assert run_daily.build_mlb_candidates() == []


# ── Funnel counters for gated candidates (drought fix) ───────────────────────
#
# SportReport has carried dropped_ev_floor / dropped_zero_stake /
# best_rejected_ev since Phase 0, but the deterministic MLB path never wrote
# to them. So the digest rendered a confident
#     "0 dropped EV-floor, 0 dropped $0-stake"
# on 2026-08-24, the day a +4.36% EV bet was killed by the 1% stake floor.
# A zero that means "not measured" is worse than silence: it reads as
# "nothing was close".
#
# The blend is dictated here rather than staged through records and FIPs, so
# the expected EVs are hand-derived rather than whatever the alpha happened to
# produce that day:
#
#   p_home = 0.599 at -200  ->  b=0.50, EV = 0.599*0.50 - 0.401 = -0.1015
#   p_away = 0.401 at +160  ->  b=1.60, EV = 0.401*1.60 - 0.599 = +0.0426
#                               qKelly = 0.0426 / 6.40 = 0.00666 < 1%

DICTATED_P_HOME = 0.599


def _lopsided_odds_game() -> OddsGame:
    return OddsGame(
        game_id="drought-1",
        sport_key="baseball_mlb",
        commence_time=FIXED_COMMENCE_UTC,
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        h2h=[BookQuote(book="fanduel", home_odds=-200, away_odds=160)],
    )


def _wire_dictated_blend(monkeypatch):
    _wire(monkeypatch, RECORDS, PITCHERS)
    monkeypatch.setattr(
        run_daily.odds_client, "get_odds", lambda sport_key: [_lopsided_odds_game()]
    )
    import analysis.blend as blend
    monkeypatch.setattr(blend, "logit_blend", lambda a, al, w: DICTATED_P_HOME)


def test_stake_floor_drop_is_counted_on_the_report(monkeypatch):
    _wire_dictated_blend(monkeypatch)
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert cands == []
    sr = report.sport("mlb")
    assert sr.dropped_zero_stake == 1, "the +160 side died at the 1% floor"
    assert sr.dropped_ev_floor == 1, "the -200 side failed the EV gate"
    assert sr.best_rejected_ev == pytest.approx(0.0426, abs=1e-9)


def test_the_gated_slate_does_not_report_itself_as_missing_data(monkeypatch):
    _wire_dictated_blend(monkeypatch)
    report = RunReport(run_date=date.today(), mode="dry-run")

    run_daily.build_mlb_candidates(report)
    reason = report.no_picks_reason()

    assert "no sport data" not in reason.lower()
    assert "1 dropped at stake floor" in reason
    assert "+4.3%" in reason


def test_a_clean_pick_leaves_the_drop_counters_at_zero(monkeypatch):
    # Guard against the counters becoming decorative in the other direction:
    # a passing slate must not manufacture drops.
    _wire(monkeypatch, RECORDS, PITCHERS)
    report = RunReport(run_date=date.today(), mode="dry-run")

    cands = run_daily.build_mlb_candidates(report)

    assert len(cands) == 1
    sr = report.sport("mlb")
    assert sr.dropped_zero_stake == 0
    assert sr.best_rejected_ev is not None  # the losing side is still recorded


# ── Every evaluated game is captured, not just the ones we bet ──────────────
#
# odds_snapshots records only games that BECAME PICKS — a sample selected on
# |p_final - anchor|, the exact quantity BLEND_WEIGHTS controls, so it can
# never fit w at any size. These pin that the new capture is NOT selected on
# the gate.

def _tmp_db(tmp_path, monkeypatch):
    from tracker import database
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "bets.db")
    database.init_db()
    return database


def test_every_evaluated_game_is_captured(monkeypatch, tmp_path):
    database = _tmp_db(tmp_path, monkeypatch)
    _wire(monkeypatch, RECORDS, PITCHERS)

    run_daily.build_mlb_candidates()

    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["event"] == "Detroit Tigers vs Kansas City Royals"
    assert rows[0]["anchor_home"] is not None
    assert rows[0]["blend_weight"] == 0.25
    assert rows[0]["home_win"] is None


def test_a_game_that_produces_no_pick_is_still_captured(monkeypatch, tmp_path):
    """The whole point: no-bet games carry as much fitting signal as bets."""
    database = _tmp_db(tmp_path, monkeypatch)
    _wire_dictated_blend(monkeypatch)   # both sides gated (see above)

    assert run_daily.build_mlb_candidates() == []

    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["became_pick"] == 0


def test_abstaining_alpha_is_captured_with_null(monkeypatch, tmp_path):
    database = _tmp_db(tmp_path, monkeypatch)
    _wire(monkeypatch, RECORDS, {})     # no pitcher data -> alpha abstains

    run_daily.build_mlb_candidates()

    rows = database.get_model_evaluations()
    assert len(rows) == 1
    assert rows[0]["alpha_raw_home"] is None
    # w=0 against an abstaining alpha: the blend is the pure market anchor.
    assert rows[0]["p_final_home"] == pytest.approx(rows[0]["anchor_home"])


def test_the_raw_alpha_is_captured_not_only_the_calibrated_one(monkeypatch, tmp_path):
    """Rows must survive a re-fit of the calibration map.

    The fit regresses on alpha_raw. If the raw column silently held the
    CALIBRATED value, every row would expire the next time
    scripts/fit_calibration.py runs — and nothing would say so. So this
    installs a map that genuinely moves the number and pins that the two
    columns differ, with raw matching the uncalibrated model output.
    """
    import json

    import analysis.calibration as calibration

    database = _tmp_db(tmp_path, monkeypatch)
    _wire(monkeypatch, RECORDS, PITCHERS)

    # A map that shrinks hard toward 0.5, so calibrated and raw cannot coincide.
    calibration.CALIBRATION_MAP_DIR.mkdir(parents=True, exist_ok=True)
    (calibration.CALIBRATION_MAP_DIR / "mlb.json").write_text(json.dumps({
        "generated": "2026-09-07", "sport": "mlb", "method": "platt",
        "params": {"a": 0.30, "b": 0.0},
        "breakpoints": [[0.0, 0.35], [0.5, 0.5], [1.0, 0.65]],
    }))
    calibration._clear_isotonic_cache()

    run_daily.build_mlb_candidates()

    row = database.get_model_evaluations()[0]
    raw, cal = row["alpha_raw_home"], row["alpha_cal_home"]
    assert raw is not None and cal is not None
    assert raw != cal, "raw column is holding the calibrated value"
    # The map shrinks toward 0.5, so the calibrated value must sit strictly
    # between the raw alpha and even money.
    assert 0.5 < cal < raw, f"expected 0.5 < {cal} < {raw}"
    assert row["calibration_a"] == 0.30  # provenance names the map applied


def test_capture_failure_never_breaks_the_pick_run(monkeypatch, tmp_path):
    """Capture is instrumentation. It must not be able to stop picks."""
    database = _tmp_db(tmp_path, monkeypatch)
    _wire(monkeypatch, RECORDS, PITCHERS)

    def boom(_evaluation):
        raise RuntimeError("disk full")

    monkeypatch.setattr(database, "insert_model_evaluation", boom)

    assert len(run_daily.build_mlb_candidates()) == 1
