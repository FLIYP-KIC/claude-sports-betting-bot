"""The budget guard must be unbypassable.

Its predecessor lived in run_daily._fetch_odds(), which capture_closing.py and
line_monitor.py never called — so they spent credits under no guard at all.
These tests pin the guard to the client itself.
"""
from datetime import date

import pytest
import requests

from pipeline.odds import OddsClient


@pytest.fixture
def client(monkeypatch):
    c = OddsClient(api_key="test-key")
    monkeypatch.setattr(c, "get_remaining_credits", lambda: 170)
    return c


def _forbid_network(monkeypatch, client):
    """Make any real HTTP call an immediate, obvious test failure."""
    def boom(*args, **kwargs):
        raise AssertionError("get_odds hit the network despite the budget guard")
    monkeypatch.setattr(client.session, "get", boom)


class FakeResponse:
    status_code = 200
    headers: dict = {}
    text = ""

    @staticmethod
    def json():
        return []


def test_get_odds_returns_empty_when_the_sport_has_no_allocation(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    _forbid_network(monkeypatch, client)
    assert client.get_odds("basketball_nba") == []


def test_get_odds_returns_empty_once_the_daily_allowance_is_spent(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr(
        "pipeline.odds.budget_state.calls_today", lambda sport, today, phase: 999
    )
    _forbid_network(monkeypatch, client)
    assert client.get_odds("baseball_mlb") == []


def test_get_odds_records_the_call_when_it_proceeds(monkeypatch, client):
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today, phase: recorded.append((sport, phase)),
    )
    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    client.get_odds("baseball_mlb")
    assert recorded == [("mlb", "picks")]


def test_a_non_200_response_still_records_the_call(monkeypatch, client):
    """The API bills for a call regardless of status code.

    Recording only on success would let a run of 500s silently drain the
    month while our own accounting insisted nothing had been spent.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today, phase: recorded.append((sport, phase)),
    )

    class Failing(FakeResponse):
        status_code = 429
        text = "quota exceeded"

    monkeypatch.setattr(client.session, "get", lambda *a, **k: Failing())

    assert client.get_odds("baseball_mlb") == []
    assert recorded == [("mlb", "picks")]


def test_unknown_credit_reading_fails_open_and_still_fetches(monkeypatch, client):
    """A None reading means the header was unavailable, not that we are broke.

    Failing closed here would take the pipeline down on a transient network
    hiccup — strictly worse than one unbudgeted call.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr(client, "get_remaining_credits", lambda: None)
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    monkeypatch.setattr("pipeline.odds.budget_state.record_call", lambda s, t, p: None)

    called = []
    monkeypatch.setattr(
        client.session, "get", lambda *a, **k: (called.append(1), FakeResponse())[1]
    )

    client.get_odds("baseball_mlb")
    assert called == [1]


def test_missing_api_key_short_circuits_before_any_budget_work(monkeypatch):
    c = OddsClient(api_key="")
    _forbid_network(monkeypatch, c)
    assert c.get_odds("baseball_mlb") == []


def test_caller_attribution_names_a_real_file_and_line():
    """The log line must identify who called, to explain the credit burn."""
    from pipeline.odds import _caller
    result = _caller()
    assert ":" in result
    assert result != "unknown"


# ── Phase plumbing: the close leg has its own reservation ────────────────────
#
# The regression this pins: picks-morning at 07:00 took the whole per-sport
# allowance, so close-capture at 15:45 got [], stored nothing, and printed
# "0 close snapshots stored" with no exception and no alert. CLV — the only
# metric that converges on a single season's sample — died in silence.


class _FixedToday:
    """Pins get_odds()'s notion of today, so the allowance arithmetic in these
    tests does not drift with the calendar (17 days left in August)."""

    @staticmethod
    def today():
        return date(2026, 8, 15)


@pytest.fixture
def one_call_client(monkeypatch):
    """A client whose mlb allowance is exactly 1 call for the day."""
    c = OddsClient(api_key="test-key")
    # 17 days left in August; 34 credits at 2/call = 1 call a day.
    monkeypatch.setattr(c, "get_remaining_credits", lambda: 34)
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds._date", _FixedToday)
    return c


def test_the_close_phase_keeps_its_call_when_picks_has_none(
    monkeypatch, one_call_client
):
    """At a total allowance of 1, close fetches and picks does not."""
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    monkeypatch.setattr("pipeline.odds.budget_state.record_call", lambda s, t, p: None)

    hits = []
    monkeypatch.setattr(
        one_call_client.session,
        "get",
        lambda *a, **k: (hits.append(1), FakeResponse())[1],
    )

    assert one_call_client.get_odds("baseball_mlb", phase="picks") == []
    assert hits == [], "picks must not spend the call reserved for the close"

    one_call_client.get_odds("baseball_mlb", phase="close")
    assert hits == [1], "the close leg must still get its reserved call"


def test_the_starved_picks_phase_says_so_loudly(monkeypatch, one_call_client, capsys):
    """Silence is what made the original bug invisible for a full month."""
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    _forbid_network(monkeypatch, one_call_client)

    one_call_client.get_odds("baseball_mlb", phase="picks")

    out = capsys.readouterr().out
    assert "WARNING" in out
    assert "close" in out.lower()
    assert "credits" in out.lower(), "the warning must name the remedy"


def test_the_phase_defaults_to_picks(monkeypatch, client):
    """Every pre-existing caller keeps working unchanged."""
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today, phase: recorded.append(phase),
    )
    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    client.get_odds("baseball_mlb")
    assert recorded == ["picks"]


