"""Loading and applying a shipped isotonic calibration map (live pricing path).

The math (fit_isotonic/apply_isotonic) is pinned by tests/test_isotonic.py.
This file pins the parts that stand between that math and real money:

  - abstention survives calibration (None in -> None out, never a number)
  - a missing map is the identity, so "not fitted yet" cannot change a price
  - a MALFORMED map is also the identity — a silently wrong mapping applied to
    every game is worse than no mapping, so validation rejects wholesale
  - loading never raises, whatever is on disk
  - the loaded map is cached (build_mlb_candidates calls this per game)
"""
from __future__ import annotations

import json

import pytest

from analysis import calibration
from analysis.calibration import calibrate_alpha, load_isotonic

VALID = [[0.30, 0.42], [0.50, 0.50], [0.70, 0.61]]


@pytest.fixture(autouse=True)
def _clear_cache():
    """Every test starts with a cold loader cache."""
    calibration._clear_isotonic_cache()
    yield
    calibration._clear_isotonic_cache()


def _write_map(tmp_path, monkeypatch, payload, sport="mlb"):
    """Point the loader at a tmp map directory holding ``payload``."""
    monkeypatch.setattr(calibration, "CALIBRATION_MAP_DIR", tmp_path)
    path = tmp_path / f"{sport}.json"
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload))
    return path


# ── load_isotonic: the happy path ────────────────────────────────────────────

def test_loads_breakpoints_from_a_valid_map(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"sport": "mlb", "breakpoints": VALID})
    assert load_isotonic("mlb") == [(0.30, 0.42), (0.50, 0.50), (0.70, 0.61)]


def test_sport_key_is_case_insensitive(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert load_isotonic("MLB") == load_isotonic("mlb") != []


# ── load_isotonic: fail-open on every bad input ──────────────────────────────

def test_missing_file_is_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, "CALIBRATION_MAP_DIR", tmp_path)
    assert load_isotonic("mlb") == []


def test_unknown_sport_is_identity(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert load_isotonic("nba") == []


def test_corrupt_json_is_identity(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, "{not valid json")
    assert load_isotonic("mlb") == []


def test_missing_breakpoints_key_is_identity(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"sport": "mlb", "n_games": 9700})
    assert load_isotonic("mlb") == []


