import json
import os
from datetime import date

import pytest

from analysis import budget_state


@pytest.fixture
def state_path(tmp_path, monkeypatch):
    path = tmp_path / "odds_budget.json"
    monkeypatch.setattr(budget_state, "STATE_PATH", path)
    return path


def test_calls_today_is_zero_when_no_state_file_exists(state_path):
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 0


def test_record_call_then_read_it_back(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 2


def test_counts_are_tracked_per_sport(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    budget_state.record_call("nfl", date(2026, 8, 15), "picks")
    budget_state.record_call("nfl", date(2026, 8, 15), "picks")
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 1
    assert budget_state.calls_today("nfl", date(2026, 8, 15), "picks") == 2


def test_counts_are_tracked_per_phase_within_one_sport(state_path):
    """The whole point of the reservation: picks-morning spending its share
    must not consume the close leg's, or CLV dies silently at 15:45."""
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")

    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 2
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "close") == 0


def test_the_two_phases_do_not_collide_in_storage(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15), "close")
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")

    payload = json.loads(state_path.read_text())
    assert payload["calls"] == {"mlb:close": 1, "mlb:picks": 1}


def test_sport_and_phase_keys_are_normalised_consistently(state_path):
    budget_state.record_call("MLB", date(2026, 8, 15), " Picks ")
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 1


def test_a_new_day_resets_the_counts(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    assert budget_state.calls_today("mlb", date(2026, 8, 16), "picks") == 0


def test_recording_on_a_new_day_discards_the_previous_day(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    budget_state.record_call("mlb", date(2026, 8, 16), "picks")
    payload = json.loads(state_path.read_text())
    assert payload["date"] == "2026-08-16"
    assert payload["calls"] == {"mlb:picks": 1}


def test_corrupt_state_file_reads_as_zero_rather_than_raising(state_path):
    state_path.write_text("{not json at all")
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 0


def test_record_call_survives_an_unwritable_path(tmp_path, monkeypatch):
    """A read-only data directory must not take the pipeline down.

    The budget degrades to unenforced rather than crashing the daily run.
    A file standing where the parent directory should be makes mkdir raise
    NotADirectoryError — a real OS failure rather than a patched one, so this
    tests the actual except branch.
    """
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file, not a directory")
    monkeypatch.setattr(budget_state, "STATE_PATH", blocker / "odds_budget.json")

    budget_state.record_call("mlb", date(2026, 8, 15), "picks")  # must not raise
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 0


# ── Hardening: a corrupted count must never grant EXTRA calls ────────────────


def test_a_negative_stored_count_clamps_to_zero_on_read(state_path):
    """Reading -5 as -5 would let the sport make 5 calls beyond its allowance.

    Hand-editing this file is a plausible operator action and a partially
    written integer is a plausible accident; either way the guard must not be
    loosened by bad data.
    """
    state_path.write_text(
        json.dumps({"date": "2026-08-15", "calls": {"mlb:picks": -5}})
    )
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 0


def test_a_negative_stored_count_clamps_before_incrementing(state_path):
    state_path.write_text(
        json.dumps({"date": "2026-08-15", "calls": {"mlb:picks": -5}})
    )
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 1


def test_a_non_numeric_stored_count_reads_as_zero(state_path):
    state_path.write_text(
        json.dumps({"date": "2026-08-15", "calls": {"mlb:picks": "lots"}})
    )
    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 0


# ── Hardening: a crash mid-write must not erase the day's counts ─────────────


def test_a_failed_write_leaves_the_previous_state_intact(state_path, monkeypatch):
    """The torn-file failure mode, in the unsafe direction.

    write_text() truncates before writing, so a crash between the two left a
    zero-length file that parses as {} — reading as a whole FRESH allowance,
    the exact opposite of the safe direction for a guard. Writing to a temp
    file and os.replace()-ing it means the old contents survive any failure.
    """
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")

    def boom(*args, **kwargs):
        raise OSError("crash between truncate and write")

    monkeypatch.setattr(os, "replace", boom)
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")  # must not raise

    assert budget_state.calls_today("mlb", date(2026, 8, 15), "picks") == 2


def test_a_failed_write_leaves_no_stray_temp_file(state_path, monkeypatch):
    """Otherwise every failed write litters the data directory forever."""
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")

    def boom(*args, **kwargs):
        raise OSError("replace failed")

    monkeypatch.setattr(os, "replace", boom)
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")

    leftovers = [p.name for p in state_path.parent.iterdir() if p != state_path]
    assert leftovers == []


def test_the_state_file_is_never_observed_partially_written(state_path):
    """The written file is always complete, parseable JSON."""
    budget_state.record_call("mlb", date(2026, 8, 15), "picks")
    payload = json.loads(state_path.read_text())
    assert payload == {"date": "2026-08-15", "calls": {"mlb:picks": 1}}