def test_an_unrecognised_phase_fetches_nothing(monkeypatch, client):
    """Zero is the safe direction — a typo must not mint a fresh allowance."""
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    _forbid_network(monkeypatch, client)

    assert client.get_odds("baseball_mlb", phase="closing") == []


def test_the_odds_log_line_reports_what_actually_happened(
    monkeypatch, one_call_client, capsys
):
    """The line used to print "call {spent+1}/{allowed}" BEFORE the budget
    check, so a blocked call logged as though it were about to happen."""
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    _forbid_network(monkeypatch, one_call_client)

    one_call_client.get_odds("baseball_mlb", phase="picks")

    out = capsys.readouterr().out
    assert "spent 0/0" in out, "must report the real counts, not a hypothetical call"
    assert "call 1/0" not in out


# ── End to end: the second call is blocked by state the first one wrote ──────


@pytest.fixture
def two_call_client(monkeypatch):
    """A client whose mlb allowance is 2 calls: 1 picks + 1 reserved close."""
    c = OddsClient(api_key="test-key")
    # 17 days left in August; 68 credits at 2/call = 2 calls a day.
    monkeypatch.setattr(c, "get_remaining_credits", lambda: 68)
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds._date", _FixedToday)
    return c


def test_a_second_call_is_blocked_by_state_the_first_call_wrote(
    monkeypatch, two_call_client
):
    """The behavior every other test in this file stubs away.

    They all replace budget_state.calls_today and record_call, so the thing
    that actually matters at 07:00 — that the second call is refused by a
    count the FIRST call persisted — was never asserted anywhere. Any
    normalisation drift between record_call (which lowercases both halves of
    its key) and sport_for_key (which does not lowercase) would leave the
    write and the read on different keys, so the counter would never be seen
    to rise and the guard would never fire. The whole suite would still pass.

    conftest.py's autouse isolate_budget_state fixture already points
    STATE_PATH at tmp_path, so this touches no production state.
    """
    hits = []
    monkeypatch.setattr(
        two_call_client.session,
        "get",
        lambda *a, **k: (hits.append(1), FakeResponse())[1],
    )

    for _ in range(3):
        two_call_client.get_odds("baseball_mlb", phase="picks")

    assert hits == [1], "only the first picks call may reach the network"


