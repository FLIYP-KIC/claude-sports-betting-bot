"""Tests for analysis/decision.py — the deterministic gate (T2.3).

Pure math, no network, no LLM. Games are real pipeline.odds.OddsGame objects
built inline from coherent BookQuotes. Boundary cases pin BOTH gates:

  EV gate:    emit iff EV >= DECISION_MIN_EV (0.03) at the best price
  Kelly gate: emit iff quarter-Kelly >= MIN_UNIT_PCT (0.01)

The two gates bind at different odds: at short prices (-150) the EV gate binds
first; at even money (+100) the Kelly gate binds first. Both directions are
pinned below so neither gate can silently rot.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from analysis.bankroll import kelly_fraction
from analysis.decision import (
    QUARTER_KELLY_MULT,
    required_ev,
    evaluate_game,
    evaluate_game_detailed,
    evaluate_moneyline,
    evaluate_moneyline_detailed,
)
from analysis.edge import american_to_decimal, calculate_ev
from config import BLEND_WEIGHTS, DECISION_MIN_EV, MIN_UNIT_PCT
from pipeline.odds import BookQuote, OddsGame

HOME = "Detroit Tigers"
AWAY = "Kansas City Royals"


def make_game(quotes: list[BookQuote]) -> OddsGame:
    return OddsGame(
        game_id="decision-test",
        sport_key="baseball_mlb",
        commence_time=datetime.now(timezone.utc) + timedelta(hours=8),
        home_team=HOME,
        away_team=AWAY,
        h2h=quotes,
    )


@pytest.fixture
def even_game() -> OddsGame:
    # best_home = ("fanduel", +100); best_away = ("draftkings", -108)
    return make_game([
        BookQuote(book="draftkings", home_odds=-102, away_odds=-108),
        BookQuote(book="fanduel", home_odds=100, away_odds=-110),
    ])


# ── Config constants this gate depends on (load-bearing for wiring) ──────────

def test_phase2_config_constants():
    assert DECISION_MIN_EV == 0.03
    assert BLEND_WEIGHTS == {"mlb": 0.25}
    assert QUARTER_KELLY_MULT == 0.25


# ── Emission and schema ──────────────────────────────────────────────────────

def test_home_edge_emits_single_orchestrator_schema_candidate(even_game):
    result = evaluate_moneyline("mlb", even_game, 0.5512, facts="anchor 49.1%")

    assert len(result) == 1
    c = result[0]
    assert set(c) == {
        "sport", "event", "bet_type", "selection", "american_odds",
        "model_win_prob", "ev", "sportsbook", "reasoning",
    }
    assert c["sport"] == "mlb"
    assert c["event"] == f"{HOME} vs {AWAY}"
    assert c["bet_type"] == "moneyline"
    assert c["selection"] == f"{HOME} ML"
    assert c["american_odds"] == 100
    assert isinstance(c["american_odds"], int)
    assert c["model_win_prob"] == pytest.approx(0.5512)
    assert c["ev"] == pytest.approx(calculate_ev(0.5512, 100), abs=1e-4)
    assert c["sportsbook"] == "fanduel"  # best home price, not merely first book
    assert c["reasoning"].startswith("anchor 49.1% | EV +")
    assert "(fanduel)" in c["reasoning"]


def test_away_edge_emits_away_side_at_its_own_best_book():
    game = make_game([BookQuote(book="draftkings", home_odds=-250, away_odds=210)])

    result = evaluate_moneyline("mlb", game, 0.30)

    assert len(result) == 1
    c = result[0]
    assert c["selection"] == f"{AWAY} ML"
    assert c["american_odds"] == 210
    assert c["sportsbook"] == "draftkings"
    assert c["model_win_prob"] == pytest.approx(0.70)  # 1 - p_home
    assert c["ev"] == pytest.approx(calculate_ev(0.70, 210), abs=1e-4)


def test_rounding_of_model_win_prob_and_ev(even_game):
    result = evaluate_moneyline("mlb", even_game, 0.55123456)

    c = result[0]
    assert c["model_win_prob"] == round(0.55123456, 4)
    assert c["ev"] == round(calculate_ev(0.55123456, 100), 4)


# ── No edge / missing data ───────────────────────────────────────────────────

def test_coin_flip_probability_emits_nothing(even_game):
    # p=0.50 at +100 is exactly 0% EV; away side is negative EV at -108.
    assert evaluate_moneyline("mlb", even_game, 0.50) == []


def test_no_h2h_quotes_returns_empty():
    assert evaluate_moneyline("mlb", make_game([]), 0.60) == []


# ── EV gate boundary (binds at short odds where Kelly clears) ────────────────
#
# At -150 the EV gate crosses at p = (1 + DECISION_MIN_EV) / decimal_odds
# ~ 0.618, where quarter-Kelly ~ 1.125% already clears its floor — so these
# two tests isolate the EV gate. The crossing p is computed from the gate
# itself (not hardcoded) so float rounding can't flip which side of the
# boundary a literal lands on.

def _ev_gate_crossing_prob(american_odds: int) -> float:
    from analysis.edge import american_to_decimal
    return (1.0 + DECISION_MIN_EV) / american_to_decimal(american_odds)


def test_ev_at_gate_boundary_is_emitted():
    game = make_game([BookQuote(book="draftkings", home_odds=-150, away_odds=130)])
    p = _ev_gate_crossing_prob(-150) + 1e-9

    quarter = kelly_fraction(p, -150) * QUARTER_KELLY_MULT
    assert quarter >= MIN_UNIT_PCT  # precondition: isolates the EV gate

    result = evaluate_moneyline("mlb", game, p)

    assert len(result) == 1
    assert result[0]["ev"] == pytest.approx(DECISION_MIN_EV, abs=1e-6)


def test_ev_just_below_gate_is_dropped_even_when_kelly_clears():
    game = make_game([BookQuote(book="draftkings", home_odds=-150, away_odds=130)])
    p = _ev_gate_crossing_prob(-150) - 1e-9

    ev = calculate_ev(p, -150)
    quarter = kelly_fraction(p, -150) * QUARTER_KELLY_MULT
    assert ev < DECISION_MIN_EV       # the EV gate is what drops it...
    assert quarter >= MIN_UNIT_PCT    # ...not the Kelly gate

    assert evaluate_moneyline("mlb", game, p) == []


# ── Kelly gate boundary (binds at plus/even odds where EV clears) ────────────

def test_quarter_kelly_exactly_at_floor_is_emitted():
    # p=0.52 @ +100: quarter-Kelly = (2*0.52-1)/4 = 1.0% exactly; EV = 4%.
    game = make_game([BookQuote(book="fanduel", home_odds=100, away_odds=-110)])

    result = evaluate_moneyline("mlb", game, 0.52)

    assert len(result) == 1
    assert result[0]["ev"] == pytest.approx(0.04, abs=1e-9)


def test_quarter_kelly_below_floor_is_dropped_even_when_ev_clears():
    # p=0.5199 @ +100: EV = +3.98% (clears the EV gate) but quarter-Kelly
    # = 0.995% < 1% floor -> dropped. This is the sub-floor drop rule the
    # orchestrator also enforces via size_bet; the gate agrees with it.
    game = make_game([BookQuote(book="fanduel", home_odds=100, away_odds=-110)])

    ev = calculate_ev(0.5199, 100)
    quarter = kelly_fraction(0.5199, 100) * QUARTER_KELLY_MULT
    assert ev >= DECISION_MIN_EV      # the Kelly gate is what drops it...
    assert quarter < MIN_UNIT_PCT     # ...not the EV gate

    assert evaluate_moneyline("mlb", game, 0.5199) == []


# ── Defensive: both sides can never be emitted together ─────────────────────

def test_synthetic_arbitrage_emits_only_higher_ev_side():
    # Books gifting +150 home (book a) and +140 away (book b) make BOTH sides
    # +EV at p=0.5 — a free-arb frankenmarket that should be impossible after
    # Phase 1's coherence gates. The defensive rule: emit only the higher-EV
    # side, never both.
    game = make_game([
        BookQuote(book="booka", home_odds=150, away_odds=-200),
        BookQuote(book="bookb", home_odds=-200, away_odds=140),
    ])

    result = evaluate_moneyline("mlb", game, 0.50)

    assert len(result) == 1
    assert result[0]["selection"] == f"{HOME} ML"  # +150 side has higher EV
    assert result[0]["american_odds"] == 150


# ── evaluate_game: facts string then delegation ──────────────────────────────

def test_evaluate_game_builds_anchor_alpha_blend_facts(even_game):
    result = evaluate_game(
        "mlb", even_game, 0.5512, p_anchor_home=0.4907, alpha_home=0.7178,
    )

    assert len(result) == 1
    reasoning = result[0]["reasoning"]
    assert reasoning.startswith("anchor 49.1% | alpha 71.8% | blend 55.1% | EV +")
    assert "(fanduel)" in reasoning


def test_evaluate_game_marks_abstaining_alpha(even_game):
    result = evaluate_game(
        "mlb", even_game, 0.5512, p_anchor_home=0.4907, alpha_home=None,
    )

    assert len(result) == 1
    assert result[0]["reasoning"].startswith("anchor 49.1% | alpha abstain | blend 55.1%")


def test_evaluate_game_handles_missing_anchor(even_game):
    result = evaluate_game("mlb", even_game, 0.5512)

    assert len(result) == 1
    assert result[0]["reasoning"].startswith("anchor n/a | alpha abstain | blend 55.1%")


def test_evaluate_game_returns_empty_when_gates_fail(even_game):
    assert evaluate_game("mlb", even_game, 0.50, p_anchor_home=0.49, alpha_home=0.51) == []


def test_evaluate_game_sport_passthrough(even_game):
    result = evaluate_game("mlb", even_game, 0.5512, p_anchor_home=0.49, alpha_home=0.72)
    assert result[0]["sport"] == "mlb"


# ── evaluate_game: calibration is visible in the reasoning ───────────────────
#
# A calibrated alpha that silently replaced the raw one would make every pick
# unauditable after the fact — "why did the model say 64%?" has no answer if
# the reasoning only ever shows the post-calibration number.

def test_evaluate_game_shows_calibration_when_it_moves_alpha(even_game):
    result = evaluate_game(
        "mlb", even_game, 0.5512,
        p_anchor_home=0.4907, alpha_home=0.6421, alpha_raw_home=0.7178,
    )

    assert len(result) == 1
    assert result[0]["reasoning"].startswith(
        "anchor 49.1% | alpha 71.8%->64.2% | blend 55.1%"
    )


def test_evaluate_game_omits_arrow_when_calibration_is_identity(even_game):
    """No shipped map means alpha_raw == alpha; don't clutter every pick."""
    result = evaluate_game(
        "mlb", even_game, 0.5512,
        p_anchor_home=0.4907, alpha_home=0.7178, alpha_raw_home=0.7178,
    )

    assert result[0]["reasoning"].startswith("anchor 49.1% | alpha 71.8% | blend 55.1%")


