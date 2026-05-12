from __future__ import annotations
from datetime import date, datetime
from typing import Optional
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
