/**
 * amilli — Nightly Picks (11pm ET / 3am UTC)
 *
 * Pure TypeScript. No Python. Pipeline:
 *   Odds API → Claude sport sub-agents → Claude orchestrator → Telegram + Google Sheets
 */

import { schedules } from "@trigger.dev/sdk";
import { sendMessage }                    from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines, fetchScoreboard, buildGameContext } from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }                        from "./lib/math.js";
import { appendPicks }                    from "./lib/sheets.js";
import { getRaceCalendar, getDriverStandings, getLastRaceResults } from "./lib/f1.js";
import { filterActiveSports }             from "./lib/season.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");
// Full candidate list — season filter removes off-season sports at runtime
const ALL_SPORTS = ["nba", "mlb", "nfl", "ufc", "soccer"] as const;

/** Check if there's an F1 race within the next 3 days */
async function buildF1WeekendContext(): Promise<{ context: string; isActive: boolean }> {
  const calendar = await getRaceCalendar();
  if (!calendar.length) return { context: "", isActive: false };

  const today   = new Date();
  const nearest = calendar[0];
  const raceDate = new Date(nearest.date);
  const daysUntil = Math.ceil((raceDate.getTime() - today.getTime()) / (1000 * 60 * 60 * 24));

  if (daysUntil > 3) return { context: "", isActive: false };

  const [standings, lastRace] = await Promise.all([
    getDriverStandings(),
    getLastRaceResults(),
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
  parts.push("Note: F1 race winner and podium props may be available on sportsbooks this weekend.");

  return { context: parts.join("\n"), isActive: true };
}

// ── Picks message formatter ─────────────────────────────────────────────────

function formatPicksMessage(
  picks: (CandidatePick & { stake: number })[],
  bankroll: number,
): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric",
    timeZone: "America/New_York",
  });

  if (!picks.length) {
    return `🎯 *amilli — ${today}*\n\nNo qualifying picks today. Minimum 4% EV threshold not met.`;
  }

  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines: string[] = [`🎯 *Today's Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];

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

// ── Main task ────────────────────────────────────────────────────────────────

export const nightlyPicksAmilli = schedules.task({
  id:          "amilli-nightly-picks",
  cron:        "0 3 * * *",   // 3:00 AM UTC = 11:00 PM ET
  maxDuration: 300,

  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    console.log(`[amilli] Nightly picks — bankroll $${bankroll}`);

    // 1. Gather data for each sport in parallel (+ F1 race weekend check)
    const activeSports = filterActiveSports(ALL_SPORTS);
    const [sportData, f1Weekend] = await Promise.all([
      Promise.all(
        activeSports.map(async (sport) => {
          const [odds, headlines] = await Promise.all([
            fetchOdds(SPORT_KEYS[sport]),
            fetchHeadlines(sport),
          ]);
          if (!odds.length) return { sport, context: "", hasGames: false };

          // Fetch verified game facts (B2B status, injuries) for today's games
          const todayGames = await fetchScoreboard(sport);
          const gameContext = await buildGameContext(sport, todayGames);

          const context = [
            oddsToContext(odds, sport),
            gameContext,
            headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
          ].filter(Boolean).join("\n\n");
          return { sport, context, hasGames: true };
        })
      ),
      buildF1WeekendContext(),
    ]);

    // 2. Run Claude sub-agents for sports with games today
    const allCandidates: CandidatePick[] = [];
    for (const { sport, context, hasGames } of sportData) {
      if (!hasGames) { console.log(`[amilli] ${sport.toUpperCase()}: no games today`); continue; }
      console.log(`[amilli] ${sport.toUpperCase()}: analyzing...`);
      const candidates = await analyzeSport(sport, context);
      console.log(`[amilli] ${sport.toUpperCase()}: ${candidates.length} candidates`);
      allCandidates.push(...candidates);
    }

    // F1 race weekend — run analysis if active
    if (f1Weekend.isActive) {
      console.log("[amilli] F1: race weekend active, analyzing...");
      const f1Candidates = await analyzeSport("f1", f1Weekend.context);
      console.log(`[amilli] F1: ${f1Candidates.length} candidates`);
      allCandidates.push(...f1Candidates);
    }

    if (!allCandidates.length) {
      await sendMessage(
        "🎯 *amilli — Nightly Run*\n\nNo qualifying picks found today.\nMinimum 4% EV threshold not met across all active sports."
      );
      return { picks: 0 };
    }

    // 3. Orchestrator selects best 1–4 picks
    const bankrollCtx = `Bankroll: $${bankroll}\nStarting: $${STARTING_BANKROLL()}\nMax daily exposure: $${(bankroll * 0.1).toFixed(2)}`;
    const finalPicks  = await orchestratePicks(allCandidates, bankrollCtx);

    // 4. Apply Kelly sizing
    const sized = finalPicks.map((p) => ({
      ...p,
      stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll),
    }));

    // 5. Send to Telegram
    await sendMessage(formatPicksMessage(sized, bankroll));

    // 6. Write to Google Sheets
    if (sized.length) {
      await appendPicks(sized);
      console.log(`[amilli] Wrote ${sized.length} picks to Sheets`);
    }

    console.log(`[amilli] Done — ${sized.length} pick(s) sent`);
    return { picks: sized.length, selections: sized.map((p) => p.selection) };
  },
});
