/**
 * amilli — MLB Picks (8am ET / 12pm UTC)
 *
 * MLB-specific task. Runs after overnight injury reports drop.
 * Exits silently if no MLB games have odds today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines, fetchScoreboard, buildGameContext } from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";
import { hasSportGamesToday }  from "./lib/season.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) {
    return `⚾ *MLB Picks — ${today}*\n\nNo qualifying MLB picks today (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`⚾ *MLB Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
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

export const mlbPicksAmilli = schedules.task({
  id:          "amilli-mlb-picks",
  cron:        "0 12 * * *",  // 12pm UTC = 8am ET
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const hasGames = await hasSportGamesToday("mlb");
    if (!hasGames) {
      console.log("[mlb] No MLB games today — task exiting silently");
      return { picks: 0, reason: "no_games" };
    }

    console.log(`[mlb] Analyzing — bankroll $${bankroll}`);
    const [odds, headlines, scoreboard] = await Promise.all([
      fetchOdds(SPORT_KEYS.mlb),
      fetchHeadlines("mlb"),
      fetchScoreboard("mlb"),
    ]);

    const gameContext = await buildGameContext("mlb", scoreboard);
    const context = [
      oddsToContext(odds, "mlb"),
      gameContext,
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("mlb", context);
    console.log(`[mlb] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`⚾ *MLB — ${new Date().toLocaleDateString("en-US", { timeZone: "America/New_York" })}*\n\nNo qualifying MLB picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: MLB\nMax exposure: $${(bankroll * 0.06).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[mlb] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
