"""Pick explainer — prose reasoning for the Telegram card (Phase 2, T2.6).

Plan decision D3: LLMs are out of the probability path. This module's single
model call turns final picks' structured facts into one human sentence each;
it NEVER changes a number, NEVER drops or reorders picks, and NEVER raises.
On any failure it falls back to a deterministic template built from the
pick's own numeric facts.

Sentences are matched back to picks by POSITION (a JSON array, same order and
length as the input), not by event name. An earlier event-keyed design broke
the first time two picks shared an event string — e.g. two F1 podium props
under the same race both key as "Belgian Grand Prix 2026" — which silently
clobbers one pick's sentence onto the other in any dict keyed by event.
Positional matching can't collide, and a length mismatch is treated as a
parse failure (template fallback for every pick) rather than guessed at.
"""
from __future__ import annotations

import json

import anthropic

from agents.tracing import traced_generation
from analysis.edge import implied_prob_from_american
from config import ANTHROPIC_API_KEY, SUBAGENT_MODEL

_client: anthropic.Anthropic | None = None

_MAX_TOKENS = 1024

EXPLAINER_SYSTEM = (
    "You are a sports betting explainer. You receive a JSON array of final "
    "picks, each with structured numeric facts (event, selection, odds, "
    "model win probability, EV, reasoning facts). Write ONE plain-English "
    "sentence per pick explaining why the bet has value, grounded ONLY in "
    "the provided facts. Never invent statistics, never change any number, "
    "never add or remove picks. Multiple picks may share the same event "
    "(e.g. two props on the same race or game) — treat each list entry as "
    "independent. "
    "Output ONLY a JSON array of strings, the SAME LENGTH and SAME ORDER as "
    "the input array — one sentence per pick, positionally matched: "
    '["<sentence for pick 0>", "<sentence for pick 1>", ...]. '
    "No prose outside the JSON."
)


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def template_reasoning(pick: dict) -> str:
    """Deterministic reasoning string from a pick's numeric facts. Never raises.

    Format: "{selection} @ {odds}: model {p:.1%} vs break-even {implied:.1%},
    EV {ev:+.1%}" where break-even = 1 / decimal odds.
    """
    selection = str(pick.get("selection") or pick.get("event") or "pick")
    odds_raw = pick.get("american_odds")
    try:
        odds = int(odds_raw)
        model_win_prob = float(pick.get("model_win_prob", 0.5))
        ev = float(pick.get("ev", 0.0))
        implied = implied_prob_from_american(odds)
        return (
            f"{selection} @ {odds}: model {model_win_prob:.1%} "
            f"vs break-even {implied:.1%}, EV {ev:+.1%}"
        )
    except Exception:  # noqa: BLE001 — template must never raise
        return f"{selection} @ {odds_raw}: structured facts unavailable"


def _ensure_reasoning(pick: dict) -> dict:
    """Return `pick` with a guaranteed non-empty "reasoning" (copy on write)."""
    if str(pick.get("reasoning") or "").strip():
        return pick
    updated = dict(pick)
    updated["reasoning"] = template_reasoning(pick)
    return updated


def explain_picks(picks: list[dict]) -> list[dict]:
    """Render final picks' reasoning via one model call, template on failure.

    Guarantees (asserted by tests/test_explainer.py):
      - never raises; never drops or reorders picks
      - never alters any numeric field
      - every returned pick has a non-empty "reasoning"
      - inputs are never mutated (copies on write)

    With no ANTHROPIC_API_KEY the picks pass through with reasoning ensured.
    On success the model's sentence is prepended to the numeric facts:
    "{sentence} [{facts}]" — the facts string is the pick's existing
    reasoning, or the template when missing.
    """
    if not picks:
        return picks
    if not ANTHROPIC_API_KEY:
        return [_ensure_reasoning(p) for p in picks]

    try:
        facts_payload = [
            {
                "event": p.get("event"),
                "selection": p.get("selection"),
                "american_odds": p.get("american_odds"),
                "model_win_prob": p.get("model_win_prob"),
                "ev": p.get("ev"),
                "reasoning": p.get("reasoning"),
            }
            for p in picks
        ]
        user_message = f"""Final picks (structured facts):
{json.dumps(facts_payload, indent=2, default=str)}

Write one sentence per pick. Return the JSON object only."""

        client = _get_client()
        messages = [{"role": "user", "content": user_message}]
        response = traced_generation(
            name="pick-explainer",
            model=SUBAGENT_MODEL,
            input_payload={"system": EXPLAINER_SYSTEM, "messages": messages},
            metadata={"agent": "explainer", "pick_count": len(picks)},
            call=lambda: client.messages.create(
                model=SUBAGENT_MODEL,
                max_tokens=_MAX_TOKENS,
                system=EXPLAINER_SYSTEM,
                messages=messages,
            ),
        )
        text = response.content[0].text.strip()
        start = text.find("[")
        if start == -1:
            return [_ensure_reasoning(p) for p in picks]
        end = text.rfind("]") + 1
        snippet = text[start:end] if end > start else text[start:]
        sentences = json.loads(snippet)  # malformed → JSONDecodeError → fallback
        # Positional match only — a dict, wrong-length, or otherwise malformed
        # array can't be safely aligned to picks, so it's treated the same as
        # any other parse failure: template fallback for every pick, rather
        # than guessing at an alignment that risks misattributing reasoning.
        if not isinstance(sentences, list) or len(sentences) != len(picks):
            return [_ensure_reasoning(p) for p in picks]
        return [_merge_sentence(p, s) for p, s in zip(picks, sentences)]
    except Exception as e:  # noqa: BLE001 — explainer must never break picks
        print(f"[WARN] pick explainer error: {e} — using template reasoning")
        return [_ensure_reasoning(p) for p in picks]


def _merge_sentence(pick: dict, sentence: object) -> dict:
    """Prepend the model's sentence to the pick's numeric facts (copy on write)."""
    if not isinstance(sentence, str) or not sentence.strip():
        return _ensure_reasoning(pick)
    facts = str(pick.get("reasoning") or "").strip() or template_reasoning(pick)
    updated = dict(pick)
    updated["reasoning"] = f"{sentence.strip()} [{facts}]"
    return updated
