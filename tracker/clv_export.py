"""
CLV (Closing Line Value) Excel tracker.

Matches the OnePage_EV_Kelly_CLV.xlsx format exactly:
  - Bot auto-fills: Date, Sport, League, Event, Market, Selection, Book,
    Stake($), Odds(Amer), Model Prob%, Notes + all formula columns
  - Left BLANK (yellow highlight) for you to fill manually:
    R = Result (W/L/Push/Pend)
    S = Closing Odds (Amer) — the real line at bet time
  - T (Closing Decimal) and U (CLV%) calculate automatically from S

Usage:
  python tracker/clv_export.py
  from tracker.clv_export import export_clv_tracker
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import date
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import (
    PatternFill, Font, Alignment, Border, Side,
    numbers as xl_numbers
)
from openpyxl.utils import get_column_letter

from tracker.database import init_db, get_all_bets
from config import STARTING_BANKROLL

OUTPUT_DIR = Path(__file__).parent.parent / "data"

# ── Styles ────────────────────────────────────────────────────────────────────
DARK_BG     = PatternFill("solid", fgColor="0D0D1A")
HEADER_BG   = PatternFill("solid", fgColor="1E1E2E")
TITLE_BG    = PatternFill("solid", fgColor="111122")
CONFIG_BG   = PatternFill("solid", fgColor="161626")
BOT_BG      = PatternFill("solid", fgColor="0D0D1A")       # auto-filled rows
BLANK_BG    = PatternFill("solid", fgColor="3A3520")       # yellow-tinted: fill manually
FORMULA_BG  = PatternFill("solid", fgColor="0D1A1A")       # formula cols

WHITE       = Font(color="FFFFFF", bold=False)
BOLD_WHITE  = Font(color="FFFFFF", bold=True)
GREEN_FG    = Font(color="00C896", bold=True)
YELLOW_FG   = Font(color="FFCC00", bold=False)
DIM_FG      = Font(color="888899")
TITLE_FG    = Font(color="00C896", bold=True, size=13)

THIN = Border(
    left=Side(style="thin", color="222233"),
    right=Side(style="thin", color="222233"),
    top=Side(style="thin", color="222233"),
    bottom=Side(style="thin", color="222233"),
)
CENTER = Alignment(horizontal="center", vertical="center")
LEFT   = Alignment(horizontal="left",   vertical="center")

SPORT_MAP = {
    "nba":    ("NBA",    "NBA"),
    "mlb":    ("MLB",    "MLB"),
    "nfl":    ("NFL",    "NFL"),
    "ufc":    ("MMA",    "UFC"),
    "tennis": ("Tennis", "ATP"),
    "soccer": ("Soccer", "MLS"),
}

# ── Column definitions ────────────────────────────────────────────────────────
# (letter, header, width, filled_by)
COLUMNS = [
    ("A", "Date",                       12, "bot"),
    ("B", "Sport",                       8, "bot"),
    ("C", "League",                      8, "bot"),
    ("D", "Event",                      28, "bot"),
    ("E", "Market",                     10, "bot"),
    ("F", "Selection",                  20, "bot"),
    ("G", "Book",                       13, "bot"),
    ("H", "Stake ($)",                  10, "bot"),
    ("I", "Odds (Amer)",                11, "bot"),
    ("J", "Decimal Odds",               13, "formula"),
    ("K", "Break-even %",               13, "formula"),
    ("L", "Model Prob %",               13, "bot"),
    ("M", "Edge % (Model-BE)",          16, "formula"),
    ("N", "EV per $",                   11, "formula"),
    ("O", "Kelly (Full)",               12, "formula"),
    ("P", "Kelly (¼)",                  11, "formula"),
    ("Q", "Stake Suggest (¼K, $)",      18, "formula"),
    ("R", "Result (W/L/Push/Pend)",     20, "manual"),   # ← fill manually
    ("S", "Closing Odds (Amer)",        18, "manual"),   # ← fill manually
    ("T", "Closing Decimal",            15, "formula"),
    ("U", "CLV % ((Close-Dec)/Dec)",    20, "formula"),
    ("V", "Notes",                      35, "bot"),
]

# ── Formula templates (replace ROW with actual row number) ────────────────────
def _formulas(row: int, bankroll_cell: str = "$B$3", max_bet_cell: str = "$D$4") -> dict:
    r = row
    return {
        "J": f'=IF(I{r}="","",IF(I{r}>0,1+I{r}/100,1+100/ABS(I{r})))',
        "K": f'=IF(I{r}="","",IF(I{r}>0,100/(100+I{r}),ABS(I{r})/(ABS(I{r})+100)))',
        "M": f'=IF(OR(L{r}="",K{r}=""),"",L{r}-K{r})',
        "N": f'=IF(J{r}="","",J{r}*(L{r})-(1-L{r}))',
        "O": f'=IF(J{r}="","",IF(J{r}-1=0,0,((J{r}-1)*(L{r})-(1-L{r}))/(J{r}-1)))',
        "P": f'=IF(O{r}="","",MAX(0,O{r}*0.25))',
        "Q": f'=IF(P{r}="","",ROUND(MIN(P{r}*{bankroll_cell},{max_bet_cell}),2))',
        "T": f'=IF(S{r}="","",IF(S{r}>0,1+S{r}/100,1+100/ABS(S{r})))',
        "U": f'=IF(OR(J{r}="",T{r}=""),"",(T{r}-J{r})/J{r})',
    }


# ── Sheet builder ─────────────────────────────────────────────────────────────

def _build_sheet(ws, bets: list[dict], sport_filter: str | None = None) -> None:
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "A8"

    if sport_filter:
        bets = [b for b in bets if (b.get("sport") or "").lower() == sport_filter.lower()]

    # Row 1 — Title
    ws.merge_cells("A1:V1")
    title = ws["A1"]
    title.value = "EV • ¼‑Kelly • CLV — One‑Page Bet Log"
    title.font = TITLE_FG
    title.fill = TITLE_BG
    title.alignment = CENTER
    ws.row_dimensions[1].height = 26

    # Row 3 — Bankroll config inputs
    config = [
        ("A3", "Bankroll ($)",          CONFIG_BG, DIM_FG),
        ("B3", STARTING_BANKROLL,       CONFIG_BG, Font(color="00C896", bold=True)),
        ("C3", "Unit %",                CONFIG_BG, DIM_FG),
        ("D3", 0.02,                    CONFIG_BG, WHITE),
        ("E3", "Max Units/Bet",         CONFIG_BG, DIM_FG),
        ("F3", 2.5,                     CONFIG_BG, WHITE),
        ("G3", "Max Daily Exposure %",  CONFIG_BG, DIM_FG),
        ("H3", 0.15,                    CONFIG_BG, WHITE),
        ("I3", "Totals / Averages",     CONFIG_BG, BOLD_WHITE),
    ]
    for addr, val, bg, fg in config:
        c = ws[addr]; c.value = val; c.fill = bg; c.font = fg; c.alignment = CENTER

    # Row 4 — Derived config + totals
    ws["A4"].value = "Unit Size ($)";      ws["A4"].font = DIM_FG
    ws["B4"].value = "=B3*D3";             ws["B4"].font = GREEN_FG
    ws["C4"].value = "Max Bet ($)";        ws["C4"].font = DIM_FG
    ws["D4"].value = "=B4*F3";             ws["D4"].font = WHITE
    ws["E4"].value = "Max Daily Exp ($)";  ws["E4"].font = DIM_FG
    ws["F4"].value = "=B3*H3";             ws["F4"].font = WHITE
    ws["J4"].value = "=SUM(H8:H508)";      ws["J4"].font = WHITE  # Total Stake
    ws["K4"].value = "Total Profit/Loss ($)"; ws["K4"].font = DIM_FG
    ws["L4"].value = "=SUMPRODUCT((R8:R508=""W"")*(H8:H508)*(J8:J508-1))-SUMPRODUCT((R8:R508=""L"")*(H8:H508))"
    ws["L4"].font  = GREEN_FG
    ws["M4"].value = "ROI";                ws["M4"].font = DIM_FG
    ws["N4"].value = "=IF(J4=0,0,L4/J4)"; ws["N4"].font = WHITE
    ws["N4"].number_format = "0.0%"
    ws["I4"].value = "Total Stake ($)";    ws["I4"].font = DIM_FG

    for col in ["A","B","C","D","E","F","G","H","I","J","K","L","M","N"]:
        ws[f"{col}4"].fill = CONFIG_BG
        ws[f"{col}4"].alignment = CENTER

    # Row 5 — CLV averages
    ws["I5"].value = "Avg CLV %";  ws["I5"].font = DIM_FG; ws["I5"].fill = CONFIG_BG
    ws["J5"].value = '=IFERROR(AVERAGEIF(U8:U508,"<>""",U8:U508),0)'
    ws["J5"].font = WHITE; ws["J5"].fill = CONFIG_BG; ws["J5"].number_format = "0.0%"
    ws["K5"].value = "Avg Edge %"; ws["K5"].font = DIM_FG; ws["K5"].fill = CONFIG_BG
    ws["L5"].value = '=IFERROR(AVERAGEIF(M8:M508,"<>""",M8:M508),0)'
    ws["L5"].font = WHITE; ws["L5"].fill = CONFIG_BG; ws["L5"].number_format = "0.0%"
    ws["M5"].value = "Hit Rate";   ws["M5"].font = DIM_FG; ws["M5"].fill = CONFIG_BG
    ws["N5"].value = '=IFERROR(COUNTIF(R8:R508,"W")/(COUNTIF(R8:R508,"W")+COUNTIF(R8:R508,"L")),0)'
    ws["N5"].font = WHITE; ws["N5"].fill = CONFIG_BG; ws["N5"].number_format = "0.0%"

    ws.row_dimensions[3].height = 18
    ws.row_dimensions[4].height = 18
    ws.row_dimensions[5].height = 18

    # Row 6 — blank spacer
    ws.row_dimensions[6].height = 6

    # Row 7 — column headers
    for col_idx, (letter, label, width, filled_by) in enumerate(COLUMNS, 1):
        cell = ws.cell(row=7, column=col_idx)
        cell.value = label
        cell.fill = HEADER_BG
        cell.border = THIN
        cell.alignment = CENTER
        if filled_by == "manual":
            cell.font = Font(color="FFCC00", bold=True)
        elif filled_by == "formula":
            cell.font = Font(color="4488AA", bold=True)
        else:
            cell.font = BOLD_WHITE
        ws.column_dimensions[letter].width = width

    ws.row_dimensions[7].height = 22

    # Data rows — from database bets
    for r_offset, bet in enumerate(bets):
        row = 8 + r_offset
        sport_key = (bet.get("sport") or "").lower()
        sport_label, league_label = SPORT_MAP.get(sport_key, (sport_key.upper(), sport_key.upper()))

        win_prob_raw = float(bet.get("model_win_prob") or 0.5)
        # model_win_prob stored as 0-1 decimal; template expects 0-1 (not %)
        # Column L formula uses it directly: L8-K8 where K8 is break-even as 0-1

        row_data = {
            "A": bet.get("placed_at", str(date.today()))[:10],
            "B": sport_label,
            "C": league_label,
            "D": bet.get("event", ""),
            "E": _market_label(bet.get("bet_type", "moneyline")),
            "F": bet.get("selection", ""),
            "G": (bet.get("sportsbook") or "").title(),
            "H": float(bet.get("amount_wagered") or 0),
            "I": int(bet.get("american_odds") or -110),
            "L": round(win_prob_raw, 4),
            "R": _result_code(bet.get("status", "pending")),
            "S": bet.get("closing_odds") or "",
            "V": (bet.get("notes") or bet.get("actual_result") or "")[:80],
        }
        formulas = _formulas(row)

        for col_idx, (letter, _, _, filled_by) in enumerate(COLUMNS, 1):
            cell = ws.cell(row=row, column=col_idx)
            cell.border = THIN
            cell.alignment = CENTER

            if letter in row_data:
                cell.value = row_data[letter]
            elif letter in formulas:
                cell.value = formulas[letter]

            # Styling by column type
            status = bet.get("status", "pending")
            if letter == "R":
                cell.fill = BLANK_BG if status == "pending" else _result_fill(status)
                cell.font = _result_font(status)
            elif letter == "S":
                cell.fill = BLANK_BG
                cell.font = YELLOW_FG
            elif filled_by == "formula":
                cell.fill = FORMULA_BG
                cell.font = DIM_FG
            else:
                cell.fill = BOT_BG
                cell.font = WHITE

            # Number formats
            if letter == "H":
                cell.number_format = '"$"#,##0.00'
            elif letter in ("J", "T"):
                cell.number_format = "0.0000"
            elif letter in ("K", "L", "M", "N", "O", "P", "U"):
                cell.number_format = "0.0%"
            elif letter == "Q":
                cell.number_format = '"$"#,##0.00'

        ws.row_dimensions[row].height = 18

    # Fill remaining empty rows 8–508 with formulas only (no data)
    last_data_row = 8 + len(bets)
    for row in range(last_data_row, 509):
        formulas = _formulas(row)
        for col_idx, (letter, _, _, filled_by) in enumerate(COLUMNS, 1):
            cell = ws.cell(row=row, column=col_idx)
            if filled_by == "formula" and letter in formulas:
                cell.value = formulas[letter]
                cell.fill = FORMULA_BG
                cell.font = DIM_FG
                cell.border = THIN
                cell.alignment = CENTER
            elif letter in ("R", "S"):
                cell.fill = BLANK_BG
                cell.border = THIN
            else:
                cell.fill = DARK_BG
                cell.border = THIN
            # Number formats on empty rows too
            if letter == "H":
                cell.number_format = '"$"#,##0.00'
            elif letter in ("K", "L", "M", "N", "O", "P", "U"):
                cell.number_format = "0.0%"
            elif letter == "Q":
                cell.number_format = '"$"#,##0.00'


