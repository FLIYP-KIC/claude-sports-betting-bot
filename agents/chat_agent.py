"""
Interactive Claude chat agent for Telegram Q&A.

Handles two types of messages:
  1. Game research queries — "what about the Lakers game?"
  2. General strategy questions — "should I parlay tonight?"

Uses live odds + ESPN news to give grounded, strategy-aware answers.
"""
from __future__ import annotations
import json
import anthropic
from config import ANTHROPIC_API_KEY, SUBAGENT_MODEL
from pipeline.odds import OddsClient
from pipeline.espn import get_news_headlines, get_schedule
from agents.tracing import traced_generation

_client: anthropic.Anthropic | None = None
odds_client = OddsClient()

CHAT_SYSTEM = """You are a professional sports betting analyst assistant named "amilli".
You have access to today's live odds and ESPN news.

Your role:
- Answer questions about specific games with data-backed analysis
- Apply the following strategy rules when relevant:
  • NBA: B2B fades (teams on 2nd night cover at ~45%), player props with recent-form edge
  • MLB: F5 (First 5 Innings) lines for pitcher matchups, park factors, xFIP vs opponent quality
  • NFL: Divisional road dogs +3–7 cover ~53%, weather adjustments for outdoor games
  • UFC: Grapplers underpriced vs strikers, method-of-victory props
  • Tennis: Surface specialists, serve/return matchup analysis
  • Soccer: BTTS when both teams xG > 1.3, Asian handicap for lower vig
- Minimum 4% EV required before recommending a bet
- Be direct and concise — this is a Telegram chat, not a report
- If the data doesn't support a bet, say so clearly

Always ground your answer in the data provided. Never make up odds or statistics."""


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def _fetch_context(query: str) -> str:
    """Pull relevant odds and news for the query."""
    context_parts = []

    # Detect sport from query
    query_lower = query.lower()
    sport_hints = {
        "nba": ["nba", "basketball", "lakers", "warriors", "celtics", "bucks", "nets", "heat", "suns", "nuggets"],
        "mlb": ["mlb", "baseball", "yankees", "dodgers", "astros", "cubs", "mets", "braves", "cardinals"],
        "nfl": ["nfl", "football", "chiefs", "eagles", "patriots", "cowboys", "rams", "bears", "packers"],
        "ufc": ["ufc", "mma", "fight", "fighter", "knockout", "submission"],
        "soccer": ["soccer", "mls", "premier", "champions league", "la liga", "bundesliga"],
        "tennis": ["tennis", "atp", "wta", "wimbledon", "open", "slam"],
    }

    sport_keys = {
        "nba": "basketball_nba", "mlb": "baseball_mlb", "nfl": "americanfootball_nfl",
        "ufc": "mma_mixed_martial_arts", "soccer": "soccer_usa_mls",
    }

    detected_sport = None
    for sport, keywords in sport_hints.items():
        if any(kw in query_lower for kw in keywords):
            detected_sport = sport
            break

    # Get odds for detected sport or all active sports
    if detected_sport and detected_sport in sport_keys:
        games = odds_client.get_odds(sport_keys[detected_sport])
        if games:
            game_summaries = []
            for g in games[:8]:
                line = f"{g.away_team} @ {g.home_team}"
                if g.best_home_odds:
                    line += f" | ML: {g.best_home_odds:+d}/{g.best_away_odds:+d}"
                if g.best_total:
                    line += f" | Total: {g.best_total} ({g.best_over_odds:+d}/{g.best_under_odds:+d})"
                game_summaries.append(line)
            context_parts.append(f"Today's {detected_sport.upper()} lines:\n" + "\n".join(game_summaries))

        # Get recent news
        headlines = get_news_headlines(detected_sport, limit=8)
        if headlines:
            context_parts.append(f"Recent {detected_sport.upper()} news:\n" + "\n".join(f"• {h}" for h in headlines))

    elif not detected_sport:
        # General question — get headlines from main sports
        for sport in ["nba", "mlb", "nfl"]:
            headlines = get_news_headlines(sport, limit=4)
            if headlines:
                context_parts.append(f"{sport.upper()} news: " + " | ".join(headlines[:3]))

    return "\n\n".join(context_parts) if context_parts else "No live data available right now."


def answer_question(query: str) -> str:
    """Main entry: research the query and return a Telegram-ready response."""
    if not ANTHROPIC_API_KEY:
        return "❌ ANTHROPIC_API_KEY not configured."

    try:
        context = _fetch_context(query)
        client = _get_client()
        messages = [{
                "role": "user",
                "content": f"Context:\n{context}\n\nQuestion: {query}"
            }]
        response = traced_generation(
            name="telegram-chat-agent",
            model=SUBAGENT_MODEL,
            input_payload={"system": CHAT_SYSTEM, "messages": messages},
            metadata={"agent": "chat_agent"},
            call=lambda: client.messages.create(
                model=SUBAGENT_MODEL,
                max_tokens=800,
                system=CHAT_SYSTEM,
                messages=messages,
            ),
        )
        return response.content[0].text.strip()
    except Exception as e:
        return f"❌ Research failed: {e}"


def get_todays_picks_summary() -> str:
    """Return a formatted summary of today's saved picks."""
    try:
        from tracker.database import init_db, get_all_bets
        from datetime import date
        init_db()
        bets = get_all_bets(50)
        today = str(date.today())
        today_bets = [b for b in bets if str(b.get("placed_at", ""))[:10] == today]
        if not today_bets:
            return f"No picks saved for {today}. Run the nightly picks first."
        lines = [f"📋 *Today's Picks — {today}*\n"]
        for b in today_bets:
            status = b.get("status", "pending")
            emoji = "✅" if status == "won" else "❌" if status == "lost" else "⏳"
            lines.append(
                f"{emoji} [{b.get('sport','?').upper()}] {b.get('selection','?')} "
                f"@ {b.get('american_odds','?')} — ${float(b.get('amount_wagered',0)):.2f}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"❌ Could not load picks: {e}"


def get_bankroll_summary() -> str:
    """Return formatted bankroll status."""
    try:
        from tracker.database import init_db, get_performance_summary
        from config import STARTING_BANKROLL
        init_db()
        perf = get_performance_summary()
        current = STARTING_BANKROLL + (perf.get("total_pl") or 0)
        pl = perf.get("total_pl") or 0
        emoji = "📈" if pl >= 0 else "📉"
        return (
            f"{emoji} *amilli Bankroll*\n\n"
            f"Balance: *${current:.2f}*\n"
            f"P&L: ${pl:+.2f}\n"
            f"ROI: {perf.get('roi_pct', 0):.1f}%\n"
            f"Win Rate: {perf.get('win_rate', 0):.1f}%\n"
            f"Bets: {perf.get('total_bets', 0)}"
        )
    except Exception as e:
        return f"❌ Could not load bankroll: {e}"
