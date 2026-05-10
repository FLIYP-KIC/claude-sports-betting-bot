/**
 * ESPN hidden API — free, no key, scores + news.
 * Covers NBA, MLB, NFL, and more.
 */

const SITE = "https://site.api.espn.com/apis/site/v2/sports";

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
  homeScore?: number;
  awayScore?: number;
  status: string;      // "Final", "In Progress", "Scheduled"
  period?: string;
  clock?: string;
}

/** Get recent + today's games for a sport, including completed scores */
export async function fetchScoreboard(sport: string): Promise<GameResult[]> {
  const path = SPORT_PATHS[sport.toLowerCase()];
  if (!path) return [];
  try {
    const res  = await fetch(`${SITE}/${path[0]}/${path[1]}/scoreboard?limit=15`, {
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
  const comp = e.competitions?.[0] ?? {};
  const competitors: any[] = comp.competitors ?? [];
  const home = competitors.find((c: any) => c.homeAway === "home") ?? {};
  const away = competitors.find((c: any) => c.homeAway === "away") ?? {};
  const status = e.status?.type?.description ?? "Unknown";
  return {
    id:        e.id,
    name:      e.name ?? "",
    homeTeam:  home.team?.displayName ?? "",
    awayTeam:  away.team?.displayName ?? "",
    homeScore: home.score != null ? parseInt(home.score) : undefined,
    awayScore: away.score != null ? parseInt(away.score) : undefined,
    status,
    period:    e.status?.period != null ? String(e.status.period) : undefined,
    clock:     e.status?.displayClock,
  };
}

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

/** Summarize scoreboard + headlines as context string for Claude */
export async function fetchContext(sport: string, query: string): Promise<string> {
  const [games, headlines] = await Promise.all([
    fetchScoreboard(sport),
    fetchHeadlines(sport),
  ]);

  const parts: string[] = [];

  // Check for a direct score match first
  const result = findMatchResult(games, query);
  if (result) parts.push(`Game result:\n${result}`);

  // Recent headlines
  if (headlines.length) parts.push(`Recent ${sport.toUpperCase()} news:\n${headlines.map((h) => `• ${h}`).join("\n")}`);

  return parts.join("\n\n") || `No ${sport.toUpperCase()} data available right now.`;
}
