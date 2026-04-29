"""
Excel bet tracker export.

Generates a formatted .xlsx file with three sheets:
  1. All Bets    — full bet history with EV, win prob, P&L, color-coded results
  2. Summary     — overall stats, bankroll growth, ROI
  3. By Sport    — breakdown of wins/losses/ROI per sport

Usage:
  python tracker/excel_export.py
  python -c "from tracker.excel_export import export_to_excel; export_to_excel()"
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from datetime import date

import openpyxl
from openpyxl import Workbook
from openpyxl.styles import (
    PatternFill, Font, Alignment, Border, Side, numbers
)
from openpyxl.styles.numbers import FORMAT_NUMBER_00
from openpyxl.utils import get_column_letter

from tracker.database import init_db, get_all_bets, get_performance_summary
from config import STARTING_BANKROLL

OUTPUT_DIR = Path(__file__).parent.parent / "data"

# ── Color palette ─────────────────────────────────────────────────────────────
GREEN_BG   = PatternFill("solid", fgColor="1A4A2E")
GREEN_FG   = Font(color="00C896", bold=False)
RED_BG     = PatternFill("solid", fgColor="4A1A1A")
RED_FG     = Font(color="FF4B4B", bold=False)
YELLOW_BG  = PatternFill("solid", fgColor="3A3A1A")
YELLOW_FG  = Font(color="FFAA00", bold=False)
HEADER_BG  = PatternFill("solid", fgColor="1E1E2E")
HEADER_FG  = Font(color="FFFFFF", bold=True)
ALT_ROW_BG = PatternFill("solid", fgColor="12121C")
NORMAL_FG  = Font(color="DDDDDD")

THIN_BORDER = Border(
    left=Side(style="thin", color="333355"),
    right=Side(style="thin", color="333355"),
    top=Side(style="thin", color="333355"),
    bottom=Side(style="thin", color="333355"),
)

CENTER = Alignment(horizontal="center", vertical="center")
LEFT   = Alignment(horizontal="left",   vertical="center")


def _header(ws, col: int, row: int, text: str, width: int = 14) -> None:
    cell = ws.cell(row=row, column=col, value=text)
    cell.fill = HEADER_BG
    cell.font = HEADER_FG
    cell.alignment = CENTER
    cell.border = THIN_BORDER
    ws.column_dimensions[get_column_letter(col)].width = width


def _cell(ws, row: int, col: int, value, fmt: str = None,
          status: str = "pending") -> None:
    cell = ws.cell(row=row, column=col, value=value)
    cell.border = THIN_BORDER
    cell.alignment = CENTER
    is_alt = (row % 2 == 0)

    if status == "won":
        cell.fill = GREEN_BG
        cell.font = GREEN_FG
    elif status == "lost":
        cell.fill = RED_BG
        cell.font = RED_FG
    elif status == "pending":
        cell.fill = YELLOW_BG
        cell.font = YELLOW_FG
    else:
        cell.fill = ALT_ROW_BG if is_alt else PatternFill("solid", fgColor="0D0D1A")
        cell.font = NORMAL_FG

    if fmt:
        cell.number_format = fmt


# ── Sheet 1: All Bets ─────────────────────────────────────────────────────────

def _build_bets_sheet(ws, bets: list[dict]) -> None:
    ws.title = "All Bets"
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "A2"

    headers = [
        ("Date",        12),
        ("Sport",        8),
        ("Event",       28),
        ("Pick",        22),
        ("Odds",         8),
        ("Win Prob %",  12),
        ("EV %",        10),
        ("Wagered $",   12),
        ("Result",      10),
        ("P&L $",       10),
        ("Book",        12),
        ("Reasoning",   35),
    ]
    for col, (label, width) in enumerate(headers, 1):
        _header(ws, col, 1, label, width)

    for r, bet in enumerate(bets, 2):
        status   = bet.get("status", "pending")
        win_prob = bet.get("model_win_prob") or bet.get("win_prob")
        ev       = bet.get("ev")

        row_data = [
            (str(bet.get("placed_at", ""))[:10],            None),
            (bet.get("sport", "").upper(),                  None),
            (bet.get("event", ""),                          None),
            (bet.get("selection", ""),                      None),
            (bet.get("american_odds"),                      "+0;-0"),
            (round(float(win_prob) * 100, 1) if win_prob else None,  "0.0%"),
            (round(float(ev) * 100, 1) if ev else None,              "0.0%"),
            (bet.get("amount_wagered"),                     '"$"#,##0.00'),
            (status.upper(),                                None),
            (bet.get("profit_loss"),                        '"$"#,##0.00;[Red]"-$"#,##0.00'),
            (bet.get("sportsbook", ""),                     None),
            (bet.get("notes", bet.get("actual_result", "")), None),
        ]

        for col, (value, fmt) in enumerate(row_data, 1):
            _cell(ws, r, col, value, fmt, status)

    # Make reasoning left-aligned
    for row in ws.iter_rows(min_row=2, min_col=12, max_col=12):
        for cell in row:
            cell.alignment = LEFT

    ws.row_dimensions[1].height = 22


# ── Sheet 2: Summary ──────────────────────────────────────────────────────────

def _build_summary_sheet(ws, perf: dict, bets: list[dict]) -> None:
    ws.title = "Summary"
    ws.sheet_view.showGridLines = False

    current_bankroll = STARTING_BANKROLL + (perf.get("total_pl") or 0)
    growth_pct = ((current_bankroll - STARTING_BANKROLL) / STARTING_BANKROLL) * 100

    rows = [
        ("📊 BANKROLL SUMMARY", None),
        ("",                    None),
        ("Starting Bankroll",   f"${STARTING_BANKROLL:,.2f}"),
        ("Current Bankroll",    f"${current_bankroll:,.2f}"),
        ("Total P&L",           f"${(perf.get('total_pl') or 0):+,.2f}"),
        ("Bankroll Growth",     f"{growth_pct:+.1f}%"),
        ("",                    None),
        ("📈 PERFORMANCE",      None),
        ("",                    None),
        ("Total Bets",          perf.get("total_bets", 0)),
        ("Wins",                perf.get("wins", 0)),
        ("Losses",              perf.get("losses", 0)),
        ("Win Rate",            f"{perf.get('win_rate', 0):.1f}%"),
        ("ROI",                 f"{perf.get('roi_pct', 0):.1f}%"),
        ("Total Wagered",       f"${(perf.get('total_wagered') or 0):,.2f}"),
        ("",                    None),
        ("📅 REPORT DATE",      None),
        ("",                    None),
        ("Generated",           str(date.today())),
    ]

    ws.column_dimensions["A"].width = 22
    ws.column_dimensions["B"].width = 18

    for r, (label, value) in enumerate(rows, 1):
        lc = ws.cell(row=r, column=1, value=label)
        vc = ws.cell(row=r, column=2, value=value)

        if label.startswith("📊") or label.startswith("📈") or label.startswith("📅"):
            lc.font = Font(color="00C896", bold=True, size=12)
        elif label:
            lc.font = Font(color="AAAACC")
            vc.font = Font(color="FFFFFF", bold=True)

        if label == "Total P&L":
            pl = perf.get("total_pl") or 0
            vc.font = Font(color="00C896" if pl >= 0 else "FF4B4B", bold=True)
        if label == "Bankroll Growth":
            vc.font = Font(color="00C896" if growth_pct >= 0 else "FF4B4B", bold=True)

    for row in ws.iter_rows():
        for cell in row:
            cell.fill = PatternFill("solid", fgColor="0D0D1A")


# ── Sheet 3: By Sport ─────────────────────────────────────────────────────────

def _build_sport_sheet(ws, bets: list[dict]) -> None:
    ws.title = "By Sport"
    ws.sheet_view.showGridLines = False

    sport_stats: dict[str, dict] = {}
    for bet in bets:
        sport = (bet.get("sport") or "unknown").upper()
        if sport not in sport_stats:
            sport_stats[sport] = {"bets": 0, "wins": 0, "losses": 0,
                                  "wagered": 0.0, "pl": 0.0, "ev_sum": 0.0, "ev_count": 0}
        s = sport_stats[sport]
        s["bets"] += 1
        status = bet.get("status", "pending")
        if status == "won":
            s["wins"] += 1
        elif status == "lost":
            s["losses"] += 1
        s["wagered"] += float(bet.get("amount_wagered") or 0)
        s["pl"] += float(bet.get("profit_loss") or 0)
        ev = bet.get("ev")
        if ev:
            s["ev_sum"] += float(ev)
            s["ev_count"] += 1

    headers = [
        ("Sport",       10), ("Bets", 8), ("Wins", 8), ("Losses", 8),
        ("Win Rate %",  12), ("Wagered $", 12), ("P&L $", 12),
        ("ROI %",       10), ("Avg EV %", 10),
    ]
    for col, (label, width) in enumerate(headers, 1):
        _header(ws, col, 1, label, width)

    for r, (sport, s) in enumerate(sorted(sport_stats.items()), 2):
        graded = s["wins"] + s["losses"]
        win_rate = (s["wins"] / graded * 100) if graded > 0 else 0
        roi = (s["pl"] / s["wagered"] * 100) if s["wagered"] > 0 else 0
        avg_ev = (s["ev_sum"] / s["ev_count"] * 100) if s["ev_count"] > 0 else 0
        pl_color = "won" if s["pl"] >= 0 else "lost"

        row_vals = [
            (sport,                          None,                   "push"),
            (s["bets"],                      None,                   "push"),
            (s["wins"],                      None,                   "won"),
            (s["losses"],                    None,                   "lost"),
            (f"{win_rate:.1f}%",             None,                   "push"),
            (s["wagered"],                   '"$"#,##0.00',          "push"),
            (s["pl"],                        '"$"+#,##0.00;"-$"#,##0.00', pl_color),
            (f"{roi:+.1f}%",                 None,                   pl_color),
            (f"{avg_ev:.1f}%",               None,                   "push"),
        ]
        for col, (value, fmt, status) in enumerate(row_vals, 1):
            _cell(ws, r, col, value, fmt, status)


# ── Main export ───────────────────────────────────────────────────────────────

def export_to_excel(output_path: str = None) -> str:
    """Export all bets to a formatted Excel file. Returns the file path."""
    init_db()
    bets = get_all_bets(limit=10000)
    perf = get_performance_summary()

    wb = Workbook()
    wb.remove(wb.active)  # remove default blank sheet

    ws_bets    = wb.create_sheet("All Bets")
    ws_summary = wb.create_sheet("Summary")
    ws_sport   = wb.create_sheet("By Sport")

    _build_bets_sheet(ws_bets, bets)
    _build_summary_sheet(ws_summary, perf, bets)
    _build_sport_sheet(ws_sport, bets)

    # Set dark background on all sheets
    dark = PatternFill("solid", fgColor="0D0D1A")
    for ws in [ws_bets, ws_summary, ws_sport]:
        ws.sheet_properties.tabColor = "00C896"

    OUTPUT_DIR.mkdir(exist_ok=True)
    if output_path is None:
        output_path = str(OUTPUT_DIR / f"betting_tracker_{date.today()}.xlsx")

    wb.save(output_path)
    return output_path


if __name__ == "__main__":
    path = export_to_excel()
    print(f"✓ Excel tracker saved to: {path}")
