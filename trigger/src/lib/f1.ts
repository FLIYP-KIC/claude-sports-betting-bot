/**
 * F1 data for the Telegram bot — Jolpica API (free, no key, Ergast format).
 * https://jolpi.ca/ergast/
 *
 * Handles: "who won the Monaco GP", "what are the standings", race calendar.
 * No FastF1 dependency — pure HTTP for TypeScript cloud tasks.
 */

const JOLPICA = "https://api.jolpi.ca/ergast/f1";
const YEAR    = () => new Date().getFullYear();

interface DriverStanding {
  position: number;
  driver:   string;
  code:     string;
  team:     string;
  points:   number;
  wins:     number;
}

interface RaceResult {
  position: number;
  driver:   string;
  code:     string;
  team:     string;
  time:     string;
  status:   string;
  fastestLap: boolean;
}

interface RaceEvent {
  round:    number;
  name:     string;
  circuit:  string;
  country:  string;
  date:     string;
}

async function jolpicaGet(path: string): Promise<any> {
  try {
    const res = await fetch(`${JOLPICA}${path}`, {
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

/** Current driver championship standings */
export async function getDriverStandings(): Promise<DriverStanding[]> {
  const data = await jolpicaGet(`/${YEAR()}/driverStandings.json`);
  const lists = data?.MRData?.StandingsTable?.StandingsLists ?? [];
  if (!lists.length) return [];
  return lists[0].DriverStandings.map((s: any) => ({
    position: parseInt(s.position),
    driver:   `${s.Driver.givenName} ${s.Driver.familyName}`,
    code:     s.Driver.code ?? "",
    team:     s.Constructors?.[0]?.name ?? "",
    points:   parseFloat(s.points),
    wins:     parseInt(s.wins),
  }));
}

/** Most recent race results */
export async function getLastRaceResults(): Promise<{ raceName: string; results: RaceResult[] }> {
  const data = await jolpicaGet(`/${YEAR()}/last/results.json`);
  const races = data?.MRData?.RaceTable?.Races ?? [];
  if (!races.length) return { raceName: "Unknown", results: [] };
  const race    = races[0];
  const results = (race.Results ?? []).map((r: any) => ({
    position:   parseInt(r.position),
    driver:     `${r.Driver.givenName} ${r.Driver.familyName}`,
    code:       r.Driver.code ?? "",
    team:       r.Constructor?.name ?? "",
    time:       r.Time?.time ?? r.status ?? "",
    status:     r.status,
    fastestLap: r.FastestLap?.rank === "1",
  }));
  return { raceName: race.raceName, results };
}

/** Upcoming race calendar */
export async function getRaceCalendar(): Promise<RaceEvent[]> {
  const data  = await jolpicaGet(`/${YEAR()}.json`);
  const races = data?.MRData?.RaceTable?.Races ?? [];
  const today = new Date().toISOString().split("T")[0];
  return races
    .filter((r: any) => r.date >= today)
    .slice(0, 5)
    .map((r: any) => ({
      round:   parseInt(r.round),
      name:    r.raceName,
      circuit: r.Circuit?.circuitName ?? "",
      country: r.Circuit?.Location?.country ?? "",
      date:    r.date,
    }));
}

/** Search past races by name keyword (e.g. "Monaco") */
export async function searchRaceResult(keyword: string): Promise<string | null> {
  // Try current season first, then previous
  for (const yr of [YEAR(), YEAR() - 1]) {
    const data  = await jolpicaGet(`/${yr}/results.json?limit=100`);
    const races = data?.MRData?.RaceTable?.Races ?? [];
    const match = races.find((r: any) =>
      r.raceName.toLowerCase().includes(keyword.toLowerCase()) ||
      r.Circuit?.Location?.country?.toLowerCase().includes(keyword.toLowerCase()) ||
      r.Circuit?.circuitName?.toLowerCase().includes(keyword.toLowerCase())
    );
    if (match) {
      const top3 = (match.Results ?? []).slice(0, 3);
      const podium = top3.map((r: any, i: number) =>
        `${i + 1}. ${r.Driver.givenName} ${r.Driver.familyName} (${r.Constructor?.name})`
      ).join("\n");
      return `🏁 *${match.raceName} ${yr}*\n\n${podium || "Results unavailable"}`;
    }
  }
  return null;
}

/** Format standings as Telegram message */
export function formatStandings(standings: DriverStanding[]): string {
  if (!standings.length) return "Standings not available.";
  const top8 = standings.slice(0, 8);
  const lines = top8.map((s) =>
    `${s.position}. ${s.driver} (${s.team}) — ${s.points}pts${s.wins ? `, ${s.wins}W` : ""}`
  );
  return `🏆 *F1 Driver Standings ${YEAR()}*\n\n` + lines.join("\n");
}

/** Format upcoming race calendar */
export function formatCalendar(events: RaceEvent[]): string {
  if (!events.length) return "No upcoming races found.";
  const lines = events.map((e) =>
    `🗓 R${e.round}: *${e.name}* — ${e.date} (${e.country})`
  );
  return lines.join("\n");
}

/** Build context string for Claude when answering F1 questions */
export async function buildF1Context(query: string): Promise<string> {
  const lower = query.toLowerCase();
  const parts: string[] = [];

  // Keyword routing
  const isResultQuery   = /who won|winner|podium|result|finish|race result/.test(lower);
  const isStandingsQuery = /standing|championship|points|leading|lead/.test(lower);
  const isCalendarQuery  = /next race|schedule|calendar|upcoming|when is/.test(lower);

  if (isResultQuery) {
    // Try to find specific race
    const keywords = ["monaco","spa","monza","silverstone","suzuka","bahrain",
                      "melbourne","miami","canada","hungary","belgium","singapore",
                      "mexico","brazil","abu dhabi","las vegas","qatar","austin","imola"];
    const circuitKw = keywords.find((kw) => lower.includes(kw));
    if (circuitKw) {
      const result = await searchRaceResult(circuitKw);
      if (result) parts.push(result);
    }
    if (!parts.length) {
      const { raceName, results } = await getLastRaceResults();
      if (results.length) {
        const top5 = results.slice(0, 5).map((r) =>
          `${r.position}. ${r.driver} (${r.team})${r.fastestLap ? " ⚡" : ""}`
        ).join("\n");
        parts.push(`🏁 *Last Race: ${raceName}*\n${top5}`);
      }
    }
  }

  if (isStandingsQuery || !parts.length) {
    const standings = await getDriverStandings();
    if (standings.length) parts.push(formatStandings(standings));
  }

  if (isCalendarQuery) {
    const calendar = await getRaceCalendar();
    if (calendar.length) parts.push(`*Upcoming Races:*\n${formatCalendar(calendar)}`);
  }

  return parts.join("\n\n") || "No F1 data available right now.";
}
