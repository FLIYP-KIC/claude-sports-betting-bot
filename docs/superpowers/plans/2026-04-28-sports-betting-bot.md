# Claude Sports Betting Bot — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a fully automated multi-agent sports betting system that ingests live odds and stats, detects positive-EV opportunities across 6 sports, generates daily picks via Claude AI agents, and tracks all bets in a Streamlit dashboard.

**Architecture:** Python monorepo with a layered pipeline — data fetchers → statistical models → Claude AI agents (orchestrator + sport sub-agents) → SQLite tracker → Streamlit dashboard. APScheduler runs the full pipeline daily at 8am.

**Tech Stack:** Python 3.11+, Claude API (opus-4-7 orchestrator / haiku-4-5 sub-agents), The Odds API, ESPN hidden API, nba_api, pybaseball, MLB-StatsAPI, nflreadpy, API-Sports, Open-Meteo, WagerBrain, Streamlit, SQLite, APScheduler, Pydantic v2

---

## ⚠️ Scope Note
This plan covers 6 subsystems. Each Phase (1–9) produces independently testable software. Phases 1–4 are prerequisites. Phases 5–8 can be built in parallel after Phase 4.

---

## File Structure

```
sports_betting_bot/
├── config.py                    # API keys, bankroll constants, sport configs
├── requirements.txt
├── .env.example
├── run_daily.py                 # CLI entry point — runs full daily pipeline
│
├── data_pipeline/
│   ├── __init__.py
│   ├── odds.py                  # The Odds API — live odds, line movement
│   ├── espn.py                  # ESPN hidden API — injuries, schedules, news RSS
│   ├── nba.py                   # nba_api wrapper — player stats, B2B detection
│   ├── mlb.py                   # MLB StatsAPI + pybaseball — Statcast, xFIP
│   ├── nfl.py                   # nflreadpy — weekly stats, rosters
│   ├── ufc.py                   # API-Sports MMA — fight cards, fighter stats
│   ├── tennis.py                # JeffSackmann CSV — ATP/WTA surface stats
│   ├── soccer.py                # API-Sports Football — fixtures, team stats
│   └── weather.py               # Open-Meteo — forecast by lat/lon
│
├── analysis/
│   ├── __init__.py
│   ├── edge.py                  # Core: EV calc, implied prob, American↔decimal odds
│   ├── bankroll.py              # Kelly Criterion sizing, stop-loss, unit rules
│   ├── nba_model.py             # B2B fades, player prop edge, pace-adjusted lines
│   ├── mlb_model.py             # F5 lines, run line value, xFIP vs. opponent xwOBA
│   ├── nfl_model.py             # Weather adjustments, line movement signal, road dogs
│   ├── ufc_model.py             # Method-of-victory probs, grappler vs. striker
│   ├── tennis_model.py          # Surface efficiency, serve/return matchup
│   └── soccer_model.py          # Dixon-Coles Poisson — xG-based goal model
│
├── agents/
│   ├── __init__.py
│   ├── prompts.py               # System prompts per sport
│   ├── sport_agents.py          # Claude haiku-4-5 sub-agents per sport
│   └── orchestrator.py          # Claude opus-4-7 — final pick selection + sizing
│
├── tracker/
│   ├── __init__.py
│   ├── models.py                # Pydantic: Pick, Bet, DailyPerformance
│   ├── database.py              # SQLite CRUD — bets, picks, bankroll snapshots
│   └── tracker.py               # Record picks, grade results, compute ROI/CLV
│
├── dashboard/
│   └── app.py                   # Streamlit: Daily Picks + Bet Tracker + Analytics
│
├── scheduler/
│   └── cron_runner.py           # APScheduler — 8am daily run_daily.py
│
└── tests/
    ├── test_edge.py
    ├── test_bankroll.py
    ├── test_odds.py
    ├── test_tracker.py
    ├── test_nba_model.py
    └── test_mlb_model.py
```

---

## Phase 1 — Project Foundation

### Task 1: Dependencies and Environment

**Files:**
- Create: `requirements.txt`
- Create: `.env.example`
- Create: `config.py`

- [ ] **Step 1: Write `requirements.txt`**

```text
# Core
anthropic>=0.40.0
pydantic>=2.0.0
python-dotenv>=1.0.0
requests>=2.31.0
httpx>=0.27.0

# Sports data
nba_api>=1.4.1
pybaseball>=2.2.7
MLB-StatsAPI>=1.7.2
nflreadpy>=0.0.10
oddsapi>=0.1.0

# Betting math
wagerbrain>=0.2.0

# Analysis
pandas>=2.2.0
numpy>=1.26.0
scipy>=1.13.0

# Dashboard
streamlit>=1.35.0
plotly>=5.22.0

# Scheduler
apscheduler>=3.10.4

# Testing
pytest>=8.2.0
pytest-cov>=5.0.0
responses>=0.25.0
```

- [ ] **Step 2: Install dependencies**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Expected: All packages install without errors.

- [ ] **Step 3: Write `.env.example`**

```bash
# The Odds API — https://the-odds-api.com (500 free credits/month)
ODDS_API_KEY=your_key_here

# Anthropic Claude API
ANTHROPIC_API_KEY=your_key_here

# API-Sports — https://api-sports.io (100 req/day free per sport)
API_SPORTS_KEY=your_key_here

# Bankroll
STARTING_BANKROLL=500.00

# Notification (optional — for Slack alerts on picks)
SLACK_WEBHOOK_URL=
```

- [ ] **Step 4: Write `config.py`**

```python
import os
from dotenv import load_dotenv

load_dotenv()

ODDS_API_KEY = os.environ["ODDS_API_KEY"]
ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
API_SPORTS_KEY = os.environ["API_SPORTS_KEY"]
STARTING_BANKROLL = float(os.getenv("STARTING_BANKROLL", "500.00"))
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")

# Bankroll management constants
MAX_UNIT_PCT = 0.03          # 3% of bankroll max per bet
MIN_UNIT_PCT = 0.01          # 1% floor
MAX_DAILY_EXPOSURE_PCT = 0.10  # 10% of bankroll per day
STOP_LOSS_PCT = 0.20         # 20% drawdown triggers review pause
MIN_EV_THRESHOLD = 0.04      # Minimum 4% edge to qualify as a pick
MAX_PARLAY_LEGS = 3
MAX_PARLAY_EXPOSURE_PCT = 0.05

# Supported sports (The Odds API sport keys)
SPORT_KEYS = {
    "nba":    "basketball_nba",
    "mlb":    "baseball_mlb",
    "nfl":    "americanfootball_nfl",
    "ufc":    "mma_mixed_martial_arts",
    "soccer": "soccer_usa_mls",  # Swap per active leagues
    "tennis": "tennis_atp_french_open",  # Swap per tournament
}

ODDS_REGIONS = "us"
ODDS_MARKETS = "h2h,spreads,totals"
ODDS_BOOKMAKERS = "draftkings,fanduel,betmgm,caesars,pointsbet"

# Claude models
ORCHESTRATOR_MODEL = "claude-opus-4-7"
SUBAGENT_MODEL = "claude-haiku-4-5-20251001"
```

- [ ] **Step 5: Create package `__init__.py` files**

```bash
touch data_pipeline/__init__.py analysis/__init__.py agents/__init__.py tracker/__init__.py
```

- [ ] **Step 6: Commit**

```bash
git init
git add requirements.txt .env.example config.py data_pipeline/__init__.py analysis/__init__.py agents/__init__.py tracker/__init__.py
git commit -m "feat: project foundation — dependencies, config, package structure"
```

---

## Phase 2 — Core Analysis Engine

### Task 2: Edge Calculator

**Files:**
- Create: `analysis/edge.py`
- Create: `tests/test_edge.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_edge.py
import pytest
from analysis.edge import (
    american_to_decimal,
    decimal_to_implied_prob,
    implied_prob_from_american,
    calculate_ev,
    has_edge,
    vig_adjusted_prob,
)


def test_american_to_decimal_positive():
    assert american_to_decimal(200) == pytest.approx(3.0)


def test_american_to_decimal_negative():
    assert american_to_decimal(-110) == pytest.approx(1.909, rel=1e-3)


def test_implied_prob_from_american_favorite():
    # -110 → 52.38%
    assert implied_prob_from_american(-110) == pytest.approx(0.5238, rel=1e-3)


def test_implied_prob_from_american_underdog():
    # +200 → 33.33%
    assert implied_prob_from_american(200) == pytest.approx(0.3333, rel=1e-3)


def test_calculate_ev_positive():
    # We estimate 55% win prob, line is -110 (payout 0.909 per unit)
    ev = calculate_ev(win_prob=0.55, american_odds=-110)
    assert ev > 0


def test_calculate_ev_negative():
    # We estimate 40% win prob, line is -110
    ev = calculate_ev(win_prob=0.40, american_odds=-110)
    assert ev < 0


def test_has_edge_true():
    assert has_edge(win_prob=0.58, american_odds=-110, min_ev=0.04) is True


def test_has_edge_false():
    assert has_edge(win_prob=0.50, american_odds=-110, min_ev=0.04) is False


def test_vig_adjusted_prob():
    # Two-way market: -110 / -110 → each true prob ~50%
    home_prob, away_prob = vig_adjusted_prob(-110, -110)
    assert home_prob == pytest.approx(0.50, abs=0.01)
    assert away_prob == pytest.approx(0.50, abs=0.01)
    assert home_prob + away_prob == pytest.approx(1.0, abs=0.001)
```

- [ ] **Step 2: Run — verify all fail**

```bash
pytest tests/test_edge.py -v
```

Expected: 8 failures — `ModuleNotFoundError: No module named 'analysis.edge'`

- [ ] **Step 3: Implement `analysis/edge.py`**

