"""Daily pick orchestration — deterministic funnel with optional LLM selection.

Phase 2 (T2.7, plan decision D3): the deterministic path (drawdown halt ->
$0-stake drop -> odds band -> apply_caps) is the DEFAULT. The legacy Opus
prompt path runs only when the env var ORCHESTRATOR_LLM == "1" (read at call
time inside orchestrate_daily_picks), retained for A/B comparison.
"""
from __future__ import annotations
import json
import os
from typing import TYPE_CHECKING
import anthropic
from config import (
    ANTHROPIC_API_KEY,
    ORCHESTRATOR_MODEL,
    STARTING_BANKROLL,
    odds_band_for,
    MAX_PICKS_PER_SPORT,
    MAX_PICKS_PER_DAY,
    MAX_DAILY_EXPOSURE_PCT,
    DECISION_MIN_EV,
)
from agents.prompts import ORCHESTRATOR_SYSTEM
from agents.tracing import traced_generation
from analysis.bankroll import BankrollState, is_drawdown_halted, size_bet
from analysis.edge import calculate_ev
from tracker.database import get_performance_summary

if TYPE_CHECKING:
    from pipeline.run_report import RunReport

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


def _pick_ev(pick: dict) -> float | None:
    """Best-effort EV extraction for report bookkeeping. None if missing/invalid."""
    try:
        return float(pick.get("ev"))
    except (TypeError, ValueError):
        return None


def _record_rejected(report: "RunReport | None", sport: str, pick: dict) -> None:
    """Track the highest EV among candidates dropped at any funnel stage
    (zero-stake or odds-band) for this sport, so a zero-pick sport can still
    report its closest miss."""
    if report is None:
        return
    ev = _pick_ev(pick)
    if ev is None:
        return
    sr = report.sport(sport)
    if sr.best_rejected_ev is None or ev > sr.best_rejected_ev:
        sr.best_rejected_ev = ev


def orchestrate_daily_picks(
    all_candidate_picks: dict[str, list[dict]],
    current_bankroll: float,
    report: "RunReport | None" = None,
) -> list[dict]:
    """
    Final pick selection. Deterministic by default: drawdown halt, $0-stake
    drop, odds-band filter, then apply_caps. When the ORCHESTRATOR_LLM env
    var is "1" (read at call time, not import time), the legacy Claude-opus
    selection prompt runs instead, with all of its original fallbacks.

    `report` is optional Phase 0 instrumentation (see pipeline/run_report.py):
    when provided, per-sport dropped_zero_stake, dropped_odds_band,
    final_picks, and best_rejected_ev counters are recorded as candidates
    move through the funnel. Omitting it preserves prior behavior exactly.
    """
    llm_selection = os.getenv("ORCHESTRATOR_LLM", "") == "1"
    state = BankrollState(current=current_bankroll, starting=STARTING_BANKROLL)

    if is_drawdown_halted(state):
        print(f"[HALT] Drawdown {state.drawdown:.1%} exceeds stop-loss threshold. No picks today.")
        return []

    flat_picks = []
    for sport, picks in all_candidate_picks.items():
        for pick in picks:
            try:
                win_prob = float(pick.get("model_win_prob", 0.5))
                odds = int(pick.get("american_odds", -110))
                enriched = dict(pick)
                enriched["sport"] = sport

                # RECOMPUTE EV from (win_prob, odds) — never trust a
                # candidate's self-reported "ev". Legacy-path (Haiku) sports
                # emit hallucinated ev fields that can contradict their own
                # win_prob: the 2026-07-17 live run shipped an "EV -2.4%"
                # soccer pick whose stated 48% @ +120 actually computes to
                # +5.6%. Engine (MLB) candidates are unaffected — their ev
                # is already this exact computation (analysis/decision.py).
                enriched["ev"] = round(calculate_ev(win_prob, odds), 4)

                # Uniform EV floor: the same DECISION_MIN_EV gate the MLB
                # engine applies, now enforced for EVERY candidate at
                # selection. The old Opus prompt said "never recommend
                # negative EV"; the deterministic path must say it in code.
                if enriched["ev"] < DECISION_MIN_EV:
                    if report is not None:
                        report.sport(sport).dropped_ev_floor += 1
                    _record_rejected(report, sport, enriched)
                    continue

                dollars = size_bet(
                    win_prob=win_prob,
                    american_odds=odds,
                    state=state,
                )
                enriched["recommended_dollars"] = dollars
                if dollars <= 0.0:
                    # Sub-floor (or no-edge) Kelly stake — drop before selection
                    # rather than forwarding a $0 "pick" downstream.
                    if report is not None:
                        report.sport(sport).dropped_zero_stake += 1
                    _record_rejected(report, sport, enriched)
                    continue
                flat_picks.append(enriched)
            except (KeyError, TypeError, ValueError):
                continue

    if not flat_picks:
        print("[INFO] No candidate picks from any sport agent today.")
        return []

    # Apply odds range cap: reject anything outside each sport's configured band
    before_band = flat_picks
    flat_picks = filter_picks_by_odds_range(flat_picks)
    if report is not None and len(flat_picks) != len(before_band):
        kept_ids = {id(p) for p in flat_picks}
        for p in before_band:
            if id(p) not in kept_ids:
                sport = str(p.get("sport", "")).lower()
                report.sport(sport).dropped_odds_band += 1
                _record_rejected(report, sport, p)

    if not flat_picks:
        print("[INFO] All candidates filtered out by odds range cap.")
        return []

    def _finalize(result: list[dict]) -> list[dict]:
        if report is not None:
            for p in result:
                sport = str(p.get("sport", "")).lower()
                report.sport(sport).final_picks += 1
        return result

    if not llm_selection:
        # Phase 2 default (T2.7/D3): selection is pure math — no model call.
        print("[INFO] Deterministic selection (ORCHESTRATOR_LLM off)")
        return _finalize(apply_caps(flat_picks, current_bankroll))

    # ── Legacy LLM selection path (ORCHESTRATOR_LLM=1 only) ─────────────────
    if not ANTHROPIC_API_KEY:
        print("[WARN] ANTHROPIC_API_KEY not set — returning top candidates by EV")
        return _finalize(apply_caps(flat_picks, current_bankroll))

    perf = get_performance_summary()
    bankroll_context = {
        "current_bankroll": round(current_bankroll, 2),
        "starting_bankroll": STARTING_BANKROLL,
        "drawdown_pct": round(state.drawdown * 100, 1),
        "total_bets_graded": perf.get("total_bets", 0),
        "roi_pct": round(perf.get("roi_pct", 0), 1),
        "win_rate_pct": round(perf.get("win_rate", 0), 1),
        "max_daily_exposure_dollars": round(current_bankroll * MAX_DAILY_EXPOSURE_PCT, 2),
    }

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
            return _finalize(apply_caps(flat_picks, current_bankroll))
        selected = json.loads(text[start:end])
        return _finalize(apply_caps(selected, current_bankroll))
    except (anthropic.APIError, json.JSONDecodeError, Exception) as e:
        print(f"[WARN] Orchestrator error: {e} — returning top candidates directly")
        return _finalize(apply_caps(flat_picks, current_bankroll))
