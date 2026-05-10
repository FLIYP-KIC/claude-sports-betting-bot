/**
 * amilli — Manual Test
 * Trigger from the dashboard to verify the bot is working.
 *
 * Payload: { "mode": "telegram" | "dry-run" | "line-check" }
 */

import { schemaTask } from "@trigger.dev/sdk";
import { z }          from "zod";
import { sendMessage }                           from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS }  from "./lib/odds.js";
import { fetchScoreboard, findMatchResult }      from "./lib/espn.js";
import { analyzeSport, orchestratePicks }        from "./lib/claude.js";
import { readTodaysPicks }                       from "./lib/sheets.js";
import { sizeBet }                               from "./lib/math.js";

export const manualTestAmilli = schemaTask({
  id:          "amilli-manual-test",
  schema:      z.object({ mode: z.enum(["telegram", "dry-run", "line-check"]).default("telegram") }),
  maxDuration: 300,

  run: async ({ mode }) => {
    console.log(`[amilli] Manual test — mode: ${mode}`);

    // ── Telegram connection test ────────────────────────────────────────────
    if (mode === "telegram") {
      await sendMessage(
        "✅ *amilli is connected!*\n\n" +
        "Trigger.dev → Sports Betting Bot → @amilli\\_bot\n\n" +
        "📅 Schedule:\n" +
        "• 11pm ET — nightly picks (Odds API + Claude)\n" +
        "• 12am/2am/4am/6am/8am — line checks\n" +
        "• Every minute — interactive bot (Q&A, bet logging)\n\n" +
        "All tasks are pure TypeScript — no Python required.\n" +
        "Ready to roll. 🎯"
      );
      return { status: "ok", detail: "Test message sent to @amilli99_bot" };
    }

    // ── Dry run: fetch odds + run Claude analysis ───────────────────────────
    if (mode === "dry-run") {
      const bankroll = parseFloat(process.env.STARTING_BANKROLL ?? "500");
      const results: string[] = [];

      for (const sport of ["nba", "mlb", "nfl"] as const) {
        const odds = await fetchOdds(SPORT_KEYS[sport]);
        if (!odds.length) { results.push(`[${sport.toUpperCase()}] No games today`); continue; }
        const context    = oddsToContext(odds, sport);
        const candidates = await analyzeSport(sport, context);
        results.push(`[${sport.toUpperCase()}] ${candidates.length} candidate(s) found`);
      }

      const summary = results.join("\n");
      await sendMessage(`🧪 *amilli — Dry Run*\n\n${summary}`);
      return { status: "ok", summary };
    }

    // ── Line check test ─────────────────────────────────────────────────────
    if (mode === "line-check") {
      const picks = await readTodaysPicks();
      await sendMessage(`🔍 *amilli — Line Check Test*\n\n${picks}`);
      return { status: "ok", picks };
    }

    return { status: "error" };
  },
});
