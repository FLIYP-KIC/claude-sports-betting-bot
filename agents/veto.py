"""Haiku veto sweep — structured news/lineup risk flags (Phase 2, T2.5).

Plan decision D3: LLMs are out of the probability path. This module's model
call NEVER prices anything — it only screens today's headlines for concrete,
material availability/context risks (scratched starter, star ruled out,
severe weather, postponement) and returns structured flags:

    [{"event": "<exact event string>", "action": "veto"|"note", "reason": "..."}]

`run_veto_sweep()` fails OPEN: any API/parse failure returns [] so a broken
screener can never block picks. `apply_vetoes()` is a pure function that
applies the flags to candidate picks post-gate, pre-selection.
"""
from __future__ import annotations

import json

import anthropic

from agents.tracing import traced_generation
from config import ANTHROPIC_API_KEY, SUBAGENT_MODEL

_client: anthropic.Anthropic | None = None

_MAX_TOKENS = 512
_VALID_ACTIONS = frozenset({"veto", "note"})

# NOTE: JSON braces are doubled ({{ }}) so VETO_SYSTEM.format(sport=...)
# renders them as literal braces in the prompt.
VETO_SYSTEM = (
    "You are a {sport} news screener for a betting pipeline. You receive "
    "today's events and recent headlines. Flag ONLY concrete, material "
    "availability/context risks (scratched starter, star ruled out, bullpen "
    "game announced, severe weather, postponement risk). Output ONLY a JSON "
    'array: [{{"event": "<exact event string from the list>", '
    '"action": "veto"|"note", "reason": "<one sentence>"}}]. '
    "Empty array if nothing material. "
    "Never comment on odds, probabilities, or value."
)


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def run_veto_sweep(sport: str, events: list[str], headlines: list[str]) -> list[dict]:
    """One Haiku call screening `headlines` for material risks to `events`.

    Returns a list of validated flag dicts. Guard clauses return [] with no
    client construction when there is no API key, no events, or no headlines.
    Any failure (network, malformed JSON) also returns [] — fail open, a
    broken screener must never block picks.
    """
    if not ANTHROPIC_API_KEY or not events or not headlines:
        return []

    system = VETO_SYSTEM.format(sport=sport.upper())
    user_message = f"""Today's {sport.upper()} events:
{json.dumps(list(events), indent=2)}

Recent headlines:
{json.dumps(list(headlines), indent=2)}

Flag material availability/context risks only. Return JSON array only."""

    try:
        client = _get_client()
        messages = [{"role": "user", "content": user_message}]
        response = traced_generation(
            name=f"{sport}-veto-sweep",
            model=SUBAGENT_MODEL,
            input_payload={"system": system, "messages": messages},
            metadata={"sport": sport, "agent": "veto_sweep"},
            call=lambda: client.messages.create(
                model=SUBAGENT_MODEL,
                max_tokens=_MAX_TOKENS,
                system=system,
                messages=messages,
            ),
        )
        text = response.content[0].text.strip()
        start = text.find("[")
        if start == -1:
            # No array block at all — treat as "nothing material".
            return []
        end = text.rfind("]") + 1
        snippet = text[start:end] if end > start else text[start:]
        parsed = json.loads(snippet)  # malformed → JSONDecodeError → fail open
        if not isinstance(parsed, list):
            return []
        return _validate_flags(parsed, events)
    except Exception as e:  # noqa: BLE001 — fail open by design (D3)
        print(f"[WARN] {sport} veto sweep error: {e} — no vetoes applied (fail open)")
        return []


def _validate_flags(parsed: list, events: list[str]) -> list[dict]:
    """Keep only well-formed entries: dict, exact event match, valid action."""
    event_set = set(events)
    flags: list[dict] = []
    for entry in parsed:
        if not isinstance(entry, dict):
            continue
        if entry.get("event") not in event_set:
            continue
        if entry.get("action") not in _VALID_ACTIONS:
            continue
        flags.append(entry)
    return flags


def apply_vetoes(
    candidates: list[dict], vetoes: list[dict]
) -> tuple[list[dict], int, list[str]]:
    """Apply veto/note flags to candidate picks. Pure function — no I/O.

    Matching is on candidate["event"] == veto["event"]:
      - action == "veto": candidate is removed
      - action == "note": candidate kept; " | note: {reason}" appended to
        its "reasoning" (on a copy — inputs are never mutated)

    Returns (kept, vetoed_count, messages) where messages are human-readable
    lines like "VETO Tigers vs Royals — scheduled starter scratched".
    Flags with no matching candidate are ignored.
    """
    if not candidates:
        return [], 0, []

    by_event: dict[str, list[dict]] = {}
    for veto in vetoes:
        if not isinstance(veto, dict):
            continue
        event = veto.get("event")
        if isinstance(event, str):
            by_event.setdefault(event, []).append(veto)

    kept: list[dict] = []
    vetoed_count = 0
    messages: list[str] = []

    for cand in candidates:
        matches = by_event.get(cand.get("event"), [])
        veto_hits = [m for m in matches if m.get("action") == "veto"]
        note_hits = [m for m in matches if m.get("action") == "note"]

        if veto_hits:
            reason = str(veto_hits[0].get("reason") or "no reason given")
            vetoed_count += 1
            messages.append(f"VETO {cand.get('event')} — {reason}")
            continue

        if note_hits:
            updated = dict(cand)  # never mutate the caller's dict
            reasoning = str(updated.get("reasoning") or "")
            for note in note_hits:
                reason = str(note.get("reason") or "no reason given")
                reasoning = f"{reasoning} | note: {reason}" if reasoning else f"note: {reason}"
                messages.append(f"NOTE {cand.get('event')} — {reason}")
            updated["reasoning"] = reasoning
            kept.append(updated)
            continue

        kept.append(cand)

    return kept, vetoed_count, messages
