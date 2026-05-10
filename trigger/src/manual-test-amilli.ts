/**
 * amilli — Manual Test
 * Trigger from the dashboard to verify the bot is working.
 *
 * Payload: { "mode": "telegram" | "dry-run" | "line-check" }
 *
 * dry-run: runs the FULL picks pipeline (odds → Claude analysis → orchestrator →
 *          Kelly sizing → formatted picks) and sends to Telegram. Does NOT write
 *          to Sheets. Safe to run any time as a preview of what the nightly run
 *          would produce.
 */

import { schemaTask } from "@trigger.dev/sdk";
import { z }          from "zod";
import { sendMessage }                               from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS }      from "./lib/odds.js";
import { fetchHeadlines }                            from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { readTodaysPicks }                           from "./lib/sheets.js";
import { sizeBet }                                   from "./lib/math.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatDryRunMessage(
  picks: (CandidatePick & { stake: number })[],
  bankroll: number,
): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric",
    timeZone: "America/New_York",
  });

  if (!picks.length) {
    return `🧪 *amilli Dry Run — ${today}*\n\nNo qualifying picks found.\nAll candidates were below the 4% EV threshold or blocked by orchestrator rules.`;
  }

  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines: string[] = [`🧪 *amilli Dry Run — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];

  picks.forEach((p, i) => {
    const evPct  = (p.ev * 100).toFixed(1);
    const winPct = (p.modelWinProb * 100).toFixed(1);
    const sign   = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}. [${(p.sport ?? "BET").toUpperCase()}]* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${evPct}%  |  Win: ${winPct}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });

  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  lines.push(`_Dry run — not saved to Sheets._`);
  return lines.join("\n");
}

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
        "• 11pm ET — nightly picks (NFL/F1 advance)\n" +
        "• 8am ET — morning picks (NBA/MLB same-day)\n" +
        "• 12am/2am/4am/6am/8am — line checks\n" +
        "• 1am + 3am — W/L auto-grader\n" +
        "• Every minute — interactive bot (Q&A, bet logging)\n\n" +
        "Ready to roll. 🎯"
      );
      return { status: "ok", detail: "Test message sent" };
    }

    // ── Dry run: full pipeline without saving ───────────────────────────────
    if (mode === "dry-run") {
      const bankroll   = STARTING_BANKROLL();
      const allCandidates: CandidatePick[] = [];

      // Run Claude analysis for each sport
      for (const sport of ["nba", "mlb", "nfl"] as const) {
        const [odds, headlines] = await Promise.all([
          fetchOdds(SPORT_KEYS[sport]),
          fetchHeadlines(sport),
        ]);
        if (!odds.length) {
          console.log(`[amilli] ${sport.toUpperCase()}: no games`);
          continue;
        }
        const context = [
          oddsToContext(odds, sport),
          headlines.length ? `News: ${headlines.slice(0, 3).join(" | ")}` : "",
        ].filter(Boolean).join("\n\n");

        console.log(`[amilli] ${sport.toUpperCase()}: analyzing...`);
        const candidates = await analyzeSport(sport, context);
        console.log(`[amilli] ${sport.toUpperCase()}: ${candidates.length} candidates`);
        allCandidates.push(...candidates);
      }

      if (!allCandidates.length) {
        await sendMessage(`🧪 *amilli Dry Run*\n\nNo candidates found across NBA/MLB/NFL today.`);
        return { status: "ok", picks: 0 };
      }

      // Orchestrate: select best 1–4 picks
      const bankrollCtx = `Bankroll: $${bankroll}\nMax daily exposure: $${(bankroll * 0.1).toFixed(2)}`;
      const finalPicks  = await orchestratePicks(allCandidates, bankrollCtx);

      // Apply Kelly sizing
      const sized = finalPicks.map((p) => ({
        ...p,
        stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll),
      }));

      await sendMessage(formatDryRunMessage(sized, bankroll));
      return { status: "ok", picks: sized.length, selections: sized.map((p) => p.selection) };
    }

    // ── Line check test ─────────────────────────────────────────────────────
    if (mode === "line-check") {
      const picks = await readTodaysPicks();
      await sendMessage(`🔍 *amilli — Today's Picks*\n\n${picks}`);
      return { status: "ok", picks };
    }

    return { status: "error" };
  },
});
