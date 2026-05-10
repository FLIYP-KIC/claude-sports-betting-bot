/**
 * amilli — Telegram Interactive Bot (every minute)
 *
 * Pure TypeScript — no Python subprocess. Handles:
 *   /picks          → today's picks from Google Sheets
 *   /bankroll       → balance summary
 *   /bets           → pending bets to grade
 *   /help           → command list
 *   "who won X"     → ESPN scoreboard lookup
 *   "what about X"  → live odds + Claude strategy analysis
 *   "placed X at Y" → log placed bet to Google Sheets
 */

import { schedules } from "@trigger.dev/sdk";
import { sendMessage, sendTyping, getUpdates, acknowledgeUpdates } from "./lib/telegram.js";
import { fetchOdds, oddsToContext, SPORT_KEYS }                    from "./lib/odds.js";
import { fetchScoreboard, findMatchResult, fetchHeadlines }        from "./lib/espn.js";
import { answerQuestion }                                           from "./lib/claude.js";
import { readTodaysPicks, updateBetResult }                        from "./lib/sheets.js";
import { buildF1Context, formatStandings, getDriverStandings }     from "./lib/f1.js";

const CHAT_ID = () => process.env.AMILLI_CHAT_ID ?? "";

// ── Sport detection ─────────────────────────────────────────────────────────

const SPORT_HINTS: Record<string, string[]> = {
  nba:    ["nba","basketball","lakers","warriors","celtics","bucks","nuggets","suns","heat","knicks","bulls","nets","thunder","okc","clippers","spurs","rockets","sixers","76ers","jazz","wizards","pistons","cavs","cavaliers","blazers","grizzlies","pelicans","raptors","magic"],
  mlb:    ["mlb","baseball","yankees","dodgers","astros","cubs","mets","braves","cardinals","giants","red sox","white sox","phillies","padres","rangers","brewers","tigers","rays","mariners","angels","royals","reds","orioles","pirates","twins","nationals","athletics"],
  nfl:    ["nfl","football","chiefs","eagles","patriots","cowboys","rams","bears","packers","steelers","ravens","bengals","browns","bills","colts","texans","jaguars","titans","broncos","raiders","chargers","seahawks","49ers","cardinals","falcons","saints","panthers","buccaneers","vikings"],
  ufc:    ["ufc","mma","fight","fighter","knockout","submission","jones","poirier","oliveira","adesanya","volkanovski","ngannou"],
  soccer: ["soccer","mls","premier","champions league","la liga","bundesliga","serie a","ligue 1","galaxy","fire","united","city","chelsea","arsenal","liverpool","barcelona","madrid","psg","juventus","inter","milan"],
  tennis: ["tennis","atp","wta","wimbledon","open","djokovic","federer","nadal","alcaraz","swiatek","sabalenka"],
  f1:     ["f1","formula 1","formula1","formula one","grand prix","gp","monaco","verstappen","hamilton","leclerc","norris","sainz","alonso","russell","perez","ferrari","mercedes","red bull","mclaren","aston martin","qualifying","pole position","pit stop","fastest lap","race winner","podium","constructors","drivers championship"],
};

function detectSport(text: string): string | null {
  const lower = text.toLowerCase();
  for (const [sport, keywords] of Object.entries(SPORT_HINTS)) {
    if (keywords.some((kw) => lower.includes(kw))) return sport;
  }
  return null;
}

// ── Bet placement parser ────────────────────────────────────────────────────

interface PlacedBet {
  selection: string;
  odds:      number;
  stake:     number;
}

function parsePlacedBet(text: string): PlacedBet | null {
  const lower = text.toLowerCase();
  const placementWords = ["placed","put ","took ","locked","wagered","bet "];
  if (!placementWords.some((w) => lower.includes(w))) return null;

  const oddsMatch = text.match(/(?:at\s+|@\s*)([+-]\d{3,4})/i) ??
                    text.match(/([+-]\d{3,4})/);
  if (!oddsMatch) return null;
  const odds = parseInt(oddsMatch[1]);

  const stakeMatch = text.match(/\$(\d+(?:\.\d{1,2})?)/) ??
                     text.match(/for\s+(\d+(?:\.\d{1,2})?)/) ??
                     text.match(/(\d+(?:\.\d{1,2})?)\s+dollars?/i);
  if (!stakeMatch) return null;
  const stake = parseFloat(stakeMatch[1]);

  const selMatch = text.match(
    /(?:placed|put|took|locked|wagered|bet)\s+(?:the\s+)?(.+?)\s+(?:at|@)\s+[+-]?\d/i
  );
  if (!selMatch) return null;
  const selection = selMatch[1].trim().replace(/^(the|a|an)\s+/i, "");

  return { selection, odds, stake };
}

// ── Message handlers ─────────────────────────────────────────────────────────