def test_evaluate_game_abstention_ignores_raw_alpha(even_game):
    """An abstaining alpha stays 'abstain' — there is nothing to calibrate."""
    result = evaluate_game(
        "mlb", even_game, 0.5512,
        p_anchor_home=0.4907, alpha_home=None, alpha_raw_home=None,
    )

    assert result[0]["reasoning"].startswith("anchor 49.1% | alpha abstain | blend 55.1%")


# ── Rejection reporting (drought fix) ────────────────────────────────────────
#
# The gate used to discard silently, so the run digest rendered
# "0 dropped EV-floor, 0 dropped $0-stake" on a day when a +4.4% EV bet had
# just been killed by the 1% stake floor. Every value below is derived by hand
# from the identity the gate actually uses:
#
#     EV        = p*b - (1-p)          b = decimal payout - 1
#     qKelly    = EV / (4b)
#     stake floor passes  iff  EV >= 4b * MIN_UNIT_PCT
#
# so a side is "stake_floor"-rejected exactly when EV >= DECISION_MIN_EV but
# EV < 4b*MIN_UNIT_PCT — the band that only exists at long prices.

def _dog_game(dog_price: int, fav_price: int) -> OddsGame:
    """One book, so best_away is exactly `dog_price` and best_home `fav_price`."""
    return make_game([BookQuote(book="fanduel", home_odds=fav_price, away_odds=dog_price)])


