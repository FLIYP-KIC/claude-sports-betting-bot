/**
 * amilli — Tennis Picks (8am ET / 12pm UTC)
 *
 * Tennis-specific task. Runs during major tournaments.
 * Exits silently if no tennis odds available today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines }      from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) return `🎾 *Tennis Picks — ${today}*\n\nNo qualifying tennis picks today.`;
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🎾 *Tennis Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const tennisPicksAmilli = schedules.task({
  id:          "amilli-tennis-picks",
  cron:        "0 12 * * *",  // 12pm UTC = 8am ET
  maxDuration: 180,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const odds = await fetchOdds(SPORT_KEYS.tennis);
    if (!odds.length) {
      console.log("[tennis] No tennis odds today — task exiting silently");
      return { picks: 0, reason: "no_odds" };
    }

    console.log(`[tennis] ${odds.length} matches found — analyzing`);
    const headlines = await fetchHeadlines("tennis");
    const context = [
      oddsToContext(odds, "tennis"),
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("tennis", context);
    if (!candidates.length) {
      await sendMessage(`🎾 *Tennis*\n\nNo qualifying tennis picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: Tennis\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) { await appendPicks(sized); await savePicks(sized); }
    console.log(`[tennis] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
