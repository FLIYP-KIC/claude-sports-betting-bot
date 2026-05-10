/**
 * amilli — Line Check (12am, 2am, 4am, 6am, 8am ET)
 *
 * Pure TypeScript. Reads today's picks from Google Sheets, fetches
 * current odds, alerts @amilli99_bot only if something actionable found.
 * Silent if nothing has changed.
 */

import { schedules } from "@trigger.dev/sdk";
import { sendMessage }                    from "./lib/telegram.js";
import { fetchOdds, SPORT_KEYS }          from "./lib/odds.js";
import { fetchHeadlines }                 from "./lib/espn.js";
import { google }                         from "googleapis";

const SHEET_ID     = () => process.env.GOOGLE_SHEET_ID ?? "";
const ML_THRESHOLD = 15;   // moneyline move worth alerting

interface StoredPick {
  sport:       string;
  selection:   string;
  event:       string;
  americanOdds: number;
  row:          number;
}

// ── Read today's pending picks from Sheets ───────────────────────────────────

async function readPendingPicks(): Promise<StoredPick[]> {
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
    const rows  = (res.data.values ?? []).slice(7);

    return rows
      .map((r, i) => ({
        sport:        (r[1] ?? "").toLowerCase(),
        event:        r[3]  ?? "",
        selection:    r[5]  ?? "",
        americanOdds: parseInt(r[8] ?? "0") || 0,
        result:       r[17] ?? "Pend",
        date:         r[0]  ?? "",
        row:          i + 8,
      }))
      .filter((r) => r.date === today && r.result === "Pend" && r.americanOdds !== 0)
      .map(({ sport, selection, event, americanOdds, row }) =>
        ({ sport, selection, event, americanOdds, row })
      );
  } catch (e: any) {
    console.error("[LineCheck] Could not read Sheets:", e.message);
    return [];
  }
}

// ── Check current lines vs stored ────────────────────────────────────────────

interface LineAlert {
  sport:        string;
  selection:    string;
  event:        string;
  storedOdds:   number;
  currentOdds:  number;
  movement:     number;
  direction:    string;
}

async function checkMovement(picks: StoredPick[]): Promise<LineAlert[]> {
  const sportGroups: Record<string, StoredPick[]> = {};
  for (const p of picks) {
    (sportGroups[p.sport] ??= []).push(p);
  }

  const alerts: LineAlert[] = [];

  for (const [sport, bets] of Object.entries(sportGroups)) {
    const key = SPORT_KEYS[sport];
    if (!key) continue;

    const games = await fetchOdds(key);
    for (const bet of bets) {
      const lower = bet.selection.toLowerCase();

      // Find a matching game
      const game = games.find((g) =>
        g.homeTeam.toLowerCase().split(" ").some((w) => bet.event.toLowerCase().includes(w)) ||
        g.awayTeam.toLowerCase().split(" ").some((w) => bet.event.toLowerCase().includes(w))
      );
      if (!game) continue;

      // Determine current line based on selection type
      let currentOdds: number | undefined;
      if (lower.includes("over")) currentOdds = game.bestOverOdds;
      else if (lower.includes("under")) currentOdds = game.bestUnderOdds;
      else if (game.homeTeam.toLowerCase().split(" ").some((w) => lower.includes(w)))
        currentOdds = game.bestHomeOdds;
      else if (game.awayTeam.toLowerCase().split(" ").some((w) => lower.includes(w)))
        currentOdds = game.bestAwayOdds;
      else
        currentOdds = game.bestHomeOdds ?? game.bestAwayOdds;

      if (!currentOdds) continue;

      const movement = Math.abs(currentOdds - bet.americanOdds);
      if (movement >= ML_THRESHOLD) {
        const better = (bet.americanOdds < 0 && currentOdds > bet.americanOdds) ||
                       (bet.americanOdds > 0 && currentOdds > bet.americanOdds);
        alerts.push({
          sport:       sport.toUpperCase(),
          selection:   bet.selection,
          event:       bet.event,
          storedOdds:  bet.americanOdds,
          currentOdds,
          movement,
          direction:   better ? "in your favor ✅" : "against you ⚠️",
        });
      }
    }
  }

  return alerts;
}

// ── Check injury news for teams in pending picks ──────────────────────────────

async function checkInjuryNews(picks: StoredPick[]): Promise<string[]> {
  const sports = [...new Set(picks.map((p) => p.sport))];
  const teamWords = new Set(
    picks.flatMap((p) => p.event.toLowerCase().replace(" @ ", " vs ").split(" vs ")
      .flatMap((side) => side.trim().split(" ").slice(-1)))
  );

  const injuryKW = ["out","injured","doubtful","questionable","scratch","day-to-day","surgery","il "];
  const alerts: string[] = [];

  for (const sport of sports) {
    if (!["nba","mlb","nfl"].includes(sport)) continue;
    const headlines = await fetchHeadlines(sport, 12);
    for (const h of headlines) {
      const lower = h.toLowerCase();
      const teamHit  = [...teamWords].some((w) => lower.includes(w));
      const injuryHit = injuryKW.some((kw) => lower.includes(kw));
      if (teamHit && injuryHit) alerts.push(`[${sport.toUpperCase()}] ${h}`);
    }
  }

  return alerts;
}

// ── Main task ────────────────────────────────────────────────────────────────

export const lineCheckAmilli = schedules.task({
  id:          "amilli-line-check",
  cron:        "0 4,6,8,10,12 * * *",  // 4,6,8,10,12 UTC = 12,2,4,6,8am ET
  maxDuration: 60,

  retry: { maxAttempts: 2, factor: 1.5, minTimeoutInMs: 10_000 },

  run: async () => {
    console.log("[amilli] Line check starting...");

    const pending = await readPendingPicks();
    if (!pending.length) {
      console.log("[amilli] No pending picks — nothing to check");
      return { alerted: false };
    }

    const [lineAlerts, injuryAlerts] = await Promise.all([
      checkMovement(pending),
      checkInjuryNews(pending),
    ]);

    if (!lineAlerts.length && !injuryAlerts.length) {
      console.log("[amilli] No significant changes — staying silent");
      return { alerted: false };
    }

    const lines: string[] = [`⚡ *amilli Line Check — ${new Date().toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "2-digit", minute: "2-digit" })} ET*\n`];

    if (lineAlerts.length) {
      lines.push("*📊 Line Movement:*");
      for (const a of lineAlerts) {
        const s = a.storedOdds > 0 ? `+${a.storedOdds}` : String(a.storedOdds);
        const c = a.currentOdds > 0 ? `+${a.currentOdds}` : String(a.currentOdds);
        lines.push(`• [${a.sport}] ${a.selection} | ${s} → ${c} (${a.movement} pts ${a.direction})`);
      }
      lines.push("");
    }

    if (injuryAlerts.length) {
      lines.push("*🏥 Injury/News (teams in your picks):*");
      for (const h of injuryAlerts.slice(0, 5)) lines.push(`• ${h}`);
    }

    await sendMessage(lines.join("\n"));
    console.log(`[amilli] Alert sent — ${lineAlerts.length} line moves, ${injuryAlerts.length} injury items`);
    return { alerted: true, lineAlerts: lineAlerts.length, injuryAlerts: injuryAlerts.length };
  },
});
