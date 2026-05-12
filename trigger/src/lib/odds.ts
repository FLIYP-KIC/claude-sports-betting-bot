/** The Odds API — direct fetch */

const API_KEY = () => process.env.ODDS_API_KEY ?? "";
const BASE    = "https://api.the-odds-api.com/v4";

export interface OddsGame {
  id: string;
  homeTeam: string;
  awayTeam: string;
  commenceTime: string;
  bestHomeOdds?: number;
  bestAwayOdds?: number;
  bestHomeSpread?: number;
  bestAwaySpread?: number;
  bestHomeSpreadOdds?: number;
  bestAwaySpreadOdds?: number;
  bestTotal?: number;
  bestOverOdds?: number;
  bestUnderOdds?: number;
  sportsbook: string;
}

export const SPORT_KEYS: Record<string, string> = {
  nba:    "basketball_nba",
  mlb:    "baseball_mlb",
  nfl:    "americanfootball_nfl",
  ufc:    "mma_mixed_martial_arts",
  soccer: "soccer_usa_mls",
  tennis: "tennis_atp_french_open",
  f1:     "motorsport_formula_1_constructor",
};

export async function fetchOdds(sportKey: string): Promise<OddsGame[]> {
  if (!API_KEY()) return [];
  try {
    const res = await fetch(
      `${BASE}/sports/${sportKey}/odds/` +
      `?apiKey=${API_KEY()}&regions=us&markets=h2h,spreads,totals` +
      `&bookmakers=draftkings,fanduel,betmgm,caesars&oddsFormat=american`,
      { signal: AbortSignal.timeout(15_000) },
    );
    if (!res.ok) return [];
    const raw: any[] = await res.json();
    return raw.map(parseGame);
  } catch {
    return [];
  }
}

function parseGame(raw: any): OddsGame {
  const game: OddsGame = {
    id: raw.id,
    homeTeam: raw.home_team,
    awayTeam: raw.away_team,
    commenceTime: raw.commence_time,
    sportsbook: "",
  };
  for (const bm of raw.bookmakers ?? []) {
    for (const market of bm.markets ?? []) {
      const outcomes: Record<string, any> = {};
      for (const o of market.outcomes ?? []) outcomes[o.name] = o;

      if (market.key === "h2h") {
        const hp = outcomes[raw.home_team]?.price;
        const ap = outcomes[raw.away_team]?.price;
        if (hp && (game.bestHomeOdds == null || hp > game.bestHomeOdds)) {
          game.bestHomeOdds = hp;
          game.sportsbook   = bm.key;
        }
        if (ap && (game.bestAwayOdds == null || ap > game.bestAwayOdds))
          game.bestAwayOdds = ap;
      } else if (market.key === "spreads") {
        const home = outcomes[raw.home_team];
        const away = outcomes[raw.away_team];
        const hp = home?.price;
        const ap = away?.price;
        if (hp && (game.bestHomeSpreadOdds == null || hp > game.bestHomeSpreadOdds)) {
          game.bestHomeSpread = home.point;
          game.bestHomeSpreadOdds = hp;
        }
        if (ap && (game.bestAwaySpreadOdds == null || ap > game.bestAwaySpreadOdds)) {
          game.bestAwaySpread = away.point;
          game.bestAwaySpreadOdds = ap;
        }
      } else if (market.key === "totals") {
        for (const o of market.outcomes ?? []) {
          if (o.name === "Over" && game.bestOverOdds == null) {
            game.bestTotal   = o.point;
            game.bestOverOdds = o.price;
          } else if (o.name === "Under" && game.bestUnderOdds == null)
            game.bestUnderOdds = o.price;
        }
      }
    }
  }
  return game;
}

/** Format odds list as readable context string for Claude */
export function oddsToContext(games: OddsGame[], sport: string): string {
  if (!games.length) return `No ${sport.toUpperCase()} lines available.`;
  const lines = games.slice(0, 8).map((g) => {
    let line = `${g.awayTeam} @ ${g.homeTeam}`;
    if (g.bestHomeOdds) line += ` | ML: ${fmt(g.bestHomeOdds)}/${fmt(g.bestAwayOdds ?? 0)}`;
    if (g.bestTotal)    line += ` | Total: ${g.bestTotal} (O${fmt(g.bestOverOdds ?? 0)}/U${fmt(g.bestUnderOdds ?? 0)})`;
    return line;
  });
  return `Today's ${sport.toUpperCase()} lines:\n${lines.join("\n")}`;
}

