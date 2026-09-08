from __future__ import annotations
from datetime import date, datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class Pick(BaseModel):
    id: Optional[int] = None
    created_at: datetime = Field(default_factory=datetime.now)
    sport: str
    event: str
    bet_type: str
    selection: str
    american_odds: int
    model_win_prob: float
    ev: float
    recommended_unit_pct: float
    recommended_dollars: float
    sportsbook: str
    game_date: date
    notes: str = ""


class Bet(BaseModel):
    id: Optional[int] = None
    pick_id: int
    placed_at: datetime = Field(default_factory=datetime.now)
    amount_wagered: float
    american_odds: int
    status: str = "pending"
    profit_loss: float = 0.0
    graded_at: Optional[datetime] = None
    actual_result: str = ""
    closing_odds: Optional[int] = None
    clv_points: Optional[float] = None
    closing_fetched: bool = False


class BankrollSnapshot(BaseModel):
    id: Optional[int] = None
    snapshot_date: date
    balance: float
    total_wagered: float
    total_profit_loss: float
    win_count: int
    loss_count: int
    roi_pct: float
    avg_clv_20: Optional[float] = None


class OddsSnapshot(BaseModel):
    """One market quote captured at a point in time, for CLV (T3.3).

    Two snapshots of the SAME (event, selection) at different ``phase``s
    let tracker.database.compute_novig_clv() measure how the market's own
    no-vig probability for our side moved between the bet and the close:

        phase="pick"  — captured when the pick was generated/saved.
        phase="close" — captured near ``commence_time`` (e.g. by a
                         line-monitor sweep), before the book pulls the
                         market.

    ``consensus_prob`` is the no-vig win probability for `selection`
    specifically (analysis.edge.novig_power output for that side, not the
    raw single-book implied probability) — nullable because a snapshot may
    be captured from a single-book price with no coherent two-way consensus
    available yet.
    """
    id: Optional[int] = None
    sport: str
    event: str
    market: str
    selection: str
    sportsbook: str
    american_odds: int
    consensus_prob: Optional[float] = None
    commence_time: datetime
    fetched_at: datetime = Field(default_factory=datetime.now)
    phase: Literal["pick", "close"]


class ModelEvaluation(BaseModel):
    """One game as the engine priced it, captured whether or not we bet it.

    This is the dataset that makes BLEND_WEIGHTS fittable. ``odds_snapshots``
    cannot serve the purpose: it records only games that became picks, a
    sample selected on |p_final - anchor|, which is the exact quantity ``w``
    controls — so fitting w on it would estimate how much to trust the model
    using only the cases where we already trusted it.

    ``alpha_raw_home`` is stored PRE-calibration on purpose. The joint fit
    regresses on it, so rows captured under one calibration map stay valid
    after the map is re-fitted. Storing only the calibrated value would make
    the dataset expire every time scripts/fit_calibration.py runs; the map's
    (method, a, b) ride along as provenance.
    """

    sport: str
    event: str
    game_date: str                      # ET calendar date, YYYY-MM-DD
    home_team: str
    away_team: str
    commence_time: str
    anchor_home: float                  # market consensus, devigged
    alpha_raw_home: Optional[float]     # None = model abstained
    alpha_cal_home: Optional[float]
    p_final_home: float
    blend_weight: float                 # w in force at capture time
    calibration_method: Optional[str] = None
    calibration_a: Optional[float] = None
    calibration_b: Optional[float] = None
    became_pick: int = 0
    home_win: Optional[int] = None      # None until graded
    graded_at: Optional[str] = None
    captured_at: str
