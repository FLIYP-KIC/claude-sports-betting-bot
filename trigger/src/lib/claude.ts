/** Anthropic Claude API calls for analysis and chat */

import Anthropic from "@anthropic-ai/sdk";

const client = () => new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY ?? "" });

const HAIKU  = "claude-haiku-4-5-20251001";
const OPUS   = "claude-opus-4-7";

// ── System prompts (mirrors agents/prompts.py) ─────────────────────────────

const CHAT_SYSTEM = `You are "amilli", a concise sports betting analyst.

You have live odds and ESPN data available. Answer questions about:
- Game results and scores (use the ESPN data provided)
- Tonight's upcoming games and strategic betting angles
- Whether a specific bet has value

Strategy rules to apply:
• NBA: B2B fades (2nd night of back-to-back covers at ~45%), player props with recent-form edge
• MLB: F5 (First 5 Innings) lines favor pitching matchups; park factors; xFIP over ERA
• NFL: Divisional road dogs +3–7 cover ~53%; weather reduces totals; sharp line movement
• UFC: Grapplers underpriced vs strikers; method-of-victory props
• Tennis: Surface specialists; serve stats vs opponent return stats
• Soccer: BTTS when both xG > 1.3; Asian handicaps for lower vig

Minimum 4% EV before recommending a bet. Be direct. No fluff. Telegram format.`;

const SPORT_CONTEXTS: Record<string, string> = {
  nba:    "Focus: B2B fades (ONLY if 'B2B' appears in the verified facts below), player props, pace-adjusted matchups.",
  mlb:    "Focus: F5 lines, pitcher xFIP vs opponent quality, park factors, weather impact.",
  nfl:    "Focus: Divisional road dogs, sharp line movement, weather adjustments for totals.",
  ufc:    "Focus: Grappler vs striker edges, method-of-victory props, cardio in late rounds.",
  tennis: "Focus: Surface win rates, serve%, recent head-to-head on same surface.",
  soccer: "Focus: BTTS probability from xG, Asian handicap value, first-half totals.",
};

const GROUNDING_RULE = `\n\n⚠️ CRITICAL: Only cite facts that appear explicitly in the "Verified facts" section above.
- Do NOT claim a team is on a B2B unless the facts say "B2B".
- Do NOT claim a player is injured unless the facts list them as injured.
- Do NOT invent rest days, recent results, or roster details not in the provided data.
- If you lack data to support a claim, omit that reasoning entirely.`;

const ORCHESTRATOR_SYSTEM = `You are a professional sports betting portfolio manager.

You receive candidate picks from multiple sports with EV, win probability, and Kelly sizing.

Select the BEST 1–4 picks for today:
- Minimum 4% EV (reject anything below)
- Max 2 picks from any single sport
- Prefer picks where model win prob > 54%
- Reject all picks if bankroll drawdown > 20%

Output ONLY a valid JSON array. Each pick MUST include ALL of these fields exactly as received:
sport, event, betType, selection, americanOdds, modelWinProb, ev, sportsbook, reasoning
No prose outside the JSON.`;

// ── Chat Q&A ───────────────────────────────────────────────────────────────

export async function answerQuestion(query: string, context: string): Promise<string> {
  if (!process.env.ANTHROPIC_API_KEY) return "❌ ANTHROPIC_API_KEY not configured.";
  try {
    const msg = await client().messages.create({
      model:      HAIKU,
      max_tokens: 600,
      system:     CHAT_SYSTEM,
      messages:   [{ role: "user", content: `Context:\n${context}\n\nQuestion: ${query}` }],
    });
    return (msg.content[0] as any).text?.trim() ?? "No response.";
  } catch (e: any) {
    return `❌ Analysis failed: ${e.message}`;
  }
}

// ── Sport analysis sub-agent ───────────────────────────────────────────────

export interface CandidatePick {
  sport:         string;
  event:         string;
  betType:       string;
  selection:     string;
  americanOdds:  number;
  modelWinProb:  number;
  ev:            number;
  sportsbook:    string;
  reasoning:     string;
}

export async function analyzeSport(
  sport: string,
  dataContext: string,
): Promise<CandidatePick[]> {
  if (!process.env.ANTHROPIC_API_KEY) return [];
  const system = `You are a ${sport.toUpperCase()} betting analyst. ${SPORT_CONTEXTS[sport] ?? ""}

Given today's data, identify 1–3 strong betting opportunities.
Output ONLY a valid JSON array with fields: event, betType, selection, americanOdds, modelWinProb, ev, sportsbook, reasoning.
If no credible edge exists, return [].${GROUNDING_RULE}`;

  try {
    const msg = await client().messages.create({
      model:      HAIKU,
      max_tokens: 800,
      system,
      messages:   [{ role: "user", content: dataContext }],
    });
    const text  = (msg.content[0] as any).text?.trim() ?? "";
    const start = text.indexOf("[");
    const end   = text.lastIndexOf("]") + 1;
    if (start === -1 || end === 0) return [];
    const raw: any[] = JSON.parse(text.slice(start, end));
    return raw.map((r) => ({ ...r, sport }));
  } catch {
    return [];
  }
}

// ── Orchestrator ───────────────────────────────────────────────────────────

export async function orchestratePicks(
  candidates: CandidatePick[],
  bankrollContext: string,
): Promise<CandidatePick[]> {
  if (!process.env.ANTHROPIC_API_KEY || !candidates.length) return [];
  try {
    const msg = await client().messages.create({
      model:      OPUS,
      max_tokens: 1500,
      system:     ORCHESTRATOR_SYSTEM,
      messages:   [{
        role:    "user",
        content: `${bankrollContext}\n\nCandidates:\n${JSON.stringify(candidates, null, 2)}`,
      }],
    });
    const text  = (msg.content[0] as any).text?.trim() ?? "";
    const start = text.indexOf("[");
    const end   = text.lastIndexOf("]") + 1;
    if (start === -1) return candidates.slice(0, 2); // fallback: top 2
    return JSON.parse(text.slice(start, end));
  } catch {
    return candidates.sort((a, b) => b.ev - a.ev).slice(0, 2);
  }
}
