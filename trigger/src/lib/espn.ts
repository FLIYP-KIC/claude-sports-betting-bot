/**
 * ESPN hidden API — free, no key, scores + news + game context.
 * Covers NBA, MLB, NFL, and more.
 */

const SITE = "https://site.api.espn.com/apis/site/v2/sports";
const CORE = "https://sports.core.api.espn.com/v2/sports";

import { normalizeTeamName } from "./odds.js";

const SPORT_PATHS: Record<string, [string, string]> = {
  nba:    ["basketball", "nba"],
  mlb:    ["baseball",   "mlb"],
  nfl:    ["football",   "nfl"],
  soccer: ["soccer",     "usa.1"],
};

export interface GameResult {
  id: string;
  name: string;
  homeTeam: string;
  awayTeam: string;
  homeTeamId?: string;   // ESPN team ID — used for injury lookups
  awayTeamId?: string;
  homeScore?: number;
  awayScore?: number;
  status: string;        // "Final", "In Progress", "Scheduled"
  period?: string;
  clock?: string;
  date?: string;         // ISO date string
}

export interface TeamGameFact {
  team:      string;
  isB2B:     boolean;   // played yesterday
  daysRest:  number;    // 0 = B2B, 1 = one day off, etc.
  lastGame?: string;    // "vs Nuggets (W 112-108)" or undefined
}

export interface GameContext {
  event:         string;   // "Timberwolves @ Nuggets"
  homeTeam:      TeamGameFact;
  awayTeam:      TeamGameFact;
  injuryNotes:   string[]; // ["KAT (Out - ankle)", "Randle (Questionable)"]
}

// ── Scoreboard fetch ──────────────────────────────────────────────────────────

/**
 * Fetch the ESPN scoreboard for a sport.
 * @param date - optional YYYYMMDD string; if omitted, returns today's games
 */
