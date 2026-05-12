/**
 * amilli — W/L Auto-Grader
 *
 * Runs at 1am ET (5am UTC) and 3am ET (7am UTC) to grade settled bets.
 * - 1am ET: catches NBA, MLB, and early NFL games
 * - 3am ET: catches late NFL Sunday night games + west coast MLB
 *
 * Pipeline:
 *   1. Read pending picks from Sheets (status = "Pend")
 *   2. For each sport, fetch ESPN final scores
 *   3. Find matching game by team name
 *   4. Ask Claude haiku to determine W/L/Push given selection + final score
 *   5. Update Sheets column R
 *   6. Send graded summary to Telegram
 *   7. Silent if no games have finished yet
 */

import { schedules } from "@trigger.dev/sdk";
import { sendMessage }            from "./lib/telegram.js";
import { fetchScoreboard }        from "./lib/espn.js";
import { updateBetResult }        from "./lib/sheets.js";
import { gradeBetBySelection }    from "./lib/db.js";
import { fetchOdds, normalizeTeamName, SPORT_KEYS, type OddsGame } from "./lib/odds.js";
import Anthropic                  from "@anthropic-ai/sdk";
import { google }                 from "googleapis";

const HAIKU = "claude-haiku-4-5-20251001";
const SHEET_ID = () => process.env.GOOGLE_SHEET_ID ?? "";

// ── Read pending picks from Sheets ────────────────────────────────────────────

interface PendingPick {
  row:          number;
  sport:        string;
  event:        string;
  selection:    string;
  americanOdds: number;
}

async function readPendingPicks(): Promise<PendingPick[]> {
  if (!SHEET_ID()) return [];
  const b64 = process.env.GOOGLE_SERVICE_ACCOUNT_B64 ?? "";
  if (!b64) return [];

  try {
    const credentials = JSON.parse(Buffer.from(b64, "base64").toString("utf-8"));
    const auth        = new google.auth.GoogleAuth({
      credentials,
      scopes: ["https://www.googleapis.com/auth/spreadsheets"],
    });
    const sheets = google.sheets({ version: "v4", auth });
    const res    = await sheets.spreadsheets.values.get({
      spreadsheetId: SHEET_ID(),
      range:         "'All Sports'!A:R",
    });

    const today = new Date().toISOString().split("T")[0];
    const rows  = (res.data.values ?? []).slice(7); // skip config + header rows

    return rows
      .map((r, i) => ({
        row:          i + 8,
        sport:        (r[1] ?? "").toLowerCase(),
        event:        r[3]  ?? "",
        selection:    r[5]  ?? "",
        americanOdds: parseInt(r[8] ?? "0") || 0,
        result:       r[17] ?? "Pend",
        date:         r[0]  ?? "",
      }))
      .filter((r) => r.date === today && r.result === "Pend" && r.americanOdds !== 0)
      .map(({ row, sport, event, selection, americanOdds }) => ({
        row, sport, event, selection, americanOdds,
      }));
  } catch (e: any) {
    console.error("[AutoGrade] Could not read pending picks:", e.message);
    return [];
  }
}

// ── Claude W/L determination ──────────────────────────────────────────────────

async function determineResult(
  selection: string,
  finalScore: string,
): Promise<"W" | "L" | "Push" | null> {
  const key = process.env.ANTHROPIC_API_KEY;
  if (!key) return null;

  try {
    const client   = new Anthropic({ apiKey: key });
    const response = await client.messages.create({
      model:      HAIKU,
      max_tokens: 20,
      system:     "You are a sports bet grader. Given a selection and final score, respond with exactly one word: W, L, or Push. Nothing else.",
      messages:   [{
        role:    "user",
        content: `Selection: ${selection}\nFinal score: ${finalScore}\nResult?`,
      }],
    });
    const text = ((response.content[0] as any).text ?? "").trim().toUpperCase();
    if (text === "W" || text === "WIN")   return "W";
    if (text === "L" || text === "LOSS")  return "L";
    if (text === "PUSH")                  return "Push";
    return null;
  } catch {
    return null;
  }
}

// ── Closing-line / CLV helpers ───────────────────────────────────────────────

function selectionUsesSpread(selection: string): boolean {
  return /\b[+-]\d+(?:\.\d+)?\b/.test(selection);
}

