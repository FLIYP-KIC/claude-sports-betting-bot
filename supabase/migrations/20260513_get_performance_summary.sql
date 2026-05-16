-- Phase B: Add get_performance_summary RPC.
-- Run in Supabase SQL Editor for project ikuuayarxwixhwusjdos.
-- This function is called on every run_daily.py startup via supabase_db.get_performance_summary().
-- Without it, the entire pipeline crashes before fetching odds or generating picks.

CREATE OR REPLACE FUNCTION get_performance_summary()
RETURNS TABLE (
  total_bets   BIGINT,
  wins         BIGINT,
  losses       BIGINT,
  total_wagered NUMERIC,
  total_pl      NUMERIC,
  roi_pct       NUMERIC,
  win_rate      NUMERIC
)
LANGUAGE sql
STABLE
AS $$
  SELECT
    COUNT(*)                                                          AS total_bets,
    COUNT(*) FILTER (WHERE status = 'won')                           AS wins,
    COUNT(*) FILTER (WHERE status = 'lost')                          AS losses,
    COALESCE(SUM(amount_wagered), 0)                                 AS total_wagered,
    COALESCE(SUM(profit_loss), 0)                                    AS total_pl,
    CASE WHEN COALESCE(SUM(amount_wagered), 0) = 0 THEN 0
         ELSE ROUND(
           COALESCE(SUM(profit_loss), 0) / SUM(amount_wagered) * 100,
           2
         )
    END                                                              AS roi_pct,
    CASE WHEN COUNT(*) FILTER (WHERE status IN ('won','lost')) = 0 THEN 0
         ELSE ROUND(
           COUNT(*) FILTER (WHERE status = 'won')::NUMERIC
           / COUNT(*) FILTER (WHERE status IN ('won','lost')) * 100,
           2
         )
    END                                                              AS win_rate
  FROM bets;
$$;
