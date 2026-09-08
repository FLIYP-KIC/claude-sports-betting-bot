from __future__ import annotations
import sqlite3
from pathlib import Path
from datetime import date, datetime, timezone
from tracker.models import Pick, Bet, BankrollSnapshot, OddsSnapshot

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

            CREATE TABLE IF NOT EXISTS odds_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sport TEXT NOT NULL,
                event TEXT NOT NULL,
                market TEXT NOT NULL,
                selection TEXT NOT NULL,
                sportsbook TEXT NOT NULL,
                american_odds INTEGER NOT NULL,
                consensus_prob REAL,
                commence_time TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                phase TEXT NOT NULL CHECK (phase IN ('pick', 'close'))
            );

            CREATE INDEX IF NOT EXISTS idx_odds_snapshots_lookup
                ON odds_snapshots (event, selection, phase, fetched_at);

            -- Per-game model evaluation: every game the engine PRICED, bet or
            -- not. Distinct from odds_snapshots, which records only games that
            -- became picks -- a sample selected on |p_final - anchor|, the
            -- exact quantity BLEND_WEIGHTS controls, and therefore useless for
            -- fitting it at any size. Unique per (event, game_date) so the
            -- 07:00 and 11:00 runs cannot double-count a game, and so a repeat
            -- meeting later in a series is still its own row.
            CREATE TABLE IF NOT EXISTS model_evaluations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sport TEXT NOT NULL,
                event TEXT NOT NULL,
                game_date TEXT NOT NULL,
                home_team TEXT NOT NULL,
                away_team TEXT NOT NULL,
                commence_time TEXT NOT NULL,
                anchor_home REAL NOT NULL,
                alpha_raw_home REAL,
                alpha_cal_home REAL,
                p_final_home REAL NOT NULL,
                blend_weight REAL NOT NULL,
                calibration_method TEXT,
                calibration_a REAL,
                calibration_b REAL,
                became_pick INTEGER NOT NULL DEFAULT 0,
                home_win INTEGER,
                graded_at TEXT,
                captured_at TEXT NOT NULL,
                -- The market's LAST price before first pitch. Compared against
                -- p_final_home this asks whether the model's morning
                -- divergence predicted where the market ended up -- measurable
                -- per game, where the outcome-based w fit needs thousands.
                closing_anchor_home REAL,
                closing_captured_at TEXT,
                UNIQUE (event, game_date)
            );

            CREATE INDEX IF NOT EXISTS idx_model_evaluations_ungraded
                ON model_evaluations (game_date) WHERE home_win IS NULL;

            -- Per-game weather, collected on every MLB run whether or not a
            -- model consumes it yet. The moneyline engine ignores weather;
            -- a totals model will need it, and Open-Meteo serves current
            -- conditions only -- history cannot be backfilled later. So we
            -- start banking it now. azimuth is the plate-to-centerfield
            -- bearing, which combined with wind_direction_deg yields
            -- "blowing out to left" rather than a raw compass number.
            CREATE TABLE IF NOT EXISTS game_weather (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                game_date TEXT NOT NULL,
                event TEXT NOT NULL,
                venue TEXT NOT NULL,
                venue_id INTEGER,
                temperature_f REAL,
                wind_speed_mph REAL,
                wind_direction_deg REAL,
                azimuth_deg REAL,
                elevation_ft REAL,
                precipitation_mm REAL,
                description TEXT,
                fetched_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_game_weather_lookup
                ON game_weather (game_date, event);

            -- Per-team bullpen quality as of a capture date. Unlike weather,
            -- this IS reconstructable later (pitching_stats_range accepts any
            -- date range), so daily capture is for provenance, resilience, and
            -- speed rather than correctness: an immutable record of what the
            -- model saw, a local source if Baseball Reference goes down, and
            -- no re-scrape on the second run of the day.
            CREATE TABLE IF NOT EXISTS bullpen_stats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                as_of_date TEXT NOT NULL,
                season INTEGER NOT NULL,
                team TEXT NOT NULL,
                bullpen_fip REAL NOT NULL,
                innings REAL NOT NULL,
                pitchers INTEGER,
                window_start TEXT NOT NULL,
                fetched_at TEXT NOT NULL,
                UNIQUE (as_of_date, team)
            );

            CREATE INDEX IF NOT EXISTS idx_bullpen_stats_lookup
                ON bullpen_stats (as_of_date, team);

            -- One row per pitcher per game, harvested from MLB boxscores.
            -- RAW appearances rather than aggregated FIP on purpose: the
            -- aggregation window, the innings floor, and any future leverage
            -- weighting then become local re-derivations instead of a 90-minute
            -- re-harvest. Exists because the Baseball Reference path drops 18.6%
            -- of relief innings as unsplittable multi-team rows (traded players)
            -- -- boxscores attribute every appearance to the team the pitcher
            -- actually threw for, so that bias does not exist here.
            -- Starters are stored too (is_starter=1): they cost nothing extra
            -- and are what finally makes k_starter fittable.
            CREATE TABLE IF NOT EXISTS reliever_appearances (
                game_id      INTEGER NOT NULL,
                game_date    TEXT    NOT NULL,
                season       INTEGER NOT NULL,
                team         TEXT    NOT NULL,
                pitcher_id   INTEGER NOT NULL,
                pitcher_name TEXT,
                is_starter   INTEGER NOT NULL,
                innings      REAL    NOT NULL,
                earned_runs  REAL,
                walks        REAL,
                strikeouts   REAL,
                home_runs    REAL,
                PRIMARY KEY (game_id, pitcher_id)
            );

            CREATE INDEX IF NOT EXISTS idx_reliever_appearances_lookup
                ON reliever_appearances (team, game_date, is_starter);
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


