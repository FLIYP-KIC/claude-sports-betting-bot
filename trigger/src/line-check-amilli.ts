/**
 * amilli — Line Check
 * Runs every 2 hours: 12am, 2am, 4am, 6am, 8am ET.
 * Checks for line movement + injuries on active picks.
 * Silent if nothing significant found — only messages @amilli99_bot with actionable info.
 */
import { schedules } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";

const ROOT = path.resolve(__dirname, "../../");

async function sendAmilli(message: string): Promise<void> {
  const token  = process.env.AMILLI_BOT_TOKEN;
  const chatId = process.env.AMILLI_CHAT_ID;
  if (!token || !chatId) return;
  await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId, text: message, parse_mode: "Markdown" }),
  });
}

function runLineCheck(): { alerted: boolean; message: string | null } {
  const script = [
    `import sys; sys.path.insert(0, '${ROOT}')`,
    `from tracker.database import init_db`,
    `from monitor.line_monitor import run_line_check`,
    `import json`,
    `init_db()`,
    `result = run_line_check()`,
    `print('|||JSON|||' + json.dumps(result))`,
  ].join("; ");

  try {
    const raw = execSync(`python3 -c "${script.replace(/"/g, '\\"')}"`, {
      encoding: "utf8",
      cwd: ROOT,
      env: {
        ...process.env,
        TELEGRAM_BOT_TOKEN: process.env.AMILLI_BOT_TOKEN ?? "",
        TELEGRAM_CHAT_ID:   process.env.AMILLI_CHAT_ID   ?? "",
      },
      timeout: 120_000,
    });
    const marker = raw.indexOf("|||JSON|||");
    if (marker === -1) return { alerted: false, message: null };
    const data = JSON.parse(raw.slice(marker + 10));
    return { alerted: !!data.message, message: data.message ?? null };
  } catch (err: any) {
    console.error("[amilli] Line check error:", err.message);
    return { alerted: false, message: null };
  }
}

export const lineCheckAmilli = schedules.task({
  id: "amilli-line-check",
  cron: "0 4,6,8,10,12 * * *",  // 4,6,8,10,12 UTC = 12,2,4,6,8am ET
  maxDuration: 60,

  retry: {
    maxAttempts: 2,
    factor: 1.5,
    minTimeoutInMs: 10_000,
  },

  run: async (payload) => {
    console.log(`[amilli] Line check — ${new Date().toISOString()}`);
    const result = runLineCheck();

    if (result.alerted && result.message) {
      await sendAmilli(result.message);
      console.log("[amilli] Alert sent to @amilli99_bot.");
    } else {
      console.log("[amilli] No significant changes — staying silent.");
    }

    return { alerted: result.alerted, ran_at: new Date().toISOString() };
  },
});