def test_stake_floor_rejection_is_reported_with_ev_and_kelly():
    # The measured 2026-08-24 case: dog at +160, p=0.401.
    #   b = 1.60
    #   EV = 0.401*1.60 - 0.599 = +0.0426   -> clears DECISION_MIN_EV (0.03)
    #   qK = 0.0426 / 6.40     =  0.006656  -> under MIN_UNIT_PCT (0.01)
    game = _dog_game(dog_price=160, fav_price=-200)
    cands, rejects = evaluate_moneyline_detailed("mlb", game, p_home_final=0.599)

    assert cands == []
    dog = [r for r in rejects if r.selection == f"{AWAY} ML"]
    assert len(dog) == 1
    r = dog[0]
    assert r.reason == "stake_floor"
    assert r.american_odds == 160
    assert r.ev == pytest.approx(0.0426, abs=1e-9)
    assert r.quarter_kelly == pytest.approx(0.0426 / 6.40, abs=1e-9)
    # The whole point: it cleared the advertised EV gate and died anyway.
    assert r.ev >= DECISION_MIN_EV
    assert r.quarter_kelly < MIN_UNIT_PCT


def test_ev_gate_rejection_is_labelled_separately_from_the_stake_floor():
    # Favourite at -200, p=0.599: b=0.50, EV = 0.599*0.50 - 0.401 = -0.1015.
    # Fails the EV gate outright, so it must NOT be blamed on the stake floor.
    game = _dog_game(dog_price=160, fav_price=-200)
    _, rejects = evaluate_moneyline_detailed("mlb", game, p_home_final=0.599)

    fav = [r for r in rejects if r.selection == f"{HOME} ML"]
    assert len(fav) == 1
    assert fav[0].reason == "ev_gate"
    assert fav[0].ev == pytest.approx(-0.1015, abs=1e-9)


