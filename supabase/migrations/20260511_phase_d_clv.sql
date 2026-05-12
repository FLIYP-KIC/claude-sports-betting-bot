-- Phase D: Closing Line Value (CLV) feedback loop.
-- Run in Supabase SQL Editor for project ikuuayarxwixhwusjdos.

ALTER TABLE bets
  ADD COLUMN IF NOT EXISTS closing_odds INTEGER,
  ADD COLUMN IF NOT EXISTS clv_points REAL,
  ADD COLUMN IF NOT EXISTS closing_fetched BOOLEAN DEFAULT FALSE;

ALTER TABLE bankroll_snapshots
  ADD COLUMN IF NOT EXISTS avg_clv_20 REAL;