def _market_label(bet_type: str) -> str:
    return {
        "moneyline": "ML",
        "spread":    "Spread",
        "total":     "Total",
        "prop":      "Prop",
        "f5":        "F5",
        "btts":      "BTTS",
        "method_of_victory": "MoV",
    }.get((bet_type or "").lower(), (bet_type or "").upper())


def _result_code(status: str) -> str:
    return {"won": "W", "lost": "L", "push": "Push", "void": "Void", "pending": "Pend"}.get(status, "Pend")


def _result_fill(status: str) -> PatternFill:
    if status == "won":
        return PatternFill("solid", fgColor="1A4A2E")
    if status == "lost":
        return PatternFill("solid", fgColor="4A1A1A")
    return PatternFill("solid", fgColor="2A2A1A")


def _result_font(status: str) -> Font:
    if status == "won":
        return Font(color="00C896", bold=True)
    if status == "lost":
        return Font(color="FF4B4B", bold=True)
    return Font(color="FFAA00")


# ── Main export ───────────────────────────────────────────────────────────────

def export_clv_tracker(output_path: str = None) -> str:
    """
    Export all bets to CLV tracker Excel matching OnePage_EV_Kelly_CLV format.
    One sheet per sport + one combined 'All Sports' sheet.
    Returns the file path.
    """
    init_db()
    all_bets = get_all_bets(limit=10000)
    # Sort newest first
    all_bets = sorted(all_bets, key=lambda b: b.get("placed_at", ""), reverse=True)

    wb = Workbook()
    wb.remove(wb.active)

    # All Sports sheet
    ws_all = wb.create_sheet("All Sports")
    ws_all.sheet_properties.tabColor = "00C896"
    _build_sheet(ws_all, all_bets)

    # Per-sport sheets
    sport_colors = {
        "nba":    "E35205",
        "mlb":    "002D72",
        "nfl":    "013369",
        "ufc":    "D20A0A",
        "tennis": "4CAF50",
        "soccer": "1E88E5",
    }
    seen_sports = {(b.get("sport") or "").lower() for b in all_bets if b.get("sport")}
    for sport in sorted(seen_sports):
        sport_label, _ = SPORT_MAP.get(sport, (sport.upper(), sport.upper()))
        ws = wb.create_sheet(sport_label)
        ws.sheet_properties.tabColor = sport_colors.get(sport, "888888")
        _build_sheet(ws, all_bets, sport_filter=sport)

    OUTPUT_DIR.mkdir(exist_ok=True)
    if output_path is None:
        output_path = str(OUTPUT_DIR / f"clv_tracker_{date.today()}.xlsx")

    wb.save(output_path)
    return output_path


if __name__ == "__main__":
    path = export_clv_tracker()
    print(f"✓ CLV tracker saved to: {path}")
