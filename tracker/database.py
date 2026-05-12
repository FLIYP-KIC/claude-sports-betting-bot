from __future__ import annotations
import sqlite3
from pathlib import Path
from datetime import datetime
from tracker.models import Pick, Bet, BankrollSnapshot

DB_PATH = Path(__file__).parent.parent / "data" / "bets.db"


def get_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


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
                pick_id INTEGER NOT NULL,
                placed_at TEXT NOT NULL,
                amount_wagered REAL NOT NULL,
                american_odds INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                profit_loss REAL NOT NULL DEFAULT 0.0,
                graded_at TEXT,
                actual_result TEXT DEFAULT '',
                closing_odds INTEGER,
                clv_points REAL,
                closing_fetched INTEGER NOT NULL DEFAULT 0,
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
                roi_pct REAL NOT NULL,
                avg_clv_20 REAL
            );
        """)
        _ensure_column(conn, "bets", "closing_odds", "INTEGER")
        _ensure_column(conn, "bets", "clv_points", "REAL")
        _ensure_column(conn, "bets", "closing_fetched", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "bankroll_snapshots", "avg_clv_20", "REAL")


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
                status, profit_loss, graded_at, actual_result, closing_odds,
                clv_points, closing_fetched)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """, (
            bet.pick_id, bet.placed_at.isoformat(), bet.amount_wagered,
            bet.american_odds, bet.status, bet.profit_loss,
            bet.graded_at.isoformat() if bet.graded_at else None,
            bet.actual_result, bet.closing_odds, bet.clv_points,
            int(bet.closing_fetched),
        ))
        return cur.lastrowid


def update_bet_result(bet_id: int, status: str, profit_loss: float, actual_result: str) -> None:
    with get_connection() as conn:
        conn.execute("""
            UPDATE bets SET status=?, profit_loss=?, graded_at=?, actual_result=?
            WHERE id=?
        """, (status, profit_loss, datetime.now().isoformat(), actual_result, bet_id))


def _american_to_decimal(american: int | float) -> float:
    return american / 100 + 1 if american > 0 else 100 / abs(american) + 1


def calculate_clv_points(our_odds: int | float, closing_odds: int | float) -> float:
    """Positive means our placed/recommended line beat the closing line."""
    return round(_american_to_decimal(our_odds) - _american_to_decimal(closing_odds), 4)


def update_bet_clv(bet_id: int, closing_odds: int, our_odds: int | None = None) -> float:
    with get_connection() as conn:
        if our_odds is None:
            row = conn.execute("SELECT american_odds FROM bets WHERE id=?", (bet_id,)).fetchone()
            if row is None:
                raise ValueError(f"Bet not found: {bet_id}")
            our_odds = int(row["american_odds"])
        clv = calculate_clv_points(our_odds, closing_odds)
        conn.execute("""
            UPDATE bets
            SET closing_odds=?, clv_points=?, closing_fetched=1
            WHERE id=?
        """, (closing_odds, clv, bet_id))
        return clv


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
        pl = d["total_pl"] or 0
        wins = d["wins"] or 0
        losses = d["losses"] or 0
        d["roi_pct"] = (pl / wagered * 100) if wagered > 0 else 0.0
        d["win_rate"] = (wins / (wins + losses) * 100) if (wins + losses) > 0 else 0.0
        d["total_pl"] = pl
        return d


def upsert_snapshot(snap: BankrollSnapshot) -> None:
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO bankroll_snapshots
                (snapshot_date, balance, total_wagered, total_profit_loss, win_count, loss_count, roi_pct, avg_clv_20)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(snapshot_date) DO UPDATE SET
                balance=excluded.balance,
                total_wagered=excluded.total_wagered,
                total_profit_loss=excluded.total_profit_loss,
                win_count=excluded.win_count,
                loss_count=excluded.loss_count,
                roi_pct=excluded.roi_pct,
                avg_clv_20=excluded.avg_clv_20
        """, (
            snap.snapshot_date.isoformat(), snap.balance, snap.total_wagered,
            snap.total_profit_loss, snap.win_count, snap.loss_count, snap.roi_pct,
            snap.avg_clv_20,
        ))