def insert_appearances(rows: list[dict]) -> int:
    """Store pitcher appearances. Idempotent on (game_id, pitcher_id).

    Returns rows written. Best-effort — 0 on failure, never raises.
    """
    if not rows:
        return 0
    try:
        with get_connection() as conn:
            conn.executemany(
                """INSERT INTO reliever_appearances
                   (game_id, game_date, season, team, pitcher_id, pitcher_name,
                    is_starter, innings, earned_runs, walks, strikeouts, home_runs)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(game_id, pitcher_id) DO UPDATE SET
                     innings=excluded.innings, earned_runs=excluded.earned_runs,
                     walks=excluded.walks, strikeouts=excluded.strikeouts,
                     home_runs=excluded.home_runs, is_starter=excluded.is_starter""",
                [
                    (r["game_id"], r["game_date"], r["season"], r["team"],
                     r["pitcher_id"], r.get("pitcher_name"), int(r["is_starter"]),
                     r["innings"], r.get("earned_runs"), r.get("walks"),
                     r.get("strikeouts"), r.get("home_runs"))
                    for r in rows
                ],
            )
        return len(rows)
    except Exception:
        return 0


def harvested_game_ids(season: int) -> set[int]:
    """game_ids already stored for a season — the harvest's resume marker."""
    try:
        with get_connection() as conn:
            return {
                r[0] for r in conn.execute(
                    "SELECT DISTINCT game_id FROM reliever_appearances WHERE season = ?",
                    (season,),
                )
            }
    except Exception:
        return set()


def upsert_bullpen_stats(as_of_date: str, season: int, window_start: str,
                         stats: dict[str, dict]) -> int:
    """Store one capture of per-team bullpen quality. Returns rows written.

    Upsert on (as_of_date, team): re-running the same day refreshes rather
    than duplicating, so picks-morning and digest-noon both writing is
    harmless. Best-effort — returns 0 on failure, never raises.
    """
    if not stats:
        return 0
    try:
        now = datetime.now().isoformat()
        with get_connection() as conn:
            conn.executemany(
                """INSERT INTO bullpen_stats
                   (as_of_date, season, team, bullpen_fip, innings, pitchers,
                    window_start, fetched_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(as_of_date, team) DO UPDATE SET
                     bullpen_fip=excluded.bullpen_fip,
                     innings=excluded.innings,
                     pitchers=excluded.pitchers,
                     window_start=excluded.window_start,
                     fetched_at=excluded.fetched_at""",
                [
                    (as_of_date, season, team, s["fip"], s["innings"],
                     s.get("pitchers"), window_start, now)
                    for team, s in stats.items()
                ],
            )
        return len(stats)
    except Exception:
        return 0