```python
from __future__ import annotations


def american_to_decimal(american: int | float) -> float:
    if american > 0:
        return (american / 100) + 1.0
    return (100 / abs(american)) + 1.0


def decimal_to_implied_prob(decimal_odds: float) -> float:
    return 1.0 / decimal_odds


def implied_prob_from_american(american: int | float) -> float:
    return decimal_to_implied_prob(american_to_decimal(american))


def calculate_ev(win_prob: float, american_odds: int | float) -> float:
    """Expected value per unit wagered (positive = profitable)."""
    decimal = american_to_decimal(american_odds)
    profit_if_win = decimal - 1.0
    return (win_prob * profit_if_win) - ((1 - win_prob) * 1.0)


def has_edge(win_prob: float, american_odds: int | float, min_ev: float = 0.04) -> bool:
    return calculate_ev(win_prob, american_odds) >= min_ev


def vig_adjusted_prob(home_american: int | float, away_american: int | float) -> tuple[float, float]:
    """Remove vig from two-way market to get true implied probabilities."""
    raw_home = implied_prob_from_american(home_american)
    raw_away = implied_prob_from_american(away_american)
    total = raw_home + raw_away
    return raw_home / total, raw_away / total
```

- [ ] **Step 4: Run — verify all pass**

```bash
pytest tests/test_edge.py -v
```

Expected: 8 passed.

- [ ] **Step 5: Commit**

```bash
git add analysis/edge.py tests/test_edge.py
git commit -m "feat: core edge calculator — EV, implied probability, vig removal"
```

---

### Task 3: Bankroll Manager (Kelly Criterion)

**Files:**
- Create: `analysis/bankroll.py`
- Create: `tests/test_bankroll.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_bankroll.py
import pytest
from analysis.bankroll import (
    kelly_fraction,
    size_bet,
    BankrollState,
    is_drawdown_halted,
)


def test_kelly_fraction_positive_ev():
    # 55% win prob at -110 → positive Kelly fraction
    frac = kelly_fraction(win_prob=0.55, american_odds=-110)
    assert frac > 0


def test_kelly_fraction_no_edge():
    # 48% win prob at -110 → negative Kelly (don't bet)
    frac = kelly_fraction(win_prob=0.48, american_odds=-110)
    assert frac <= 0


def test_size_bet_respects_max():
    state = BankrollState(current=500.0, starting=500.0)
    # Even high Kelly fraction, max is 3% = $15
    bet = size_bet(win_prob=0.70, american_odds=-110, state=state, kelly_fraction_cap=0.25)
    assert bet <= 500.0 * 0.03


def test_size_bet_minimum_floor():
    state = BankrollState(current=500.0, starting=500.0)
    # Thin edge — result should be at least 1% = $5
    bet = size_bet(win_prob=0.53, american_odds=-110, state=state)
    assert bet >= 500.0 * 0.01


def test_drawdown_halted_triggers():
    state = BankrollState(current=395.0, starting=500.0)  # -21% drawdown
    assert is_drawdown_halted(state, threshold=0.20) is True


def test_drawdown_halted_ok():
    state = BankrollState(current=420.0, starting=500.0)  # -16% drawdown
    assert is_drawdown_halted(state, threshold=0.20) is False
```

- [ ] **Step 2: Run — verify all fail**

```bash
pytest tests/test_bankroll.py -v
```

- [ ] **Step 3: Implement `analysis/bankroll.py`**

```python
from __future__ import annotations
from dataclasses import dataclass
from analysis.edge import american_to_decimal
from config import MAX_UNIT_PCT, MIN_UNIT_PCT, STOP_LOSS_PCT


@dataclass
class BankrollState:
    current: float
    starting: float

    @property
    def drawdown(self) -> float:
        return (self.starting - self.current) / self.starting


def kelly_fraction(win_prob: float, american_odds: int | float) -> float:
    """Full Kelly fraction. Returns ≤0 when no edge."""
    b = american_to_decimal(american_odds) - 1.0  # net profit per unit
    q = 1.0 - win_prob
    return (b * win_prob - q) / b


def size_bet(
    win_prob: float,
    american_odds: int | float,
    state: BankrollState,
    kelly_fraction_cap: float = 0.25,  # fractional Kelly — use 25% of full Kelly
) -> float:
    """Return dollar amount to wager, capped between MIN and MAX unit pct."""
    kf = kelly_fraction(win_prob, american_odds)
    if kf <= 0:
        return 0.0
    fractional = kf * kelly_fraction_cap
    pct = max(MIN_UNIT_PCT, min(MAX_UNIT_PCT, fractional))
    return round(state.current * pct, 2)


def is_drawdown_halted(state: BankrollState, threshold: float = STOP_LOSS_PCT) -> bool:
    return state.drawdown >= threshold
```

- [ ] **Step 4: Run — verify all pass**

```bash
pytest tests/test_bankroll.py -v
```

- [ ] **Step 5: Commit**

```bash
git add analysis/bankroll.py tests/test_bankroll.py
git commit -m "feat: Kelly Criterion bankroll manager with fractional sizing and drawdown halt"
```

---

## Phase 3 — Bet Tracker

### Task 4: Database Schema and Models

**Files:**
- Create: `tracker/models.py`
- Create: `tracker/database.py`

- [ ] **Step 1: Write `tracker/models.py`**

```python
from __future__ import annotations
from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field


class Pick(BaseModel):
    id: Optional[int] = None
    created_at: datetime = Field(default_factory=datetime.now)
    sport: str                     # "nba", "mlb", "nfl", "ufc", "tennis", "soccer"
    event: str                     # "Lakers vs Warriors"
    bet_type: str                  # "moneyline", "spread", "total", "prop"
    selection: str                 # "Lakers -3.5", "Over 228.5", "LeBron Over 27.5 pts"
    american_odds: int
    model_win_prob: float          # Our estimated win probability
    ev: float                      # Expected value
    recommended_unit_pct: float    # e.g. 0.02 = 2% of bankroll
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
    status: str = "pending"        # "pending", "won", "lost", "push", "void"
    profit_loss: float = 0.0
    graded_at: Optional[datetime] = None
    actual_result: str = ""        # e.g. "Lakers won 112-108"


class BankrollSnapshot(BaseModel):
    id: Optional[int] = None
    snapshot_date: date
    balance: float
    total_wagered: float
    total_profit_loss: float
    win_count: int
    loss_count: int
    roi_pct: float
```

- [ ] **Step 2: Write `tracker/database.py`**

```python
from __future__ import annotations
import sqlite3
from pathlib import Path
from datetime import datetime, date
from tracker.models import Pick, Bet, BankrollSnapshot

DB_PATH = Path(__file__).parent.parent / "data" / "bets.db"


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS picks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                sport TEXT NOT NULL,
                event TEXT NOT NULL,
                bet_type TEXT NOT NULL,
                selection TEXT NOT NULL,
                american_odds INTEGER NOT NULL,
                model_win_prob REAL NOT NULL,
                ev REAL NOT NULL,
                recommended_unit_pct REAL NOT NULL,
                recommended_dollars REAL NOT NULL,
                sportsbook TEXT NOT NULL,
                game_date TEXT NOT NULL,
                notes TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS bets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pick_id INTEGER NOT NULL REFERENCES picks(id),
                placed_at TEXT NOT NULL,
                amount_wagered REAL NOT NULL,
                american_odds INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                profit_loss REAL NOT NULL DEFAULT 0.0,
                graded_at TEXT,
                actual_result TEXT DEFAULT '',
                FOREIGN KEY (pick_id) REFERENCES picks(id)
            );

            CREATE TABLE IF NOT EXISTS bankroll_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_date TEXT NOT NULL UNIQUE,
                balance REAL NOT NULL,
                total_wagered REAL NOT NULL,
                total_profit_loss REAL NOT NULL,
                win_count INTEGER NOT NULL,
                loss_count INTEGER NOT NULL,
                roi_pct REAL NOT NULL
            );
        """)


def insert_pick(pick: Pick) -> int:
    with get_connection() as conn:
        cur = conn.execute("""
            INSERT INTO picks (created_at, sport, event, bet_type, selection,
                american_odds, model_win_prob, ev, recommended_unit_pct,
                recommended_dollars, sportsbook, game_date, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            pick.created_at.isoformat(), pick.sport, pick.event, pick.bet_type,
            pick.selection, pick.american_odds, pick.model_win_prob, pick.ev,
            pick.recommended_unit_pct, pick.recommended_dollars,
            pick.sportsbook, pick.game_date.isoformat(), pick.notes,
        ))
        return cur.lastrowid


def insert_bet(bet: Bet) -> int:
    with get_connection() as conn:
        cur = conn.execute("""
            INSERT INTO bets (pick_id, placed_at, amount_wagered, american_odds,
                status, profit_loss, graded_at, actual_result)
            VALUES (?,?,?,?,?,?,?,?)
        """, (
            bet.pick_id, bet.placed_at.isoformat(), bet.amount_wagered,
            bet.american_odds, bet.status, bet.profit_loss,
            bet.graded_at.isoformat() if bet.graded_at else None,
            bet.actual_result,
        ))
        return cur.lastrowid


def update_bet_result(bet_id: int, status: str, profit_loss: float, actual_result: str) -> None:
    with get_connection() as conn:
        conn.execute("""
            UPDATE bets SET status=?, profit_loss=?, graded_at=?, actual_result=?
            WHERE id=?
        """, (status, profit_loss, datetime.now().isoformat(), actual_result, bet_id))


def get_pending_bets() -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT b.*, p.selection, p.sport, p.event FROM bets b "
            "JOIN picks p ON b.pick_id = p.id WHERE b.status='pending'"
        ).fetchall()
        return [dict(r) for r in rows]


def get_all_bets(limit: int = 200) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT b.*, p.selection, p.sport, p.event, p.bet_type "
            "FROM bets b JOIN picks p ON b.pick_id = p.id "
            "ORDER BY b.placed_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def get_performance_summary() -> dict:
    with get_connection() as conn:
        row = conn.execute("""
            SELECT
                COUNT(*) as total_bets,
                SUM(CASE WHEN status='won' THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN status='lost' THEN 1 ELSE 0 END) as losses,
                SUM(amount_wagered) as total_wagered,
                SUM(profit_loss) as total_pl
            FROM bets WHERE status != 'pending'
        """).fetchone()
        d = dict(row)
        wagered = d["total_wagered"] or 0
        d["roi_pct"] = (d["total_pl"] / wagered * 100) if wagered > 0 else 0.0
        d["win_rate"] = (d["wins"] / (d["wins"] + d["losses"]) * 100) if (d["wins"] + d["losses"]) > 0 else 0.0
        return d


def upsert_snapshot(snap: BankrollSnapshot) -> None:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO bankroll_snapshots
                (snapshot_date, balance, total_wagered, total_profit_loss, win_count, loss_count, roi_pct)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(snapshot_date) DO UPDATE SET
                balance=excluded.balance,
                total_wagered=excluded.total_wagered,
                total_profit_loss=excluded.total_profit_loss,
                win_count=excluded.win_count,
                loss_count=excluded.loss_count,
                roi_pct=excluded.roi_pct
        """, (
            snap.snapshot_date.isoformat(), snap.balance, snap.total_wagered,
            snap.total_profit_loss, snap.win_count, snap.loss_count, snap.roi_pct,
        ))
```

