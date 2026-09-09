"""Deterministic decision gate — Phase 2 (T2.3) of Anchor + Alpha + Gate.

Pure math, no I/O, no LLM. Given a coherent OddsGame and the final blended
home win probability, emit orchestrator-schema candidate dicts for any side
whose edge clears BOTH gates at its best executable price:

    EV gate:    calculate_ev(p, best_odds)        >= DECISION_MIN_EV
    Kelly gate: kelly_fraction(p, best_odds)/4    >= MIN_UNIT_PCT

The Kelly gate mirrors analysis.bankroll.size_bet's sub-floor drop rule
(quarter-Kelly stakes under 1% of bankroll are dropped, never floored up), so
nothing this module emits can later die as a $0 stake in the orchestrator.

This replaces the LLM-invented ``model_win_prob``/``ev`` numbers that caused
the original circularity bug — see tests/test_planted_edge_e2e.py for the
regression test that locks the fix.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from analysis.bankroll import kelly_fraction
from analysis.edge import american_to_decimal, calculate_ev
from config import DECISION_MIN_EV, MIN_UNIT_PCT

if TYPE_CHECKING:  # OddsGame is only needed for type hints; keep analysis
    from pipeline.odds import OddsGame  # free of pipeline imports at runtime.

# Quarter Kelly — matches the kelly_fraction_cap=0.25 default that
# analysis.bankroll.size_bet uses when the orchestrator sizes the bet, so the
# gate here and the sizing there agree on what "too small to bet" means.
QUARTER_KELLY_MULT = 0.25


def required_ev(american_odds: int | float) -> float:
    """The EV a side must clear at ``american_odds`` to be emitted at all.

    THE ADVERTISED GATE IS NOT THE REAL ONE. ``config.DECISION_MIN_EV`` reads
    3%, but the gate also requires quarter-Kelly >= ``MIN_UNIT_PCT``, and
    quarter-Kelly is ``EV / (4b)``. So the stake floor silently imposes
    ``EV >= 4b * MIN_UNIT_PCT``, which is 4.0% at +100, 6.4% at +160 and 8.0%
    at +200 — several times what anyone reads off the config, and steepest
    exactly where the model's edges skew (underdogs).

    Measured 2026-09-07: the best EV across all 10 MLB picks ever shipped is
    4.90%, so under this rule no price longer than about **+122** has ever
    been reachable. That is a real policy — the floor being the quality gate
    is stated at config.py:30 — but it was an invisible one, inferable only by
    composing two constants. This function is that bar, named:

        required_ev = max(DECISION_MIN_EV, 4b * MIN_UNIT_PCT)

    Behaviour is unchanged. ``ev >= DECISION_MIN_EV and qKelly >= MIN_UNIT_PCT``
    is exactly ``ev >= required_ev(odds)`` for every price and every EV — swept
    and pinned in tests/test_decision.py. The point is visibility, not motion.
    """
    b = american_to_decimal(american_odds) - 1.0
    return max(DECISION_MIN_EV, 4.0 * b * MIN_UNIT_PCT)


@dataclass(frozen=True)
class Rejection:
    """One side that was priced but not emitted, and which gate stopped it.

    The gate used to discard silently. That made a run digest render
    "0 dropped EV-floor, 0 dropped $0-stake" on a day when a +4.4% EV bet had
    just been killed by the 1% stake floor — a confident zero that reads as
    "nothing was close" when something was. These carry the numbers back up so
    the digest can name the real cause.

    ``reason`` is one of:
      ``"ev_gate"``     — EV < DECISION_MIN_EV. The advertised gate did it.
      ``"stake_floor"`` — EV cleared, but quarter-Kelly < MIN_UNIT_PCT. Because
                          quarter-Kelly is ``EV / (4b)``, this band only exists
                          at long prices: it needs ``EV >= 4b * MIN_UNIT_PCT``,
                          i.e. 4.0% at +100 and 6.4% at +160.
    """

    selection: str
    american_odds: int
    model_win_prob: float
    ev: float
    quarter_kelly: float
    reason: str
    reasoning: str


def evaluate_moneyline_detailed(
    sport: str,
    game: "OddsGame",
    p_home_final: float,
    facts: str = "",
) -> tuple[list[dict], list[Rejection]]:
    """Gate both moneyline sides of one game at their best executable prices.

    Args:
        sport: lowercase sport key ("mlb") — passed through to the candidate.
        game: OddsGame with coherent per-book h2h quotes. Both ``best_home``
            and ``best_away`` must exist, else no candidates.
        p_home_final: final blended home win probability; the away side is
            evaluated at ``1 - p_home_final``.
        facts: structured context prefix for the reasoning string
            (see evaluate_game).

    Returns:
        ``(candidates, rejections)``. ``candidates`` holds 0 or 1
        orchestrator-schema dicts — never 2: a single probability cannot make
        both sides +EV unless the books' best prices imply a free arbitrage,
        and even then only the higher-EV side is emitted (defensive rule,
        unit-tested). ``rejections`` holds one ``Rejection`` per priced side
        that a gate stopped, so callers can report WHICH gate did it. The
        arbitrage de-dup above is not a gate and is not counted as one.
    """
    best_home = game.best_home
    best_away = game.best_away
    if not best_home or not best_away:
        return [], []

    sides = (
        (game.home_team, p_home_final, best_home),
        (game.away_team, 1.0 - p_home_final, best_away),
    )

    candidates: list[dict] = []
    rejections: list[Rejection] = []
    for team, p, (book, odds) in sides:
        ev = calculate_ev(p, odds)
        quarter_kelly = kelly_fraction(p, odds) * QUARTER_KELLY_MULT
        if ev < required_ev(odds):
            # Order matters: a side failing BOTH is an EV failure, not a
            # stake-floor one. Blaming the floor for a -3% EV side would
            # manufacture evidence for lowering it.
            reason = "ev_gate" if ev < DECISION_MIN_EV else "stake_floor"
            rejections.append(Rejection(
                selection=f"{team} ML",
                american_odds=int(odds),
                model_win_prob=round(p, 4),
                ev=ev,
                quarter_kelly=quarter_kelly,
                reason=reason,
                reasoning=facts,
            ))
        else:
            candidates.append({
                "sport": sport,
                "event": f"{game.home_team} vs {game.away_team}",
                "bet_type": "moneyline",
                "selection": f"{team} ML",
                "american_odds": int(odds),
                "model_win_prob": round(p, 4),
                "ev": round(ev, 4),
                "sportsbook": book,
                "reasoning": facts + f" | EV {ev:+.1%} at {odds} ({book})",
            })

    if len(candidates) > 1:
        # Both sides passing means the best prices across books gift a free
        # arbitrage against our single p — a frankenmarket that Phase 1's
        # coherence gates should make impossible. Emit only the stronger side.
        candidates = [max(candidates, key=lambda c: c["ev"])]
    return candidates, rejections


def evaluate_moneyline(
    sport: str,
    game: "OddsGame",
    p_home_final: float,
    facts: str = "",
) -> list[dict]:
    """Candidates only — the pre-existing signature, unchanged for callers
    that do not report rejections."""
    return evaluate_moneyline_detailed(sport, game, p_home_final, facts)[0]


def evaluate_game_detailed(
    sport: str,
    game: "OddsGame",
    p_final_home: float,
    p_anchor_home: float | None = None,
    alpha_home: float | None = None,
    alpha_raw_home: float | None = None,
) -> tuple[list[dict], list[Rejection]]:
    """Build the anchor/alpha/blend facts string, then gate the moneyline.

    The facts land in each candidate's ``reasoning`` so every pick (and the
    Telegram card downstream) shows exactly why the model disagreed with the
    market: "anchor 49.1% | alpha 71.8% | blend 55.1% | EV +10.2% at 100
    (fanduel)". An abstaining alpha renders as "alpha abstain".

    Args:
        alpha_home: the alpha actually blended — post-calibration when a map
            is shipped.
        alpha_raw_home: the model's pre-calibration output. When it differs
            from ``alpha_home`` the facts render "alpha 71.8%->64.2%", so a
            pick stays auditable: without it, a calibrated number would be
            indistinguishable from a raw one after the fact.

    Totals markets are deliberately not evaluated here — Phase 5 (plan §4).
    """
    anchor_txt = f"{p_anchor_home:.1%}" if p_anchor_home is not None else "n/a"
    if alpha_home is None:
        alpha_txt = "abstain"
    elif alpha_raw_home is not None and f"{alpha_raw_home:.1%}" != f"{alpha_home:.1%}":
        alpha_txt = f"{alpha_raw_home:.1%}->{alpha_home:.1%}"
    else:
        alpha_txt = f"{alpha_home:.1%}"
    facts = f"anchor {anchor_txt} | alpha {alpha_txt} | blend {p_final_home:.1%}"
    return evaluate_moneyline_detailed(sport, game, p_final_home, facts)


def evaluate_game(
    sport: str,
    game: "OddsGame",
    p_final_home: float,
    p_anchor_home: float | None = None,
    alpha_home: float | None = None,
    alpha_raw_home: float | None = None,
) -> list[dict]:
    """Candidates only — the pre-existing signature, unchanged."""
    return evaluate_game_detailed(
        sport, game, p_final_home, p_anchor_home, alpha_home, alpha_raw_home,
    )[0]