def test_a_passing_side_produces_a_candidate_and_no_rejection(even_game):
    # p=0.5512 at +100: b=1.0, EV = 0.5512 - 0.4488 = +0.1024, qK = 0.0256.
    cands, rejects = evaluate_moneyline_detailed("mlb", even_game, 0.5512)
    assert len(cands) == 1
    assert cands[0]["selection"] == f"{HOME} ML"
    assert [r.selection for r in rejects] == [f"{AWAY} ML"]


def test_evaluate_moneyline_returns_exactly_the_detailed_candidates(even_game):
    # Backward-compatibility: the thin wrapper must not drift from the pair.
    plain = evaluate_moneyline("mlb", even_game, 0.5512)
    detailed, _ = evaluate_moneyline_detailed("mlb", even_game, 0.5512)
    assert plain == detailed


def test_no_quotes_yields_neither_candidates_nor_rejections():
    cands, rejects = evaluate_moneyline_detailed("mlb", make_game([]), 0.60)
    assert cands == [] and rejects == []


def test_evaluate_game_detailed_carries_the_facts_into_rejections():
    game = _dog_game(dog_price=160, fav_price=-200)
    _, rejects = evaluate_game_detailed(
        "mlb", game, 0.599, p_anchor_home=0.55, alpha_home=0.72,
    )
    dog = [r for r in rejects if r.reason == "stake_floor"][0]
    assert "anchor 55.0%" in dog.reasoning and "alpha 72.0%" in dog.reasoning


