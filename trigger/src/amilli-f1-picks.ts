/**
 * amilli — F1 Race Weekend Picks (Friday/Saturday 6pm ET / 10pm UTC)
 *
 * F1-specific task. Only runs when a race is within 72 hours.
 * Uses getRaceCalendar() from lib/f1.ts for race weekend detection.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";
import { getRaceCalendar, getDriverStandings, getLastRaceResults } from "./lib/f1.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

async function isF1RaceWeekend(): Promise<boolean> {
  const calendar = await getRaceCalendar();
  if (!calendar.length) return false;
  const nearest = calendar[0];
  const daysUntil = Math.ceil(
    (new Date(nearest.date).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
  );
  return daysUntil <= 3;
}

async function buildF1PicksContext(): Promise<string> {
  const calendar = await getRaceCalendar();
  if (!calendar.length) return "";
  const nearest = calendar[0];
  const daysUntil = Math.ceil(
    (new Date(nearest.date).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
  );
  const [standings, lastRace, odds] = await Promise.all([
    getDriverStandings(),
    getLastRaceResults(),
    fetchOdds(SPORT_KEYS.f1),
  ]);

  const parts: string[] = [
    `F1 Race Weekend: ${nearest.name} (${nearest.country}) — ${nearest.date}`,
    `Days until race: ${daysUntil}`,
  ];
  if (standings.length) {
    parts.push(`Championship Top 5: ${standings.slice(0, 5).map((s) => `${s.position}.${s.code}(${s.points}pts)`).join(", ")}`);
  }
  if (lastRace.results.length) {
    const top3 = lastRace.results.slice(0, 3).map((r) => `${r.position}.${r.code}`).join(", ");
    parts.push(`Last race (${lastRace.raceName}): ${top3}`);
  }
  if (odds.length) {
    parts.push(oddsToContext(odds, "f1"));
  }
  return parts.join("\n");
}

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) {
    return `🏎️ *F1 Picks — ${today}*\n\nNo qualifying F1 picks this race weekend (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🏎️ *F1 Race Weekend Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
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

export const f1PicksAmilli = schedules.task({
  id:          "amilli-f1-picks",
  cron:        "0 22 * * 5,6", // 10pm UTC Fri/Sat = 6pm ET Fri/Sat
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const isRaceWeekend = await isF1RaceWeekend();
    if (!isRaceWeekend) {
      console.log("[f1] No F1 race within 72 hours — task exiting silently");
      return { picks: 0, reason: "no_race_weekend" };
    }

    console.log("[f1] Race weekend detected — analyzing");
    const context = await buildF1PicksContext();
    if (!context) {
      console.log("[f1] Could not build F1 context — exiting");
      return { picks: 0, reason: "no_context" };
    }

    const candidates = await analyzeSport("f1", context);
    console.log(`[f1] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`🏎️ *F1 Race Weekend*\n\nNo qualifying F1 picks this weekend.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: F1\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[f1] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
