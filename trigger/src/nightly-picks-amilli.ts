/**
 * amilli — Nightly Picks
 * Runs at 11pm ET (3am UTC) every night.
 * Generates tomorrow's picks via Python pipeline → sends to @amilli99_bot
 */
import { schedules } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";

const ROOT = path.resolve(__dirname, "../../");

function runPython(script: string, args: string[] = []): string {
  try {
    return execSync(`python3 ${path.join(ROOT, script)} ${args.join(" ")}`, {
      encoding: "utf8",
      cwd: ROOT,
      env: {
        ...process.env,
        // Map amilli vars so Python config.py finds them
        TELEGRAM_BOT_TOKEN: process.env.AMILLI_BOT_TOKEN ?? "",
        TELEGRAM_CHAT_ID:   process.env.AMILLI_CHAT_ID   ?? "",
      },
      timeout: 600_000,
    });
  } catch (err: any) {
    return (err.stdout ?? "") + "\n" + (err.message ?? "Unknown error");
  }
}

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

export const nightlyPicksAmilli = schedules.task({
  id: "amilli-nightly-picks",
  cron: "0 3 * * *",    // 3:00 AM UTC = 11:00 PM ET
  maxDuration: 600,

  retry: {
    maxAttempts: 2,
    factor: 2,
    minTimeoutInMs: 30_000,
  },

  run: async (payload) => {
    console.log(`[amilli] Nightly picks starting — ${new Date().toISOString()}`);

    const output = runPython("run_daily.py", ["--cloud"]);
    console.log("Pipeline output:\n", output);

    const picksMatch = output.match(/TODAY'S PICKS \((\d+) bet/);
    const pickCount  = picksMatch ? parseInt(picksMatch[1]) : 0;

    if (pickCount === 0 && !output.includes("NO QUALIFYING PICKS")) {
      await sendAmilli(
        `⚠️ *amilli — Picks Run Issue*\n\nThe nightly run completed but no picks were found.\n\nThis may be normal (no qualifying games) or an error. Check trigger.dev logs.`
      );
    }

    console.log(`[amilli] Done. Picks found: ${pickCount}`);
    return { picks_found: pickCount, ran_at: new Date().toISOString() };
  },
});
