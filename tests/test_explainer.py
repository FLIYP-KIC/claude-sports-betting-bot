"""Tests for agents/explainer.py — prose explanations for final picks (Phase 2, T2.6).

Plan decision D3: one model call renders human reasoning for the Telegram
card; a deterministic template is the fallback. The explainer must NEVER
raise, NEVER drop or reorder picks, and NEVER alter any numeric field.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import agents.explainer as explainer_module
from agents.explainer import explain_picks, template_reasoning

NUMERIC_FIELDS = ("american_odds", "model_win_prob", "ev", "recommended_dollars")


def pick(
    event: str = "Yankees vs Red Sox",
    selection: str = "Home ML",
    american_odds: int = -110,
    model_win_prob: float = 0.58,
    ev: float = 0.05,
    reasoning: str | None = "anchor 52% | alpha 58% | blend 54%",
) -> dict:
    p = {
        "sport": "mlb",
        "event": event,
        "bet_type": "moneyline",
        "selection": selection,
        "american_odds": american_odds,
        "model_win_prob": model_win_prob,
        "ev": ev,
        "recommended_dollars": 10.0,
        "sportsbook": "draftkings",
    }
    if reasoning is not None:
        p["reasoning"] = reasoning
    return p


# ── template_reasoning ──────────────────────────────────────────────────────

def test_template_reasoning_exact_format_negative_odds():
    p = pick(reasoning=None)
    # implied for -110 = 1/1.909090... = 0.523809... -> "52.4%"
    assert (
        template_reasoning(p)
        == "Home ML @ -110: model 58.0% vs break-even 52.4%, EV +5.0%"
    )


def test_template_reasoning_exact_format_positive_odds():
    p = pick(selection="Away ML", american_odds=150, model_win_prob=0.45, ev=0.125)
    # implied for +150 = 1/2.5 = 0.4 -> "40.0%"
    assert (
        template_reasoning(p)
        == "Away ML @ 150: model 45.0% vs break-even 40.0%, EV +12.5%"
    )


def test_template_reasoning_negative_ev_signed():
    p = pick(model_win_prob=0.50, ev=-0.021)
    result = template_reasoning(p)
    assert "EV -2.1%" in result


def test_template_reasoning_never_raises_on_empty_pick():
    result = template_reasoning({})
    assert isinstance(result, str)
    assert result.strip()


def test_template_reasoning_never_raises_on_zero_odds():
    # american_to_decimal(0) would divide by zero — must be caught.
    result = template_reasoning({"selection": "X", "american_odds": 0})
    assert isinstance(result, str)
    assert result.strip()


def test_template_reasoning_never_raises_on_non_numeric_fields():
    result = template_reasoning(
        {"selection": "X", "american_odds": "not-a-number", "model_win_prob": "?", "ev": None}
    )
    assert isinstance(result, str)
    assert result.strip()


def test_template_reasoning_uses_implied_prob_from_american():
    # break-even must be 1/decimal-odds, e.g. -200 -> 2/3 -> "66.7%"
    p = pick(american_odds=-200, model_win_prob=0.70, ev=0.05)
    assert "break-even 66.7%" in template_reasoning(p)


# ── explain_picks: no-LLM paths ─────────────────────────────────────────────

def test_empty_picks_returned_unchanged():
    assert explain_picks([]) == []


def test_no_api_key_keeps_existing_reasoning_verbatim(monkeypatch):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "")
    picks = [pick(reasoning="anchor 52% | alpha 58%")]

    result = explain_picks(picks)

    assert len(result) == 1
    assert result[0]["reasoning"] == "anchor 52% | alpha 58%"


def test_no_api_key_fills_missing_reasoning_with_template(monkeypatch):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "")
    picks = [pick(reasoning=None)]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == template_reasoning(picks[0])
    assert result[0]["reasoning"].strip()


def test_no_api_key_fills_empty_string_reasoning(monkeypatch):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "")
    picks = [pick(reasoning="")]

    result = explain_picks(picks)

    assert result[0]["reasoning"].strip()


def test_no_api_key_never_constructs_client(monkeypatch):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "")

    def _boom():
        raise AssertionError("must not construct a client with no API key")

    monkeypatch.setattr(explainer_module, "_get_client", _boom)
    result = explain_picks([pick()])
    assert len(result) == 1


# ── helpers for LLM-path tests ──────────────────────────────────────────────

def _install_fake_llm(monkeypatch, text: str, captured: dict | None = None):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "dummy-key")

    class FakeMessages:
        def create(self, **kwargs):
            if captured is not None:
                captured["create_kwargs"] = kwargs
            return SimpleNamespace(content=[SimpleNamespace(text=text)])

    class FakeClient:
        messages = FakeMessages()

    monkeypatch.setattr(explainer_module, "_get_client", lambda: FakeClient())

    def fake_traced_generation(*, name, model, input_payload, metadata, call):
        if captured is not None:
            captured["name"] = name
            captured["model"] = model
            captured["input_payload"] = input_payload
        return call()

    monkeypatch.setattr(explainer_module, "traced_generation", fake_traced_generation)


# ── explain_picks: LLM path ─────────────────────────────────────────────────

def test_llm_sentence_prepended_keeping_facts(monkeypatch):
    sentence = "Cole dominates lefty-heavy lineups and the market has not adjusted."
    _install_fake_llm(monkeypatch, json.dumps([sentence]))
    picks = [pick(reasoning="anchor 52% | alpha 58% | blend 54%")]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == f"{sentence} [anchor 52% | alpha 58% | blend 54%]"


def test_llm_sentence_with_missing_facts_uses_template_as_facts(monkeypatch):
    sentence = "Sharp money moved this line overnight."
    _install_fake_llm(monkeypatch, json.dumps([sentence]))
    picks = [pick(reasoning=None)]

    result = explain_picks(picks)

    expected_facts = template_reasoning(picks[0])
    assert result[0]["reasoning"] == f"{sentence} [{expected_facts}]"


def test_one_call_with_correct_trace_name_model_and_max_tokens(monkeypatch):
    captured: dict = {}
    _install_fake_llm(monkeypatch, "{}", captured)

    explain_picks([pick()])

    assert captured["name"] == "pick-explainer"
    assert captured["model"] == explainer_module.SUBAGENT_MODEL
    assert captured["create_kwargs"]["max_tokens"] == 1024
    assert captured["create_kwargs"]["model"] == explainer_module.SUBAGENT_MODEL


def test_llm_payload_contains_pick_facts(monkeypatch):
    captured: dict = {}
    _install_fake_llm(monkeypatch, "{}", captured)

    explain_picks([pick()])

    content = captured["input_payload"]["messages"][0]["content"]
    assert "Yankees vs Red Sox" in content
    assert "Home ML" in content
    assert "-110" in content
    assert "0.58" in content


def test_response_length_mismatch_falls_back_for_every_pick(monkeypatch):
    # Positional matching can't safely align a response of the wrong length —
    # treated as a parse failure for the whole batch, not a per-pick miss.
    _install_fake_llm(monkeypatch, json.dumps(["one", "two"]))
    picks = [pick(reasoning="original facts")]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == "original facts"


def test_non_string_sentence_falls_back(monkeypatch):
    _install_fake_llm(monkeypatch, json.dumps([42]))
    picks = [pick(reasoning="original facts")]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == "original facts"


def test_prose_without_json_array_falls_back_to_template(monkeypatch):
    _install_fake_llm(monkeypatch, "I could not produce JSON today, sorry.")
    picks = [pick(reasoning=None)]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == template_reasoning(picks[0])


def test_json_object_response_falls_back(monkeypatch):
    # The old event-keyed {event: sentence} schema is no longer valid output —
    # a bare object (not a list) must fall back like any other malformed reply.
    _install_fake_llm(monkeypatch, json.dumps({"Yankees vs Red Sox": "not an array"}))
    picks = [pick(reasoning="original facts")]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == "original facts"


def test_malformed_json_falls_back_without_raising(monkeypatch):
    _install_fake_llm(monkeypatch, '["unterminated')
    picks = [pick(reasoning="original facts")]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == "original facts"


def test_client_exception_falls_back_with_warn(monkeypatch, capsys):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "dummy-key")

    def _boom():
        raise RuntimeError("network exploded")

    monkeypatch.setattr(explainer_module, "_get_client", _boom)
    picks = [pick(reasoning=None), pick(event="Cubs vs Cardinals", reasoning="kept facts")]

    result = explain_picks(picks)

    assert len(result) == 2
    assert result[0]["reasoning"] == template_reasoning(picks[0])
    assert result[1]["reasoning"] == "kept facts"
    assert "[WARN]" in capsys.readouterr().out


def test_json_array_embedded_in_prose_is_parsed(monkeypatch):
    sentence = "Value comes from the scratched opposing starter."
    text = f'Here you go:\n{json.dumps([sentence])}\nHope that helps.'
    _install_fake_llm(monkeypatch, text)
    picks = [pick(reasoning="facts")]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == f"{sentence} [facts]"


def test_duplicate_event_picks_each_keep_their_own_sentence(monkeypatch):
    # Regression: two picks under the same event (e.g. two F1 podium props on
    # the same race, both event="Belgian Grand Prix 2026") must never have one
    # pick's sentence silently applied to the other. Positional matching is
    # the fix — dict-by-event matching collided here in production.
    sentence_a = "Russell is the safer podium price given constructor form."
    sentence_b = "Hamilton has historically thrived on this circuit."
    _install_fake_llm(monkeypatch, json.dumps([sentence_a, sentence_b]))
    picks = [
        pick(event="Belgian Grand Prix 2026", selection="Russell Top 3", reasoning="facts A"),
        pick(event="Belgian Grand Prix 2026", selection="Hamilton Top 3", reasoning="facts B"),
    ]

    result = explain_picks(picks)

    assert result[0]["reasoning"] == f"{sentence_a} [facts A]"
    assert result[1]["reasoning"] == f"{sentence_b} [facts B]"


# ── invariants: never drop, never reorder, never alter numbers, no mutation ─

def _three_picks() -> list[dict]:
    return [
        pick(event="Game A", reasoning="facts A"),
        pick(event="Game B", reasoning=None),
        pick(event="Game C", reasoning="facts C"),
    ]


def test_never_drops_or_reorders_picks_llm_path(monkeypatch):
    _install_fake_llm(
        monkeypatch, json.dumps(["sentence A", "sentence B", "sentence C"])
    )
    picks = _three_picks()

    result = explain_picks(picks)

    assert [p["event"] for p in result] == ["Game A", "Game B", "Game C"]


def test_never_drops_or_reorders_picks_no_key_path(monkeypatch):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "")
    picks = _three_picks()

    result = explain_picks(picks)

    assert [p["event"] for p in result] == ["Game A", "Game B", "Game C"]


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
def test_numeric_fields_never_altered_llm_path(monkeypatch, field):
    _install_fake_llm(monkeypatch, json.dumps(["s", "s", "s"]))
    picks = _three_picks()
    before = [p[field] for p in picks]

    result = explain_picks(picks)

    assert [p[field] for p in result] == before


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
def test_numeric_fields_never_altered_no_key_path(monkeypatch, field):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "")
    picks = _three_picks()
    before = [p[field] for p in picks]

    result = explain_picks(picks)

    assert [p[field] for p in result] == before


@pytest.mark.parametrize("field", NUMERIC_FIELDS)
def test_numeric_fields_never_altered_on_failure(monkeypatch, field):
    monkeypatch.setattr(explainer_module, "ANTHROPIC_API_KEY", "dummy-key")

    def _boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(explainer_module, "_get_client", _boom)
    picks = _three_picks()
    before = [p[field] for p in picks]

    result = explain_picks(picks)

    assert [p[field] for p in result] == before


def test_input_picks_are_not_mutated(monkeypatch):
    _install_fake_llm(monkeypatch, json.dumps(["new sentence", "s", "s"]))
    picks = _three_picks()
    original_reasoning_a = picks[0]["reasoning"]

    explain_picks(picks)

    assert picks[0]["reasoning"] == original_reasoning_a
    assert "reasoning" not in picks[1]  # missing key stays missing on the input
