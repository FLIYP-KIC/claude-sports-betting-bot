-- Phase 3 (T3.3): odds_snapshots for probability-space Closing Line Value.
-- Run in Supabase SQL Editor for project ikuuayarxwixhwusjdos.
--
-- Mirrors tracker/database.py's odds_snapshots table (SQLite). See that
-- module's insert_odds_snapshot() / latest_snapshot() /
-- update_bet_clv_from_snapshots() / compute_novig_clv() for the read/write
-- contract and the full CLV formula documentation:
--
--     clv_points = closing_novig_prob - pick_novig_prob
--
-- Two snapshots of the SAME (event, selection) at different phases —
-- "pick" (captured when the pick was generated/saved) and "close"
-- (captured near commence_time, before the book pulls the market) — let
-- grading measure how the market's own no-vig probability for our side
-- moved between the bet and the close. Positive means we beat the closing
-- line (plan §3 KPI: avg CLV of the last 30 picks > 0).

CREATE TABLE IF NOT EXISTS odds_snapshots (
    id              BIGSERIAL PRIMARY KEY,
    sport           TEXT NOT NULL,
    event           TEXT NOT NULL,
    market          TEXT NOT NULL,
    selection       TEXT NOT NULL,
    sportsbook      TEXT NOT NULL,
    american_odds   INTEGER NOT NULL,
    consensus_prob  DOUBLE PRECISION,
    commence_time   TIMESTAMPTZ NOT NULL,
    fetched_at      TIMESTAMPTZ NOT NULL,
    phase           TEXT NOT NULL CHECK (phase IN ('pick', 'close'))
);

CREATE INDEX IF NOT EXISTS idx_odds_snapshots_lookup
    ON odds_snapshots (event, selection, phase, fetched_at);

-- closing_odds / clv_points / closing_fetched on bets already exist from the
-- Phase D migration (20260511_phase_d_clv.sql) — nothing additive needed
-- there. Grading now ALSO fills those same columns from odds_snapshots
-- (probability-space CLV) when both a 'pick' and a 'close' snapshot exist;
-- the legacy odds-difference CLV path (calculate_clv_points/update_bet_clv)
-- is untouched and still used as a fallback when no snapshots exist.
