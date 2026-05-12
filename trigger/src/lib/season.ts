/**
 * Sport season calendar — determines which sports have active games today.
 *
 * Saves Odds API credits and reduces compute by skipping sports in off-season.
 * The `hasGames` check in each task provides a second safety net (if the API
 * returns empty results for an "active" sport, it's still skipped gracefully).
 *
 * Months are 1-indexed (1 = January, 12 = December).
 */

import { fetchOdds, SPORT_KEYS } from "./odds.js";

const SPORT_ACTIVE_MONTHS: Record<string, number[]> = {
  nba:    [10, 11, 12, 1, 2, 3, 4, 5, 6],   // Regular season Oct–Apr, playoffs through Jun
  mlb:    [4, 5, 6, 7, 8, 9, 10],            // Regular season Apr–Sep, postseason Oct
  nfl:    [9, 10, 11, 12, 1, 2],             // Regular season Sep–Jan, playoffs through Feb
  ufc:    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], // Year-round, no off-season
  tennis: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], // Year-round (Australian Open, Roland Garros, Wimbledon, US Open)
  soccer: [3, 4, 5, 6, 7, 8, 9, 10, 11],    // MLS Mar–Nov; European leagues Aug–May (overlap works)
  f1:     [3, 4, 5, 6, 7, 8, 9, 10, 11],    // Mar–Nov (handled separately with race weekend check)
};

/**
 * Returns true if the given sport has scheduled games this month.
 * Safe default: returns true for unknown sports (don't block new sports).
 */
export function isInSeason(sport: string, date: Date = new Date()): boolean {
  const month = date.getMonth() + 1;
  const activeMonths = SPORT_ACTIVE_MONTHS[sport.toLowerCase()];
  if (!activeMonths) return true; // unknown sport — allow through
  return activeMonths.includes(month);
}

/**
 * Filters a list of sports to only those with active schedules today.
 * Logs which sports are being skipped so trigger.dev logs show the reason.
 */
export function filterActiveSports<T extends string>(
  sports: readonly T[],
  date: Date = new Date(),
): T[] {
  const active: T[]   = [];
  const skipped: T[]  = [];

  for (const sport of sports) {
    if (isInSeason(sport, date)) {
      active.push(sport);
    } else {
      skipped.push(sport);
      console.log(`[amilli] ${sport.toUpperCase()}: off-season (month ${date.getMonth() + 1}), skipping`);
    }
  }

  if (active.length) {
    console.log(`[amilli] Active sports: ${active.map((s) => s.toUpperCase()).join(", ")}`);
  }

  return active;
}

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