function findClosingOdds(pick: PendingPick, games: OddsGame[]): number | undefined {
  const eventLower = pick.event.toLowerCase();
  const selectionLower = pick.selection.toLowerCase();
  const game = games.find((g) => {
    const homeName = normalizeTeamName(g.homeTeam);
    const awayName = normalizeTeamName(g.awayTeam);
    return Boolean(
      (homeName && eventLower.includes(homeName)) ||
      (awayName && eventLower.includes(awayName))
    );
  });
  if (!game) return undefined;

  if (selectionLower.includes("over")) return game.bestOverOdds;
  if (selectionLower.includes("under")) return game.bestUnderOdds;

  const homeName = normalizeTeamName(game.homeTeam);
  const awayName = normalizeTeamName(game.awayTeam);
  const isSpread = selectionUsesSpread(pick.selection);

  if (homeName && selectionLower.includes(homeName)) {
    return isSpread ? game.bestHomeSpreadOdds : game.bestHomeOdds;
  }
  if (awayName && selectionLower.includes(awayName)) {
    return isSpread ? game.bestAwaySpreadOdds : game.bestAwayOdds;
  }
  return undefined;
}

// ── Main task ────────────────────────────────────────────────────────────────

export const autoGradeAmilli = schedules.task({
  id:          "amilli-auto-grade",
  cron:        "0 5,7 * * *",   // 5am UTC = 1am ET, 7am UTC = 3am ET
  maxDuration: 120,

  run: async () => {
    console.log("[amilli] Auto-grade run starting...");

    const pending = await readPendingPicks();
    if (!pending.length) {
      console.log("[amilli] No pending picks to grade");
      return { graded: 0 };
    }

    console.log(`[amilli] ${pending.length} pending pick(s) to check`);

    // Group by sport
    const bySport: Record<string, PendingPick[]> = {};
    for (const pick of pending) {
      (bySport[pick.sport] ??= []).push(pick);
    }

    const gradedResults: string[] = [];
    let gradedCount = 0;

    for (const [sport, picks] of Object.entries(bySport)) {
      // Fetch ESPN final scores for this sport
      const [games, closingLines] = await Promise.all([
        fetchScoreboard(sport),
        SPORT_KEYS[sport] ? fetchOdds(SPORT_KEYS[sport]) : Promise.resolve([]),
      ]);
      const finalGames = games.filter((g) =>
        g.status === "Final" || g.status === "Game Over"
      );

      if (!finalGames.length) {
        console.log(`[amilli] ${sport.toUpperCase()}: no final games yet`);
        continue;
      }

      for (const pick of picks) {
        // Find matching game by team keyword
        const eventLower = pick.event.toLowerCase();
        const game = finalGames.find((g) =>
          g.homeTeam.toLowerCase().split(" ").some((w) => eventLower.includes(w)) ||
          g.awayTeam.toLowerCase().split(" ").some((w) => eventLower.includes(w))
        );

        if (!game || game.homeScore == null || game.awayScore == null) continue;

        const finalScore = `${game.awayTeam} ${game.awayScore}, ${game.homeTeam} ${game.homeScore}`;
        console.log(`[amilli] Grading: "${pick.selection}" | ${finalScore}`);

        const result = await determineResult(pick.selection, finalScore);
        if (!result) {
          console.log(`[amilli] Could not determine result for: ${pick.selection}`);
          continue;
        }

        const closingOdds = findClosingOdds(pick, closingLines);
        const updated = await updateBetResult(pick.selection, result, closingOdds);
        const gradedBet = await gradeBetBySelection(pick.selection, result, closingOdds);
        if (updated) {
          gradedCount++;
          const emoji = result === "W" ? "✅" : result === "L" ? "❌" : "➖";
          const clv = gradedBet?.clvPoints;
          const clvText = clv != null
            ? ` | CLV ${clv >= 0 ? "+" : ""}${clv.toFixed(3)}`
            : "";
          gradedResults.push(`${emoji} [${sport.toUpperCase()}] ${pick.selection} → *${result}*${clvText}`);
          console.log(`[amilli] Graded: ${pick.selection} → ${result}`);
        }
      }
    }

    if (!gradedCount) {
      console.log("[amilli] No picks graded — games may still be in progress");
      return { graded: 0 };
    }

    // Send Telegram summary
    const msg = `📊 *amilli — ${gradedCount} Bet${gradedCount > 1 ? "s" : ""} Graded*\n\n` +
                gradedResults.join("\n") +
                `\n\n_Results updated in Google Sheets._`;
    await sendMessage(msg);

    console.log(`[amilli] Auto-grade complete — ${gradedCount} graded`);
    return { graded: gradedCount, results: gradedResults };
  },
});
