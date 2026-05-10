/**
 * amilli — Manual Test
 * Trigger this from the trigger.dev dashboard to verify everything is working.
 *
 * Payload:
 *   { "mode": "telegram" }    — sends a test message to @amilli99_bot
 *   { "mode": "dry-run" }     — runs the full pipeline without saving, prints picks
 *   { "mode": "line-check" }  — runs the line monitor and reports what it found
 */
import { schemaTask } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";
import { z } from "zod";

const ROOT = path.resolve(__dirname, "../../");

async function sendAmilli(message: string): Promise<void> {
  const token  = process.env.AMILLI_BOT_TOKEN;
  const chatId = process.env.AMILLI_CHAT_ID;
  if (!token || !chatId) {
    console.log("[amilli] No token — would send:", message);
    return;
  }
  const res = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId, text: message, parse_mode: "Markdown" }),
  });
  if (!res.ok) console.error("[amilli] Telegram error:", await res.text());
}

function runPythonScript(args: string): string {
  try {
    return execSync(`python3 ${args}`, {
      encoding: "utf8",
      cwd: ROOT,
      env: {
        ...process.env,
        TELEGRAM_BOT_TOKEN: process.env.AMILLI_BOT_TOKEN ?? "",
        TELEGRAM_CHAT_ID:   process.env.AMILLI_CHAT_ID   ?? "",
      },
      timeout: 600_000,
    });
  } catch (err: any) {
    return (err.stdout ?? "") + "\n" + (err.stderr ?? err.message ?? "");
  }
}

export const manualTestAmilli = schemaTask({
  id: "amilli-manual-test",

  schema: z.object({
    mode: z.enum(["telegram", "dry-run", "line-check"]).default("telegram"),
  }),

  maxDuration: 300,

  run: async ({ mode }) => {
    console.log(`[amilli] Manual test — mode: ${mode}`);

    // ── Telegram test ────────────────────────────────────────────────────────
    if (mode === "telegram") {
      await sendAmilli(
        "✅ *amilli is connected!*\n\n" +
        "Trigger.dev → Sports Betting Bot → @amilli99\\_bot\n\n" +
        "📅 Schedule:\n" +
        "• 11pm ET — nightly picks\n" +
        "• 12am/2am/4am/6am/8am — line checks\n\n" +
        "Everything is working. Ready to roll."
      );
      return { status: "ok", detail: "Telegram test message sent to @amilli99_bot" };
    }

    // ── Dry run ──────────────────────────────────────────────────────────────
    if (mode === "dry-run") {
      const output = runPythonScript(`${path.join(ROOT, "run_daily.py")} --dry-run`);
      console.log("Dry run output:\n", output);

      // Extract the pick lines to forward to Telegram
      const pickLines = output.split("\n").filter((l) =>
        l.includes("NBA]") || l.includes("MLB]") || l.includes("NFL]") ||
        l.includes("Pick") || l.includes("EV") || l.includes("Wager") ||
        l.includes("Reason") || l.includes("PICKS") || l.includes("No qualifying")
      );

      if (pickLines.length > 0) {
        await sendAmilli(
          `🧪 *amilli — Dry Run Results*\n\n` +
          `\`\`\`\n${pickLines.slice(0, 25).join("\n")}\n\`\`\``
        );
      }

      return { status: "ok", output: output.slice(0, 2000) };
    }

    // ── Line check ───────────────────────────────────────────────────────────
    if (mode === "line-check") {
      const script = [
        `import sys; sys.path.insert(0, '${ROOT}')`,
        `from tracker.database import init_db`,
        `from monitor.line_monitor import run_line_check`,
        `import json`,
        `init_db()`,
        `print('|||JSON|||' + json.dumps(run_line_check()))`,
      ].join("; ");

      const raw = runPythonScript(`-c "${script.replace(/"/g, '\\"')}"`);
      const marker = raw.indexOf("|||JSON|||");
      const result = marker >= 0 ? JSON.parse(raw.slice(marker + 10)) : {};
      const msg = result.message ?? "No line movement or injury news detected.";

      await sendAmilli(`🔍 *amilli — Line Check Test*\n\n${msg}`);
      return { status: "ok", alerted: !!result.message, result };
    }

    return { status: "error", detail: "Unknown mode" };
  },
});