def get_latest_bullpen_stats(max_age_days: int = 7) -> tuple[str, dict[str, dict]]:
    """Most recent stored capture within `max_age_days`. ``("", {})`` if none.

    This is the resilience path: Baseball Reference rate-limits (HTTP 429) and
    has broken outright before, so when today's fetch fails the model uses the
    last good capture rather than dropping the bullpen term entirely. Bounded
    by age because a month-old bullpen is worse than no bullpen — a team's
    relief corps turns over at the deadline.
    """
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT as_of_date FROM bullpen_stats "
                "WHERE julianday('now') - julianday(as_of_date) <= ? "
                "ORDER BY as_of_date DESC LIMIT 1", (max_age_days,)
            ).fetchone()
            if row is None:
                return "", {}
            as_of = row["as_of_date"]
        return as_of, get_bullpen_stats(as_of)
    except Exception:
        return "", {}


def get_bullpen_stats(as_of_date: str) -> dict[str, dict]:
    """Read back a capture. ``{}`` when that date was never captured."""
    try:
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT team, bullpen_fip, innings, pitchers FROM bullpen_stats "
                "WHERE as_of_date = ?", (as_of_date,)
            ).fetchall()
        return {
            r["team"]: {"fip": r["bullpen_fip"], "innings": r["innings"],
                        "pitchers": r["pitchers"]}
            for r in rows
        }
    except Exception:
        return {}


def insert_game_weather(row: dict) -> int:
    """Store one game's weather observation. Best-effort; returns 0 on failure.

    Idempotent per (game_date, event, description+temp) is deliberately NOT
    enforced: multiple observations per day are useful — conditions at the
    07:00 run and the 09:00 run differ, and a totals model wants the reading
    nearest first pitch.
    """
    try:
        with get_connection() as conn:
            cur = conn.execute(
                """INSERT INTO game_weather
                   (game_date, event, venue, venue_id, temperature_f,
                    wind_speed_mph, wind_direction_deg, azimuth_deg,
                    elevation_ft, precipitation_mm, description, fetched_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    str(row.get("game_date", "")),
                    str(row.get("event", "")),
                    str(row.get("venue", "")),
                    row.get("venue_id"),
                    row.get("temperature_f"),
                    row.get("wind_speed_mph"),
                    row.get("wind_direction_deg"),
                    row.get("azimuth_deg"),
                    row.get("elevation_ft"),
                    row.get("precipitation_mm"),
                    str(row.get("description", "")),
                    datetime.now().isoformat(),
                ),
            )
            return cur.lastrowid or 0
    except Exception:
        return 0


def void_bet(bet_id: int, reason: str) -> bool:
    """Retire a bet that can never be graded, without touching the bankroll.

    Used for picks on sports the grader cannot resolve (F1 — auto_grade.py
    reports "ESPN grading not supported for this sport"), which would otherwise
    sit status='pending' forever and be rescanned nightly by close-capture and
    auto-grade.

    Voided rows stay in the table for history but are excluded from
    get_performance_summary() — see the WHERE clause there. profit_loss is
    forced to 0.0 so a void can never move P/L.

    Returns True when a row transitioned to void, False when the id is unknown
    or already void (idempotent — safe to re-run).
    """
    with get_connection() as conn:
        cur = conn.execute(
            "UPDATE bets SET status='void', profit_loss=0.0, graded_at=?, "
            "actual_result=? WHERE id=? AND status != 'void'",
            (datetime.now().isoformat(), f"VOID: {reason}", bet_id),
        )
        return cur.rowcount > 0


def get_performance_summary() -> dict:
    with get_connection() as conn:
        # 'void' is excluded alongside 'pending': a voided bet never settled, so
        # counting it would inflate total_bets and add its stake to
        # total_wagered, silently deflating ROI.
        row = conn.execute("""
            SELECT
                COUNT(*) as total_bets,
                SUM(CASE WHEN status='won' THEN 1 ELSE 0 END) as wins,
                SUM(CASE WHEN status='lost' THEN 1 ELSE 0 END) as losses,
                SUM(amount_wagered) as total_wagered,
                SUM(profit_loss) as total_pl
            FROM bets WHERE status NOT IN ('pending', 'void')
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


def todays_pick_keys(game_date) -> set[tuple[str, str, str]]:
    """(sport, event, selection) keys already saved for `game_date`.

    Idempotency lookup for run_daily.save_picks(): both daily scheduled jobs
    (picks-morning and digest-noon) run the live pipeline, so the second run
    must be able to recognize picks the first already took. Sport is lowered
    to match save_picks' key normalization.
    """
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT sport, event, selection FROM picks WHERE game_date = ?",
            (game_date.isoformat(),),
        ).fetchall()
    return {(str(r[0]).lower(), str(r[1]), str(r[2])) for r in rows}


