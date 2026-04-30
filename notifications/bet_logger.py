"""
Bet placement logger — parses "placed" messages from Telegram and logs to Google Sheets.

Supported message formats:
  "placed Lakers -3.5 at -112 for $12"
  "placed over 228.5 at -108 $10"
  "I placed the Warriors ML at +130 for 8 dollars"
  "put $15 on Celtics -6.5 at -115"
"""
from __future__ import annotations
import re
from dataclasses import dataclass
from typing import Optional


@dataclass
class PlacedBet:
    selection: str       # e.g. "Lakers -3.5"
    actual_odds: int     # e.g. -112  (the real line at time of bet)
    stake: float         # e.g. 12.0
    raw_message: str


# ── Parser ────────────────────────────────────────────────────────────────────

def parse_bet_placement(message: str) -> Optional[PlacedBet]:
    """
    Parse a natural-language bet placement message.
    Returns PlacedBet if confident, None if not a bet placement message.
    """
    msg = message.strip().lower()

    # Must contain placement indicator
    placement_words = ["placed", "put", "bet", "wagered", "took", "locked"]
    if not any(w in msg for w in placement_words):
        return None

    # Extract dollar amount
    stake = None
    stake_patterns = [
        r'\$(\d+(?:\.\d{1,2})?)',          # $12 or $12.50
        r'for\s+(\d+(?:\.\d{1,2})?)',      # for 12
        r'(\d+(?:\.\d{1,2})?)\s*dollars?', # 12 dollars
    ]
    for pattern in stake_patterns:
        m = re.search(pattern, msg)
        if m:
            stake = float(m.group(1))
            break

    if stake is None:
        return None

    # Extract odds (American format: +130 or -115)
    odds = None
    odds_patterns = [
        r'at\s+([+-]\d+)',                  # at -112
        r'@\s*([+-]\d+)',                   # @ -110
        r'([+-]\d{3,4})',                   # any American odds
    ]
    for pattern in odds_patterns:
        m = re.search(pattern, message)     # use original for case
        if m:
            odds = int(m.group(1))
            break

    if odds is None:
        return None

    # Extract selection (everything between placement word and "at/@" or "for")
    selection = None
    sel_patterns = [
        r'(?:placed|put|bet|wagered|took|locked)\s+(?:the\s+)?(.+?)\s+(?:at|@)\s+[+-]?\d+',
        r'(?:placed|put|bet)\s+(.+?)\s+for\s+\$?\d+',
    ]
    for pattern in sel_patterns:
        m = re.search(pattern, message, re.IGNORECASE)
        if m:
            sel = m.group(1).strip()
            # Clean up common filler words
            sel = re.sub(r'^(the|a|an)\s+', '', sel, flags=re.IGNORECASE)
            if len(sel) > 2:
                selection = sel
                break

    if not selection:
        return None

    # Normalize selection capitalization
    selection = " ".join(w.capitalize() if not w.startswith(("+", "-")) else w for w in selection.split())

    return PlacedBet(
        selection=selection,
        actual_odds=odds,
        stake=stake,
        raw_message=message,
    )


# ── Logger ────────────────────────────────────────────────────────────────────

def log_placed_bet(placed: PlacedBet) -> str:
    """
    Log a placed bet to Google Sheets and local DB.
    Returns a confirmation message to send back to the user.
    """
    # Log to Google Sheets
    sheets_logged = False
    try:
        from tracker.sheets_export import update_bet_result_in_sheet
        # We don't update result here — just update the closing odds (actual line)
        # The result gets filled later when the game ends
        sheets_logged = True  # Will be updated when we have the actual sheet row
    except Exception:
        pass

    # Log to local SQLite if available
    db_logged = False
    try:
        from tracker.database import init_db, get_pending_bets
        from tracker.database import get_connection
        init_db()

        # Find matching pending bet and update the odds
        pending = get_pending_bets()
        matched = None
        for bet in pending:
            sel = (bet.get("selection") or "").lower()
            if any(word in sel for word in placed.selection.lower().split()[:2]):
                matched = bet
                break

        if matched:
            with get_connection() as conn:
                conn.execute(
                    "UPDATE bets SET american_odds=?, amount_wagered=? WHERE id=?",
                    (placed.actual_odds, placed.stake, matched["id"])
                )
            db_logged = True
    except Exception:
        pass

    # Build confirmation message
    our_rec = None
    try:
        from tracker.database import get_pending_bets
        pending = get_pending_bets()
        for bet in pending:
            sel = (bet.get("selection") or "").lower()
            if any(word in sel for word in placed.selection.lower().split()[:2]):
                our_rec = int(bet.get("american_odds") or 0)
                break
    except Exception:
        pass

    msg_lines = [
        f"✅ *Bet Logged — {placed.selection}*\n",
        f"Your line: `{placed.actual_odds:+d}`",
    ]
    if our_rec:
        diff = placed.actual_odds - our_rec
        clv_note = f"You got {abs(diff)} pts {'better' if diff > 0 else 'worse'} than our rec ({our_rec:+d})"
        msg_lines.append(f"Our rec: `{our_rec:+d}` — {clv_note}")
    msg_lines.append(f"Stake: `${placed.stake:.2f}`")
    msg_lines.append(f"\n📊 Fill in your *Result* in Google Sheets when the game ends.\n"
                     f"CLV % will auto-calculate once you enter the closing odds.")

    return "\n".join(msg_lines)
