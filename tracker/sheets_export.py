"""
Google Sheets sync — OnePage_EV_Kelly_CLV format.

Creates tabs: All Sports, NBA, MLB, NFL, UFC, Tennis, Soccer
Each tab matches the 22-column CLV structure with formulas.

Auth (cloud): GOOGLE_SERVICE_ACCOUNT_B64 env var (base64-encoded service account JSON)
Auth (local): credentials/google_token.json (OAuth2, created by setup_google_sheets.py)

Sheet: https://docs.google.com/spreadsheets/d/1RWbuFDHfyiiXo3nyWdnrxQpg3i-cV2TpTdGzO94Tqjw
"""
from __future__ import annotations
import sys, os, base64, json, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import date
from config import GOOGLE_SHEET_ID, STARTING_BANKROLL
from tracker.database import init_db, get_all_bets

TOKEN_FILE = Path("credentials/google_token.json")
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

SPORT_MAP = {
    "nba": ("NBA", "NBA"), "mlb": ("MLB", "MLB"), "nfl": ("NFL", "NFL"),
    "ufc": ("MMA", "UFC"), "tennis": ("Tennis", "ATP"), "soccer": ("Soccer", "MLS"),
}

SPORT_TABS = ["NBA", "MLB", "NFL", "MMA", "Tennis", "Soccer"]

# ── Auth ──────────────────────────────────────────────────────────────────────

def _get_gspread_client():
    """Try service account (cloud) first, fall back to OAuth token (local)."""
    import gspread

    # Cloud: service account stored as base64 env var
    sa_b64 = os.getenv("GOOGLE_SERVICE_ACCOUNT_B64", "")
    if sa_b64:
        try:
            from google.oauth2.service_account import Credentials
            sa_json = json.loads(base64.b64decode(sa_b64).decode())
            creds = Credentials.from_service_account_info(sa_json, scopes=SCOPES)
            return gspread.authorize(creds)
        except Exception as e:
            print(f"[Sheets] Service account auth failed: {e}")

    # Local: OAuth2 token file
    if TOKEN_FILE.exists():
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                TOKEN_FILE.write_text(creds.to_json())
            return gspread.authorize(creds)
        except Exception as e:
            print(f"[Sheets] OAuth token auth failed: {e}")

    raise RuntimeError(
        "No Google Sheets credentials found.\n"
        "Cloud: set GOOGLE_SERVICE_ACCOUNT_B64 env var.\n"
        "Local: run python setup_google_sheets.py"
    )


# ── CLV Column structure ──────────────────────────────────────────────────────

HEADERS = [
    "Date", "Sport", "League", "Event", "Market", "Selection", "Book",
    "Stake ($)", "Odds (Amer)", "Decimal Odds", "Break-even %", "Model Prob %",
    "Edge % (Model-BE)", "EV per $", "Kelly (Full)", "Kelly (¼)",
    "Stake Suggest (¼K,$)", "Result (W/L/Push/Pend)", "Closing Odds (Amer)",
    "Closing Decimal", "CLV % ((Close-Dec)/Dec)", "Notes",
]

def _row_formulas(row: int, bankroll_cell: str = "$H$3") -> dict:
    r = row
    return {
        "J": f'=IF(I{r}="","",IF(I{r}>0,1+I{r}/100,1+100/ABS(I{r})))',
        "K": f'=IF(I{r}="","",IF(I{r}>0,100/(100+I{r}),ABS(I{r})/(ABS(I{r})+100)))',
        "M": f'=IF(OR(L{r}="",K{r}=""),"",L{r}-K{r})',
        "N": f'=IF(J{r}="","",J{r}*(L{r})-(1-L{r}))',
        "O": f'=IF(J{r}="","",IF(J{r}-1=0,0,((J{r}-1)*(L{r})-(1-L{r}))/(J{r}-1)))',
        "P": f'=IF(O{r}="","",MAX(0,O{r}*0.25))',
        "Q": f'=IFERROR(ROUND(MIN(P{r}*{bankroll_cell},H{r}*2.5),2),"")',
        "T": f'=IF(S{r}="","",IF(S{r}>0,1+S{r}/100,1+100/ABS(S{r})))',
        "U": f'=IF(OR(J{r}="",T{r}=""),"",(T{r}-J{r})/J{r})',
    }

