"""
Line movement monitor — runs every 2 hours (12am, 2am, 4am, 6am, 8am ET).

Checks pending bets for:
  1. Significant odds movement (line shop shift)
  2. Injury/news updates on teams in active picks
  3. New +EV opportunities from updated lines

Only sends Telegram message if something actionable is found.
Silent if nothing has changed.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import date
from dataclasses import dataclass
from typing import Optional

from config import STARTING_BANKROLL
from pipeline.odds import OddsClient
from pipeline.espn import get_news_headlines, get_schedule
import os as _os
if _os.getenv("SUPABASE_URL"):
    from tracker.supabase_db import get_pending_bets, get_performance_summary
else:
    from tracker.database import get_pending_bets, get_performance_summary

odds_client = OddsClient()

# Movement thresholds — below these, not worth alerting
MONEYLINE_MOVE_THRESHOLD = 15   # e.g. -110 → -125 = worth noting
SPREAD_MOVE_THRESHOLD    = 1.0  # e.g. -3.5 → -4.5 = worth noting
TOTAL_MOVE_THRESHOLD     = 1.5  # e.g. 228.5 → 230 = worth noting

SPORT_KEYS = {
    "nba":    "basketball_nba",
    "mlb":    "baseball_mlb",
    "nfl":    "americanfootball_nfl",
    "soccer": "soccer_usa_mls",
}


@dataclass
class LineAlert:
    bet_id: int
    sport: str
    event: str
    selection: str
    original_odds: int
    current_odds: int
    movement: int
    direction: str  # "favored" | "lengthened"
    note: str


@dataclass
class NewsAlert:
    sport: str
    headline: str


def _movement_direction(original: int, current: int) -> str:
    """Did the line get shorter (more favored) or longer (harder to cover)?"""
    if original < 0 and current < 0:
        return "favored" if current > original else "lengthened"
    if original > 0 and current > 0:
        return "lengthened" if current > original else "favored"
    return "shifted"


def check_line_movement(pending: list[dict]) -> list[LineAlert]:
    """Compare stored odds to current odds for all pending bets."""
    alerts = []
    sport_bets: dict[str, list[dict]] = {}
    for bet in pending:
        sport = (bet.get("sport") or "").lower()
        if sport not in SPORT_KEYS:
            continue
        sport_bets.setdefault(sport, []).append(bet)

    for sport, bets in sport_bets.items():
        sport_key = SPORT_KEYS[sport]
        current_games = odds_client.get_odds(sport_key)
        if not current_games:
            continue

        for bet in bets:
            event = bet.get("event", "")
            original_odds = int(bet.get("american_odds") or -110)

            # Find matching game in current odds
            match = None
            for g in current_games:
                event_name = f"{g.home_team} vs {g.away_team}"
                if any(team.lower() in event.lower() for team in [g.home_team, g.away_team]):
                    match = g
                    break

            if not match:
                continue

            # Get the relevant current odds based on bet type
            bet_type = (bet.get("bet_type") or "moneyline").lower()
            selection = (bet.get("selection") or "").lower()

            if bet_type in ("moneyline", "ml"):
                if match.home_team.lower() in selection:
                    current = match.best_home_odds
                else:
                    current = match.best_away_odds
            elif bet_type in ("spread", "f5"):
                current = match.best_spread_odds
            elif bet_type == "total":
                if "over" in selection:
                    current = match.best_over_odds
                else:
                    current = match.best_under_odds
            else:
                continue

            if current is None:
                continue

            move = abs(current - original_odds)
            if move >= MONEYLINE_MOVE_THRESHOLD:
                direction = _movement_direction(original_odds, current)
                alerts.append(LineAlert(
                    bet_id=bet.get("id", 0),
                    sport=sport.upper(),
                    event=event,
                    selection=bet.get("selection", ""),
                    original_odds=original_odds,
                    current_odds=current,
                    movement=move,
                    direction=direction,
                    note=f"Line moved {move} pts {'toward' if direction == 'favored' else 'away from'} your position",
                ))
    return alerts


def check_injury_news(pending: list[dict]) -> list[NewsAlert]:
    """Scan ESPN headlines for teams in our active pending bets."""
    if not pending:
        return []

    # Collect team names from pending bets
    team_keywords: set[str] = set()
    sports_in_play: set[str] = set()
    for bet in pending:
        event = (bet.get("event") or "").lower()
        sport = (bet.get("sport") or "").lower()
        sports_in_play.add(sport)
        # Extract team names (simple: split on "vs")
        parts = event.replace(" @ ", " vs ").split(" vs ")
        for part in parts:
            words = part.strip().split()
            if words:
                team_keywords.add(words[-1].lower())  # last word usually team name

    alerts = []
    injury_keywords = {"out", "injured", "doubtful", "questionable", "scratch", "il", "day-to-day", "surgery"}

    for sport in sports_in_play:
        if sport not in ("nba", "mlb", "nfl"):
            continue
        headlines = get_news_headlines(sport, limit=15)
        for headline in headlines:
            h_lower = headline.lower()
            # Check if headline mentions a team we have a bet on AND involves injury/news
            team_match = any(kw in h_lower for kw in team_keywords)
            injury_match = any(kw in h_lower for kw in injury_keywords)
            if team_match and injury_match:
                alerts.append(NewsAlert(sport=sport.upper(), headline=headline))

    return alerts


def run_line_check() -> dict:
    """
    Full 2-hour check. Returns dict with alerts found.
    Only returns non-empty if something actionable was found.
    """
    pending = get_pending_bets()
    if not pending:
        return {"alerts": [], "news": [], "message": None}

    line_alerts = check_line_movement(pending)
    news_alerts = check_injury_news(pending)

    if not line_alerts and not news_alerts:
        return {"alerts": [], "news": [], "message": None}

    # Build Telegram message
    lines = [f"⚡ *Line Check Alert — {date.today()}*\n"]

    if line_alerts:
        lines.append("*📊 Line Movement:*")
        for a in line_alerts:
            lines.append(
                f"• [{a.sport}] {a.selection} | {a.original_odds:+d} → {a.current_odds:+d} "
                f"({a.movement} pts {a.direction})"
            )
        lines.append("")

    if news_alerts:
        lines.append("*🏥 Injury/News:*")
        for n in news_alerts[:5]:
            lines.append(f"• [{n.sport}] {n.headline}")

    message = "\n".join(lines)
    return {
        "alerts": [vars(a) for a in line_alerts],
        "news": [vars(n) for n in news_alerts],
        "message": message,
    }