def get_gradable_bets(as_of: date | None = None) -> list[dict]:
    """Pending bets ready to grade: status='pending' AND the pick's
    game_date <= as_of (defaults to today).

    Unlike get_pending_bets(), this also joins p.bet_type and p.game_date —
    scripts/auto_grade.py needs both to parse the selection and to know
    which games are eligible to check. Added instead of changing
    get_pending_bets()'s existing shape (monitor/line_monitor.py, the
    dashboard, and notifications/bet_logger.py all consume that today).
    """
    cutoff = (as_of or date.today()).isoformat()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT b.*, p.selection, p.sport, p.event, p.bet_type, p.game_date "
            "FROM bets b JOIN picks p ON b.pick_id = p.id "
            "WHERE b.status='pending' AND p.game_date <= ? "
            "ORDER BY p.game_date ASC",
            (cutoff,),
        ).fetchall()
        return [dict(r) for r in rows]


# ── Odds snapshots + probability-space CLV (T3.3) ────────────────────────────
#
# calculate_clv_points()/update_bet_clv() above (Phase D, pre-existing) are
# untouched — they compute CLV from a single pair of American odds. The
# functions below are an additive, more rigorous alternative that compares
# de-vigged (no-vig) market probabilities for the SAME selection captured at
# two points in time (see analysis.edge.novig_power), which stays
# comparable across differently-shaped markets and removes vig drift from
# the signal. Both paths write the same bets.closing_odds/clv_points/
# closing_fetched columns; whichever runs last for a given bet wins.

