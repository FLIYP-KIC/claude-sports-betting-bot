/**
 * amilli — NBA Picks (11pm ET / 3am UTC)
 *
 * NBA-specific task. Fires nightly during NBA season.
 * Exits silently if no NBA games have odds today.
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
    return `🏀 *NBA Picks — ${today}*\n\nNo qualifying NBA picks today (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🏀 *NBA Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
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

export const nbaPicksAmilli = schedules.task({
  id:          "amilli-nba-picks",
  cron:        "0 3 * * *",   // 3am UTC = 11pm ET
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const hasGames = await hasSportGamesToday("nba");
    if (!hasGames) {
      console.log("[nba] No NBA games today — task exiting silently");
      return { picks: 0, reason: "no_games" };
    }

    console.log(`[nba] Analyzing — bankroll $${bankroll}`);
    const [odds, headlines, scoreboard] = await Promise.all([
      fetchOdds(SPORT_KEYS.nba),
      fetchHeadlines("nba"),
      fetchScoreboard("nba"),
    ]);

    const gameContext = await buildGameContext("nba", scoreboard);
    const context = [
      oddsToContext(odds, "nba"),
      gameContext,
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("nba", context);
    console.log(`[nba] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`🏀 *NBA — ${new Date().toLocaleDateString("en-US", { timeZone: "America/New_York" })}*\n\nNo qualifying NBA picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: NBA\nMax exposure: $${(bankroll * 0.06).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[nba] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
