/**
 * amilli — UFC Picks (Saturday 6pm ET / 10pm UTC)
 *
 * UFC-specific task. Fires Saturdays — UFC events are almost always Saturday nights.
 * Exits silently if no UFC odds are available today.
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
  if (!picks.length) {
    return `🥊 *UFC Picks — ${today}*\n\nNo qualifying UFC picks this weekend (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🥊 *UFC Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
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

export const ufcPicksAmilli = schedules.task({
  id:          "amilli-ufc-picks",
  cron:        "0 22 * * 6",  // 10pm UTC Saturday = 6pm ET Saturday
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const odds = await fetchOdds(SPORT_KEYS.ufc);
    if (!odds.length) {
      console.log("[ufc] No UFC odds available this week — task exiting silently");
      return { picks: 0, reason: "no_odds" };
    }

    console.log(`[ufc] ${odds.length} fights found — analyzing`);
    const headlines = await fetchHeadlines("ufc");

    const context = [
      oddsToContext(odds, "ufc"),
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("ufc", context);
    console.log(`[ufc] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`🥊 *UFC — ${new Date().toLocaleDateString("en-US", { timeZone: "America/New_York" })}*\n\nNo qualifying UFC picks this weekend.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: UFC\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[ufc] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