- [ ] **Step 3: Write tests**

```python
# tests/test_tracker.py
import pytest
from datetime import date, datetime
from tracker.database import init_db, insert_pick, insert_bet, update_bet_result, get_pending_bets, get_performance_summary
from tracker.models import Pick, Bet


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    import tracker.database as db_module
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "test_bets.db")
    init_db()


def make_pick(**kwargs) -> Pick:
    defaults = dict(
        sport="nba", event="Lakers vs Warriors", bet_type="spread",
        selection="Lakers -3.5", american_odds=-110, model_win_prob=0.56,
        ev=0.06, recommended_unit_pct=0.02, recommended_dollars=10.0,
        sportsbook="draftkings", game_date=date.today(),
    )
    defaults.update(kwargs)
    return Pick(**defaults)


def test_insert_and_retrieve_pick():
    pick = make_pick()
    pick_id = insert_pick(pick)
    assert pick_id == 1


def test_insert_bet_and_pending():
    pick_id = insert_pick(make_pick())
    bet = Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=-110)
    insert_bet(bet)
    pending = get_pending_bets()
    assert len(pending) == 1
    assert pending[0]["status"] == "pending"


def test_grade_bet_won():
    pick_id = insert_pick(make_pick())
    bet = Bet(pick_id=pick_id, amount_wagered=10.0, american_odds=-110)
    bet_id = insert_bet(bet)
    update_bet_result(bet_id, "won", 9.09, "Lakers won 112-108")
    summary = get_performance_summary()
    assert summary["wins"] == 1
    assert summary["total_pl"] == pytest.approx(9.09, abs=0.01)


def test_roi_calculation():
    pick_id = insert_pick(make_pick())
    bet = Bet(pick_id=pick_id, amount_wagered=100.0, american_odds=-110)
    bet_id = insert_bet(bet)
    update_bet_result(bet_id, "won", 90.90, "")
    summary = get_performance_summary()
    assert summary["roi_pct"] == pytest.approx(90.90, abs=0.1)
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_tracker.py -v
```

Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add tracker/ tests/test_tracker.py
git commit -m "feat: bet tracker — SQLite schema, Pydantic models, CRUD operations"
```

---

## Phase 4 — Data Pipeline

### Task 5: Odds Fetcher (The Odds API)

**Files:**
- Create: `data_pipeline/odds.py`
- Create: `tests/test_odds.py`

- [ ] **Step 1: Write failing test (mocked)**

```python
# tests/test_odds.py
import pytest
import responses as responses_lib
from data_pipeline.odds import OddsClient, OddsGame


@pytest.fixture
def client():
    return OddsClient(api_key="test_key")


@responses_lib.activate
def test_fetch_games_returns_list(client):
    responses_lib.add(
        responses_lib.GET,
        "https://api.the-odds-api.com/v4/sports/basketball_nba/odds/",
        json=[{
            "id": "abc123",
            "sport_key": "basketball_nba",
            "sport_title": "NBA",
            "commence_time": "2026-04-29T00:00:00Z",
            "home_team": "LA Lakers",
            "away_team": "Golden State Warriors",
            "bookmakers": [{
                "key": "draftkings",
                "title": "DraftKings",
                "markets": [{
                    "key": "h2h",
                    "outcomes": [
                        {"name": "LA Lakers", "price": -130},
                        {"name": "Golden State Warriors", "price": 110},
                    ]
                }]
            }]
        }],
        status=200,
    )
    games = client.get_odds("basketball_nba")
    assert len(games) == 1
    assert isinstance(games[0], OddsGame)
    assert games[0].home_team == "LA Lakers"
    assert games[0].best_home_odds == -130


@responses_lib.activate
def test_fetch_games_empty_on_404(client):
    responses_lib.add(
        responses_lib.GET,
        "https://api.the-odds-api.com/v4/sports/basketball_nba/odds/",
        json={"message": "not found"},
        status=404,
    )
    games = client.get_odds("basketball_nba")
    assert games == []
```

- [ ] **Step 2: Run — verify both fail**

```bash
pytest tests/test_odds.py -v
```

- [ ] **Step 3: Implement `data_pipeline/odds.py`**

```python
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
import requests
from config import ODDS_API_KEY, ODDS_REGIONS, ODDS_BOOKMAKERS

BASE_URL = "https://api.the-odds-api.com/v4"


@dataclass
class OddsGame:
    game_id: str
    sport_key: str
    commence_time: datetime
    home_team: str
    away_team: str
    best_home_odds: Optional[int] = None
    best_away_odds: Optional[int] = None
    best_home_spread: Optional[float] = None
    best_spread_odds: Optional[int] = None
    best_total: Optional[float] = None
    best_over_odds: Optional[int] = None
    best_under_odds: Optional[int] = None
    sportsbook: str = ""