export async function fetchScoreboard(
  sport:  string,
  date?:  string,
): Promise<GameResult[]> {
  const path = SPORT_PATHS[sport.toLowerCase()];
  if (!path) return [];
  try {
    const params = date ? `?dates=${date}&limit=20` : `?limit=20`;
    const res    = await fetch(`${SITE}/${path[0]}/${path[1]}/scoreboard${params}`, {
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) return [];
    const data: any = await res.json();
    return (data.events ?? []).map(parseEvent);
  } catch {
    return [];
  }
}

function parseEvent(e: any): GameResult {
  const comp        = e.competitions?.[0] ?? {};
  const competitors: any[] = comp.competitors ?? [];
  const home        = competitors.find((c: any) => c.homeAway === "home") ?? {};
  const away        = competitors.find((c: any) => c.homeAway === "away") ?? {};
  const status      = e.status?.type?.description ?? "Unknown";
  return {
    id:          e.id,
    name:        e.name ?? "",
    homeTeam:    home.team?.displayName ?? "",
    awayTeam:    away.team?.displayName ?? "",
    homeTeamId:  home.team?.id,
    awayTeamId:  away.team?.id,
    homeScore:   home.score != null ? parseInt(home.score) : undefined,
    awayScore:   away.score != null ? parseInt(away.score) : undefined,
    status,
    period:      e.status?.period != null ? String(e.status.period) : undefined,
    clock:       e.status?.displayClock,
    date:        e.date,
  };
}

// ── B2B detection ─────────────────────────────────────────────────────────────

/** Format YYYYMMDD for the ESPN scoreboard date param */
function toESPNDate(d: Date): string {
  return d.toISOString().slice(0, 10).replace(/-/g, "");
}

/** Get yesterday's and two days ago's YYYYMMDD strings */
function recentDates(): { yesterday: string; twoDaysAgo: string } {
  const now  = new Date();
  const d1   = new Date(now); d1.setDate(now.getDate() - 1);
  const d2   = new Date(now); d2.setDate(now.getDate() - 2);
  return { yesterday: toESPNDate(d1), twoDaysAgo: toESPNDate(d2) };
}

/**
 * Determines rest days for each team in today's games.
 * Compares today's matchups against yesterday's (and prior day) final results.
 */
async function buildB2BMap(
  sport:      string,
  todayGames: GameResult[],
): Promise<Map<string, TeamGameFact>> {
  const { yesterday, twoDaysAgo } = recentDates();

  // Fetch last 2 days of results in parallel
  const [yestGames, d2Games] = await Promise.all([
    fetchScoreboard(sport, yesterday),
    fetchScoreboard(sport, twoDaysAgo),
  ]);

  const allTeams = new Set([
    ...todayGames.flatMap((g) => [g.homeTeam, g.awayTeam]),
  ]);

  const factMap = new Map<string, TeamGameFact>();

  for (const team of allTeams) {
    const normTeam = normalizeTeamName(team);

    // Check if team played yesterday
    const playedYesterday = yestGames.find(
      (g) =>
        (g.status === "Final" || g.status === "Game Over") &&
        (normalizeTeamName(g.homeTeam) === normTeam ||
         normalizeTeamName(g.awayTeam) === normTeam)
    );

    // Check if team played 2 days ago (gives daysRest = 1)
    const played2DaysAgo = !playedYesterday && d2Games.find(
      (g) =>
        (g.status === "Final" || g.status === "Game Over") &&
        (normalizeTeamName(g.homeTeam) === normTeam ||
         normalizeTeamName(g.awayTeam) === normTeam)
    );

    const isB2B   = !!playedYesterday;
    const daysRest = isB2B ? 0 : played2DaysAgo ? 1 : 2;

    let lastGame: string | undefined;
    const lastG = playedYesterday ?? played2DaysAgo;
    if (lastG) {
      const opponent = normalizeTeamName(lastG.homeTeam) === normTeam
        ? lastG.awayTeam
        : lastG.homeTeam;
      const teamScore = normalizeTeamName(lastG.homeTeam) === normTeam
        ? lastG.homeScore
        : lastG.awayScore;
      const oppScore  = normalizeTeamName(lastG.homeTeam) === normTeam
        ? lastG.awayScore
        : lastG.homeScore;
      const result =
        teamScore != null && oppScore != null
          ? teamScore > oppScore ? "W" : teamScore < oppScore ? "L" : "T"
          : "?";
      lastGame = `vs ${opponent} (${result} ${teamScore ?? "?"}–${oppScore ?? "?"})`;
    }

    factMap.set(team, { team, isB2B, daysRest, lastGame });
    if (!playedYesterday && !played2DaysAgo) {
      console.log(`[espn] No recent games found for "${team}" (normalized: "${normTeam}") — may be new team or name mismatch`);
    }
  }

  return factMap;
}

// ── Injuries ──────────────────────────────────────────────────────────────────

const SPORT_LEAGUE_PATHS: Record<string, [string, string]> = {
  nba: ["basketball", "nba"],
  mlb: ["baseball",  "mlb"],
  nfl: ["football",  "nfl"],
};

/** Fetch top injuries for a team (ESPN team ID) — max 3 to avoid rate limits */
async function fetchTeamInjuries(
  sport:  string,
  teamId: string,
): Promise<string[]> {
  const paths = SPORT_LEAGUE_PATHS[sport.toLowerCase()];
  if (!paths || !teamId) return [];

  const url = `${CORE}/${paths[0]}/leagues/${paths[1]}/teams/${teamId}/injuries`;
  try {
    const res  = await fetch(url, { signal: AbortSignal.timeout(6_000) });
    if (!res.ok) return [];
    const data: any = await res.json();
    const items: any[] = (data.items ?? []).slice(0, 4);

    const injuries: string[] = [];
    for (const item of items) {
      const ref = item.$ref;
      if (!ref) continue;
      try {
        const detail: any = await (await fetch(ref, { signal: AbortSignal.timeout(5_000) })).json();
        const name   = detail.athlete?.displayName ?? "Unknown";
        const status = detail.status ?? "Unknown";
        const type   = detail.type?.abbreviation ?? detail.type?.text ?? "";
        injuries.push(`${name} (${status}${type ? ` — ${type}` : ""})`);
      } catch { /* skip individual ref failures */ }
    }
    return injuries;
  } catch {
    return [];
  }
}

// ── Main context builder ──────────────────────────────────────────────────────

/**
 * Build verified game context for all of today's games in a sport.
 * Returns a string Claude can use to make accurate claims about:
 * - Back-to-back situations (verified from yesterday's scoreboard)
 * - Injury status (from ESPN Core API)
 * - Days of rest for each team
 *
 * This prevents Claude from hallucinating B2B or injury claims.
 */
export async function buildGameContext(
  sport:      string,
  todayGames: GameResult[],
): Promise<string> {
  if (!todayGames.length) return "";

  // B2B and rest data
  const b2bMap = await buildB2BMap(sport, todayGames);

  // Injuries for teams playing today (limited to avoid too many API calls)
  const injuryMap = new Map<string, string[]>();
  const teamsWithIds = todayGames.flatMap((g) => [
    { team: g.homeTeam, id: g.homeTeamId },
    { team: g.awayTeam, id: g.awayTeamId },
  ]).filter((t) => t.id);

  // Fetch injuries for up to 6 teams in parallel
  await Promise.all(
    teamsWithIds.slice(0, 6).map(async ({ team, id }) => {
      const injuries = await fetchTeamInjuries(sport, id!);
      if (injuries.length) injuryMap.set(team, injuries);
    })
  );

  // Build context string per game
  const lines: string[] = [`Verified ${sport.toUpperCase()} facts for today's games:`];

  for (const game of todayGames) {
    const homeFact = b2bMap.get(game.homeTeam);
    const awayFact = b2bMap.get(game.awayTeam);

    lines.push(`\n${game.awayTeam} @ ${game.homeTeam}:`);

    // Rest / B2B info
    if (homeFact) {
      const restStr = homeFact.isB2B
        ? `⚠️ B2B (played yesterday${homeFact.lastGame ? " — " + homeFact.lastGame : ""})`
        : `${homeFact.daysRest} day${homeFact.daysRest !== 1 ? "s" : ""} rest${homeFact.lastGame ? " — last game: " + homeFact.lastGame : ""}`;
      lines.push(`  ${game.homeTeam} (home): ${restStr}`);
    }
    if (awayFact) {
      const restStr = awayFact.isB2B
        ? `⚠️ B2B (played yesterday${awayFact.lastGame ? " — " + awayFact.lastGame : ""})`
        : `${awayFact.daysRest} day${awayFact.daysRest !== 1 ? "s" : ""} rest${awayFact.lastGame ? " — last game: " + awayFact.lastGame : ""}`;
      lines.push(`  ${game.awayTeam} (away): ${restStr}`);
    }

    // Injuries
    const homeInj = injuryMap.get(game.homeTeam);
    const awayInj = injuryMap.get(game.awayTeam);
    if (homeInj?.length) lines.push(`  ${game.homeTeam} injuries: ${homeInj.join(", ")}`);
    if (awayInj?.length) lines.push(`  ${game.awayTeam} injuries: ${awayInj.join(", ")}`);
  }

  return lines.join("\n");
}

// ── Existing helpers (unchanged) ──────────────────────────────────────────────

/** Find a specific matchup by team keywords and return a human-readable result */
export function findMatchResult(games: GameResult[], query: string): string | null {
  const q = query.toLowerCase();
  const match = games.find((g) =>
    g.homeTeam.toLowerCase().split(" ").some((w) => q.includes(w)) ||
    g.awayTeam.toLowerCase().split(" ").some((w) => q.includes(w))
  );
  if (!match) return null;

  if (match.status === "Final" || match.status === "Game Over") {
    if (match.homeScore != null && match.awayScore != null) {
      const winner = match.homeScore > match.awayScore ? match.homeTeam : match.awayTeam;
      return (
        `${match.awayTeam} @ ${match.homeTeam}\n` +
        `Final: ${match.awayScore}–${match.homeScore}\n` +
        `Winner: *${winner}*`
      );
    }
  }
  if (match.status === "In Progress") {
    return (
      `${match.awayTeam} @ ${match.homeTeam}\n` +
      `Score: ${match.awayScore ?? 0}–${match.homeScore ?? 0} ` +
      `(${match.period ? `Q${match.period}` : ""} ${match.clock ?? ""})`
    );
  }
  return null;
}

/** Fetch recent headlines for a sport */
export async function fetchHeadlines(sport: string, limit = 8): Promise<string[]> {
  const path = SPORT_PATHS[sport.toLowerCase()];
  if (!path) return [];
  try {
    const rssUrl = `https://www.espn.com/espn/rss/${sport.toLowerCase()}/news`;
    const res    = await fetch(rssUrl, { signal: AbortSignal.timeout(8_000) });
    if (!res.ok) return [];
    const text = await res.text();
    const titles: string[] = [];
    const regex  = /<title><!\[CDATA\[(.*?)\]\]><\/title>/g;
    const simple = /<title>(.*?)<\/title>/g;
    let m: RegExpExecArray | null;
    while ((m = regex.exec(text)) !== null && titles.length < limit) titles.push(m[1]);
    while (titles.length < limit && (m = simple.exec(text)) !== null) {
      if (!m[1].toLowerCase().includes("espn")) titles.push(m[1]);
    }
    return titles.slice(0, limit);
  } catch {
    return [];
  }
}

/** Summarize scoreboard + headlines as context string for Claude Q&A */
export async function fetchContext(sport: string, query: string): Promise<string> {
  const [games, headlines] = await Promise.all([
    fetchScoreboard(sport),
    fetchHeadlines(sport),
  ]);

  const parts: string[] = [];

  const result = findMatchResult(games, query);
  if (result) parts.push(`Game result:\n${result}`);

  if (headlines.length)
    parts.push(`Recent ${sport.toUpperCase()} news:\n${headlines.map((h) => `• ${h}`).join("\n")}`);

  return parts.join("\n\n") || `No ${sport.toUpperCase()} data available right now.`;
}
