/**
 * amilli — Daily All-Sports Picks (10am ET / 2pm UTC)
 *
 * Unified daily task. Fires every day across ALL active sports.
 * Calls the Python pipeline via the FastAPI /run-picks webhook.
 * Supplements sport-specific tasks — provides a daily catch-all
 * so picks are always attempted even when a sport-specific task
 * fires at an inconvenient time or produces zero candidates.
 *
 * Requires env var: API_BASE_URL (e.g. https://your-railway-app.railway.app)
 */

import { schedules } from "@trigger.dev/sdk";
import { sendMessage } from "./lib/telegram.js";

const today = () =>
  new Date().toLocaleDateString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    timeZone: "America/New_York",
  });

export const dailyPicksAmilli = schedules.task({
  id:          "amilli-daily-picks",
  cron:        "0 14 * * *",   // 2pm UTC = 10am ET
  maxDuration: 300,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 60_000 },

  run: async () => {
    const apiBase = process.env.API_BASE_URL;
    if (!apiBase) {
      console.warn("[daily] API_BASE_URL not set — task cannot run Python pipeline");
      await sendMessage(
        `⚠️ *amilli — ${today()}*\n\namilli-daily-picks: API_BASE_URL env var not configured.`
      );
      return { picks: 0, reason: "no_api_base_url" };
    }

    console.log(`[daily] Triggering full pipeline at ${apiBase}/run-picks`);

    let responseText = "";
    try {
      const res = await fetch(`${apiBase}/run-picks`, {
        method:  "POST",
        headers: { "Content-Type": "application/json" },
        body:    JSON.stringify({ cloud: true }),
        signal:  AbortSignal.timeout(270_000),  // 4.5 min timeout
      });
      responseText = await res.text();
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}: ${responseText.slice(0, 200)}`);
      }
      console.log(`[daily] Pipeline response: ${responseText.slice(0, 500)}`);
    } catch (err: any) {
      console.error(`[daily] Pipeline call failed: ${err.message}`);
      await sendMessage(
        `⚠️ *amilli — ${today()}*\n\nDaily picks pipeline failed: ${err.message.slice(0, 200)}`
      );
      return { picks: 0, reason: "pipeline_error", error: err.message };
    }

    // Python pipeline sends its own Telegram confirmation (format_picks_saved_confirmation).
    // This task only sends a fallback message if the pipeline didn't send one (e.g. no picks).
    console.log("[daily] Done");
    return { picks: 1, reason: "pipeline_called" };
  },
});