function fmt(n: number): string { return n > 0 ? `+${n}` : String(n); }

/**
 * Returns true if the UTC string represents a game starting tomorrow in ET.
 * Used by the nightly task to filter out same-day and future games.
 */
export function isNextCalendarDayET(utcString: string): boolean {
  const toETDateStr = (d: Date): string =>
    d.toLocaleDateString("en-CA", { timeZone: "America/New_York" }); // "YYYY-MM-DD"

  const nowETStr = toETDateStr(new Date());
  const [y, m, d] = nowETStr.split("-").map(Number);
  // Build tomorrow's date string without timezone math
  const tomorrowDate = new Date(y, m - 1, d + 1);
  const tomorrowETStr = tomorrowDate.toLocaleDateString("en-CA");

  return toETDateStr(new Date(utcString)) === tomorrowETStr;
}

/**
 * Returns true if American odds are within the acceptable risk range.
 * Hard cap: -150 to +200. Anything outside is too volatile for consistent ROI.
 */
export function isInOddsRange(americanOdds: number): boolean {
  return americanOdds >= -150 && americanOdds <= 200;
}

/**
 * Strips city prefix from team name and lowercases.
 * Handles "San Antonio Spurs" -> "spurs", "Lakers" -> "lakers".
 * Used when matching Odds API team names against ESPN game data.
 */
export function normalizeTeamName(name: string): string {
  const parts = name.trim().split(/\s+/);
  // Last word is typically the team name (Spurs, Lakers, Warriors)
  return (parts[parts.length - 1] ?? name).toLowerCase();
}

const OPTIC_BASE = "https://api.opticodds.com/api/v3";

export interface NovigLine {
  gameId:        string;
  homeTeam:      string;
  awayTeam:      string;
  commenceTime:  string;
  novigHomeProb: number;
  novigAwayProb: number;
  novigHomeOdds: number;
  novigAwayOdds: number;
}

/**
 * Fetch no-vig lines from Novig via Optic Odds API.
 * Returns [] if OPTIC_ODDS_API_KEY not configured.
 * Novig removes bookmaker juice → true implied probability.
 */
export async function fetchNovigOdds(sportKey: string): Promise<NovigLine[]> {
  const key = process.env.OPTIC_ODDS_API_KEY;
  if (!key) return [];
  try {
    const res = await fetch(
      `${OPTIC_BASE}/fixtures/odds?sport=${sportKey}&sportsbook=novig&odds_format=american&key=${key}`,
      { signal: AbortSignal.timeout(12_000) },
    );
    if (!res.ok) return [];
    const data: any = await res.json();
    const fixtures: any[] = data.data ?? [];
    return fixtures.flatMap((f: any) => {
      const h2h = (f.odds ?? []).find((m: any) => m.market_name === "moneyline");
      if (!h2h) return [];
      const home = h2h.outcomes?.find((o: any) => o.side === "home");
      const away = h2h.outcomes?.find((o: any) => o.side === "away");
      if (!home || !away) return [];
      const toProb = (american: number): number =>
        american > 0 ? 100 / (american + 100) : Math.abs(american) / (Math.abs(american) + 100);
      return [{
        gameId:        f.id ?? "",
        homeTeam:      f.home_team ?? "",
        awayTeam:      f.away_team ?? "",
        commenceTime:  f.start_date ?? "",
        novigHomeProb: parseFloat(toProb(home.american_odds).toFixed(4)),
        novigAwayProb: parseFloat(toProb(away.american_odds).toFixed(4)),
        novigHomeOdds: home.american_odds,
        novigAwayOdds: away.american_odds,
      }];
    });
  } catch {
    return [];
  }
}

/**
 * Build a lookup map: normalized team name -> NovigLine.
 * Used to enrich OddsGame objects with true implied probabilities.
 */
export function buildNovigMap(novigLines: NovigLine[]): Map<string, NovigLine> {
  const map = new Map<string, NovigLine>();
  for (const line of novigLines) {
    map.set(normalizeTeamName(line.homeTeam), line);
    map.set(normalizeTeamName(line.awayTeam), line);
  }
  return map;
}

export interface DKLineSnapshot {
  gameId:    string;
  homeTeam:  string;
  awayTeam:  string;
  homeOdds:  number;
  awayOdds:  number;
  fetchedAt: string;
}

/**
 * Fetch current DraftKings moneylines via Optic Odds.
 * Used for sharp action detection: DK moves first when sharp money comes in.
 */