async function handleCommand(cmd: string): Promise<string> {
  switch (cmd) {
    case "/picks":
      return await readTodaysPicks();

    case "/bankroll":
      return "💰 *Bankroll* — check Google Sheets Summary tab for current balance.";

    case "/bets":
      return await readTodaysPicks();  // shows pending bets with status

    case "/start":
    case "/help":
      return (
        "🎯 *amilli Sports Betting Bot*\n\n" +
        "*Commands:*\n" +
        "/picks — today's logged picks\n" +
        "/bets — same as /picks\n" +
        "/help — this message\n\n" +
        "*Ask anything:*\n" +
        "_'Who won Lakers vs OKC?'_\n" +
        "_'What's the line on tonight's Dodgers game?'_\n" +
        "_'Should I bet the under on the Warriors game?'_\n\n" +
        "*Log a bet:*\n" +
        "_'Placed Lakers -3.5 at -112 for $12'_"
      );

    default:
      return `Unknown command: ${cmd}`;
  }
}

async function handleBetPlacement(text: string): Promise<string | null> {
  const bet = parsePlacedBet(text);
  if (!bet) return null;

  // Best effort: log to Sheets with result "Pend" and closing odds = actual odds placed
  const logged = await updateBetResult(bet.selection, "Pend" as any, bet.odds);

  const sign = bet.odds > 0 ? `+${bet.odds}` : String(bet.odds);
  return (
    `✅ *Bet Logged*\n\n` +
    `Pick: \`${bet.selection}\`\n` +
    `Your line: \`${sign}\`\n` +
    `Stake: \`$${bet.stake.toFixed(2)}\`\n\n` +
    `${logged ? "Updated in Google Sheets ✓" : "⚠️ Couldn't find matching pick in Sheets — was it logged from the nightly run?"}\n` +
    `_Fill in Result (R) in Sheets once the game ends. CLV % auto-calculates._`
  );
}

async function handleQuestion(text: string): Promise<string> {
  const sport  = detectSport(text);
  const parts: string[] = [];

  // F1 — handled entirely by Jolpica API, no ESPN needed
  if (sport === "f1") {
    return await buildF1Context(text);
  }

  if (sport) {
    // Try ESPN scoreboard for direct result queries
    const games = await fetchScoreboard(sport);
    const result = findMatchResult(games, text);
    if (result) return result;  // direct score answer — no Claude needed

    // Get odds context for upcoming games
    const oddsKey = SPORT_KEYS[sport];
    const [odds, headlines] = await Promise.all([
      oddsKey ? fetchOdds(oddsKey) : Promise.resolve([]),
      fetchHeadlines(sport),
    ]);

    if (odds.length) parts.push(oddsToContext(odds, sport));
    if (headlines.length) parts.push(`Recent news:\n${headlines.map((h) => `• ${h}`).join("\n")}`);
  } else {
    // No sport detected — get multi-sport news
    const newsResults = await Promise.all(
      ["nba", "mlb", "nfl"].map((s) => fetchHeadlines(s, 3))
    );
    newsResults.forEach((hl, i) => {
      const s = ["nba", "mlb", "nfl"][i];
      if (hl.length) parts.push(`${s.toUpperCase()}: ${hl.slice(0, 2).join(" | ")}`);
    });
  }

  const context = parts.join("\n\n") || "No live data available.";
  return await answerQuestion(text, context);
}

// ── Scheduled polling ────────────────────────────────────────────────────────

export const telegramPollAmilli = schedules.task({
  id:          "amilli-telegram-poll",
  cron:        "* * * * *",
  maxDuration: 50,

  run: async () => {
    if (!process.env.AMILLI_BOT_TOKEN) return { processed: 0 };

    const updates = await getUpdates(0);
    if (!updates.length) return { processed: 0 };

    console.log(`[amilli] ${updates.length} message(s) to process`);

    for (const update of updates) {
      const msg = update.message ?? update.channel_post;
      if (!msg?.text) continue;

      const text   = msg.text.trim();
      const chatId = String(msg.chat?.id ?? CHAT_ID());

      // Only respond to our registered chat
      if (CHAT_ID() && chatId !== CHAT_ID()) continue;

      console.log(`[amilli] Processing: "${text.slice(0, 80)}"`);

      // Route the message
      if (text.startsWith("/")) {
        const reply = await handleCommand(text.split(" ")[0].toLowerCase());
        await sendMessage(reply, chatId);
        continue;
      }

      // Bet placement
      const betReply = await handleBetPlacement(text);
      if (betReply) {
        await sendMessage(betReply, chatId);
        await acknowledgeUpdates([update]);
        continue;
      }

      // Game Q&A
      await sendTyping(chatId);
      const answer = await handleQuestion(text);
      if (answer) await sendMessage(answer, chatId);
    }

    await acknowledgeUpdates(updates);
    return { processed: updates.length };
  },
});