_COL_LETTERS = "ABCDEFGHIJKLMNOPQRSTUV"

def _col_index(letter: str) -> int:
    return ord(letter) - ord("A") + 1


# ── Sheet builder ─────────────────────────────────────────────────────────────

def _build_tab(ws, bets: list[dict]) -> None:
    """Write CLV structure to a worksheet."""
    # Row 1 — title
    ws.update("A1", [["EV • ¼‑Kelly • CLV — Sports Betting Log"]])

    # Row 3 — config labels
    ws.update("A3:H3", [[
        "Bankroll ($)", STARTING_BANKROLL,
        "Unit %", 0.02,
        "Max Units/Bet", 2.5,
        "Max Daily Exp %", 0.15,
    ]])

    # Row 4 — derived + totals (16 values: A–P)
    ws.update("A4:P4", [[
        "Unit Size ($)", f"=B3*D3",
        "Max Bet ($)", f"=B4*F3",
        "Max Daily ($)", f"=B3*H3",
        "", "",
        "Total Stake ($)", f"=SUM(H8:H1000)",
        "", "",
        "Total P&L ($)", f'=SUMPRODUCT((R8:R1000="W")*(H8:H1000)*(J8:J1000-1))-SUMPRODUCT((R8:R1000="L")*(H8:H1000))',
        "ROI", f"=IFERROR(L4/J4,0)",
    ]], value_input_option="USER_ENTERED")

    # Row 5 — averages
    ws.update("I5:N5", [[
        "Avg CLV %", f'=IFERROR(AVERAGEIF(U8:U1000,"<>",U8:U1000),0)',
        "Avg Edge %", f'=IFERROR(AVERAGEIF(M8:M1000,"<>",M8:M1000),0)',
        "Hit Rate", f'=IFERROR(COUNTIF(R8:R1000,"W")/(COUNTIF(R8:R1000,"W")+COUNTIF(R8:R1000,"L")),0)',
    ]], value_input_option="USER_ENTERED")

    # Row 7 — column headers
    ws.update("A7:V7", [HEADERS], value_input_option="USER_ENTERED")

    # Freeze header rows
    ws.freeze(rows=7, cols=0)

    # Data rows
    if not bets:
        # Write formula rows for empty slots
        formula_rows = []
        for i in range(500):
            row = 8 + i
            formulas = _row_formulas(row)
            data_row = [""] * 22
            for letter, formula in formulas.items():
                data_row[_col_index(letter) - 1] = formula
            formula_rows.append(data_row)
        ws.update(f"A8:V{8+len(formula_rows)-1}", formula_rows, value_input_option="USER_ENTERED")
        return

    # Populate data rows from database
    all_rows = []
    for bet in bets:
        row_num = 8 + len(all_rows)
        sport_key = (bet.get("sport") or "").lower()
        sport_label, league_label = SPORT_MAP.get(sport_key, (sport_key.upper(), sport_key.upper()))
        win_prob = float(bet.get("model_win_prob") or 0.5)
        status = bet.get("status", "pending")
        result_code = {"won": "W", "lost": "L", "push": "Push", "void": "Void", "pending": "Pend"}.get(status, "Pend")

        formulas = _row_formulas(row_num)
        data_row = [
            str(bet.get("placed_at", ""))[:10],   # A Date
            sport_label,                            # B Sport
            league_label,                           # C League
            bet.get("event", ""),                   # D Event
            _market_label(bet.get("bet_type", "")), # E Market
            bet.get("selection", ""),               # F Selection
            (bet.get("sportsbook") or "").title(),  # G Book
            float(bet.get("amount_wagered") or 0),  # H Stake
            int(bet.get("american_odds") or -110),  # I Odds (our recommended line)
            formulas["J"],  # J Decimal
            formulas["K"],  # K Break-even
            round(win_prob, 4),                     # L Model Prob
            formulas["M"],  # M Edge
            formulas["N"],  # N EV
            formulas["O"],  # O Kelly Full
            formulas["P"],  # P Kelly 1/4
            formulas["Q"],  # Q Stake Suggest
            result_code,    # R Result
            "",             # S Closing Odds ← user fills (actual line at bet time)
            formulas["T"],  # T Closing Decimal
            formulas["U"],  # U CLV %
            (bet.get("notes") or bet.get("actual_result") or "")[:100],  # V Notes
        ]
        all_rows.append(data_row)

    # Fill remaining slots with formulas
    for i in range(len(all_rows), 500):
        row_num = 8 + i
        formulas = _row_formulas(row_num)
        empty_row = [""] * 22
        for letter, formula in formulas.items():
            empty_row[_col_index(letter) - 1] = formula
        all_rows.append(empty_row)

    if all_rows:
        ws.update(f"A8:V{8 + len(all_rows) - 1}", all_rows, value_input_option="USER_ENTERED")