export async function fetchDraftKingsLines(sportKey: string): Promise<DKLineSnapshot[]> {
  const key = process.env.OPTIC_ODDS_API_KEY;
  if (!key) return [];
  try {
    const res = await fetch(
      `${OPTIC_BASE}/fixtures/odds?sport=${sportKey}&sportsbook=draftkings&odds_format=american&key=${key}`,
      { signal: AbortSignal.timeout(12_000) },
    );
    if (!res.ok) return [];
    const data: any = await res.json();
    const fetchedAt = new Date().toISOString();
    return (data.data ?? []).flatMap((f: any) => {
      const h2h = (f.odds ?? []).find((m: any) => m.market_name === "moneyline");
      if (!h2h) return [];
      const home = h2h.outcomes?.find((o: any) => o.side === "home");
      const away = h2h.outcomes?.find((o: any) => o.side === "away");
      if (!home || !away) return [];
      return [{
        gameId:   f.id ?? "",
        homeTeam: f.home_team ?? "",
        awayTeam: f.away_team ?? "",
        homeOdds: home.american_odds,
        awayOdds: away.american_odds,
        fetchedAt,
      }];
    });
  } catch {
    return [];
  }
}

export interface ProphetXLine {
  eventId:         string;
  homeTeam:        string;
  awayTeam:        string;
  homeImpliedProb: number;
  awayImpliedProb: number;
}

// ProphetX uses session-based auth: POST access_key+secret_key → get session token.
// Sandbox: https://api-ss-sandbox.prophetexchange.com
// Production: TBD (check docs.prophetx.co/reference after account upgrade)
const PROPHETX_BASE = "https://api-ss-sandbox.prophetexchange.com";

/**
 * Authenticate with ProphetX and return a session token.
 * Requires PROPHETX_ACCESS_KEY + PROPHETX_SECRET_KEY in env.
 */
async function getProphetXSessionToken(): Promise<string | null> {
  const accessKey = process.env.PROPHETX_ACCESS_KEY;
  const secretKey = process.env.PROPHETX_SECRET_KEY;
  if (!accessKey || !secretKey) return null;
  try {
    const res = await fetch(`${PROPHETX_BASE}/participant/auth/login`, {
      method: "POST",
      headers: { "accept": "application/json", "content-type": "application/json" },
      body: JSON.stringify({ access_key: accessKey, secret_key: secretKey }),
      signal: AbortSignal.timeout(10_000),
    });
    if (!res.ok) return null;
    const data: any = await res.json();
    // Token field name TBD — check actual response shape once you have credentials
    return data.token ?? data.session_token ?? data.access_token ?? null;
  } catch {
    return null;
  }
}

/**
 * Fetch prediction market prices from ProphetX.
 * Returns [] if PROPHETX_ACCESS_KEY / PROPHETX_SECRET_KEY not configured.
 * Auth: POST access_key+secret_key → session token → use in market requests.
 * NOTE: Market data endpoint path is TBD — update once ProphetX account is active.
 */
export async function fetchProphetXLines(sportSlug: string): Promise<ProphetXLine[]> {
  const sessionToken = await getProphetXSessionToken();
  if (!sessionToken) return [];
  try {
    // TODO: Replace with correct market data endpoint from docs.prophetx.co/reference
    const res = await fetch(
      `${PROPHETX_BASE}/market?sport=${sportSlug}&market_type=moneyline`,
      {
        headers: { "Authorization": `Bearer ${sessionToken}`, "accept": "application/json" },
        signal: AbortSignal.timeout(10_000),
      },
    );
    if (!res.ok) return [];
    const data: any = await res.json();
    return (data.markets ?? data.data ?? []).map((m: any) => ({
      eventId:         m.event_id ?? m.id ?? "",
      homeTeam:        m.home_team ?? "",
      awayTeam:        m.away_team ?? "",
      homeImpliedProb: m.home_probability ?? m.home_price ?? 0.5,
      awayImpliedProb: m.away_probability ?? m.away_price ?? 0.5,
    }));
  } catch {
    return [];
  }
}

/**
 * Returns true if Novig and ProphetX agree within thresholdPct probability points.
 * Both agreeing = consensus signal = higher-confidence pick.
 */
export function hasConsensus(
  novigProb: number,
  prophetxProb: number,
  thresholdPct = 0.03,
): boolean {
  return Math.abs(novigProb - prophetxProb) <= thresholdPct;
}