def insert_odds_snapshot(snap: OddsSnapshot) -> int:
    """Persist one odds_snapshots row.

    ``phase`` is "pick" (captured when a pick is generated/saved) or
    "close" (captured near commence_time, before the book pulls the
    market) — see latest_snapshot() and update_bet_clv_from_snapshots().
    """
    with get_connection() as conn:
        cur = conn.execute("""
            INSERT INTO odds_snapshots
                (sport, event, market, selection, sportsbook, american_odds,
                 consensus_prob, commence_time, fetched_at, phase)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            snap.sport, snap.event, snap.market, snap.selection, snap.sportsbook,
            snap.american_odds, snap.consensus_prob,
            snap.commence_time.isoformat(), snap.fetched_at.isoformat(), snap.phase,
        ))
        return cur.lastrowid


def latest_snapshot(event: str, selection: str, phase: str) -> dict | None:
    """Most recent odds_snapshots row for (event, selection, phase), or None."""
    with get_connection() as conn:
        row = conn.execute("""
            SELECT * FROM odds_snapshots
            WHERE event=? AND selection=? AND phase=?
            ORDER BY fetched_at DESC LIMIT 1
        """, (event, selection, phase)).fetchone()
        return dict(row) if row else None


def compute_novig_clv(pick_novig_prob: float, closing_novig_prob: float) -> float:
    """Probability-space closing line value.

        clv_points = closing_novig_prob - pick_novig_prob

    Both inputs are no-vig (de-vigged) market win probabilities for the SAME
    selection — analysis.edge.novig_power()-style output, not a raw single-
    book implied probability and not our own model's probability.
    ``pick_novig_prob`` is the market's fair probability for our side at the
    moment we bet it; ``closing_novig_prob`` is the market's fair
    probability for that same side right before the game starts.

    Positive means the market moved TOWARD our side after we bet (the
    closing price implies a higher win probability for our selection than
    it did when we took it) — i.e. we beat the closing line, the standard
    definition of positive CLV and the best available proxy for long-run
    edge before enough graded bets exist to trust raw ROI (plan §3 KPI:
    avg CLV of the last 30 picks > 0). Negative means the market drifted
    away from us.
    """
    return round(closing_novig_prob - pick_novig_prob, 4)


def update_bet_clv_from_snapshots(bet_id: int, event: str, selection: str) -> float | None:
    """Compute and persist probability-space CLV for `bet_id` from odds_snapshots.

    Looks up the latest 'pick' and 'close' phase snapshots for
    (event, selection). Only writes anything when BOTH snapshots exist AND
    both have a non-null consensus_prob — otherwise the bet is left
    completely untouched and this returns None (never guess at a partial
    CLV). On success, persists closing_odds (the close snapshot's
    american_odds), clv_points (see compute_novig_clv), and
    closing_fetched=1 on the bet, and returns clv_points.
    """
    pick_snap = latest_snapshot(event, selection, "pick")
    close_snap = latest_snapshot(event, selection, "close")
    if not pick_snap or not close_snap:
        return None

    pick_prob = pick_snap.get("consensus_prob")
    close_prob = close_snap.get("consensus_prob")
    if pick_prob is None or close_prob is None:
        return None

    clv = compute_novig_clv(pick_prob, close_prob)
    with get_connection() as conn:
        conn.execute("""
            UPDATE bets SET closing_odds=?, clv_points=?, closing_fetched=1
            WHERE id=?
        """, (close_snap["american_odds"], clv, bet_id))
    return clv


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


# ── Per-game model evaluation capture (feeds the blend-weight fit) ───────────

def insert_model_evaluation(evaluation) -> None:
    """Store one per-game evaluation. Idempotent per (event, game_date).

    INSERT OR IGNORE keeps the FIRST capture of a game on a given day.
    picks-morning (07:00 local) and digest-noon (11:00 local) both run the
    full pipeline; the morning run is the one that actually produced picks,
    so first-write-wins records the state the decision was made under.
    """
    with get_connection() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO model_evaluations
               (sport, event, game_date, home_team, away_team, commence_time,
                anchor_home, alpha_raw_home, alpha_cal_home, p_final_home,
                blend_weight, calibration_method, calibration_a, calibration_b,
                became_pick, home_win, graded_at, captured_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (evaluation.sport, evaluation.event, evaluation.game_date,
             evaluation.home_team, evaluation.away_team, evaluation.commence_time,
             evaluation.anchor_home, evaluation.alpha_raw_home,
             evaluation.alpha_cal_home, evaluation.p_final_home,
             evaluation.blend_weight, evaluation.calibration_method,
             evaluation.calibration_a, evaluation.calibration_b,
             evaluation.became_pick, evaluation.home_win, evaluation.graded_at,
             evaluation.captured_at),
        )


def get_model_evaluations(graded_only: bool = False) -> list[dict]:
    """All captured evaluations, oldest first."""
    where = "WHERE home_win IS NOT NULL" if graded_only else ""
    with get_connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM model_evaluations {where} ORDER BY game_date, id"
        ).fetchall()
    return [dict(r) for r in rows]


def get_ungraded_model_evaluations() -> list[dict]:
    """Captured evaluations still awaiting an outcome, oldest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM model_evaluations WHERE home_win IS NULL "
            "ORDER BY game_date, id"
        ).fetchall()
    return [dict(r) for r in rows]


def grade_model_evaluation(event: str, game_date: str, home_win: int) -> None:
    """Attach a realized outcome. Scoped to (event, game_date) — a repeat
    meeting later in the series must not inherit this result."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE model_evaluations SET home_win = ?, graded_at = ? "
            "WHERE event = ? AND game_date = ?",
            (int(home_win), datetime.now(timezone.utc).isoformat(), event, game_date),
        )


def set_evaluation_closing_anchor(event: str, game_date: str, anchor: float) -> None:
    """Attach the market's closing anchor. FIRST write wins.

    Two close passes run daily (08:45 and 15:45 local). A day game is captured
    by the early pass and has vanished from the market by the late one; a night
    game is absent from the early pass. Should both ever see the same game, the
    earlier row is the one taken before first pitch on the tighter margin, so a
    later write must not clobber it -- hence the IS NULL guard.
    """
    with get_connection() as conn:
        conn.execute(
            "UPDATE model_evaluations SET closing_anchor_home = ?, "
            "closing_captured_at = ? "
            "WHERE event = ? AND game_date = ? AND closing_anchor_home IS NULL",
            (float(anchor), datetime.now(timezone.utc).isoformat(), event, game_date),
        )


def get_evaluations_without_close(game_date: str) -> list[dict]:
    """Rows for ``game_date`` that still have no closing anchor."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM model_evaluations "
            "WHERE game_date = ? AND closing_anchor_home IS NULL ORDER BY id",
            (game_date,),
        ).fetchall()
    return [dict(r) for r in rows]
