/** Supabase persistence for picks and bets — mirrors tracker/supabase_db.py */

import { createClient } from "@supabase/supabase-js";
import type { CandidatePick } from "./claude.js";

function client() {
  const url = process.env.SUPABASE_URL;
  const key = process.env.SUPABASE_KEY;
  if (!url || !key) throw new Error("SUPABASE_URL / SUPABASE_KEY not configured");
  return createClient(url, key);
}

const todayStr = () => new Date().toISOString().split("T")[0];

export interface GradedBet {
  id: string;
  profitLoss: number;
  clvPoints?: number;
}

function calcProfitLoss(stake: number, odds: number, result: "W" | "L" | "Push"): number {
  if (result === "Push") return 0;
  if (result === "L")    return -stake;
  return odds > 0 ? stake * (odds / 100) : stake * (100 / Math.abs(odds));
}

function americanToDecimal(american: number): number {
  return american > 0 ? american / 100 + 1 : 100 / Math.abs(american) + 1;
}

export function calculateClvPoints(ourOdds: number, closingOdds: number): number {
  return parseFloat((americanToDecimal(ourOdds) - americanToDecimal(closingOdds)).toFixed(4));
}

/** Insert picks + pending bets into Supabase. Silently skips if unconfigured. */
export async function savePicks(
  picks: (CandidatePick & { stake: number })[],
): Promise<void> {
  if (!process.env.SUPABASE_URL || !picks.length) return;
  const sb = client();

  for (const p of picks) {
    try {
      const { data: pickRow, error: pickErr } = await sb
        .from("picks")
        .insert({
          sport:                 p.sport ?? "unknown",
          event:                 p.event,
          bet_type:              p.betType ?? "moneyline",
          selection:             p.selection,
          american_odds:         p.americanOdds,
          model_win_prob:        p.modelWinProb,
          ev:                    p.ev,
          recommended_unit_pct:  0.02,
          recommended_dollars:   p.stake,
          sportsbook:            p.sportsbook ?? "unknown",
          game_date:             todayStr(),
          notes:                 p.reasoning ?? "",
        })
        .select("id")
        .single();

      if (pickErr || !pickRow) {
        console.error("[DB] pick insert failed:", pickErr?.message);
        continue;
      }

      const { error: betErr } = await sb.from("bets").insert({
        pick_id:        pickRow.id,
        amount_wagered: p.stake,
        american_odds:  p.americanOdds,
        status:         "pending",
      });

      if (betErr) console.error("[DB] bet insert failed:", betErr.message);
      else console.log(`[DB] Saved: ${p.selection} ($${p.stake.toFixed(2)})`);
    } catch (e: any) {
      console.error("[DB] savePicks error:", e.message);
    }
  }
}

/**
 * Grade a pending bet by selection keyword match.
 * Called from auto-grade after Sheets is updated.
 */
export async function gradeBetBySelection(
  selection: string,
  result: "W" | "L" | "Push",
  closingOdds?: number,
): Promise<GradedBet | null> {
  if (!process.env.SUPABASE_URL) return null;
  const sb = client();

  try {
    // Find today's picks whose selection contains the first keyword
    const keyword = selection.split(" ")[0];
    const { data: picks } = await sb
      .from("picks")
      .select("id")
      .eq("game_date", todayStr())
      .ilike("selection", `%${keyword}%`);

    if (!picks?.length) return null;

    const { data: bets } = await sb
      .from("bets")
      .select("id, amount_wagered, american_odds")
      .in("pick_id", picks.map((p: any) => p.id))
      .eq("status", "pending");

    if (!bets?.length) return null;

    const bet = bets[0] as any;
    const ourOdds = parseInt(bet.american_odds);
    const pl  = calcProfitLoss(
      parseFloat(bet.amount_wagered),
      ourOdds,
      result,
    );
    const dbStatus = result === "W" ? "won" : result === "L" ? "lost" : "push";
    const clvPoints = closingOdds != null ? calculateClvPoints(ourOdds, closingOdds) : undefined;
    const update: Record<string, any> = {
      status:        dbStatus,
      profit_loss:   pl,
      graded_at:     new Date().toISOString(),
      actual_result: result,
    };
    if (closingOdds != null) {
      update.closing_odds = closingOdds;
      update.clv_points = clvPoints;
      update.closing_fetched = true;
    }

    await sb.from("bets").update(update).eq("id", bet.id);

    console.log(`[DB] Graded: ${selection} → ${dbStatus} ($${pl.toFixed(2)})`);
    return { id: bet.id, profitLoss: pl, clvPoints };
  } catch (e: any) {
    console.error("[DB] gradeBetBySelection error:", e.message);
    return null;
  }
}

/**
 * Update a bet record with its closing line odds and CLV.
 * Positive CLV means our placed/recommended odds beat the closing line.
 */
export async function updateBetCLV(
  betId: string,
  closingOdds: number,
  ourOdds: number,
): Promise<number | null> {
  if (!process.env.SUPABASE_URL) return null;
  const clvPoints = calculateClvPoints(ourOdds, closingOdds);
  const { error } = await client()
    .from("bets")
    .update({
      closing_odds:    closingOdds,
      clv_points:      clvPoints,
      closing_fetched: true,
    })
    .eq("id", betId);
  if (error) {
    console.error("[DB] updateBetCLV failed:", error.message);
    return null;
  }
  return clvPoints;
}