def test_empty_breakpoints_is_identity(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": []})
    assert load_isotonic("mlb") == []


def test_non_monotone_values_rejected_wholesale(tmp_path, monkeypatch):
    """A map that isn't isotonic isn't a calibration map — reject it all."""
    _write_map(tmp_path, monkeypatch,
               {"breakpoints": [[0.3, 0.42], [0.5, 0.61], [0.7, 0.50]]})
    assert load_isotonic("mlb") == []


def test_unsorted_x_rejected(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch,
               {"breakpoints": [[0.5, 0.42], [0.3, 0.50], [0.7, 0.61]]})
    assert load_isotonic("mlb") == []


def test_value_outside_unit_interval_rejected(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch,
               {"breakpoints": [[0.3, 0.42], [0.5, 0.50], [0.7, 1.4]]})
    assert load_isotonic("mlb") == []


def test_non_numeric_entries_rejected(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch,
               {"breakpoints": [[0.3, 0.42], ["mid", 0.50]]})
    assert load_isotonic("mlb") == []


def test_wrong_pair_arity_rejected(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": [[0.3, 0.42, 0.9]]})
    assert load_isotonic("mlb") == []


def test_breakpoints_not_a_list_rejected(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": {"0.3": 0.42}})
    assert load_isotonic("mlb") == []


def test_bare_list_payload_rejected(tmp_path, monkeypatch):
    """The artifact is an object with metadata, not a naked breakpoint list."""
    _write_map(tmp_path, monkeypatch, VALID)
    assert load_isotonic("mlb") == []


# ── load_isotonic: caching ───────────────────────────────────────────────────

def test_map_is_read_once_then_cached(tmp_path, monkeypatch):
    path = _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert load_isotonic("mlb") == [(0.30, 0.42), (0.50, 0.50), (0.70, 0.61)]
    path.unlink()  # cache must survive the file vanishing mid-run
    assert load_isotonic("mlb") == [(0.30, 0.42), (0.50, 0.50), (0.70, 0.61)]


def test_absence_is_cached_too(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, "CALIBRATION_MAP_DIR", tmp_path)
    assert load_isotonic("mlb") == []
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert load_isotonic("mlb") == []  # still cached as absent


# ── calibrate_alpha: the contract that protects the blend ────────────────────

def test_abstention_survives_calibration(tmp_path, monkeypatch):
    """None means 'no opinion'. Calibration must never manufacture one."""
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert calibrate_alpha("mlb", None) is None


def test_no_map_returns_alpha_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(calibration, "CALIBRATION_MAP_DIR", tmp_path)
    assert calibrate_alpha("mlb", 0.7183) == 0.7183


def test_applies_the_map(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert calibrate_alpha("mlb", 0.40) == pytest.approx(0.50)
    assert calibrate_alpha("mlb", 0.65) == pytest.approx(0.61)


def test_above_last_breakpoint_uses_last_value(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    assert calibrate_alpha("mlb", 0.97) == pytest.approx(0.61)


def test_calibration_shrinks_an_overconfident_alpha(tmp_path, monkeypatch):
    """The whole point: an over-extreme alpha comes back closer to the market.

    With a map whose tails are less extreme than the raw model, calibration
    must move both a high and a low alpha TOWARD 0.5 — that is what turns
    fewer spurious edges into fewer spurious picks downstream.
    """
    _write_map(tmp_path, monkeypatch,
               {"breakpoints": [[0.35, 0.44], [0.50, 0.50], [0.75, 0.58]]})
    assert 0.5 > calibrate_alpha("mlb", 0.30) > 0.30
    assert 0.5 < calibrate_alpha("mlb", 0.72) < 0.72


def test_never_raises_on_a_broken_map(tmp_path, monkeypatch):
    _write_map(tmp_path, monkeypatch, "}}}garbage")
    assert calibrate_alpha("mlb", 0.61) == 0.61


# ── Visibility: a silent fallback to uncalibrated is the dangerous case ──────
#
# Running uncalibrated by ACCIDENT is not a neutral failure. The alpha is
# systematically over-confident, so an unnoticed missing map pushes prices
# further from the market, clears the EV gate more often, and produces MORE
# picks — the same asymmetric error the k_starter note in analysis/mlb_alpha.py
# warns about. Fail-open is right; fail-open AND silent is not.

def test_loading_a_map_announces_its_provenance(tmp_path, monkeypatch, capsys):
    _write_map(tmp_path, monkeypatch, {
        "breakpoints": VALID,
        "method": "platt",
        "params": {"a": 0.5737, "b": 0.02465},
        "n_games": 9004,
        "generated": "2026-08-14",
    })

    load_isotonic("mlb")

    out = capsys.readouterr().out
    assert "calibration" in out and "mlb" in out
    assert "platt" in out and "0.57" in out       # which curve is actually live
    assert "9,004" in out or "9004" in out        # what it was fitted on
    assert "2026-08-14" in out                    # how stale it is


def test_a_missing_map_says_so_out_loud(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(calibration, "CALIBRATION_MAP_DIR", tmp_path)

    load_isotonic("mlb")

    assert "UNCALIBRATED" in capsys.readouterr().out


def test_provenance_is_announced_once_not_per_game(tmp_path, monkeypatch, capsys):
    """build_mlb_candidates calls this per game; the log must not repeat."""
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    load_isotonic("mlb")
    capsys.readouterr()

    for _ in range(15):
        load_isotonic("mlb")

    assert capsys.readouterr().out == ""


def test_status_and_breakpoints_share_one_cache_entry(tmp_path, monkeypatch):
    """The digest must not be able to describe a calibration that isn't live.

    Status and breakpoints were once two separate dicts, and load_isotonic's
    early return on a cache hit touched only one. Nothing reached that state
    through the public API, but the invariant held by convention rather than
    construction: populate breakpoints without status and the run digest
    reports UNCALIBRATED over calibrated pricing — a lie about real money, in
    the one place added specifically to stop silent miscalibration.

    Asserted structurally because that is the actual fix. A behavioural test
    cannot tell one cache from two consistently-updated ones, which is exactly
    why the first version of this test passed against the fragile design.
    """
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID})
    load_isotonic("mlb")

    holders = [
        name for name in dir(calibration)
        if name.endswith("_CACHE")
        and isinstance(getattr(calibration, name), dict)
        and "mlb" in getattr(calibration, name)
    ]
    assert holders == ["_MAP_CACHE"], (
        f"calibration state is split across {holders}; a single entry is what "
        f"keeps the digest from disagreeing with live pricing"
    )


def test_status_survives_a_cache_hit(tmp_path, monkeypatch):
    """Second call goes through the early return — status must still be right."""
    _write_map(tmp_path, monkeypatch, {"breakpoints": VALID, "method": "platt"})
    load_isotonic("mlb")

    assert "platt" in calibration.calibration_status("mlb")
    assert "UNCALIBRATED" not in calibration.calibration_status("mlb")


def test_status_never_raises_when_the_cache_is_not_populated(monkeypatch):
    """calibration_status runs inside the daily pick loop — it must not raise.

    Collapsing the two caches into one briefly made this index the cache
    directly, so anything that returned from load_isotonic without populating
    it (a stub, a future refactor) turned a calibration detail into a KeyError
    that killed the whole MLB run. This module's contract is the opposite:
    every failure degrades to "uncalibrated", never to "no picks".
    """
    monkeypatch.setattr(calibration, "load_isotonic", lambda sport: [])

    assert "UNCALIBRATED" in calibration.calibration_status("mlb")


def test_status_never_raises_when_loading_explodes(monkeypatch):
    def boom(sport):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(calibration, "load_isotonic", boom)

    assert "UNCALIBRATED" in calibration.calibration_status("mlb")