def test_the_close_reservation_survives_the_picks_phase_spending_out(
    monkeypatch, two_call_client
):
    """Phases are counted independently in real persisted state, not just in
    the pure allowance math."""
    hits = []
    monkeypatch.setattr(
        two_call_client.session,
        "get",
        lambda *a, **k: (hits.append(1), FakeResponse())[1],
    )

    for _ in range(3):
        two_call_client.get_odds("baseball_mlb", phase="picks")
    assert hits == [1]

    two_call_client.get_odds("baseball_mlb", phase="close")
    assert hits == [1, 1], "the close leg's reserved call must survive"

    two_call_client.get_odds("baseball_mlb", phase="close")
    assert hits == [1, 1], "and the close leg is itself capped at its reserve"


def test_the_sport_key_written_matches_the_sport_key_read(two_call_client):
    """Names the drift hazard directly, so a future rename fails loudly here.

    get_odds derives its sport via config.sport_for_key ("baseball_mlb" ->
    "mlb") and budget_state stores "<sport>:<phase>". If either side changed
    its normalisation the counter would be written under one key and read
    under another.
    """
    from datetime import date as real_date

    from analysis import budget_state

    two_call_client.session.get = lambda *a, **k: FakeResponse()
    two_call_client.get_odds("baseball_mlb", phase="picks")

    assert budget_state.calls_today("mlb", real_date(2026, 8, 15), "picks") == 1


# ── Post-review hardening ────────────────────────────────────────────────────


def test_a_timed_out_fetch_still_records_the_call(monkeypatch, client):
    """The API bills for a call that timed out on our side.

    record_call used to sit inside the try, after session.get, so a ReadTimeout
    unwound past it. A slow API could then be retried indefinitely against a
    counter that never moved — credits spent invisibly, which is the exact
    hole the guard exists to close.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    recorded = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.record_call",
        lambda sport, today, phase: recorded.append((sport, phase)),
    )

    def timeout(*args, **kwargs):
        raise requests.exceptions.ReadTimeout("too slow")

    monkeypatch.setattr(client.session, "get", timeout)

    assert client.get_odds("baseball_mlb") == []
    assert recorded == [("mlb", "picks")]


def test_a_blocked_fetch_publishes_a_reason_for_the_digest(monkeypatch, client):
    """A budget block must be nameable in the run digest, not just stdout.

    "N games, 0 odds, 0 picks" is byte-identical to an API outage or a devig
    regression. This repo has already lost five days to a failure whose only
    signal was a log file.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 999)
    _forbid_network(monkeypatch, client)

    assert client.get_odds("baseball_mlb") == []
    assert client.last_block_reason is not None
    assert "budget spent" in client.last_block_reason
    assert "mlb" in client.last_block_reason


def test_a_successful_fetch_clears_any_previous_block_reason(monkeypatch, client):
    """Stale reasons would misreport a healthy run as budget-starved."""
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    monkeypatch.setattr("pipeline.odds.budget_state.record_call", lambda s, t, p: None)
    client.last_block_reason = "stale reason from an earlier call"

    class FakeResponse:
        status_code = 200
        headers: dict = {}

        @staticmethod
        def json():
            return []

    monkeypatch.setattr("pipeline.odds.budget_state.calls_today", lambda s, t, p: 0)
    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    client.get_odds("baseball_mlb")
    assert client.last_block_reason is None


def test_phase_is_normalized_before_the_allowance_and_the_warning(monkeypatch, client):
    """An odd-cased phase must bucket and warn identically to a clean one.

    The allowance math and the state key both lowercase internally, so an
    unnormalized phase was blocked correctly but skipped the starvation
    warning — silently reproducing the failure the warning announces.
    """
    monkeypatch.setattr("analysis.budget.ODDS_SPORT_ALLOCATION", {"mlb": 1.0})
    seen = []
    monkeypatch.setattr(
        "pipeline.odds.budget_state.calls_today",
        lambda sport, today, phase: seen.append(phase) or 0,
    )
    monkeypatch.setattr("pipeline.odds.budget_state.record_call", lambda s, t, p: None)

    class FakeResponse:
        status_code = 200
        headers: dict = {}

        @staticmethod
        def json():
            return []

    monkeypatch.setattr(client.session, "get", lambda *a, **k: FakeResponse())

    client.get_odds("baseball_mlb", phase="  PICKS  ")
    assert seen == ["picks"]
