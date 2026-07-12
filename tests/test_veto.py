"""Tests for agents/veto.py — Haiku-driven news/lineup veto sweep (Phase 2, T2.5).

Plan decision D3: LLMs are out of the probability path. This module never
prices anything — it only flags concrete availability/context risks from
headlines. It must fail open: any parse/network failure returns [] so a
broken screener never blocks picks.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import agents.veto as veto_module
from agents.veto import VETO_SYSTEM, apply_vetoes, run_veto_sweep


# ── run_veto_sweep: guard clauses short-circuit before any network call ────

def test_returns_empty_list_when_no_api_key(monkeypatch):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "")
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["Ace scratched"])
    assert result == []


def test_returns_empty_list_when_no_events(monkeypatch):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "dummy-key")
    result = run_veto_sweep("mlb", [], ["Ace scratched"])
    assert result == []


def test_returns_empty_list_when_no_headlines(monkeypatch):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "dummy-key")
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], [])
    assert result == []


def test_returns_empty_list_when_no_events_and_no_headlines(monkeypatch):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "dummy-key")
    result = run_veto_sweep("mlb", [], [])
    assert result == []


def test_no_api_key_never_constructs_client(monkeypatch):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "")

    def _boom():
        raise AssertionError("must not construct a client with no API key")

    monkeypatch.setattr(veto_module, "_get_client", _boom)
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])
    assert result == []


def test_no_events_never_constructs_client(monkeypatch):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "dummy-key")

    def _boom():
        raise AssertionError("must not construct a client with no events")

    monkeypatch.setattr(veto_module, "_get_client", _boom)
    result = run_veto_sweep("mlb", [], ["headline"])
    assert result == []


# ── helpers for the "real call" tests ───────────────────────────────────────

def _install_fake_llm(monkeypatch, text: str, captured: dict | None = None):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "dummy-key")

    class FakeMessages:
        def create(self, **kwargs):
            if captured is not None:
                captured["create_kwargs"] = kwargs
            return SimpleNamespace(content=[SimpleNamespace(text=text)])

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setattr(veto_module, "_get_client", lambda: FakeClient())

    def fake_traced_generation(*, name, model, input_payload, metadata, call):
        if captured is not None:
            captured["name"] = name
            captured["model"] = model
            captured["input_payload"] = input_payload
            captured["metadata"] = metadata
        return call()

    monkeypatch.setattr(veto_module, "traced_generation", fake_traced_generation)


# ── run_veto_sweep: happy path + trace wiring ───────────────────────────────

def test_one_call_with_correct_trace_name_model_and_max_tokens(monkeypatch):
    captured: dict = {}
    _install_fake_llm(monkeypatch, "[]", captured)

    run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["Ace scratched"])

    assert captured["name"] == "mlb-veto-sweep"
    assert captured["model"] == veto_module.SUBAGENT_MODEL
    assert captured["create_kwargs"]["max_tokens"] == 512
    assert captured["create_kwargs"]["model"] == veto_module.SUBAGENT_MODEL


def test_parses_veto_flags_matching_exact_event(monkeypatch):
    response_text = json.dumps(
        [{"event": "Yankees vs Red Sox", "action": "veto", "reason": "Ace scratched"}]
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["Ace scratched pregame"])

    assert result == [
        {"event": "Yankees vs Red Sox", "action": "veto", "reason": "Ace scratched"}
    ]


def test_discards_entries_whose_event_is_not_exact_member(monkeypatch):
    response_text = json.dumps(
        [{"event": "Mets vs Phillies", "action": "veto", "reason": "not in today's events"}]
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == []


def test_discards_entries_with_invalid_action(monkeypatch):
    response_text = json.dumps(
        [{"event": "Yankees vs Red Sox", "action": "bet", "reason": "should never happen"}]
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == []


def test_keeps_note_action(monkeypatch):
    response_text = json.dumps(
        [{"event": "Yankees vs Red Sox", "action": "note", "reason": "bullpen game likely"}]
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == [
        {"event": "Yankees vs Red Sox", "action": "note", "reason": "bullpen game likely"}
    ]


def test_discards_non_dict_entries(monkeypatch):
    response_text = (
        '["just a string", '
        '{"event": "Yankees vs Red Sox", "action": "veto", "reason": "ok"}]'
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == [{"event": "Yankees vs Red Sox", "action": "veto", "reason": "ok"}]


def test_parses_first_json_array_block_ignoring_surrounding_prose(monkeypatch):
    response_text = (
        "Here is my analysis:\n"
        '[{"event": "Yankees vs Red Sox", "action": "veto", "reason": "ok"}]\n'
        "Done."
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == [{"event": "Yankees vs Red Sox", "action": "veto", "reason": "ok"}]


def test_empty_array_response_returns_empty_list(monkeypatch):
    _install_fake_llm(monkeypatch, "[]")
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["nothing material"])
    assert result == []


def test_multiple_events_only_flags_material_ones(monkeypatch):
    response_text = json.dumps(
        [{"event": "Yankees vs Red Sox", "action": "veto", "reason": "Ace scratched"}]
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep(
        "mlb",
        ["Yankees vs Red Sox", "Cubs vs Cardinals"],
        ["Ace scratched", "unrelated headline"],
    )

    assert len(result) == 1
    assert result[0]["event"] == "Yankees vs Red Sox"


# ── run_veto_sweep: fail-open on error ──────────────────────────────────────

def test_malformed_json_fails_open(monkeypatch, capsys):
    _install_fake_llm(monkeypatch, "[{not valid json")
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])
    assert result == []
    out = capsys.readouterr().out
    assert "[WARN]" in out


def test_no_json_block_in_response_returns_empty_list(monkeypatch):
    _install_fake_llm(monkeypatch, "no json here at all")
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])
    assert result == []


def test_client_exception_fails_open(monkeypatch, capsys):
    monkeypatch.setattr(veto_module, "ANTHROPIC_API_KEY", "dummy-key")

    def _boom():
        raise RuntimeError("network exploded")

    monkeypatch.setattr(veto_module, "_get_client", _boom)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == []
    out = capsys.readouterr().out
    assert "[WARN]" in out
    assert "mlb" in out


def test_response_json_object_not_array_fails_open_gracefully(monkeypatch):
    # An unexpected top-level JSON type must never raise or leak a bad shape.
    _install_fake_llm(monkeypatch, '{"event": "oops"}')
    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])
    assert result == []


def test_entry_missing_required_keys_is_discarded_not_fatal(monkeypatch):
    response_text = json.dumps(
        [
            {"event": "Yankees vs Red Sox"},  # missing action/reason
            {"action": "veto", "reason": "no event key"},  # missing event
            {"event": "Yankees vs Red Sox", "action": "veto", "reason": "valid"},
        ]
    )
    _install_fake_llm(monkeypatch, response_text)

    result = run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert result == [{"event": "Yankees vs Red Sox", "action": "veto", "reason": "valid"}]


# ── VETO_SYSTEM prompt shape ─────────────────────────────────────────────

def test_veto_system_formats_with_sport_and_documents_json_schema():
    formatted = VETO_SYSTEM.format(sport="MLB")
    assert "MLB" in formatted
    assert "veto" in formatted
    assert "note" in formatted
    assert "odds" in formatted.lower() or "probabilit" in formatted.lower()


def test_run_veto_sweep_uppercases_sport_in_system_prompt(monkeypatch):
    captured: dict = {}
    _install_fake_llm(monkeypatch, "[]", captured)

    run_veto_sweep("mlb", ["Yankees vs Red Sox"], ["headline"])

    assert "MLB" in captured["input_payload"]["system"]


# ── apply_vetoes: pure function, no I/O ─────────────────────────────────────

def candidate(event: str, reasoning: str = "facts here") -> dict:
    return {
        "sport": "mlb",
        "event": event,
        "selection": "Home ML",
        "american_odds": -110,
        "model_win_prob": 0.58,
        "ev": 0.05,
        "reasoning": reasoning,
    }


def test_apply_vetoes_removes_vetoed_candidate():
    candidates = [candidate("Tigers vs Royals")]
    vetoes = [
        {"event": "Tigers vs Royals", "action": "veto", "reason": "scheduled starter scratched"}
    ]

    kept, vetoed_count, messages = apply_vetoes(candidates, vetoes)

    assert kept == []
    assert vetoed_count == 1
    assert messages == ["VETO Tigers vs Royals — scheduled starter scratched"]


def test_apply_vetoes_note_keeps_candidate_and_appends_reasoning():
    candidates = [candidate("Tigers vs Royals", reasoning="anchor 55% alpha 58%")]
    vetoes = [{"event": "Tigers vs Royals", "action": "note", "reason": "bullpen game likely"}]

    kept, vetoed_count, messages = apply_vetoes(candidates, vetoes)

    assert len(kept) == 1
    assert kept[0]["reasoning"] == "anchor 55% alpha 58% | note: bullpen game likely"
    assert vetoed_count == 0


def test_apply_vetoes_passes_through_unaffected_candidates():
    candidates = [candidate("Mets vs Phillies")]
    vetoes = [{"event": "Tigers vs Royals", "action": "veto", "reason": "unrelated"}]

    kept, vetoed_count, messages = apply_vetoes(candidates, vetoes)

    assert kept == candidates
    assert vetoed_count == 0
    assert messages == []


def test_apply_vetoes_mixed_candidates():
    candidates = [
        candidate("Tigers vs Royals"),  # vetoed
        candidate("Mets vs Phillies"),  # untouched
        candidate("Cubs vs Cardinals", reasoning="facts"),  # noted
    ]
    vetoes = [
        {"event": "Tigers vs Royals", "action": "veto", "reason": "starter scratched"},
        {"event": "Cubs vs Cardinals", "action": "note", "reason": "weather risk"},
    ]

    kept, vetoed_count, messages = apply_vetoes(candidates, vetoes)

    kept_events = {c["event"] for c in kept}
    assert kept_events == {"Mets vs Phillies", "Cubs vs Cardinals"}
    assert vetoed_count == 1
    assert len(messages) == 2


def test_apply_vetoes_empty_vetoes_returns_candidates_unchanged():
    candidates = [candidate("Mets vs Phillies")]
    kept, vetoed_count, messages = apply_vetoes(candidates, [])
    assert kept == candidates
    assert vetoed_count == 0
    assert messages == []


def test_apply_vetoes_empty_candidates_returns_empty():
    kept, vetoed_count, messages = apply_vetoes(
        [], [{"event": "x", "action": "veto", "reason": "y"}]
    )
    assert kept == []
    assert vetoed_count == 0
    assert messages == []


def test_apply_vetoes_is_pure_does_not_mutate_inputs():
    candidates = [candidate("Tigers vs Royals", reasoning="orig")]
    vetoes = [{"event": "Tigers vs Royals", "action": "note", "reason": "weather"}]
    original_reasoning = candidates[0]["reasoning"]

    apply_vetoes(candidates, vetoes)

    assert candidates[0]["reasoning"] == original_reasoning  # input dict untouched
    assert len(candidates) == 1  # input list untouched


def test_apply_vetoes_deterministic_across_calls():
    candidates = [candidate("Tigers vs Royals")]
    vetoes = [{"event": "Tigers vs Royals", "action": "veto", "reason": "x"}]

    result1 = apply_vetoes(candidates, vetoes)
    result2 = apply_vetoes(candidates, vetoes)

    assert result1[1] == result2[1]
    assert result1[2] == result2[2]


def test_apply_vetoes_handles_missing_reason_key_gracefully():
    candidates = [candidate("Tigers vs Royals")]
    vetoes = [{"event": "Tigers vs Royals", "action": "veto"}]  # no "reason"

    kept, vetoed_count, messages = apply_vetoes(candidates, vetoes)

    assert kept == []
    assert vetoed_count == 1
    assert len(messages) == 1
    assert "Tigers vs Royals" in messages[0]


def test_apply_vetoes_ignores_veto_entries_with_no_matching_candidate():
    candidates = [candidate("Mets vs Phillies")]
    vetoes = [{"event": "Nonexistent Game", "action": "veto", "reason": "n/a"}]

    kept, vetoed_count, messages = apply_vetoes(candidates, vetoes)

    assert len(kept) == 1
    assert vetoed_count == 0
    assert messages == []
