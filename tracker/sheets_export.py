"""
Google Sheets sync — writes All Bets, Summary, and CLV data to the shared sheet.

Auth: uses OAuth2 token saved by setup_google_sheets.py (credentials/google_token.json).
Sheet: https://docs.google.com/spreadsheets/d/1RWbuFDHfyiiXo3nyWdnrxQpg3i-cV2TpTdGzO94Tqjw

Run manually:
  python tracker/sheets_export.py
Called automatically at end of each live run_daily.py run.
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import date
from config import GOOGLE_SHEET_ID, STARTING_BANKROLL
from tracker.database import init_db, get_all_bets, get_performance_summary

TOKEN_FILE = Path("credentials/google_token.json")
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

SPORT_MAP = {
    "nba": "NBA", "mlb": "MLB", "nfl": "NFL",
    "ufc": "MMA", "tennis": "Tennis", "soccer": "Soccer",
}


def _get_gspread_client():
    """Return authenticated gspread client using saved OAuth token."""
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    import gspread

    if not TOKEN_FILE.exists():
        raise FileNotFoundError(
            f"Google token not found at {TOKEN_FILE}. "
            "Run: python setup_google_sheets.py"
        )

    creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        TOKEN_FILE.write_text(creds.to_json())

    return gspread.authorize(creds)


def build_bets_rows(bets: list[dict]) -> list[list]:
    header = [
        "Date", "Sport", "Event", "Pick", "Odds (Amer)",
        "Win Prob %", "EV %", "Wagered ($)", "Result", "P&L ($)",
        "Closing Odds", "CLV %", "Book", "Notes",
    ]
    rows = [header]
    for b in bets:
        win_prob = b.get("model_win_prob")
        ev = b.get("ev")
        rows.append([
            str(b.get("placed_at", ""))[:10],
            SPORT_MAP.get((b.get("sport") or "").lower(), (b.get("sport") or "").upper()),
            b.get("event", ""),
            b.get("selection", ""),
            b.get("american_odds", ""),
            f"{float(win_prob)*100:.1f}%" if win_prob else "",
            f"{float(ev)*100:.1f}%" if ev else "",
            float(b.get("amount_wagered") or 0),
            {"won": "W", "lost": "L", "push": "Push", "void": "Void", "pending": "Pending"}.get(
                b.get("status", "pending"), "Pending"),
            float(b.get("profit_loss") or 0),
            "",   # Closing Odds — filled manually
            "",   # CLV % — calculated once closing odds filled
            b.get("sportsbook", ""),
            b.get("notes", b.get("actual_result", "")),
        ])
    return rows


def build_summary_rows(perf: dict, current_bankroll: float) -> list[list]:
    pl = perf.get("total_pl") or 0
    return [
        ["📊 BANKROLL SUMMARY", ""],
        ["Starting Bankroll", f"${STARTING_BANKROLL:.2f}"],
        ["Current Bankroll", f"${current_bankroll:.2f}"],
        ["Total P&L", f"${pl:+.2f}"],
        ["Bankroll Growth %", f"{((current_bankroll - STARTING_BANKROLL) / STARTING_BANKROLL * 100):+.1f}%"],
        ["", ""],
        ["📈 PERFORMANCE", ""],
        ["Total Bets Graded", perf.get("total_bets", 0)],
        ["Wins", perf.get("wins", 0)],
        ["Losses", perf.get("losses", 0)],
        ["Win Rate", f"{perf.get('win_rate', 0):.1f}%"],
        ["ROI", f"{perf.get('roi_pct', 0):.1f}%"],
        ["Total Wagered", f"${(perf.get('total_wagered') or 0):.2f}"],
        ["", ""],
        ["Last Synced", str(date.today())],
    ]


def sync_to_sheets() -> bool:
    """Sync all bets to Google Sheets. Returns True on success."""
    if not GOOGLE_SHEET_ID:
        print("[Sheets] GOOGLE_SHEET_ID not set — skipping sync")
        return False

    try:
        gc = _get_gspread_client()
        sh = gc.open_by_key(GOOGLE_SHEET_ID)

        init_db()
        bets = get_all_bets(limit=10000)
        perf = get_performance_summary()
        current_bankroll = STARTING_BANKROLL + (perf.get("total_pl") or 0)

        bets_rows = build_bets_rows(bets)
        summary_rows = build_summary_rows(perf, current_bankroll)

        import gspread

        # All Bets sheet
        try:
            ws = sh.worksheet("All Bets")
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet("All Bets", rows=2000, cols=14)
        ws.clear()
        ws.update(bets_rows, value_input_option="USER_ENTERED")
        ws.freeze(rows=1)

        # Summary sheet
        try:
            ws_s = sh.worksheet("Summary")
        except gspread.WorksheetNotFound:
            ws_s = sh.add_worksheet("Summary", rows=50, cols=2)
        ws_s.clear()
        ws_s.update(summary_rows)

        print(f"[Sheets] ✓ Synced {len(bets)} bets → {sh.title}")
        return True

    except FileNotFoundError as e:
        print(f"[Sheets] {e}")
        return False
    except Exception as e:
        print(f"[Sheets] Sync failed: {e}")
        return False


def sync_picks_to_sheets(picks: list[dict], bankroll: float) -> bool:
    """Write today's fresh picks to Google Sheets (cloud mode — no SQLite needed)."""
    if not GOOGLE_SHEET_ID:
        return False
    try:
        gc = _get_gspread_client()
        sh = gc.open_by_key(GOOGLE_SHEET_ID)

        import gspread
        header = [
            "Date", "Sport", "Event", "Pick", "Odds", "Win Prob %",
            "EV %", "Wager ($)", "Book", "Reasoning",
            "Result",         # ← fill manually after game
            "Closing Odds",   # ← fill manually (real line at bet time)
            "CLV %",          # ← auto-calculates once closing odds filled
        ]
        rows = [header]
        for p in picks:
            win_prob = p.get("model_win_prob", 0)
            ev = p.get("ev", 0)
            rows.append([
                str(date.today()),
                (p.get("sport") or "").upper(),
                p.get("event", ""),
                p.get("selection", ""),
                p.get("american_odds", ""),
                f"{float(win_prob)*100:.1f}%",
                f"{float(ev)*100:.1f}%",
                f"${float(p.get('recommended_dollars', 0)):.2f}",
                p.get("sportsbook", ""),
                p.get("reasoning", p.get("notes", "")),
                "Pending", "", "",
            ])

        try:
            ws = sh.worksheet("Today's Picks")
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = sh.add_worksheet("Today's Picks", rows=50, cols=13)

        ws.update(rows, value_input_option="USER_ENTERED")
        ws.freeze(rows=1)
        print(f"[Sheets] ✓ {len(picks)} picks written to 'Today's Picks' tab")
        return True
    except Exception as e:
        print(f"[Sheets] sync_picks_to_sheets failed: {e}")
        return False


if __name__ == "__main__":
    success = sync_to_sheets()
    print("✓ Done" if success else "✗ Failed — check output above")