class OddsClient:
    def __init__(self, api_key: str = ODDS_API_KEY):
        self.api_key = api_key
        self.session = requests.Session()

    def get_odds(self, sport_key: str) -> list[OddsGame]:
        try:
            resp = self.session.get(
                f"{BASE_URL}/sports/{sport_key}/odds/",
                params={
                    "apiKey": self.api_key,
                    "regions": ODDS_REGIONS,
                    "markets": "h2h,spreads,totals",
                    "bookmakers": ODDS_BOOKMAKERS,
                    "oddsFormat": "american",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                return []
            return [self._parse_game(g) for g in resp.json()]
        except requests.RequestException:
            return []

    def _parse_game(self, raw: dict) -> OddsGame:
        game = OddsGame(
            game_id=raw["id"],
            sport_key=raw["sport_key"],
            commence_time=datetime.fromisoformat(raw["commence_time"].replace("Z", "+00:00")),
            home_team=raw["home_team"],
            away_team=raw["away_team"],
        )
        for bm in raw.get("bookmakers", []):
            for market in bm.get("markets", []):
                outcomes = {o["name"]: o["price"] for o in market["outcomes"]}
                if market["key"] == "h2h":
                    home_price = outcomes.get(raw["home_team"])
                    away_price = outcomes.get(raw["away_team"])
                    if home_price and (game.best_home_odds is None or home_price > game.best_home_odds):
                        game.best_home_odds = int(home_price)
                        game.sportsbook = bm["key"]
                    if away_price and (game.best_away_odds is None or away_price > game.best_away_odds):
                        game.best_away_odds = int(away_price)
                elif market["key"] == "totals":
                    for o in market["outcomes"]:
                        if o["name"] == "Over" and game.best_over_odds is None:
                            game.best_total = o.get("point")
                            game.best_over_odds = int(o["price"])
                        elif o["name"] == "Under" and game.best_under_odds is None:
                            game.best_under_odds = int(o["price"])
        return game
```

- [ ] **Step 4: Run — verify both pass**

```bash
pytest tests/test_odds.py -v
```

- [ ] **Step 5: Commit**

```bash
git add data_pipeline/odds.py tests/test_odds.py
git commit -m "feat: odds data pipeline — The Odds API wrapper with best-odds extraction"
```

---

### Task 6: ESPN Injuries + Schedules

**Files:**
- Create: `data_pipeline/espn.py`

```python
# data_pipeline/espn.py
from __future__ import annotations
import requests
from dataclasses import dataclass
from typing import Optional

SITE_API = "https://site.api.espn.com/apis/site/v2/sports"
CORE_API = "https://sports.core.api.espn.com/v2/sports"

SPORT_PATHS = {
    "nfl":    ("football", "nfl"),
    "nba":    ("basketball", "nba"),
    "mlb":    ("baseball", "mlb"),
    "soccer": ("soccer", "usa.1"),
}


@dataclass
class InjuryReport:
    player_name: str
    team: str
    sport: str
    status: str       # "Out", "Questionable", "Doubtful", "Day-To-Day"
    injury_type: str


def get_injuries(sport: str, team_id: int) -> list[InjuryReport]:
    sport_path, league = SPORT_PATHS.get(sport, ("football", "nfl"))
    url = f"{CORE_API}/{sport_path}/leagues/{league}/teams/{team_id}/injuries"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        reports = []
        for item in items:
            ref_resp = requests.get(item["$ref"], timeout=10)
            if ref_resp.status_code != 200:
                continue
            data = ref_resp.json()
            athlete = data.get("athlete", {})
            reports.append(InjuryReport(
                player_name=athlete.get("displayName", "Unknown"),
                team=str(team_id),
                sport=sport,
                status=data.get("status", "Unknown"),
                injury_type=data.get("type", {}).get("description", "Unknown"),
            ))
        return reports
    except requests.RequestException:
        return []


def get_schedule(sport: str, limit: int = 10) -> list[dict]:
    sport_path, league = SPORT_PATHS.get(sport, ("football", "nfl"))
    url = f"{SITE_API}/{sport_path}/{league}/scoreboard"
    try:
        resp = requests.get(url, params={"limit": limit}, timeout=10)
        resp.raise_for_status()
        events = resp.json().get("events", [])
        games = []
        for e in events:
            competitions = e.get("competitions", [{}])
            comp = competitions[0] if competitions else {}
            competitors = comp.get("competitors", [])
            teams = [c.get("team", {}).get("displayName", "") for c in competitors]
            games.append({
                "game_id": e.get("id"),
                "name": e.get("name"),
                "date": e.get("date"),
                "teams": teams,
                "venue": comp.get("venue", {}).get("fullName", ""),
            })
        return games
    except requests.RequestException:
        return []


def get_news_headlines(sport: str, limit: int = 10) -> list[str]:
    sport_path, league = SPORT_PATHS.get(sport, ("football", "nfl"))
    rss_url = f"https://www.espn.com/espn/rss/{sport}/news"
    try:
        import xml.etree.ElementTree as ET
        resp = requests.get(rss_url, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
        items = root.findall(".//item/title")
        return [item.text for item in items[:limit] if item.text]
    except Exception:
        return []
```

- [ ] **Commit**

```bash
git add data_pipeline/espn.py
git commit -m "feat: ESPN data pipeline — injuries, schedules, news RSS"
```

---

### Task 7: NBA Data Pipeline

**Files:**
- Create: `data_pipeline/nba.py`

```python
# data_pipeline/nba.py
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
import pandas as pd
from nba_api.stats.endpoints import (
    ScoreboardV2, TeamGameLog, CommonPlayerInfo,
    LeagueDashPlayerStats, PlayerGameLog,
)
from nba_api.stats.static import teams as nba_teams_static
import time


CURRENT_SEASON = "2025-26"


@dataclass
class NBAGame:
    game_id: str
    game_date: date
    home_team: str
    away_team: str
    home_team_id: int
    away_team_id: int
    is_home_b2b: bool = False
    is_away_b2b: bool = False


def get_todays_games() -> list[NBAGame]:
    """Fetch today's NBA games and flag back-to-back situations."""
    try:
        sb = ScoreboardV2()
        games_df = sb.game_header.get_data_frame()
        games = []
        for _, row in games_df.iterrows():
            home_id = int(row["HOME_TEAM_ID"])
            away_id = int(row["VISITOR_TEAM_ID"])
            game = NBAGame(
                game_id=str(row["GAME_ID"]),
                game_date=date.today(),
                home_team=row["HOME_TEAM_NAME"] if "HOME_TEAM_NAME" in row else str(home_id),
                away_team=row["VISITOR_TEAM_NAME"] if "VISITOR_TEAM_NAME" in row else str(away_id),
                home_team_id=home_id,
                away_team_id=away_id,
                is_home_b2b=_check_b2b(home_id),
                is_away_b2b=_check_b2b(away_id),
            )
            games.append(game)
            time.sleep(0.6)  # respect rate limits
        return games
    except Exception:
        return []


def _check_b2b(team_id: int) -> bool:
    """True if the team played yesterday."""
    from datetime import datetime, timedelta
    try:
        log = TeamGameLog(
            team_id=team_id,
            season=CURRENT_SEASON,
            date_from_nullable=(datetime.now() - timedelta(days=2)).strftime("%m/%d/%Y"),
            date_to_nullable=datetime.now().strftime("%m/%d/%Y"),
        )
        df = log.get_data_frames()[0]
        if len(df) >= 2:
            return True
        yesterday = (datetime.now() - timedelta(days=1)).strftime("%b %d, %Y")
        return any(yesterday in str(d) for d in df.get("GAME_DATE", []))
    except Exception:
        return False


def get_player_season_averages(season: str = CURRENT_SEASON) -> pd.DataFrame:
    """Return all players' season stat averages."""
    try:
        stats = LeagueDashPlayerStats(season=season, per_mode_simple="PerGame")
        return stats.get_data_frames()[0]
    except Exception:
        return pd.DataFrame()


def get_player_last_n_games(player_id: int, last_n: int = 5) -> pd.DataFrame:
    """Recent game log for prop line comparison."""
    try:
        log = PlayerGameLog(player_id=player_id, season=CURRENT_SEASON)
        df = log.get_data_frames()[0]
        return df.head(last_n)
    except Exception:
        return pd.DataFrame()
```

- [ ] **Commit**

```bash
git add data_pipeline/nba.py
git commit -m "feat: NBA data pipeline — today's games, B2B detection, player stats"
```

---

### Task 8: MLB Data Pipeline

**Files:**
- Create: `data_pipeline/mlb.py`

```python
# data_pipeline/mlb.py
from __future__ import annotations
from dataclasses import dataclass
from datetime import date
import statsapi
import pandas as pd
try:
    from pybaseball import statcast_pitcher, pitching_stats_bref
    PYBASEBALL_AVAILABLE = True
except ImportError:
    PYBASEBALL_AVAILABLE = False


@dataclass
class MLBGame:
    game_id: int
    game_date: date
    home_team: str
    away_team: str
    home_pitcher: str
    away_pitcher: str
    venue: str
    home_pitcher_id: int = 0
    away_pitcher_id: int = 0


def get_todays_games() -> list[MLBGame]:
    today = date.today().strftime("%m/%d/%Y")
    try:
        schedule = statsapi.schedule(start_date=today, end_date=today)
        games = []
        for g in schedule:
            if g["status"] in ("Final", "Game Over"):
                continue
            games.append(MLBGame(
                game_id=g["game_id"],
                game_date=date.today(),
                home_team=g["home_name"],
                away_team=g["away_name"],
                home_pitcher=g.get("home_probable_pitcher", "TBD"),
                away_pitcher=g.get("away_probable_pitcher", "TBD"),
                venue=g.get("venue_name", ""),
            ))
        return games
    except Exception:
        return []


def get_pitcher_stats(pitcher_name: str) -> dict:
    """Return key xFIP and ERA stats for a pitcher (from Baseball Reference)."""
    if not PYBASEBALL_AVAILABLE:
        return {}
    try:
        df = pitching_stats_bref(date.today().year)
        row = df[df["Name"].str.contains(pitcher_name.split()[-1], case=False)]
        if row.empty:
            return {}
        r = row.iloc[0]
        return {
            "era": float(r.get("ERA", 0)),
            "xfip": float(r.get("xFIP", 0)) if "xFIP" in r else None,
            "k_per_9": float(r.get("SO9", 0)) if "SO9" in r else None,
            "whip": float(r.get("WHIP", 0)),
            "innings": float(r.get("IP", 0)),
        }
    except Exception:
        return {}
```

- [ ] **Commit**

```bash
git add data_pipeline/mlb.py
git commit -m "feat: MLB data pipeline — today's games, probable pitchers, xFIP stats"
```

---

### Task 9: Weather Fetcher

**Files:**
- Create: `data_pipeline/weather.py`

```python
# data_pipeline/weather.py
from __future__ import annotations
from dataclasses import dataclass
import requests

BASE_URL = "https://api.open-meteo.com/v1/forecast"

# Stadium coordinates (lat, lon) for outdoor NFL/MLB venues
STADIUMS: dict[str, tuple[float, float]] = {
    "Lambeau Field":       (44.5013, -88.0622),
    "Soldier Field":       (41.8623, -87.6167),
    "Gillette Stadium":    (42.0909, -71.2643),
    "MetLife Stadium":     (40.8135, -74.0745),
    "Arrowhead Stadium":   (39.0490, -94.4839),
    "Highmark Stadium":    (42.7738, -78.7870),
    "Acrisure Stadium":    (40.4468, -80.0158),
    "FirstEnergy Stadium": (41.5061, -81.6995),
    "Empower Field":       (39.7439, -105.0201),
    "AT&T Stadium":        (32.7480, -97.0928),
    # MLB outdoor parks
    "Fenway Park":         (42.3467, -71.0972),
    "Wrigley Field":       (41.9484, -87.6553),
    "Nationals Park":      (38.8730, -77.0074),
    "Target Field":        (44.9817, -93.2779),
    "Kauffman Stadium":    (39.0517, -94.4803),
    "PNC Park":            (40.4469, -80.0057),
    "Coors Field":         (39.7559, -104.9942),
}


@dataclass
class GameWeather:
    venue: str
    temperature_f: float
    wind_speed_mph: float
    wind_direction_deg: float
    precipitation_mm: float
    description: str

    @property
    def is_significant_wind(self) -> bool:
        return self.wind_speed_mph >= 15

    @property
    def is_precipitation(self) -> bool:
        return self.precipitation_mm > 0.5


def get_game_weather(venue: str) -> GameWeather | None:
    coords = STADIUMS.get(venue)
    if not coords:
        return None
    lat, lon = coords
    try:
        resp = requests.get(BASE_URL, params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,wind_speed_10m,wind_direction_10m,precipitation",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "precipitation_unit": "mm",
            "timezone": "auto",
        }, timeout=10)
        resp.raise_for_status()
        current = resp.json()["current"]
        wind = current["wind_speed_10m"]
        precip = current["precipitation"]
        desc_parts = []
        if wind >= 20:
            desc_parts.append(f"Strong wind {wind:.0f}mph")
        if precip > 0.5:
            desc_parts.append(f"Precipitation {precip:.1f}mm")
        return GameWeather(
            venue=venue,
            temperature_f=current["temperature_2m"],
            wind_speed_mph=wind,
            wind_direction_deg=current["wind_direction_10m"],
            precipitation_mm=precip,
            description=", ".join(desc_parts) or "Clear",
        )
    except Exception:
        return None
```

- [ ] **Commit**

```bash
git add data_pipeline/weather.py
git commit -m "feat: weather pipeline — Open-Meteo forecasts for outdoor stadium venues"
```

---

## Phase 5 — Sport Analysis Models

### Task 10: NBA Analysis Model

**Files:**
- Create: `analysis/nba_model.py`
- Create: `tests/test_nba_model.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_nba_model.py
import pytest
from analysis.nba_model import (
    b2b_fade_adjustment,
    estimate_nba_win_prob,
    find_prop_edge,
)


def test_b2b_reduces_win_prob():
    base = 0.55
    adjusted = b2b_fade_adjustment(base, team_is_b2b=True)
    assert adjusted < base


def test_no_b2b_unchanged():
    base = 0.55
    adjusted = b2b_fade_adjustment(base, team_is_b2b=False)
    assert adjusted == base


def test_estimate_win_prob_returns_valid_range():
    prob = estimate_nba_win_prob(
        home_moneyline=-150,
        away_moneyline=130,
        home_is_b2b=True,
        away_is_b2b=False,
    )
    assert 0 < prob < 1


def test_find_prop_edge_over():
    result = find_prop_edge(
        player_name="LeBron James",
        stat="PTS",
        line=26.5,
        last_5_values=[28, 32, 25, 31, 29],  # avg 29 > 26.5
        prop_over_odds=-115,
        prop_under_odds=-105,
    )
    assert result["direction"] == "over"
    assert result["ev"] > 0


def test_find_prop_edge_under():
    result = find_prop_edge(
        player_name="Test Player",
        stat="REB",
        line=9.5,
        last_5_values=[6, 7, 5, 8, 6],  # avg 6.4 < 9.5
        prop_over_odds=-110,
        prop_under_odds=-110,
    )
    assert result["direction"] == "under"
    assert result["ev"] > 0
```

- [ ] **Step 2: Run — verify fail**

```bash
pytest tests/test_nba_model.py -v
```

- [ ] **Step 3: Implement `analysis/nba_model.py`**

```python
from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev, implied_prob_from_american

B2B_WIN_PROB_PENALTY = 0.04  # 4% reduction when team on back-to-back


def b2b_fade_adjustment(base_prob: float, team_is_b2b: bool) -> float:
    if not team_is_b2b:
        return base_prob
    return max(0.01, base_prob - B2B_WIN_PROB_PENALTY)


def estimate_nba_win_prob(
    home_moneyline: int,
    away_moneyline: int,
    home_is_b2b: bool = False,
    away_is_b2b: bool = False,
) -> float:
    """Vig-removed home win probability with B2B adjustment."""
    home_prob, away_prob = vig_adjusted_prob(home_moneyline, away_moneyline)
    home_prob = b2b_fade_adjustment(home_prob, home_is_b2b)
    # Renormalize after adjustment
    total = home_prob + (1 - away_prob + (B2B_WIN_PROB_PENALTY if away_is_b2b else 0))
    return home_prob


def find_prop_edge(
    player_name: str,
    stat: str,
    line: float,
    last_5_values: list[float],
    prop_over_odds: int,
    prop_under_odds: int,
    min_ev: float = 0.04,
) -> dict:
    """Compare player's recent average to the prop line. Return edge dict."""
    avg = sum(last_5_values) / len(last_5_values)
    std = (sum((x - avg) ** 2 for x in last_5_values) / len(last_5_values)) ** 0.5

    # Simple normal distribution approximation for over/under probability
    from scipy.stats import norm
    z_over = (avg - line) / (std + 0.001)
    over_prob = float(norm.cdf(z_over))  # P(player > line) approximation
    under_prob = 1.0 - over_prob

    over_ev = calculate_ev(over_prob, prop_over_odds)
    under_ev = calculate_ev(under_prob, prop_under_odds)

    if over_ev >= under_ev and over_ev >= min_ev:
        return {"direction": "over", "ev": over_ev, "win_prob": over_prob, "avg": avg, "line": line, "stat": stat, "player": player_name}
    elif under_ev >= min_ev:
        return {"direction": "under", "ev": under_ev, "win_prob": under_prob, "avg": avg, "line": line, "stat": stat, "player": player_name}
    return {"direction": "none", "ev": max(over_ev, under_ev), "avg": avg, "line": line, "stat": stat, "player": player_name}
```

- [ ] **Step 4: Run — verify pass**

```bash
pytest tests/test_nba_model.py -v
```

- [ ] **Step 5: Commit**

```bash
git add analysis/nba_model.py tests/test_nba_model.py
git commit -m "feat: NBA analysis model — B2B fade, win probability, player prop edge"
```

---

### Task 11: MLB Analysis Model

**Files:**
- Create: `analysis/mlb_model.py`

```python
# analysis/mlb_model.py
from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev, implied_prob_from_american

PARK_FACTORS: dict[str, float] = {
    "Coors Field": 1.35,        # +35% run environment
    "Great American Ball Park": 1.10,
    "Fenway Park": 1.08,
    "PNC Park": 0.92,
    "T-Mobile Park": 0.90,
    "Oracle Park": 0.88,
    "Petco Park": 0.87,
}


def park_adjusted_total(base_total: float, venue: str) -> float:
    factor = PARK_FACTORS.get(venue, 1.0)
    return round(base_total * factor, 1)


def pitcher_quality_score(era: float, xfip: float | None, innings: float) -> float:
    """0–1 quality score. Higher = better pitcher."""
    if innings < 20:
        return 0.5  # insufficient data
    # Use xFIP if available, fall back to ERA
    metric = xfip if xfip else era
    # ERA < 3.00 → elite; > 5.00 → poor
    normalized = max(0.0, min(1.0, (5.0 - metric) / 3.0))
    return normalized


def estimate_mlb_win_prob(
    home_ml: int,
    away_ml: int,
    home_pitcher_score: float = 0.5,
    away_pitcher_score: float = 0.5,
    venue: str = "",
) -> float:
    home_prob, away_prob = vig_adjusted_prob(home_ml, away_ml)
    # Pitcher quality adjustment: differential shifts probability ±3%
    pitcher_diff = home_pitcher_score - away_pitcher_score  # range -1 to +1
    adjustment = pitcher_diff * 0.06  # max ±6% shift
    return max(0.01, min(0.99, home_prob + adjustment))


def first_five_value(
    home_f5_ml: int,
    away_f5_ml: int,
    home_pitcher_score: float,
    away_pitcher_score: float,
    min_ev: float = 0.04,
) -> dict:
    """Evaluate first-5-innings line for pitcher-driven value."""
    adjusted_home_prob = estimate_mlb_win_prob(
        home_f5_ml, away_f5_ml, home_pitcher_score, away_pitcher_score
    )
    home_ev = calculate_ev(adjusted_home_prob, home_f5_ml)
    away_ev = calculate_ev(1 - adjusted_home_prob, away_f5_ml)
    if home_ev >= away_ev and home_ev >= min_ev:
        return {"side": "home", "ev": home_ev, "win_prob": adjusted_home_prob}
    elif away_ev >= min_ev:
        return {"side": "away", "ev": away_ev, "win_prob": 1 - adjusted_home_prob}
    return {"side": "none", "ev": max(home_ev, away_ev), "win_prob": adjusted_home_prob}
```

- [ ] **Commit**

```bash
git add analysis/mlb_model.py
git commit -m "feat: MLB analysis model — park factors, pitcher quality scoring, F5 value"
```

---

### Task 12: NFL, UFC, Tennis, Soccer Models (stubs with core logic)

**Files:**
- Create: `analysis/nfl_model.py`
- Create: `analysis/ufc_model.py`
- Create: `analysis/tennis_model.py`
- Create: `analysis/soccer_model.py`

- [ ] **Write `analysis/nfl_model.py`**

```python
from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev

# Research basis: road dogs +3 to +7 cover ~53% in divisional games historically
DIVISIONAL_ROAD_DOG_BOOST = 0.03


def weather_total_adjustment(base_total: float, wind_mph: float, precip_mm: float) -> float:
    """Adjust expected total downward for wind/rain."""
    adj = base_total
    if wind_mph >= 20:
        adj -= 3.0
    elif wind_mph >= 15:
        adj -= 1.5
    if precip_mm > 1.0:
        adj -= 2.0
    return max(adj, 30.0)


def line_movement_signal(open_ml: int, current_ml: int, side: str) -> str:
    """Detect sharp money: favorite price dropping = public on dog."""
    if side == "favorite":
        if current_ml < open_ml:  # price got cheaper (more negative)
            return "sharp_fade"
        elif current_ml > open_ml:
            return "sharp_action"
    return "neutral"


def estimate_nfl_win_prob(home_ml: int, away_ml: int, is_divisional: bool = False, home_is_dog: bool = False) -> float:
    home_prob, away_prob = vig_adjusted_prob(home_ml, away_ml)
    if is_divisional and home_is_dog:
        home_prob += DIVISIONAL_ROAD_DOG_BOOST
    return min(0.99, max(0.01, home_prob))
```

- [ ] **Write `analysis/ufc_model.py`**

```python
from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev, implied_prob_from_american


GRAPPLER_VS_STRIKER_EDGE = 0.05  # Grapplers undervalued vs. pure strikers


def estimate_ufc_win_prob(
    fighter_a_ml: int,
    fighter_b_ml: int,
    fighter_a_is_grappler: bool = False,
    fighter_b_is_striker: bool = False,
) -> float:
    a_prob, b_prob = vig_adjusted_prob(fighter_a_ml, fighter_b_ml)
    if fighter_a_is_grappler and fighter_b_is_striker:
        a_prob += GRAPPLER_VS_STRIKER_EDGE
    return min(0.99, max(0.01, a_prob))


def method_of_victory_ev(
    finish_rate_a: float,  # historical KO/Sub rate for fighter A
    finish_odds: int,       # odds for "A by KO/Sub"
    min_ev: float = 0.04,
) -> dict:
    ev = calculate_ev(finish_rate_a, finish_odds)
    return {"has_edge": ev >= min_ev, "ev": ev, "win_prob": finish_rate_a}
```

- [ ] **Write `analysis/tennis_model.py`**

```python
from __future__ import annotations
from analysis.edge import vig_adjusted_prob, calculate_ev

SURFACE_SPECIALIST_BOOST = 0.04


def surface_adjusted_prob(
    player_a_ml: int,
    player_b_ml: int,
    player_a_surface_win_rate: float,   # e.g. 0.68 on clay
    player_b_surface_win_rate: float,
    average_win_rate: float = 0.50,
) -> float:
    a_prob, _ = vig_adjusted_prob(player_a_ml, player_b_ml)
    a_surface_edge = player_a_surface_win_rate - average_win_rate
    b_surface_edge = player_b_surface_win_rate - average_win_rate
    net_adjustment = (a_surface_edge - b_surface_edge) * 0.5
    return min(0.99, max(0.01, a_prob + net_adjustment))
```

- [ ] **Write `analysis/soccer_model.py`**

```python
from __future__ import annotations
import math
from analysis.edge import calculate_ev, implied_prob_from_american


def poisson_prob(mean: float, k: int) -> float:
    return (math.exp(-mean) * mean**k) / math.factorial(k)


def match_outcome_probs(home_xg: float, away_xg: float, max_goals: int = 8) -> dict:
    """Dixon-Coles style: compute home_win/draw/away_win probs from xG."""
    home_win = draw = away_win = 0.0
    for h in range(max_goals):
        for a in range(max_goals):
            p = poisson_prob(home_xg, h) * poisson_prob(away_xg, a)
            if h > a:
                home_win += p
            elif h == a:
                draw += p
            else:
                away_win += p
    return {"home_win": home_win, "draw": draw, "away_win": away_win}


def btts_probability(home_xg: float, away_xg: float) -> float:
    """Both Teams To Score probability from xG."""
    prob_home_scores = 1 - poisson_prob(home_xg, 0)
    prob_away_scores = 1 - poisson_prob(away_xg, 0)
    return prob_home_scores * prob_away_scores
```

- [ ] **Commit all models**

```bash
git add analysis/nfl_model.py analysis/ufc_model.py analysis/tennis_model.py analysis/soccer_model.py
git commit -m "feat: sport analysis models — NFL weather/line movement, UFC method-of-victory, tennis surface, soccer Poisson xG"
```

---

## Phase 6 — AI Agent Layer (Claude)

### Task 13: Agent Prompts

**Files:**
- Create: `agents/prompts.py`

```python
# agents/prompts.py

ORCHESTRATOR_SYSTEM = """You are a professional sports betting analyst and bankroll manager.

You receive structured JSON data from sport-specific sub-agents containing:
- Candidate picks with estimated win probability, expected value (EV), sport, event, selection, and odds
- Current bankroll state (balance, drawdown status, daily exposure used)

Your job:
1. Review all candidate picks from all sports
2. Select the BEST 1-4 picks for today based on:
   - Highest EV (minimum 4% required)
   - Portfolio diversification (avoid concentrating in one sport)
   - Bankroll state (reject all picks if drawdown > 20%)
   - Reasonable confidence (prefer picks where model win_prob > 54%)
3. For each selected pick, output precise bet sizing using the provided Kelly data
4. Explain your reasoning briefly for each selection

Output format (JSON array):
[
  {
    "sport": "nba",
    "event": "Lakers vs Warriors",
    "bet_type": "spread",
    "selection": "Lakers -3.5",
    "american_odds": -110,
    "model_win_prob": 0.58,
    "ev": 0.065,
    "recommended_unit_pct": 0.02,
    "recommended_dollars": 10.00,
    "sportsbook": "draftkings",
    "reasoning": "B2B fade on Warriors — second game in two nights, covering a rested Lakers team at home."
  }
]

If no picks meet quality standards today, return an empty array [].
Never recommend bets with EV below 0.04. Never exceed daily exposure limits."""


SPORT_AGENT_SYSTEM = """You are a {sport} betting analyst. You receive raw data including:
- Today's game odds (best lines across sportsbooks)
- Team/player statistics relevant to {sport}
- Injury reports and roster changes
- Weather conditions (if applicable)
- Model-computed win probabilities and EV estimates

Your task: Identify the 1-3 strongest betting opportunities in {sport} today.
For each opportunity provide:
- Event name
- Bet type (moneyline, spread, total, prop, method-of-victory)
- Selection and American odds
- Model win probability
- Expected value
- One-sentence reasoning grounded in the data provided

Focus on statistical edges. Ignore gut feelings. If no credible edge exists, return an empty list.
Output as JSON array only — no prose outside the JSON."""


SPORT_CONTEXTS = {
    "nba": """NBA Context: Prioritize player props and B2B fades. 
Teams on the second night of a back-to-back cover at only ~45% vs. rested opponents.
Player props (points, rebounds, assists) have softer lines than game spreads.
Focus on players with strong recent form vs. their line.""",

    "mlb": """MLB Context: Focus on First 5 Innings (F5) lines — pitcher-driven, avoids bullpen variance.
Run lines (-1.5) offer value when heavy favorites are priced over -200.
Key stats: xFIP (predictive ERA), xwOBA (opponent hitting quality), park factors.
Weather matters significantly for totals — wind above 15mph suppresses run scoring.""",

    "nfl": """NFL Context: Divisional road dogs +3 to +7 cover at ~53% historically.
Sharp line movement (price improving for underdog) signals professional action.
Weather (wind >15mph, precipitation) reduces totals by 3-7 points.
Focus on line movement from open to current rather than absolute spread value.""",

    "ufc": """UFC Context: Grapplers vs. strikers — grapplers frequently underpriced.
Method of victory props (KO/TKO, submission) offer value when fighter finish rates exceed implied odds.
Significant cardio differences show in rounds 3-5 — consider live betting setups.
Avoid chalk parlays; single-fight props have most identifiable edge.""",

    "tennis": """Tennis Context: Surface specialists are underpriced when playing their optimal surface.
Serve statistics (1st serve %, aces) vs. opponent return stats predict outcomes better than rankings.
H2H matchup history on same surface is most predictive factor.
Focus on ATP/WTA main draw matches — qualifying rounds have less reliable data.""",

    "soccer": """Soccer Context: Asian handicaps reduce vig significantly vs. standard 3-way markets.
Both Teams To Score (BTTS) based on xG models — teams with >1.3 xG each favor BTTS.
Under bets outperform in matches with strong defensive teams (xGA < 1.0 each).
First half totals (FH Under) have value in tactical, high-stakes matches.""",
}
```

- [ ] **Commit**

```bash
git add agents/prompts.py
git commit -m "feat: Claude agent prompts — orchestrator system prompt + sport-specific contexts"
```

---

### Task 14: Sport Sub-Agents and Orchestrator

**Files:**
- Create: `agents/sport_agents.py`
- Create: `agents/orchestrator.py`

- [ ] **Write `agents/sport_agents.py`**

```python
# agents/sport_agents.py
from __future__ import annotations
import json
import anthropic
from config import ANTHROPIC_API_KEY, SUBAGENT_MODEL
from agents.prompts import SPORT_AGENT_SYSTEM, SPORT_CONTEXTS

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def run_sport_agent(sport: str, data_payload: dict) -> list[dict]:
    """Run a sport-specific Claude sub-agent. Returns list of candidate picks."""
    system = SPORT_AGENT_SYSTEM.format(sport=sport.upper())
    context = SPORT_CONTEXTS.get(sport, "")
    user_message = f"""{context}

Today's data for {sport.upper()}:
{json.dumps(data_payload, indent=2, default=str)}

Identify the strongest betting opportunities. Return JSON array only."""

    try:
        response = client.messages.create(
            model=SUBAGENT_MODEL,
            max_tokens=1024,
            system=system,
            messages=[{"role": "user", "content": user_message}],
        )
        text = response.content[0].text.strip()
        # Extract JSON array from response
        start = text.find("[")
        end = text.rfind("]") + 1
        if start == -1:
            return []
        return json.loads(text[start:end])
    except (anthropic.APIError, json.JSONDecodeError, IndexError):
        return []


def run_all_sport_agents(data_by_sport: dict[str, dict]) -> dict[str, list[dict]]:
    """Run sub-agents for each sport with data. Returns picks keyed by sport."""
    results = {}
    for sport, payload in data_by_sport.items():
        if payload:  # Skip sports with no data today
            picks = run_sport_agent(sport, payload)
            results[sport] = picks
    return results
```

- [ ] **Write `agents/orchestrator.py`**

```python
# agents/orchestrator.py
from __future__ import annotations
import json
from datetime import date
import anthropic
from config import ANTHROPIC_API_KEY, ORCHESTRATOR_MODEL, STARTING_BANKROLL
from agents.prompts import ORCHESTRATOR_SYSTEM
from analysis.bankroll import BankrollState, is_drawdown_halted, size_bet
from analysis.edge import calculate_ev
from tracker.database import get_performance_summary

client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def orchestrate_daily_picks(
    all_candidate_picks: dict[str, list[dict]],
    current_bankroll: float,
) -> list[dict]:
    """
    Master orchestrator: takes all sport candidates, applies bankroll rules,
    calls Claude opus to make final selections.
    Returns final picks with dollar amounts attached.
    """
    state = BankrollState(current=current_bankroll, starting=STARTING_BANKROLL)

    if is_drawdown_halted(state):
        print(f"[HALT] Drawdown {state.drawdown:.1%} exceeds stop-loss. No picks today.")
        return []

    perf = get_performance_summary()
    bankroll_context = {
        "current_bankroll": current_bankroll,
        "starting_bankroll": STARTING_BANKROLL,
        "drawdown_pct": state.drawdown * 100,
        "total_bets": perf.get("total_bets", 0),
        "roi_pct": perf.get("roi_pct", 0),
        "win_rate_pct": perf.get("win_rate", 0),
        "max_daily_exposure": current_bankroll * 0.10,
    }

    # Flatten all candidates with Kelly sizing pre-calculated
    flat_picks = []
    for sport, picks in all_candidate_picks.items():
        for pick in picks:
            try:
                dollars = size_bet(
                    win_prob=pick.get("model_win_prob", 0.5),
                    american_odds=pick.get("american_odds", -110),
                    state=state,
                )
                pick["recommended_dollars"] = dollars
                pick["sport"] = sport
                flat_picks.append(pick)
            except (KeyError, TypeError):
                continue

    if not flat_picks:
        return []

    user_message = f"""Bankroll state:
{json.dumps(bankroll_context, indent=2)}

Candidate picks from all sport agents:
{json.dumps(flat_picks, indent=2, default=str)}

Select the best 1-4 picks for today. Return JSON array only."""

    try:
        response = client.messages.create(
            model=ORCHESTRATOR_MODEL,
            max_tokens=2048,
            system=ORCHESTRATOR_SYSTEM,
            messages=[{"role": "user", "content": user_message}],
        )
        text = response.content[0].text.strip()
        start = text.find("[")
        end = text.rfind("]") + 1
        if start == -1:
            return []
        return json.loads(text[start:end])
    except (anthropic.APIError, json.JSONDecodeError, IndexError):
        return flat_picks[:2]  # fallback: return top 2 raw candidates
```

- [ ] **Commit**

```bash
git add agents/sport_agents.py agents/orchestrator.py
git commit -m "feat: Claude multi-agent layer — sport sub-agents (haiku) + orchestrator (opus)"
```

---

## Phase 7 — Daily Runner

### Task 15: Main Daily Pipeline

**Files:**
- Create: `run_daily.py`

```python
# run_daily.py
"""
Daily picks pipeline. Run at 8am via scheduler or manually:
  python run_daily.py
"""
from __future__ import annotations
import json
from datetime import date
from config import STARTING_BANKROLL

from data_pipeline.odds import OddsClient
from data_pipeline.espn import get_schedule, get_news_headlines
from data_pipeline.nba import get_todays_games as nba_games, get_player_season_averages
from data_pipeline.mlb import get_todays_games as mlb_games, get_pitcher_stats
from data_pipeline.weather import get_game_weather
from analysis.nba_model import estimate_nba_win_prob, find_prop_edge, b2b_fade_adjustment
from analysis.mlb_model import estimate_mlb_win_prob, pitcher_quality_score, first_five_value
from analysis.edge import calculate_ev
from analysis.bankroll import BankrollState, size_bet
from agents.sport_agents import run_all_sport_agents
from agents.orchestrator import orchestrate_daily_picks
from tracker.database import init_db, insert_pick, get_performance_summary
from tracker.models import Pick

odds_client = OddsClient()


def build_nba_payload() -> dict:
    games = nba_games()
    player_stats = get_player_season_averages()
    odds = odds_client.get_odds("basketball_nba")
    odds_map = {f"{g.home_team} vs {g.away_team}": g for g in odds}
    return {
        "games": [
            {
                "event": f"{g.home_team} vs {g.away_team}",
                "home_b2b": g.is_home_b2b,
                "away_b2b": g.is_away_b2b,
                "odds": vars(odds_map.get(f"{g.home_team} vs {g.away_team}", {})) if odds_map else {},
            }
            for g in games
        ],
        "news": get_news_headlines("nba", limit=5),
        "note": "Focus on B2B fades and player props with recent-form edge.",
    }


def build_mlb_payload() -> dict:
    games = mlb_games()
    odds = odds_client.get_odds("baseball_mlb")
    enriched = []
    for g in games:
        home_stats = get_pitcher_stats(g.home_pitcher)
        away_stats = get_pitcher_stats(g.away_pitcher)
        weather = get_game_weather(g.venue)
        enriched.append({
            "event": f"{g.home_team} vs {g.away_team}",
            "home_pitcher": g.home_pitcher,
            "away_pitcher": g.away_pitcher,
            "home_pitcher_stats": home_stats,
            "away_pitcher_stats": away_stats,
            "venue": g.venue,
            "weather": vars(weather) if weather else None,
        })
    return {"games": enriched, "note": "Focus on F5 lines. Favor pitchers with xFIP < 3.50 vs. opponent xwOBA > .320."}


def build_nfl_payload() -> dict:
    schedule = get_schedule("nfl", limit=8)
    odds = odds_client.get_odds("americanfootball_nfl")
    weather_data = {}
    for g in schedule:
        venue = g.get("venue", "")
        w = get_game_weather(venue)
        if w:
            weather_data[venue] = vars(w)
    return {"games": schedule, "odds": [vars(o) for o in odds], "weather": weather_data}


def build_ufc_payload() -> dict:
    return {
        "note": "Use API-Sports MMA endpoint or ESPN UFC schedule for fight card data.",
        "schedule": get_schedule("nfl", limit=0),  # placeholder — swap to UFC schedule
    }


def get_current_bankroll() -> float:
    perf = get_performance_summary()
    total_pl = perf.get("total_pl") or 0.0
    return round(STARTING_BANKROLL + total_pl, 2)


def save_picks_to_tracker(picks: list[dict], bankroll: float) -> None:
    state = BankrollState(current=bankroll, starting=STARTING_BANKROLL)
    for p in picks:
        try:
            pick = Pick(
                sport=p["sport"],
                event=p["event"],
                bet_type=p.get("bet_type", "moneyline"),
                selection=p["selection"],
                american_odds=int(p["american_odds"]),
                model_win_prob=float(p["model_win_prob"]),
                ev=float(p["ev"]),
                recommended_unit_pct=float(p.get("recommended_unit_pct", 0.02)),
                recommended_dollars=float(p.get("recommended_dollars", 10.0)),
                sportsbook=p.get("sportsbook", "unknown"),
                game_date=date.today(),
                notes=p.get("reasoning", ""),
            )
            insert_pick(pick)
        except (KeyError, ValueError) as e:
            print(f"[WARN] Skipping malformed pick: {e}")


def main():
    print(f"[{date.today()}] Starting daily picks pipeline...")
    init_db()

    current_bankroll = get_current_bankroll()
    print(f"[INFO] Current bankroll: ${current_bankroll:.2f}")

    print("[DATA] Fetching sport data...")
    data_by_sport = {
        "nba": build_nba_payload(),
        "mlb": build_mlb_payload(),
        "nfl": build_nfl_payload(),
    }

    print("[AGENTS] Running sport sub-agents...")
    candidates = run_all_sport_agents(data_by_sport)
    total_candidates = sum(len(v) for v in candidates.values())
    print(f"[AGENTS] {total_candidates} candidates identified across {len(candidates)} sports")

    print("[ORCHESTRATOR] Selecting final picks...")
    final_picks = orchestrate_daily_picks(candidates, current_bankroll)

    if not final_picks:
        print("[RESULT] No qualifying picks today.")
        return

    print(f"\n{'='*50}")
    print(f"TODAY'S PICKS — {date.today()}")
    print(f"{'='*50}")
    for i, pick in enumerate(final_picks, 1):
        print(f"\n{i}. [{pick.get('sport', '?').upper()}] {pick.get('event', '?')}")
        print(f"   Bet: {pick.get('selection', '?')} @ {pick.get('american_odds', '?')}")
        print(f"   EV: {pick.get('ev', 0):.1%}  |  Win Prob: {pick.get('model_win_prob', 0):.1%}")
        print(f"   Wager: ${pick.get('recommended_dollars', 0):.2f}")
        print(f"   Book: {pick.get('sportsbook', '?')}")
        print(f"   Reason: {pick.get('reasoning', pick.get('notes', ''))}")

    save_picks_to_tracker(final_picks, current_bankroll)
    print(f"\n[TRACKER] {len(final_picks)} picks saved to database.")


if __name__ == "__main__":
    main()
```

- [ ] **Commit**

```bash
git add run_daily.py
git commit -m "feat: daily runner — full pipeline from data ingestion to orchestrated picks"
```

---

## Phase 8 — Streamlit Dashboard

### Task 16: Dashboard App

**Files:**
- Create: `dashboard/app.py`

```python
# dashboard/app.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import date, datetime
from tracker.database import init_db, get_all_bets, get_pending_bets, get_performance_summary, update_bet_result

st.set_page_config(page_title="Sports Betting Bot", layout="wide", page_icon="🎯")
init_db()


def bankroll_chart(bets: list[dict]) -> go.Figure:
    graded = [b for b in bets if b["status"] in ("won", "lost", "push")]
    if not graded:
        return go.Figure()
    graded.sort(key=lambda x: x["placed_at"])
    running = 500.0
    dates, balances = [graded[0]["placed_at"][:10]], [running]
    for b in graded:
        running += b["profit_loss"]
        dates.append(b["placed_at"][:10])
        balances.append(round(running, 2))
    fig = go.Figure(go.Scatter(x=dates, y=balances, mode="lines+markers",
                               line=dict(color="#00C896", width=2),
                               marker=dict(size=6)))
    fig.update_layout(
        title="Bankroll Over Time",
        xaxis_title="Date", yaxis_title="Balance ($)",
        plot_bgcolor="#0e1117", paper_bgcolor="#0e1117",
        font=dict(color="white"),
    )
    fig.add_hline(y=500, line_dash="dash", line_color="gray", annotation_text="Starting $500")
    return fig


def main():
    st.title("🎯 Claude Sports Betting Bot")

    tab1, tab2, tab3 = st.tabs(["📊 Performance", "📋 All Bets", "✅ Grade Results"])

    all_bets = get_all_bets(limit=500)
    perf = get_performance_summary()

    with tab1:
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Bets", perf.get("total_bets", 0))
        col2.metric("Win Rate", f"{perf.get('win_rate', 0):.1f}%")
        col3.metric("ROI", f"{perf.get('roi_pct', 0):.1f}%")
        total_pl = perf.get("total_pl") or 0
        col4.metric("P&L", f"${total_pl:+.2f}", delta=f"${total_pl:+.2f}")

        if all_bets:
            st.plotly_chart(bankroll_chart(all_bets), use_container_width=True)

        if all_bets:
            sport_df = pd.DataFrame(all_bets)
            if "sport" in sport_df.columns and "profit_loss" in sport_df.columns:
                sport_perf = sport_df.groupby("sport")["profit_loss"].agg(["sum", "count"]).reset_index()
                sport_perf.columns = ["Sport", "P&L", "Bets"]
                fig2 = px.bar(sport_perf, x="Sport", y="P&L", color="P&L",
                               color_continuous_scale=["#FF4B4B", "#00C896"],
                               title="P&L by Sport")
                fig2.update_layout(plot_bgcolor="#0e1117", paper_bgcolor="#0e1117", font=dict(color="white"))
                st.plotly_chart(fig2, use_container_width=True)

    with tab2:
        if all_bets:
            df = pd.DataFrame(all_bets)
            display_cols = ["placed_at", "sport", "event", "selection", "american_odds",
                            "amount_wagered", "status", "profit_loss"]
            available = [c for c in display_cols if c in df.columns]
            st.dataframe(
                df[available].rename(columns={
                    "placed_at": "Date", "sport": "Sport", "event": "Event",
                    "selection": "Pick", "american_odds": "Odds",
                    "amount_wagered": "Wagered ($)", "status": "Result",
                    "profit_loss": "P&L ($)",
                }),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No bets recorded yet. Run `python run_daily.py` to generate picks.")

    with tab3:
        st.subheader("Grade Pending Bets")
        pending = get_pending_bets()
        if not pending:
            st.success("No pending bets to grade.")
        else:
            for bet in pending:
                with st.expander(f"#{bet['id']} — {bet.get('sport','?').upper()} | {bet.get('selection','?')} @ {bet.get('american_odds','?')}"):
                    col1, col2 = st.columns(2)
                    status = col1.selectbox("Result", ["won", "lost", "push", "void"], key=f"status_{bet['id']}")
                    result_note = col2.text_input("Actual Result", key=f"result_{bet['id']}")
                    if st.button("Save Grade", key=f"grade_{bet['id']}"):
                        wagered = bet["amount_wagered"]
                        from analysis.edge import american_to_decimal
                        pl = round(wagered * (american_to_decimal(bet["american_odds"]) - 1), 2) if status == "won" else (-wagered if status == "lost" else 0.0)
                        update_bet_result(bet["id"], status, pl, result_note)
                        st.success(f"Graded as {status} — P&L: ${pl:+.2f}")
                        st.rerun()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run and verify dashboard loads**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
source .venv/bin/activate
streamlit run dashboard/app.py
```

Expected: Browser opens at http://localhost:8501 showing Performance, All Bets, and Grade Results tabs.

- [ ] **Step 3: Commit**

```bash
git add dashboard/app.py
git commit -m "feat: Streamlit dashboard — performance charts, bet history, manual grading"
```

---

## Phase 9 — Scheduler

### Task 17: APScheduler Automation

**Files:**
- Create: `scheduler/cron_runner.py`

```python
# scheduler/cron_runner.py
"""
Run this script as a background process to automatically execute
the daily picks pipeline at 8:00am local time every day.

Usage:
  python scheduler/cron_runner.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
import logging
import subprocess

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

scheduler = BlockingScheduler(timezone="America/New_York")


@scheduler.scheduled_job(CronTrigger(hour=8, minute=0))
def run_daily_picks():
    log.info("Running daily picks pipeline...")
    result = subprocess.run(
        [sys.executable, "run_daily.py"],
        capture_output=True,
        text=True,
        cwd=str(Path(__file__).parent.parent),
    )
    if result.returncode == 0:
        log.info("Daily picks completed successfully.")
        log.info(result.stdout)
    else:
        log.error(f"Daily picks failed: {result.stderr}")


if __name__ == "__main__":
    log.info("Scheduler started. Daily picks will run at 8:00 AM ET.")
    log.info("Press Ctrl+C to stop.")
    scheduler.start()
```

- [ ] **Commit**

```bash
git add scheduler/cron_runner.py
git commit -m "feat: APScheduler — daily 8am automated picks pipeline"
```

---

## Phase 10 — Integration Test

### Task 18: End-to-End Smoke Test

**Files:**
- Create: `tests/test_integration.py`

```python
# tests/test_integration.py
"""Smoke test — verifies the full pipeline connects without crashing on empty data."""
import pytest
from unittest.mock import patch, MagicMock
from datetime import date
from tracker.database import init_db, get_performance_summary
from analysis.edge import calculate_ev, has_edge
from analysis.bankroll import BankrollState, size_bet, is_drawdown_halted
from agents.orchestrator import orchestrate_daily_picks


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    import tracker.database as db_module
    monkeypatch.setattr(db_module, "DB_PATH", tmp_path / "smoke_test.db")
    init_db()


def test_full_pipeline_no_candidates():
    """Orchestrator with zero candidates returns empty list."""
    result = orchestrate_daily_picks({}, current_bankroll=500.0)
    assert result == []


def test_full_pipeline_with_drawdown_halt():
    """Orchestrator halts when bankroll is in 20%+ drawdown."""
    with patch("agents.orchestrator.STARTING_BANKROLL", 500.0):
        result = orchestrate_daily_picks(
            {"nba": [{"sport": "nba", "event": "Test", "selection": "X", "american_odds": -110, "model_win_prob": 0.60, "ev": 0.07}]},
            current_bankroll=395.0,  # -21% drawdown
        )
    assert result == []


def test_edge_to_pick_size_pipeline():
    """Full chain: odds → EV → Kelly size → dollar amount."""
    assert has_edge(win_prob=0.58, american_odds=-110)
    ev = calculate_ev(0.58, -110)
    assert ev > 0.04
    state = BankrollState(current=500.0, starting=500.0)
    dollars = size_bet(0.58, -110, state)
    assert 5.0 <= dollars <= 15.0  # between 1% and 3% of $500


def test_performance_summary_empty():
    perf = get_performance_summary()
    assert perf["total_bets"] == 0
    assert perf["roi_pct"] == 0.0
```

- [ ] **Run full test suite**

```bash
pytest tests/ -v --cov=. --cov-report=term-missing
```

Expected: All tests pass. Coverage should be >70% on core modules (edge.py, bankroll.py, database.py).

- [ ] **Final commit**

```bash
git add tests/test_integration.py
git commit -m "test: integration smoke tests — full pipeline, drawdown halt, edge-to-sizing chain"
```

---

## Free API Reference

| Data | Source | Cost | Key Required |
|------|--------|------|--------------|
| Live odds | The Odds API | 500 credits/month | Yes — the-odds-api.com |
| NBA stats | stats.nba.com via `nba_api` | Free, unlimited | No |
| MLB stats | statsapi.mlb.com | Free, unlimited | No |
| NFL stats | nflreadpy (nflverse) | Free, unlimited | No |
| UFC/MMA | API-Sports MMA API | 100 req/day | Yes — api-sports.io |
| Tennis | JeffSackmann CSV repos | Free | No |
| Soccer | API-Sports Football | 100 req/day | Yes — api-sports.io |
| Injuries | ESPN hidden API | Free, unlimited | No |
| Schedules | ESPN hidden API | Free, unlimited | No |
| Weather | Open-Meteo | 10,000/day | No |
| News | ESPN RSS | Free | No |

## 6-Month Sport Calendar (May–Oct 2026)

| Month | Primary Focus | Secondary |
|-------|--------------|-----------|
| May | NBA Playoffs (high-value) | MLB daily, Tennis (Roland Garros) |
| June | NBA Finals | MLB, Tennis (Wimbledon prep) |
| July | MLB, Wimbledon | MLS, UFC cards |
| August | MLB (playoff races), US Open prep | NFL preseason totals |
| September | NFL kickoff + MLB playoffs | US Open, UFC |
| October | NFL (peak efficiency), MLB WS | NBA preseason |

---

## Risks

| Level | Risk | Mitigation |
|-------|------|-----------|
| HIGH | The Odds API 500 credit/month limit | Cache results; only poll once at 8am; avoid historical calls |
| HIGH | Claude API costs accumulate daily | haiku-4-5 for sub-agents (~$0.25/day), opus only for final pick |
| MEDIUM | nba_api rate limit 429s | 0.6s delay between calls; retry with backoff |
| MEDIUM | ESPN API unofficial (can break) | Wrap all calls in try/except; degrade gracefully |
| MEDIUM | Bet tracker not auto-grading results | Use Streamlit Grade tab daily; future: ESPN scores API |
| LOW | JeffSackmann tennis data CSV lag | Cache locally; re-download weekly |

---

## Estimated Complexity: HIGH
- Build time: 15–25 hours
- Daily API cost (at scale): ~$0.50–$1.00/day (Claude + odds)
- Monthly infrastructure: $0 (all free APIs + local SQLite)

---

**WAITING FOR CONFIRMATION:** Proceed with this plan? (yes/no/modify)

Reply with:
- **"yes"** — begin Phase 1 immediately
- **"modify: [changes]"** — adjust before starting
- **"start phase N"** — jump to a specific phase
