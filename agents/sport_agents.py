from __future__ import annotations
import json
import anthropic
from config import ANTHROPIC_API_KEY, SUBAGENT_MODEL
from agents.prompts import SPORT_AGENT_SYSTEM, SPORT_CONTEXTS
from agents.tracing import traced_generation

_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def run_sport_agent(sport: str, data_payload: dict) -> list[dict]:
    """Run a sport-specific Claude sub-agent. Returns list of candidate picks."""
    if not ANTHROPIC_API_KEY:
        return []

    system = SPORT_AGENT_SYSTEM.format(sport=sport.upper())
    context = SPORT_CONTEXTS.get(sport, "")
    user_message = f"""{context}

Today's data for {sport.upper()}:
{json.dumps(data_payload, indent=2, default=str)}

Identify the strongest betting opportunities. Return JSON array only."""

    try:
        client = _get_client()
        messages = [{"role": "user", "content": user_message}]
        response = traced_generation(
            name=f"{sport}-sport-agent",
            model=SUBAGENT_MODEL,
            input_payload={"system": system, "messages": messages},
            metadata={"sport": sport, "agent": "sport_agent"},
            call=lambda: client.messages.create(
                model=SUBAGENT_MODEL,
                max_tokens=2048,  # 1024 truncated F1's verbose JSON mid-array (2026-07-17 09:00 run)
                system=system,
                messages=messages,
            ),
        )
        text = response.content[0].text.strip()
        start = text.find("[")
        end = text.rfind("]") + 1
        if start == -1 or end == 0:
            return []
        return json.loads(text[start:end])
    except (anthropic.APIError, json.JSONDecodeError, IndexError, Exception) as e:
        print(f"[WARN] {sport} agent error: {e}")
        return []


def run_all_sport_agents(data_by_sport: dict[str, dict]) -> dict[str, list[dict]]:
    """Run sub-agents for each sport that has data today. Returns picks keyed by sport."""
    results = {}
    for sport, payload in data_by_sport.items():
        if payload:
            print(f"  [{sport.upper()}] Running sub-agent...")
            picks = run_sport_agent(sport, payload)
            results[sport] = picks
            print(f"  [{sport.upper()}] {len(picks)} candidates found")
    return results
