from __future__ import annotations
import json
import anthropic
from config import (
    ANTHROPIC_API_KEY,
    ORCHESTRATOR_MODEL,
    STARTING_BANKROLL,
    odds_band_for,
    MAX_PICKS_PER_SPORT,
    MAX_PICKS_PER_DAY,
    MAX_DAILY_EXPOSURE_PCT,
)
from agents.prompts import ORCHESTRATOR_SYSTEM
from agents.tracing import traced_generation
from analysis.bankroll import BankrollState, is_drawdown_halted, size_bet
from tracker.database import get_performance_summary

_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def filter_picks_by_odds_range(picks: list[dict]) -> list[dict]:
    """Remove picks outside their sport's american-odds band (see config.odds_band_for)."""
    result = []
    for p in picks:
        try:
            odds = int(p.get("american_odds") or 0)
            lo, hi = odds_band_for(str(p.get("sport", "")))
            if lo <= odds <= hi:
                result.append(p)
        except (TypeError, ValueError):
            pass  # drop picks with non-numeric or missing odds
    return result


def apply_caps(picks: list[dict], bankroll: float) -> list[dict]:
    """Deterministically enforce per-sport count, per-day count, and exposure caps.

    Picks are ranked by EV (desc). Per-sport cap is applied first, then the
    global day cap, then the daily-exposure dollar cap (drop lowest-EV picks
    until total recommended_dollars fits MAX_DAILY_EXPOSURE_PCT of bankroll).
    """
    ranked = sorted(picks, key=lambda p: float(p.get("ev", 0)), reverse=True)

    per_sport: dict[str, int] = {}
    after_sport_cap: list[dict] = []
    for p in ranked:
        sport = str(p.get("sport", "")).lower()
        count = per_sport.get(sport, 0)
        if count >= MAX_PICKS_PER_SPORT:
            continue
        per_sport[sport] = count + 1
        after_sport_cap.append(p)

    capped = after_sport_cap[:MAX_PICKS_PER_DAY]

    exposure_limit = bankroll * MAX_DAILY_EXPOSURE_PCT
    selected: list[dict] = []
    running = 0.0
    for p in capped:  # already EV-desc, so we keep the strongest that fit
        dollars = float(p.get("recommended_dollars", 0) or 0)
        if running + dollars > exposure_limit:
            continue
        running += dollars
        selected.append(p)
    return selected


def orchestrate_daily_picks(
    all_candidate_picks: dict[str, list[dict]],
    current_bankroll: float,
) -> list[dict]:
    """
    Final pick selection. Applies bankroll rules, then asks Claude opus
    to choose the best 1-4 bets from all sport candidates.
    """
    state = BankrollState(current=current_bankroll, starting=STARTING_BANKROLL)

    if is_drawdown_halted(state):
        print(f"[HALT] Drawdown {state.drawdown:.1%} exceeds stop-loss threshold. No picks today.")
        return []

    perf = get_performance_summary()
    bankroll_context = {
        "current_bankroll": round(current_bankroll, 2),
        "starting_bankroll": STARTING_BANKROLL,
        "drawdown_pct": round(state.drawdown * 100, 1),
        "total_bets_graded": perf.get("total_bets", 0),
        "roi_pct": round(perf.get("roi_pct", 0), 1),
        "win_rate_pct": round(perf.get("win_rate", 0), 1),
        "max_daily_exposure_dollars": round(current_bankroll * 0.10, 2),
    }

    flat_picks = []
    for sport, picks in all_candidate_picks.items():
        for pick in picks:
            try:
                dollars = size_bet(
                    win_prob=float(pick.get("model_win_prob", 0.5)),
                    american_odds=int(pick.get("american_odds", -110)),
                    state=state,
                )
                enriched = dict(pick)
                enriched["recommended_dollars"] = dollars
                enriched["sport"] = sport
                flat_picks.append(enriched)
            except (KeyError, TypeError, ValueError):
                continue

    if not flat_picks:
        print("[INFO] No candidate picks from any sport agent today.")
        return []

    # Apply odds range cap: reject anything outside -150 to +200
    flat_picks = filter_picks_by_odds_range(flat_picks)
    if not flat_picks:
        print("[INFO] All candidates filtered out by odds range cap (-150 to +200).")
        return []

    if not ANTHROPIC_API_KEY:
        print("[WARN] ANTHROPIC_API_KEY not set — returning top candidates by EV")
        return apply_caps(flat_picks, current_bankroll)

    user_message = f"""Bankroll state:
{json.dumps(bankroll_context, indent=2)}

Candidate picks from all sport agents:
{json.dumps(flat_picks, indent=2, default=str)}

Select the best 1-4 picks. Return JSON array only."""

    try:
        client = _get_client()
        messages = [{"role": "user", "content": user_message}]
        response = traced_generation(
            name="daily-pick-orchestrator",
            model=ORCHESTRATOR_MODEL,
            input_payload={"system": ORCHESTRATOR_SYSTEM, "messages": messages},
            metadata={"agent": "orchestrator", "candidate_count": len(flat_picks)},
            call=lambda: client.messages.create(
                model=ORCHESTRATOR_MODEL,
                max_tokens=2048,
                system=ORCHESTRATOR_SYSTEM,
                messages=messages,
            ),
        )
        text = response.content[0].text.strip()
        start = text.find("[")
        end = text.rfind("]") + 1
        if start == -1 or end == 0:
            return apply_caps(flat_picks, current_bankroll)
        selected = json.loads(text[start:end])
        return apply_caps(selected, current_bankroll)
    except (anthropic.APIError, json.JSONDecodeError, Exception) as e:
        print(f"[WARN] Orchestrator error: {e} — returning top candidates directly")
        return apply_caps(flat_picks, current_bankroll)