def _market_label(bet_type: str) -> str:
    return {
        "moneyline": "ML", "spread": "Spread", "total": "Total",
        "prop": "Prop", "f5": "F5", "btts": "BTTS", "method_of_victory": "MoV",
    }.get((bet_type or "").lower(), (bet_type or "").upper())


# ── Main sync ─────────────────────────────────────────────────────────────────

def setup_sheet_tabs(sh) -> None:
    """Create all tabs if they don't exist. Safe to call multiple times."""
    import gspread
    existing = {ws.title for ws in sh.worksheets()}
    needed = ["All Sports"] + SPORT_TABS + ["Summary"]
    for tab in needed:
        if tab not in existing:
            sh.add_worksheet(tab, rows=1000, cols=22)
            print(f"[Sheets] Created tab: {tab}")
    # Remove default Sheet1 if present
    if "Sheet1" in existing:
        try:
            sh.del_worksheet(sh.worksheet("Sheet1"))
        except Exception:
            pass


def sync_to_sheets() -> bool:
    """Full sync: all tabs with CLV structure."""
    if not GOOGLE_SHEET_ID:
        print("[Sheets] GOOGLE_SHEET_ID not set")
        return False
    try:
        gc = _get_gspread_client()
        sh = gc.open_by_key(GOOGLE_SHEET_ID)
        setup_sheet_tabs(sh)

        init_db()
        all_bets = get_all_bets(limit=10000)
        all_bets = sorted(all_bets, key=lambda b: b.get("placed_at", ""), reverse=False)

        # All Sports tab
        _build_tab(sh.worksheet("All Sports"), all_bets)

        # Per-sport tabs
        sport_key_map = {
            "NBA": "nba", "MLB": "mlb", "NFL": "nfl",
            "MMA": "ufc", "Tennis": "tennis", "Soccer": "soccer",
        }
        for tab_name, sport_key in sport_key_map.items():
            filtered = [b for b in all_bets if (b.get("sport") or "").lower() == sport_key]
            _build_tab(sh.worksheet(tab_name), filtered)

        # Summary tab
        _build_summary(sh.worksheet("Summary"), all_bets)

        print(f"[Sheets] ✓ Synced {len(all_bets)} bets across all tabs")
        return True
    except Exception as e:
        print(f"[Sheets] Sync failed: {e}")
        return False


