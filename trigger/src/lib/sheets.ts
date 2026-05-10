/** Google Sheets write via googleapis — service account auth */

import { google, sheets_v4 } from "googleapis";
import type { CandidatePick } from "./claude.js";

const SHEET_ID = () => process.env.GOOGLE_SHEET_ID ?? "";

function getAuth() {
  const b64 = process.env.GOOGLE_SERVICE_ACCOUNT_B64 ?? "";
  if (!b64) throw new Error("GOOGLE_SERVICE_ACCOUNT_B64 not configured");
  const credentials = JSON.parse(Buffer.from(b64, "base64").toString("utf-8"));
  return new google.auth.GoogleAuth({
    credentials,
    scopes: ["https://www.googleapis.com/auth/spreadsheets"],
  });
}

function rowFormulas(row: number, bankrollCell = "$H$3"): Record<string, string> {
  return {
    J: `=IF(I${row}="","",IF(I${row}>0,1+I${row}/100,1+100/ABS(I${row})))`,
    K: `=IF(I${row}="","",IF(I${row}>0,100/(100+I${row}),ABS(I${row})/(ABS(I${row})+100)))`,
    M: `=IF(OR(L${row}="",K${row}=""),"",L${row}-K${row})`,
    N: `=IF(J${row}="","",J${row}*(L${row})-(1-L${row}))`,
    O: `=IF(J${row}="","",IF(J${row}-1=0,0,((J${row}-1)*(L${row})-(1-L${row}))/(J${row}-1)))`,
    P: `=IF(O${row}="","",MAX(0,O${row}*0.25))`,
    Q: `=IFERROR(ROUND(MIN(P${row}*${bankrollCell},H${row}*2.5),2),"")`,
    T: `=IF(S${row}="","",IF(S${row}>0,1+S${row}/100,1+100/ABS(S${row})))`,
    U: `=IF(OR(J${row}="",T${row}=""),"",(T${row}-J${row})/J${row})`,
  };
}

/** Append today's picks to the "All Sports" tab */
export async function appendPicks(
  picks: (CandidatePick & { stake: number })[],
): Promise<void> {
  if (!SHEET_ID() || !picks.length) return;
  try {
    const auth   = getAuth();
    const sheets = google.sheets({ version: "v4", auth });
    const today  = new Date().toISOString().split("T")[0];

    // Find the first empty row after the header (row 8+)
    const existing = await sheets.spreadsheets.values.get({
      spreadsheetId: SHEET_ID(),
      range:         "'All Sports'!A:A",
    });
    const nextRow = Math.max(8, (existing.data.values?.length ?? 7) + 1);

    const sportMap: Record<string, string> = {
      nba: "NBA", mlb: "MLB", nfl: "NFL",
      ufc: "MMA", tennis: "Tennis", soccer: "Soccer",
    };

    const rows = picks.map((p, i) => {
      const row = nextRow + i;
      const f   = rowFormulas(row);
      const sport = sportMap[p.sport?.toLowerCase() ?? ""] ?? p.sport?.toUpperCase() ?? "";
      return [
        today,           // A  Date
        sport,           // B  Sport
        sport,           // C  League
        p.event,         // D  Event
        p.betType,       // E  Market
        p.selection,     // F  Selection
        p.sportsbook,    // G  Book
        p.stake,         // H  Stake ($)
        p.americanOdds,  // I  Odds (our line)
        f.J,             // J  Decimal (formula)
        f.K,             // K  Break-even (formula)
        p.modelWinProb,  // L  Model Prob
        f.M,             // M  Edge (formula)
        f.N,             // N  EV (formula)
        f.O,             // O  Kelly Full (formula)
        f.P,             // P  Kelly ¼ (formula)
        f.Q,             // Q  Stake Suggest (formula)
        "Pend",          // R  Result ← user fills
        "",              // S  Closing Odds ← user fills (real line at bet time)
        f.T,             // T  Closing Decimal (formula)
        f.U,             // U  CLV % (formula)
        p.reasoning,     // V  Notes
      ];
    });

    await sheets.spreadsheets.values.update({
      spreadsheetId:     SHEET_ID(),
      range:             `'All Sports'!A${nextRow}:V${nextRow + rows.length - 1}`,
      valueInputOption:  "USER_ENTERED",
      requestBody:       { values: rows },
    });
    console.log(`[Sheets] Wrote ${rows.length} picks starting at row ${nextRow}`);
  } catch (e: any) {
    console.error("[Sheets] appendPicks failed:", e.message);
  }
}

/** Update result (R) and optionally closing odds (S) for a matching row */
export async function updateBetResult(
  selection: string,
  result: "W" | "L" | "Push" | "Void",
  closingOdds?: number,
): Promise<boolean> {
  if (!SHEET_ID()) return false;
  try {
    const auth   = getAuth();
    const sheets = google.sheets({ version: "v4", auth });

    // Read column F (selection) to find the matching row
    const res = await sheets.spreadsheets.values.get({
      spreadsheetId: SHEET_ID(),
      range:         "'All Sports'!F:F",
    });
    const rows = res.data.values ?? [];
    for (let i = 7; i < rows.length; i++) { // start at row 8 (index 7)
      if (rows[i]?.[0]?.toString().toLowerCase().includes(selection.toLowerCase())) {
        const rowNum = i + 1;
        await sheets.spreadsheets.values.update({
          spreadsheetId:    SHEET_ID(),
          range:            `'All Sports'!R${rowNum}`,
          valueInputOption: "USER_ENTERED",
          requestBody:      { values: [[result]] },
        });
        if (closingOdds != null) {
          await sheets.spreadsheets.values.update({
            spreadsheetId:    SHEET_ID(),
            range:            `'All Sports'!S${rowNum}`,
            valueInputOption: "USER_ENTERED",
            requestBody:      { values: [[closingOdds]] },
          });
        }
        return true;
      }
    }
    return false;
  } catch (e: any) {
    console.error("[Sheets] updateBetResult failed:", e.message);
    return false;
  }
}

/** Read today's picks from "All Sports" tab */
export async function readTodaysPicks(): Promise<string> {
  if (!SHEET_ID()) return "Google Sheets not configured.";
  const today = new Date().toISOString().split("T")[0];
  try {
    const auth   = getAuth();
    const sheets = google.sheets({ version: "v4", auth });
    const res    = await sheets.spreadsheets.values.get({
      spreadsheetId: SHEET_ID(),
      range:         "'All Sports'!A:R",
    });
    const rows = (res.data.values ?? []).slice(7); // skip header rows
    const todayRows = rows.filter((r) => r[0] === today);
    if (!todayRows.length) return `No picks logged for ${today} yet.`;

    const lines = [`📋 *Picks — ${today}*\n`];
    for (const r of todayRows) {
      const sport  = r[1]  ?? "?";
      const sel    = r[5]  ?? "?";
      const odds   = r[8]  ?? "?";
      const stake  = r[7]  ?? "?";
      const result = r[17] ?? "Pend";
      const emoji  = result === "W" ? "✅" : result === "L" ? "❌" : "⏳";
      lines.push(`${emoji} [${sport}] ${sel} @ ${odds} — $${stake} — ${result}`);
    }
    return lines.join("\n");
  } catch (e: any) {
    return `❌ Could not read picks: ${e.message}`;
  }
}
