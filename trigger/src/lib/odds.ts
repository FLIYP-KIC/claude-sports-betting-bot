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
};

export async function fetchOdds(sportKey: string): Promise<OddsGame[]> {
  if (!API_KEY()) return [];
  try {
    const res = await fetch(
      `${BASE}/sports/${sportKey}/odds/` +
      `?apiKey=${API_KEY()}&regions=us&markets=h2h,totals` +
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