def _build_summary(ws, bets: list[dict]) -> None:
    from tracker.database import get_performance_summary
    perf = get_performance_summary()
    current = STARTING_BANKROLL + (perf.get("total_pl") or 0)
    pl = perf.get("total_pl") or 0
    rows = [
        ["Claude Sports Betting Bot — Summary", ""],
        ["", ""],
        ["BANKROLL", ""],
        ["Starting", f"${STARTING_BANKROLL:.2f}"],
        ["Current", f"${current:.2f}"],
        ["P&L", f"${pl:+.2f}"],
        ["Growth", f"{((current-STARTING_BANKROLL)/STARTING_BANKROLL*100):+.1f}%"],
        ["", ""],
        ["PERFORMANCE", ""],
        ["Total Bets", perf.get("total_bets", 0)],
        ["Wins", perf.get("wins", 0)],
        ["Losses", perf.get("losses", 0)],
        ["Win Rate", f"{perf.get('win_rate', 0):.1f}%"],
        ["ROI", f"{perf.get('roi_pct', 0):.1f}%"],
        ["Total Wagered", f"${(perf.get('total_wagered') or 0):.2f}"],
        ["", ""],
        ["Last Synced", str(date.today())],
    ]
    ws.clear()
    ws.update("A1", rows)


def sync_picks_to_sheets(picks: list[dict], bankroll: float) -> bool:
    """Write today's fresh picks to All Sports tab (cloud mode)."""
    if not GOOGLE_SHEET_ID:
        return False
    try:
        gc = _get_gspread_client()
        sh = gc.open_by_key(GOOGLE_SHEET_ID)
        setup_sheet_tabs(sh)

        ws = sh.worksheet("All Sports")
        # Find next empty row after row 7
        existing = ws.get_all_values()
        next_row = max(8, len(existing) + 1)

        rows_to_add = []
        for p in picks:
            row_num = next_row + len(rows_to_add)
            win_prob = float(p.get("model_win_prob") or 0.5)
            sport_key = (p.get("sport") or "").lower()
            sport_label, league_label = SPORT_MAP.get(sport_key, (sport_key.upper(), sport_key.upper()))
            formulas = _row_formulas(row_num)
            rows_to_add.append([
                str(date.today()),
                sport_label, league_label,
                p.get("event", ""),
                _market_label(p.get("bet_type", "moneyline")),
                p.get("selection", ""),
                (p.get("sportsbook") or "").title(),
                float(p.get("recommended_dollars") or 0),
                int(p.get("american_odds") or -110),
                formulas["J"], formulas["K"],
                round(win_prob, 4),
                formulas["M"], formulas["N"], formulas["O"], formulas["P"], formulas["Q"],
                "Pend", "", formulas["T"], formulas["U"],
                (p.get("reasoning") or p.get("notes") or "")[:100],
            ])

        if rows_to_add:
            ws.update(f"A{next_row}:V{next_row+len(rows_to_add)-1}",
                      rows_to_add, value_input_option="USER_ENTERED")
        print(f"[Sheets] ✓ {len(rows_to_add)} picks written to All Sports tab")
        return True
    except Exception as e:
        print(f"[Sheets] sync_picks_to_sheets failed: {e}")
        return False


def update_bet_result_in_sheet(selection: str, result: str, closing_odds: int | None = None) -> bool:
    """Update result (R) and optionally closing odds (S) for a row matching selection."""
    if not GOOGLE_SHEET_ID:
        return False
    try:
        gc = _get_gspread_client()
        sh = gc.open_by_key(GOOGLE_SHEET_ID)
        ws = sh.worksheet("All Sports")
        data = ws.get_all_values()
        for i, row in enumerate(data[7:], start=8):  # skip config rows
            if len(row) >= 6 and selection.lower() in (row[5] or "").lower():
                result_code = {"won": "W", "lost": "L", "push": "Push", "void": "Void"}.get(result.lower(), result)
                ws.update(f"R{i}", [[result_code]])
                if closing_odds is not None:
                    ws.update(f"S{i}", [[closing_odds]])
                return True
        return False
    except Exception as e:
        print(f"[Sheets] update_bet_result failed: {e}")
        return False


if __name__ == "__main__":
    success = sync_to_sheets()
    print("✓ Done" if success else "✗ Failed")
