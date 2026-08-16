import json
from datetime import date

import pytest

from analysis import budget_state


@pytest.fixture
def state_path(tmp_path, monkeypatch):
    path = tmp_path / "odds_budget.json"
    monkeypatch.setattr(budget_state, "STATE_PATH", path)
    return path


def test_calls_today_is_zero_when_no_state_file_exists(state_path):
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 0


def test_record_call_then_read_it_back(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    budget_state.record_call("mlb", date(2026, 8, 15))
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 2


def test_counts_are_tracked_per_sport(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    budget_state.record_call("nfl", date(2026, 8, 15))
    budget_state.record_call("nfl", date(2026, 8, 15))
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 1
    assert budget_state.calls_today("nfl", date(2026, 8, 15)) == 2


def test_a_new_day_resets_the_counts(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    assert budget_state.calls_today("mlb", date(2026, 8, 16)) == 0


def test_recording_on_a_new_day_discards_the_previous_day(state_path):
    budget_state.record_call("mlb", date(2026, 8, 15))
    budget_state.record_call("mlb", date(2026, 8, 16))
    payload = json.loads(state_path.read_text())
    assert payload["date"] == "2026-08-16"
    assert payload["calls"] == {"mlb": 1}


def test_corrupt_state_file_reads_as_zero_rather_than_raising(state_path):
    state_path.write_text("{not json at all")
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 0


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

    budget_state.record_call("mlb", date(2026, 8, 15))  # must not raise
    assert budget_state.calls_today("mlb", date(2026, 8, 15)) == 0
