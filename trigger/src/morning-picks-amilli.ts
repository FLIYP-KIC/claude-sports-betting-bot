/**
 * amilli — Morning Picks (8am ET / 12pm UTC)
 *
 * Runs after overnight injury reports drop and same-day lines settle.
 * Covers NBA and MLB — the sports where morning data matters most.
 * NFL lines settle days in advance so NFL is handled by nightly-picks.
 *
 * Same pipeline as nightly-picks: Odds → Claude haiku per sport →
 * Claude opus orchestrator → Kelly sizing → Telegram + Sheets.
 */

import { schedules } from "@trigger.dev/sdk";
import { sendMessage }                                from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS }       from "./lib/odds.js";
import { fetchHeadlines, fetchScoreboard, buildGameContext } from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }                                    from "./lib/math.js";
import { appendPicks }                                from "./lib/sheets.js";
import { filterActiveSports }                         from "./lib/season.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

// Same-day sports where morning injury reports and settled lines matter most
// Season filter removes off-season sports at runtime (e.g. no NFL in May)
const ALL_MORNING_SPORTS = ["nba", "mlb", "tennis", "soccer"] as const;

function formatMorningMessage(
  picks: (CandidatePick & { stake: number })[],
  bankroll: number,
): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric",
    timeZone: "America/New_York",
  });

  if (!picks.length) {
    return `☀️ *amilli Morning — ${today}*\n\nNo qualifying picks for today's games.\nMinimum 4% EV threshold not met.`;
  }

  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines: string[] = [`☀️ *Morning Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];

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
  return lines.join("\n");
}

export const morningPicksAmilli = schedules.task({
  id:          "amilli-morning-picks",
  cron:        "0 12 * * *",   // 12pm UTC = 8am ET
  maxDuration: 300,

  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    console.log(`[amilli] Morning picks — bankroll $${bankroll}`);

    // 1. Gather data for active same-day sports in parallel
    const activeSports = filterActiveSports(ALL_MORNING_SPORTS);
    const sportData = await Promise.all(
      activeSports.map(async (sport) => {
        const [odds, headlines] = await Promise.all([
          fetchOdds(SPORT_KEYS[sport]),
          fetchHeadlines(sport),
        ]);
        if (!odds.length) return { sport, context: "", hasGames: false };

        // Fetch verified game facts (B2B status, injuries) — prevents hallucination
        const todayGames  = await fetchScoreboard(sport);
        const gameContext = await buildGameContext(sport, todayGames);

        const context = [
          oddsToContext(odds, sport),
          gameContext,
          headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
        ].filter(Boolean).join("\n\n");
        return { sport, context, hasGames: true };
      })
    );

    // 2. Run Claude sub-agents for sports with games today
    const allCandidates: CandidatePick[] = [];
    for (const { sport, context, hasGames } of sportData) {
      if (!hasGames) { console.log(`[amilli] ${sport.toUpperCase()}: no games`); continue; }
      console.log(`[amilli] ${sport.toUpperCase()}: analyzing...`);
      const candidates = await analyzeSport(sport, context);
      console.log(`[amilli] ${sport.toUpperCase()}: ${candidates.length} candidates`);
      allCandidates.push(...candidates);
    }

    if (!allCandidates.length) {
      await sendMessage(`☀️ *amilli Morning*\n\nNo qualifying picks for today's NBA/MLB games.`);
      return { picks: 0 };
    }

    // 3. Orchestrate: select best 1–3 picks (smaller exposure in morning run)
    const bankrollCtx = `Bankroll: $${bankroll}\nMax daily exposure: $${(bankroll * 0.06).toFixed(2)}\nThis is the morning run — prefer higher-confidence picks only.`;
    const finalPicks  = await orchestratePicks(allCandidates, bankrollCtx);

    // 4. Apply Kelly sizing
    const sized = finalPicks.map((p) => ({
      ...p,
      stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll),
    }));

    // 5. Send to Telegram
    await sendMessage(formatMorningMessage(sized, bankroll));

    // 6. Append to Google Sheets
    if (sized.length) {
      await appendPicks(sized);
    }

    console.log(`[amilli] Morning picks done — ${sized.length} pick(s)`);
    return { picks: sized.length, selections: sized.map((p) => p.selection) };
  },
});
