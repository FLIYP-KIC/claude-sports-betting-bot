"""T2.8 — planted-edge end-to-end regression test (pure Python, no network/LLM).

THE test that locks out the original zero-picks circularity bug class:
- a genuine, planted divergence between market and fundamentals MUST surface
  exactly one pick through anchor -> alpha -> blend -> gate -> orchestrator;
- neutral fundamentals MUST yield zero picks (the engine refuses to bet
  without real divergence — the property the old LLM-echo system violated);
- missing starter data MUST abstain to pure anchor, which can never clear the
  EV gate against the books' own prices.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from analysis.blend import logit_blend
from analysis.decision import evaluate_game
from analysis.mlb_alpha import mlb_alpha_prob
from config import BLEND_WEIGHTS
from pipeline.odds import BookQuote, OddsGame


def _game() -> OddsGame:
    """Two coherent books pricing an effective coin-flip (anchor ~= 49%)."""
    return OddsGame(
        game_id="e2e-1",
        sport_key="baseball_mlb",
        commence_time=datetime.now(timezone.utc) + timedelta(days=1),
        home_team="Detroit Tigers",
        away_team="Kansas City Royals",
        h2h=[
            BookQuote(book="draftkings", home_odds=-102, away_odds=-108),
            BookQuote(book="fanduel", home_odds=100, away_odds=-110),
        ],
    )


HOME_RECORD = {"w_pct": 0.58, "gp": 90}
AWAY_RECORD = {"w_pct": 0.42, "gp": 90}
GOOD_HOME_SP = {"fip": 3.10, "innings": 100.0}
WEAK_AWAY_SP = {"fip": 4.60, "innings": 95.0}
NEUTRAL_RECORD = {"w_pct": 0.500, "gp": 90}
NEUTRAL_SP = {"fip": 4.00, "innings": 100.0}


def _pipeline(game, home_rec, away_rec, home_sp, away_sp):
    anchor = game.consensus_home_prob
    alpha = mlb_alpha_prob(home_rec, away_rec, home_sp, away_sp)
    p_final = logit_blend(anchor, alpha, BLEND_WEIGHTS["mlb"])
    return anchor, alpha, p_final, evaluate_game(
        "mlb", game, p_final, p_anchor_home=anchor, alpha_home=alpha
    )


def test_planted_edge_yields_exactly_one_home_pick():
    game = _game()
    anchor, alpha, p_final, cands = _pipeline(
        game, HOME_RECORD, AWAY_RECORD, GOOD_HOME_SP, WEAK_AWAY_SP
    )

    assert anchor == pytest.approx(0.49, abs=0.01)      # market: coin flip
    assert alpha is not None and alpha > 0.58           # fundamentals: home strong
    assert alpha == pytest.approx(0.718, abs=0.005)
    assert 0.54 < p_final < 0.56                        # w=0.25 blend

    assert len(cands) == 1                              # exactly one pick
    pick = cands[0]
    assert pick["selection"] == "Detroit Tigers ML"
    assert pick["american_odds"] == 100                 # best executable price
    assert pick["sportsbook"] == "fanduel"
    assert pick["ev"] == pytest.approx(0.102, abs=0.01)
    assert "anchor" in pick["reasoning"] and "blend" in pick["reasoning"]


def test_planted_edge_survives_orchestrator_deterministically(monkeypatch):
    from agents import orchestrator

    # Deterministic default path (no LLM, no DB): flag off is the new default.
    monkeypatch.delenv("ORCHESTRATOR_LLM", raising=False)
    from pipeline.run_report import RunReport
    from datetime import date

    game = _game()
    *_, cands = _pipeline(game, HOME_RECORD, AWAY_RECORD, GOOD_HOME_SP, WEAK_AWAY_SP)
    report = RunReport(run_date=date.today(), mode="dry-run")

    final = orchestrator.orchestrate_daily_picks(
        {"mlb": cands}, current_bankroll=500.0, report=report
    )

    assert len(final) == 1
    assert final[0]["recommended_dollars"] > 0
    assert report.sport("mlb").final_picks == 1
    assert report.sport("mlb").dropped_zero_stake == 0


def test_neutral_fundamentals_yield_zero_picks():
    """No-edge honesty: near-market alpha must not manufacture a pick."""
    game = _game()
    anchor, alpha, p_final, cands = _pipeline(
        game, NEUTRAL_RECORD, dict(NEUTRAL_RECORD), NEUTRAL_SP, dict(NEUTRAL_SP)
    )

    assert alpha == pytest.approx(0.54, abs=0.001)      # HFA only
    assert 0.49 < p_final < 0.52
    assert cands == []


def test_missing_starter_abstains_to_anchor_and_no_pick():
    game = _game()
    anchor, alpha, p_final, cands = _pipeline(
        game, HOME_RECORD, AWAY_RECORD, GOOD_HOME_SP, {"fip": None, "innings": 95.0}
    )

    assert alpha is None                                # abstention contract
    assert p_final == anchor                            # blend passes anchor through
    assert cands == []                                  # anchor can't beat its own books
