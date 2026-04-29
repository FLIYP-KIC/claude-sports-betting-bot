/**
 * Trigger.dev scheduled tasks for Sports Betting Bot.
 *
 * Schedule (all times ET → UTC offset -4 during EDT):
 *   11:00 PM ET = 03:00 UTC  → nightly full picks run
 *   12:00 AM ET = 04:00 UTC  → line check
 *    2:00 AM ET = 06:00 UTC  → line check
 *    4:00 AM ET = 08:00 UTC  → line check
 *    6:00 AM ET = 10:00 UTC  → line check
 *    8:00 AM ET = 12:00 UTC  → line check
 *
 * Deploy:
 *   cd trigger && npx trigger.dev@latest deploy
 *
 * Environment variables needed in trigger.dev dashboard:
 *   RAILWAY_API_URL — e.g. https://claude-sports-betting-bot.up.railway.app
 *   API_SECRET      — matches the API_SECRET in Railway env vars
 */

import { schedules, logger } from "@trigger.dev/sdk/v3";

const RAILWAY_API_URL = process.env.RAILWAY_API_URL ?? "";
const API_SECRET      = process.env.API_SECRET ?? "";

const headers = {
  "Content-Type": "application/json",
  "Authorization": `Bearer ${API_SECRET}`,
};

async function callApi(path: string): Promise<Record<string, unknown>> {
  const url = `${RAILWAY_API_URL}${path}`;
  logger.info(`Calling ${url}`);
  const res = await fetch(url, { method: "POST", headers });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API call failed: ${res.status} — ${body}`);
  }
  return res.json();
}

// ── Nightly picks run — 11pm ET (3am UTC) ────────────────────────────────────
export const nightlyPicksTask = schedules.task({
  id: "nightly-picks",
  cron: "0 3 * * *",       // 3:00 AM UTC = 11:00 PM ET
  maxDuration: 300,          // 5 min max — nba_api can be slow
  run: async (payload) => {
    logger.info("Starting nightly picks run", { scheduledAt: payload.timestamp });
    const result = await callApi("/run-picks");
    logger.info("Nightly picks complete", result);
    return result;
  },
});

// ── 2-hour line checks — 12am, 2am, 4am, 6am, 8am ET ─────────────────────────
export const lineCheckTask = schedules.task({
  id: "line-check",
  cron: "0 4,6,8,10,12 * * *",  // 4,6,8,10,12 UTC = 12,2,4,6,8am ET
  maxDuration: 60,
  run: async (payload) => {
    logger.info("Running line check", { scheduledAt: payload.timestamp });
    const result = await callApi("/check-lines");
    logger.info("Line check result", result);
    return result;
  },
});