# ── required_ev: the real bar, made visible ─────────────────────────────────
#
# config.py advertises DECISION_MIN_EV = 3%. The bar that actually binds is a
# side effect of two rules interacting, and nobody had worked it through:
# quarter-Kelly is EV/(4b), so clearing MIN_UNIT_PCT needs EV >= 4b*MIN_UNIT_PCT,
# which is 6.4% at +160 and 8% at +200. Measured 2026-09-07, the model's best
# EV across all 10 shipped picks is 4.90%, so everything past about +122 was
# unreachable — silently. This function names that bar so it can be read,
# logged and tested instead of inferred.

def test_required_ev_is_the_advertised_gate_on_short_prices():
    # At -150: b=0.667, 4b*1% = 2.67% < 3%, so DECISION_MIN_EV binds.
    assert required_ev(-150) == pytest.approx(DECISION_MIN_EV)
    assert required_ev(-200) == pytest.approx(DECISION_MIN_EV)


def test_required_ev_is_the_stake_floor_on_long_prices():
    # Hand-derived: required = 4 * b * MIN_UNIT_PCT.
    assert required_ev(100) == pytest.approx(0.040)   # b=1.00 -> 4.0%
    assert required_ev(160) == pytest.approx(0.064)   # b=1.60 -> 6.4%
    assert required_ev(200) == pytest.approx(0.080)   # b=2.00 -> 8.0%


def test_required_ev_crossover_is_where_the_two_rules_meet():
    """Below the crossover the EV gate binds; above it, the stake floor does.
    4b*0.01 == 0.03 at b = 0.75, i.e. -133."""
    assert required_ev(-134) == pytest.approx(DECISION_MIN_EV)
    assert required_ev(-133) == pytest.approx(DECISION_MIN_EV, abs=1e-4)
    assert required_ev(-132) > DECISION_MIN_EV


@pytest.mark.parametrize("odds", [-400, -250, -200, -150, -120, -110, 100, 110,
                                  125, 150, 175, 200, 300, 500])
def test_required_ev_is_exactly_equivalent_to_the_two_original_gates(odds):
    """The load-bearing property: naming the bar must not move it.

    Swept across the price range, `ev >= required_ev(odds)` must agree with
    `ev >= DECISION_MIN_EV and quarter_kelly >= MIN_UNIT_PCT` for every EV,
    including right at each boundary where an off-by-epsilon would hide.
    """
    req = required_ev(odds)
    for ev in (req - 1e-9, req, req + 1e-9, -0.5, 0.0, 0.02, 0.05, 0.5):
        p = _prob_for_ev(ev, odds)
        old = (calculate_ev(p, odds) >= DECISION_MIN_EV
               and kelly_fraction(p, odds) * QUARTER_KELLY_MULT >= MIN_UNIT_PCT)
        new = calculate_ev(p, odds) >= required_ev(odds)
        assert old == new, f"divergence at odds={odds} ev={ev}"


def _prob_for_ev(ev: float, odds: int) -> float:
    """Invert EV = p*b - (1-p)  ->  p = (ev + 1) / (b + 1). Derived, not fitted."""
    b = american_to_decimal(odds) - 1.0
    return (ev + 1.0) / (b + 1.0)


def test_the_gate_emits_exactly_when_ev_clears_required_ev(even_game):
    """End-to-end: the function and the live gate cannot disagree."""
    odds = even_game.best_home[1]
    req = required_ev(odds)
    just_under = _prob_for_ev(req - 1e-6, odds)
    just_over = _prob_for_ev(req + 1e-6, odds)

    assert evaluate_moneyline("mlb", even_game, just_under) == []
    assert len(evaluate_moneyline("mlb", even_game, just_over)) == 1
