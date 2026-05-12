# Phase B: Per-Sport Trigger.dev Architecture Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the monolithic `nightly-picks-amilli.ts` and `morning-picks-amilli.ts` with 6 dedicated per-sport tasks (NBA, MLB, UFC, F1, Tennis, Soccer), each with its own schedule and season guard.

**Architecture:** Each sport task is a thin wrapper: import shared lib, run season guard, build sport context, call `analyzeSport()`, call `orchestratePicks()`, send Telegram + write Supabase + Sheets. All heavy logic stays in `trigger/src/lib/`. The two monolithic tasks are deleted after all 6 sport tasks are verified.

**Tech Stack:** TypeScript, trigger.dev SDK, existing shared lib (`odds.ts`, `espn.ts`, `claude.ts`, `db.ts`, `sheets.ts`, `telegram.ts`, `math.ts`, `season.ts`)

**Prerequisite:** Phase A complete (odds range filter and normalizeTeamName already in odds.ts).

---

## File Map

| Action | File | Change |
|--------|------|--------|
| Create | `trigger/src/amilli-nba-picks.ts` | NBA-only picks task, 11pm ET |
| Create | `trigger/src/amilli-mlb-picks.ts` | MLB-only picks task, 8am ET |
| Create | `trigger/src/amilli-ufc-picks.ts` | UFC-only picks task, Sat 6pm ET |
| Create | `trigger/src/amilli-f1-picks.ts` | F1 race weekend picks, Fri/Sat 6pm ET |
| Create | `trigger/src/amilli-tennis-picks.ts` | Tennis-only picks task, 8am ET |
| Create | `trigger/src/amilli-soccer-picks.ts` | Soccer/MLS picks task, 10am ET |
| Modify | `trigger/src/lib/season.ts` | Add `hasSportGamesToday()` async guard |
| Modify | `trigger/src/lib/odds.ts` | Add F1 SPORT_KEY |
| Delete | `trigger/src/nightly-picks-amilli.ts` | Removed after sport tasks verified |
| Delete | `trigger/src/morning-picks-amilli.ts` | Removed after sport tasks verified |

---

## Task 1: Add async season guard to season.ts

The existing `filterActiveSports()` is synchronous and month-based. The sport tasks need an async guard that also checks whether the Odds API returns any games today.

**Files:**
- Modify: `trigger/src/lib/season.ts`

- [ ] **Step 1: Add `hasSportGamesToday()` to season.ts**

Open `trigger/src/lib/season.ts`. Append after the `filterActiveSports()` function (after line 57):

```typescript
import { fetchOdds, SPORT_KEYS } from "./odds.js";

/**
 * Returns true if the sport is in-season AND the Odds API has games today/soon.
 * Use at the top of every sport task as a fast-exit guard.
 */
export async function hasSportGamesToday(sport: string): Promise<boolean> {
  if (!isInSeason(sport)) return false;
  const sportKey = SPORT_KEYS[sport.toLowerCase()];
  if (!sportKey) return false;
  const odds = await fetchOdds(sportKey);
  return odds.length > 0;
}
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add trigger/src/lib/season.ts
git commit -m "feat: add hasSportGamesToday async guard to season.ts"
```

---

## Task 2: Create amilli-nba-picks.ts

**Files:**
- Create: `trigger/src/amilli-nba-picks.ts`

- [ ] **Step 1: Create the NBA task**

Create `trigger/src/amilli-nba-picks.ts`:

```typescript
/**
 * amilli — NBA Picks (11pm ET / 3am UTC)
 *
 * NBA-specific task. Fires nightly during NBA season.
 * Exits silently if no NBA games have odds today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS, isInOddsRange } from "./lib/odds.js";
import { fetchHeadlines, fetchScoreboard, buildGameContext } from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";
import { hasSportGamesToday }  from "./lib/season.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) {
    return `🏀 *NBA Picks — ${today}*\n\nNo qualifying NBA picks today (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🏀 *NBA Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const nbaPicksAmilli = schedules.task({
  id:          "amilli-nba-picks",
  cron:        "0 3 * * *",   // 3am UTC = 11pm ET
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const hasGames = await hasSportGamesToday("nba");
    if (!hasGames) {
      console.log("[nba] No NBA games today — task exiting silently");
      return { picks: 0, reason: "no_games" };
    }

    console.log(`[nba] Analyzing — bankroll $${bankroll}`);
    const [odds, headlines, scoreboard] = await Promise.all([
      fetchOdds(SPORT_KEYS.nba),
      fetchHeadlines("nba"),
      fetchScoreboard("nba"),
    ]);

    const gameContext = await buildGameContext("nba", scoreboard);
    const context = [
      oddsToContext(odds, "nba"),
      gameContext,
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("nba", context);
    console.log(`[nba] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`🏀 *NBA — ${new Date().toLocaleDateString("en-US", { timeZone: "America/New_York" })}*\n\nNo qualifying NBA picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: NBA\nMax exposure: $${(bankroll * 0.06).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[nba] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add trigger/src/amilli-nba-picks.ts
git commit -m "feat: add amilli-nba-picks dedicated task"
```

---

## Task 3: Create amilli-mlb-picks.ts

**Files:**
- Create: `trigger/src/amilli-mlb-picks.ts`

- [ ] **Step 1: Create the MLB task**

Create `trigger/src/amilli-mlb-picks.ts`:

```typescript
/**
 * amilli — MLB Picks (8am ET / 12pm UTC)
 *
 * MLB-specific task. Runs after overnight injury reports drop.
 * Exits silently if no MLB games have odds today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines, fetchScoreboard, buildGameContext } from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";
import { hasSportGamesToday }  from "./lib/season.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) {
    return `⚾ *MLB Picks — ${today}*\n\nNo qualifying MLB picks today (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`⚾ *MLB Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const mlbPicksAmilli = schedules.task({
  id:          "amilli-mlb-picks",
  cron:        "0 12 * * *",  // 12pm UTC = 8am ET
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const hasGames = await hasSportGamesToday("mlb");
    if (!hasGames) {
      console.log("[mlb] No MLB games today — task exiting silently");
      return { picks: 0, reason: "no_games" };
    }

    console.log(`[mlb] Analyzing — bankroll $${bankroll}`);
    const [odds, headlines, scoreboard] = await Promise.all([
      fetchOdds(SPORT_KEYS.mlb),
      fetchHeadlines("mlb"),
      fetchScoreboard("mlb"),
    ]);

    const gameContext = await buildGameContext("mlb", scoreboard);
    const context = [
      oddsToContext(odds, "mlb"),
      gameContext,
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("mlb", context);
    console.log(`[mlb] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`⚾ *MLB — ${new Date().toLocaleDateString("en-US", { timeZone: "America/New_York" })}*\n\nNo qualifying MLB picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: MLB\nMax exposure: $${(bankroll * 0.06).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[mlb] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add trigger/src/amilli-mlb-picks.ts
git commit -m "feat: add amilli-mlb-picks dedicated task"
```

---

## Task 4: Create amilli-ufc-picks.ts

**Files:**
- Create: `trigger/src/amilli-ufc-picks.ts`

- [ ] **Step 1: Create the UFC task**

Create `trigger/src/amilli-ufc-picks.ts`:

```typescript
/**
 * amilli — UFC Picks (Saturday 6pm ET / 10pm UTC)
 *
 * UFC-specific task. Fires Saturdays — UFC events are almost always Saturday nights.
 * Exits silently if no UFC odds are available today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines }      from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";
import { isInSeason }          from "./lib/season.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) {
    return `🥊 *UFC Picks — ${today}*\n\nNo qualifying UFC picks this weekend (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🥊 *UFC Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const ufcPicksAmilli = schedules.task({
  id:          "amilli-ufc-picks",
  cron:        "0 22 * * 6",  // 10pm UTC Saturday = 6pm ET Saturday
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const odds = await fetchOdds(SPORT_KEYS.ufc);
    if (!odds.length) {
      console.log("[ufc] No UFC odds available this week — task exiting silently");
      return { picks: 0, reason: "no_odds" };
    }

    console.log(`[ufc] ${odds.length} fights found — analyzing`);
    const headlines = await fetchHeadlines("ufc");

    const context = [
      oddsToContext(odds, "ufc"),
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("ufc", context);
    console.log(`[ufc] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`🥊 *UFC — ${new Date().toLocaleDateString("en-US", { timeZone: "America/New_York" })}*\n\nNo qualifying UFC picks this weekend.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: UFC\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[ufc] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
```

- [ ] **Step 2: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 3: Commit**

```bash
git add trigger/src/amilli-ufc-picks.ts
git commit -m "feat: add amilli-ufc-picks dedicated task"
```

---

## Task 5: Create amilli-f1-picks.ts

**Files:**
- Create: `trigger/src/amilli-f1-picks.ts`
- Modify: `trigger/src/lib/odds.ts` — add F1 SPORT_KEY

- [ ] **Step 1: Add F1 to SPORT_KEYS in odds.ts**

Open `trigger/src/lib/odds.ts`. In the `SPORT_KEYS` record (line 19), add the F1 key:

```typescript
export const SPORT_KEYS: Record<string, string> = {
  nba:    "basketball_nba",
  mlb:    "baseball_mlb",
  nfl:    "americanfootball_nfl",
  ufc:    "mma_mixed_martial_arts",
  soccer: "soccer_usa_mls",
  tennis: "tennis_atp_french_open",
  f1:     "motorsport_formula_1_constructor",  // ADD THIS LINE
};
```

- [ ] **Step 2: Create the F1 task**

Create `trigger/src/amilli-f1-picks.ts`:

```typescript
/**
 * amilli — F1 Race Weekend Picks (Friday/Saturday 6pm ET / 10pm UTC)
 *
 * F1-specific task. Only runs when a race is within 72 hours.
 * Uses existing getRaceCalendar() and getDriverStandings() from lib/f1.ts.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";
import { getRaceCalendar, getDriverStandings, getLastRaceResults } from "./lib/f1.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

async function isF1RaceWeekend(): Promise<boolean> {
  const calendar = await getRaceCalendar();
  if (!calendar.length) return false;
  const nearest = calendar[0];
  const daysUntil = Math.ceil(
    (new Date(nearest.date).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
  );
  return daysUntil <= 3;
}

async function buildF1Context(): Promise<string> {
  const calendar = await getRaceCalendar();
  const nearest = calendar[0];
  const daysUntil = Math.ceil(
    (new Date(nearest.date).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
  );
  const [standings, lastRace, odds] = await Promise.all([
    getDriverStandings(),
    getLastRaceResults(),
    fetchOdds(SPORT_KEYS.f1),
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
  if (odds.length) {
    parts.push(oddsToContext(odds, "f1"));
  }
  return parts.join("\n");
}

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) {
    return `🏎️ *F1 Picks — ${today}*\n\nNo qualifying F1 picks this race weekend (4% EV minimum not met).`;
  }
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🏎️ *F1 Race Weekend Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const f1PicksAmilli = schedules.task({
  id:          "amilli-f1-picks",
  cron:        "0 22 * * 5,6", // 10pm UTC Fri/Sat = 6pm ET Fri/Sat
  maxDuration: 240,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const isRaceWeekend = await isF1RaceWeekend();
    if (!isRaceWeekend) {
      console.log("[f1] No F1 race within 72 hours — task exiting silently");
      return { picks: 0, reason: "no_race_weekend" };
    }

    console.log("[f1] Race weekend detected — analyzing");
    const context = await buildF1Context();
    const candidates = await analyzeSport("f1", context);
    console.log(`[f1] ${candidates.length} candidates`);
    if (!candidates.length) {
      await sendMessage(`🏎️ *F1 Race Weekend*\n\nNo qualifying F1 picks this weekend.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: F1\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) {
      await appendPicks(sized);
      await savePicks(sized);
    }
    console.log(`[f1] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
```

- [ ] **Step 3: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 4: Commit**

```bash
git add trigger/src/amilli-f1-picks.ts trigger/src/lib/odds.ts
git commit -m "feat: add amilli-f1-picks with race weekend detection"
```

---

## Task 6: Create amilli-tennis-picks.ts and amilli-soccer-picks.ts

**Files:**
- Create: `trigger/src/amilli-tennis-picks.ts`
- Create: `trigger/src/amilli-soccer-picks.ts`

- [ ] **Step 1: Create Tennis task**

Create `trigger/src/amilli-tennis-picks.ts`:

```typescript
/**
 * amilli — Tennis Picks (8am ET / 12pm UTC)
 *
 * Tennis-specific task. Runs during major tournaments.
 * Exits silently if no tennis odds available today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines }      from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) return `🎾 *Tennis Picks — ${today}*\n\nNo qualifying tennis picks today.`;
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`🎾 *Tennis Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const tennisPicksAmilli = schedules.task({
  id:          "amilli-tennis-picks",
  cron:        "0 12 * * *",  // 12pm UTC = 8am ET
  maxDuration: 180,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const odds = await fetchOdds(SPORT_KEYS.tennis);
    if (!odds.length) {
      console.log("[tennis] No tennis odds today — task exiting silently");
      return { picks: 0, reason: "no_odds" };
    }

    console.log(`[tennis] ${odds.length} matches found — analyzing`);
    const headlines = await fetchHeadlines("tennis");
    const context = [
      oddsToContext(odds, "tennis"),
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("tennis", context);
    if (!candidates.length) {
      await sendMessage(`🎾 *Tennis*\n\nNo qualifying tennis picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: Tennis\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) { await appendPicks(sized); await savePicks(sized); }
    console.log(`[tennis] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
```

- [ ] **Step 2: Create Soccer task**

Create `trigger/src/amilli-soccer-picks.ts`:

```typescript
/**
 * amilli — Soccer/MLS Picks (10am ET / 2pm UTC)
 *
 * Soccer-specific task. Runs during MLS and European seasons.
 * Exits silently if no soccer odds available today.
 */

import { schedules }           from "@trigger.dev/sdk";
import { sendMessage }         from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS } from "./lib/odds.js";
import { fetchHeadlines }      from "./lib/espn.js";
import { analyzeSport, orchestratePicks, type CandidatePick } from "./lib/claude.js";
import { sizeBet }             from "./lib/math.js";
import { appendPicks }         from "./lib/sheets.js";
import { savePicks }           from "./lib/db.js";

const STARTING_BANKROLL = () => parseFloat(process.env.STARTING_BANKROLL ?? "500");

function formatMessage(picks: (CandidatePick & { stake: number })[], bankroll: number): string {
  const today = new Date().toLocaleDateString("en-US", {
    weekday: "short", month: "short", day: "numeric", timeZone: "America/New_York",
  });
  if (!picks.length) return `⚽ *Soccer Picks — ${today}*\n\nNo qualifying soccer picks today.`;
  const total = picks.reduce((s, p) => s + p.stake, 0);
  const lines = [`⚽ *Soccer Picks — ${today}*`, `Bankroll: $${bankroll.toFixed(2)}\n`];
  picks.forEach((p, i) => {
    const sign = p.americanOdds > 0 ? `+${p.americanOdds}` : String(p.americanOdds);
    lines.push(
      `*${i + 1}.* ${p.event}\n` +
      `  Pick: \`${p.selection}\` @ \`${sign}\`\n` +
      `  EV: ${(p.ev * 100).toFixed(1)}%  |  Win: ${(p.modelWinProb * 100).toFixed(1)}%\n` +
      `  Wager: $${p.stake.toFixed(2)} on ${p.sportsbook}\n` +
      `  _${p.reasoning}_`
    );
  });
  lines.push(`\nTotal exposure: $${total.toFixed(2)}`);
  return lines.join("\n");
}

export const soccerPicksAmilli = schedules.task({
  id:          "amilli-soccer-picks",
  cron:        "0 14 * * *",  // 2pm UTC = 10am ET
  maxDuration: 180,
  retry: { maxAttempts: 2, factor: 2, minTimeoutInMs: 30_000 },

  run: async () => {
    const bankroll = STARTING_BANKROLL();
    const odds = await fetchOdds(SPORT_KEYS.soccer);
    if (!odds.length) {
      console.log("[soccer] No soccer odds today — task exiting silently");
      return { picks: 0, reason: "no_odds" };
    }

    console.log(`[soccer] ${odds.length} matches found — analyzing`);
    const headlines = await fetchHeadlines("soccer");
    const context = [
      oddsToContext(odds, "soccer"),
      headlines.length ? `News: ${headlines.slice(0, 4).join(" | ")}` : "",
    ].filter(Boolean).join("\n\n");

    const candidates = await analyzeSport("soccer", context);
    if (!candidates.length) {
      await sendMessage(`⚽ *Soccer*\n\nNo qualifying soccer picks today.`);
      return { picks: 0 };
    }

    const bankrollCtx = `Bankroll: $${bankroll}\nSport: Soccer\nMax exposure: $${(bankroll * 0.04).toFixed(2)}`;
    const finalPicks = await orchestratePicks(candidates, bankrollCtx);
    const sized = finalPicks.map((p) => ({ ...p, stake: sizeBet(p.modelWinProb, p.americanOdds, bankroll) }));

    await sendMessage(formatMessage(sized, bankroll));
    if (sized.length) { await appendPicks(sized); await savePicks(sized); }
    console.log(`[soccer] Done — ${sized.length} pick(s)`);
    return { picks: sized.length };
  },
});
```

- [ ] **Step 3: Verify TypeScript compiles**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors.

- [ ] **Step 4: Commit**

```bash
git add trigger/src/amilli-tennis-picks.ts trigger/src/amilli-soccer-picks.ts
git commit -m "feat: add amilli-tennis-picks and amilli-soccer-picks dedicated tasks"
```

---

## Task 7: Deploy per-sport tasks and verify

- [ ] **Step 1: Deploy all new tasks**

```bash
cd trigger && npm run deploy 2>&1
```

Expected output includes all 6 new task IDs:
- `amilli-nba-picks`
- `amilli-mlb-picks`
- `amilli-ufc-picks`
- `amilli-f1-picks`
- `amilli-tennis-picks`
- `amilli-soccer-picks`

- [ ] **Step 2: Test each task with manual trigger**

In trigger.dev dashboard, manually trigger each task. Verify in run logs:
- Task runs without errors
- If no games for that sport: logs "exiting silently" with reason
- If games exist: candidates fetched, picks selected or "no qualifying picks" message sent to Telegram

- [ ] **Step 3: Verify no task scheduling conflicts**

NBA picks (11pm ET, `0 3 * * *`) and old nightly picks (11pm ET, `0 3 * * *`) will fire at the same time until nightly is deleted. Confirm in trigger.dev dashboard that both are listed separately with unique IDs before deleting.

---

## Task 8: Delete monolithic tasks

**Only execute this task after Task 7 verification passes.**

**Files:**
- Delete: `trigger/src/nightly-picks-amilli.ts`
- Delete: `trigger/src/morning-picks-amilli.ts`

- [ ] **Step 1: Delete the files**

```bash
rm "trigger/src/nightly-picks-amilli.ts"
rm "trigger/src/morning-picks-amilli.ts"
```

- [ ] **Step 2: Verify TypeScript compiles without the deleted files**

```bash
cd trigger && npx tsc --noEmit 2>&1
```

Expected: No errors. (The trigger.config.ts scans `./src` — deleted files won't appear.)

- [ ] **Step 3: Redeploy to deregister old tasks**

```bash
cd trigger && npm run deploy 2>&1
```

After deploy, the old `amilli-nightly-picks` and `amilli-morning-picks` tasks should be gone from trigger.dev dashboard.

- [ ] **Step 4: Commit the deletion**

```bash
git add -A
git commit -m "feat: remove monolithic nightly/morning tasks, replaced by per-sport tasks"
```
