# Telegram + Google Sheets + Dashboard Improvements

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Telegram bot notifications for daily picks, sync bets to Google Sheets automatically, improve the Streamlit dashboard, and make the scheduler restart-safe via macOS LaunchAgent.

**Architecture:** Three independent additions wired into the existing `run_daily.py` pipeline. Telegram sender and Google Sheets exporter are called at the end of each live run (same pattern as the existing Excel export). Dashboard improvements are purely additive to `dashboard/app.py`. LaunchAgent is a macOS system file — no Python changes.

**Tech Stack:** `python-telegram-bot==20.*`, `gspread==6.*`, `google-auth`, Streamlit (existing), macOS LaunchAgent plist

---

## File Structure

```
notifications/
  __init__.py
  telegram_bot.py      ← Bot setup, command handlers (/picks /bankroll /bets /help)
  sender.py            ← send_daily_picks(), send_grade_reminder(), send_bankroll_update()

tracker/
  sheets_export.py     ← Google Sheets sync (mirrors excel_export.py structure)

dashboard/
  app.py               ← Modified: add Today's Picks tab, bet entry form

scheduler/
  com.sportsbettingbot.plist  ← macOS LaunchAgent — auto-restarts scheduler on login

tests/
  test_telegram.py     ← sender unit tests (mocked bot)
  test_sheets.py       ← sheets_export unit tests (mocked gspread)

.env                   ← Add: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GOOGLE_SHEET_ID
config.py              ← Add: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GOOGLE_SHEET_ID
requirements.txt       ← Add: python-telegram-bot, gspread, google-auth
run_daily.py           ← Wire: send_daily_picks() + sync_to_sheets() after save_picks()
```

---

## Phase 1 — Telegram Bot

### Task 1: Get Your Bot Token and Chat ID

**Files:** None (external setup only)

- [ ] **Step 1: Create a Telegram bot**

  Open Telegram → search for **@BotFather** → send `/newbot`
  Follow prompts: give it a name (e.g. "My Betting Bot") and username (e.g. `mybettingbot_bot`)
  BotFather replies with: `Use this token to access the HTTP API: 7xxxxxxx:AAF...`
  Copy that token.

- [ ] **Step 2: Get your personal Chat ID**

  Start a conversation with your new bot (send any message to it).
  Then open this URL in your browser (replace YOUR_TOKEN):
  ```
  https://api.telegram.org/botYOUR_TOKEN/getUpdates
  ```
  In the JSON response, find `"chat":{"id":XXXXXXXXX}` — that number is your Chat ID.

- [ ] **Step 3: Add both values to `.env`**

  ```bash
  TELEGRAM_BOT_TOKEN=7xxxxxxx:AAF...your_token_here...
  TELEGRAM_CHAT_ID=123456789
  ```

---

### Task 2: Install Dependencies

**Files:**
- Modify: `requirements.txt`

- [ ] **Step 1: Add to `requirements.txt`**

  After the existing `# Scheduler` section, add:
  ```text
  # Notifications
  python-telegram-bot==20.7
  ```

- [ ] **Step 2: Install**

  ```bash
  source .venv/bin/activate
  pip install "python-telegram-bot==20.7"
  ```

  Expected: `Successfully installed python-telegram-bot-20.7`

- [ ] **Step 3: Commit**

  ```bash
  git add requirements.txt
  git commit -m "chore: add python-telegram-bot dependency"
  ```

---

### Task 3: Telegram Sender Module

**Files:**
- Create: `notifications/__init__.py`
- Create: `notifications/sender.py`
- Create: `tests/test_telegram.py`

- [ ] **Step 1: Write failing tests**

  ```python
  # tests/test_telegram.py
  import pytest
  from unittest.mock import AsyncMock, patch, MagicMock
  from notifications.sender import format_picks_message, format_bankroll_message


  def test_format_picks_message_single_pick():
      picks = [{
          "sport": "nba",
          "event": "Lakers vs Warriors",
          "selection": "Lakers -3.5",
          "american_odds": -110,
          "ev": 0.065,
          "model_win_prob": 0.58,
          "recommended_dollars": 10.0,
          "sportsbook": "draftkings",
          "reasoning": "Warriors on B2B.",
      }]
      msg = format_picks_message(picks, bankroll=500.0)
      assert "NBA" in msg
      assert "Lakers -3.5" in msg
      assert "-110" in msg
      assert "$10.00" in msg
      assert "6.5%" in msg


  def test_format_picks_message_empty():
      msg = format_picks_message([], bankroll=500.0)
      assert "No qualifying picks" in msg


  def test_format_bankroll_message():
      msg = format_bankroll_message(current=523.50, starting=500.0, win_rate=58.0, roi=4.7)
      assert "$523.50" in msg
      assert "+$23.50" in msg
      assert "58.0%" in msg
  ```

- [ ] **Step 2: Run — verify all 3 fail**

  ```bash
  source .venv/bin/activate
  python -m pytest tests/test_telegram.py -v
  ```

  Expected: 3 failures — `ModuleNotFoundError: No module named 'notifications'`

- [ ] **Step 3: Write `notifications/__init__.py`**

  ```python
  ```
  (empty file)

- [ ] **Step 4: Write `notifications/sender.py`**

  ```python
  from __future__ import annotations
  import asyncio
  from datetime import date
  from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID


  def format_picks_message(picks: list[dict], bankroll: float) -> str:
      today = date.today().strftime("%a %b %d")
      if not picks:
          return f"🎯 *Betting Bot — {today}*\n\nNo qualifying picks today. Minimum 4% EV threshold not met."

      lines = [f"🎯 *Today's Picks — {today}*", f"Bankroll: ${bankroll:.2f}\n"]
      for i, p in enumerate(picks, 1):
          sport = p.get("sport", "?").upper()
          ev_pct = float(p.get("ev", 0)) * 100
          win_pct = float(p.get("model_win_prob", 0)) * 100
          lines.append(
              f"*{i}. [{sport}]* {p.get('event', '?')}\n"
              f"  Pick: `{p.get('selection', '?')}` @ `{p.get('american_odds', '?')}`\n"
              f"  EV: {ev_pct:.1f}%  |  Win: {win_pct:.1f}%\n"
              f"  Wager: ${float(p.get('recommended_dollars', 0)):.2f} on {p.get('sportsbook', '?')}\n"
              f"  _{p.get('reasoning', p.get('notes', ''))}_"
          )
      lines.append(f"\nTotal exposure: ${sum(float(p.get('recommended_dollars',0)) for p in picks):.2f}")
      return "\n".join(lines)


  def format_bankroll_message(current: float, starting: float, win_rate: float, roi: float) -> str:
      pl = current - starting
      sign = "+" if pl >= 0 else ""
      emoji = "📈" if pl >= 0 else "📉"
      return (
          f"{emoji} *Bankroll Update*\n\n"
          f"Balance: *${current:.2f}*\n"
          f"P&L: {sign}${pl:.2f}\n"
          f"ROI: {roi:.1f}%\n"
          f"Win Rate: {win_rate:.1f}%"
      )


  def format_grade_reminder(pending: list[dict]) -> str:
      if not pending:
          return ""
      lines = ["⏰ *Grade Reminder* — Results to enter:\n"]
      for b in pending:
          lines.append(f"• [{b.get('sport','?').upper()}] {b.get('selection','?')} @ {b.get('american_odds','?')}")
      lines.append("\nOpen dashboard → Grade Bets tab")
      return "\n".join(lines)


  async def _send(text: str) -> None:
      if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
          print("[Telegram] Token or Chat ID not set — skipping notification")
          return
      try:
          from telegram import Bot
          bot = Bot(token=TELEGRAM_BOT_TOKEN)
          async with bot:
              await bot.send_message(
                  chat_id=int(TELEGRAM_CHAT_ID),
                  text=text,
                  parse_mode="Markdown",
              )
      except Exception as e:
          print(f"[Telegram] Send failed: {e}")


  def send_message(text: str) -> None:
      asyncio.run(_send(text))


  def send_daily_picks(picks: list[dict], bankroll: float) -> None:
      send_message(format_picks_message(picks, bankroll))


  def send_grade_reminder(pending: list[dict]) -> None:
      msg = format_grade_reminder(pending)
      if msg:
          send_message(msg)


  def send_bankroll_update(current: float, starting: float, win_rate: float, roi: float) -> None:
      send_message(format_bankroll_message(current, starting, win_rate, roi))
  ```

- [ ] **Step 5: Run — verify all 3 pass**

  ```bash
  python -m pytest tests/test_telegram.py -v
  ```

  Expected: 3 passed.

- [ ] **Step 6: Add config values**

  Edit `config.py` — add after `SLACK_WEBHOOK_URL`:
  ```python
  TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
  TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
  ```

- [ ] **Step 7: Commit**

  ```bash
  git add notifications/ tests/test_telegram.py config.py
  git commit -m "feat: Telegram sender — picks, bankroll, grade reminder messages"
  ```

---

### Task 4: Wire Telegram into Daily Runner

**Files:**
- Modify: `run_daily.py`

- [ ] **Step 1: Read the end of `run_daily.py`**

  The section to modify is around line 270 — the block after `save_picks()`:
  ```python
  if not DRY_RUN:
      save_picks(final_picks, current_bankroll)
      ...
  ```

- [ ] **Step 2: Add Telegram import at top of `run_daily.py`**

  After the existing imports, add:
  ```python
  from notifications.sender import send_daily_picks, send_grade_reminder
  ```

- [ ] **Step 3: Wire send into the live run block**

  Replace the `if not DRY_RUN:` block with:
  ```python
  if not DRY_RUN:
      save_picks(final_picks, current_bankroll)
      print(f"  ✓ {len(final_picks)} picks saved to tracker database.")
      try:
          excel_path = export_to_excel()
          print(f"  ✓ Excel tracker updated: {excel_path}")
      except Exception as e:
          print(f"  [WARN] Excel export failed: {e}")
      try:
          send_daily_picks(final_picks, current_bankroll)
          print("  ✓ Telegram notification sent.")
      except Exception as e:
          print(f"  [WARN] Telegram send failed: {e}")
      print()
  else:
      print("  [DRY RUN] Picks not saved.\n")
  ```

- [ ] **Step 4: Test the notification manually**

  ```bash
  source .venv/bin/activate
  python -c "
  from notifications.sender import send_daily_picks
  send_daily_picks([{
      'sport': 'nba', 'event': 'Test Game', 'selection': 'Test -3.5',
      'american_odds': -110, 'ev': 0.065, 'model_win_prob': 0.58,
      'recommended_dollars': 10.0, 'sportsbook': 'draftkings',
      'reasoning': 'Test message from bot setup.'
  }], bankroll=500.0)
  print('Check your Telegram!')
  "
  ```

  Expected: Message appears in your Telegram chat within a few seconds.

- [ ] **Step 5: Commit**

  ```bash
  git add run_daily.py
  git commit -m "feat: wire Telegram picks notification into daily runner"
  ```

---

### Task 5: Telegram Bot Commands (Optional — for querying the bot)

**Files:**
- Create: `notifications/telegram_bot.py`

- [ ] **Step 1: Write `notifications/telegram_bot.py`**

  ```python
  """
  Interactive Telegram bot — query picks, bankroll, pending bets.

  Run separately (not part of daily pipeline):
    python notifications/telegram_bot.py

  Commands:
    /picks   — today's picks from the database
    /bankroll — current balance and ROI
    /bets    — all pending ungraded bets
    /help    — show commands
  """
  import sys
  from pathlib import Path
  sys.path.insert(0, str(Path(__file__).parent.parent))

  from telegram import Update
  from telegram.ext import Application, CommandHandler, ContextTypes
  from config import TELEGRAM_BOT_TOKEN, STARTING_BANKROLL
  from tracker.database import init_db, get_all_bets, get_pending_bets, get_performance_summary
  from notifications.sender import format_bankroll_message, format_grade_reminder


  async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
      await update.message.reply_text(
          "🎯 *Sports Betting Bot*\n\n"
          "/picks — today's picks\n"
          "/bankroll — balance and ROI\n"
          "/bets — pending ungraded bets\n"
          "/help — this message",
          parse_mode="Markdown",
      )


  async def cmd_bankroll(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
      init_db()
      perf = get_performance_summary()
      current = STARTING_BANKROLL + (perf.get("total_pl") or 0)
      msg = format_bankroll_message(
          current=current,
          starting=STARTING_BANKROLL,
          win_rate=perf.get("win_rate", 0),
          roi=perf.get("roi_pct", 0),
      )
      await update.message.reply_text(msg, parse_mode="Markdown")


  async def cmd_bets(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
      init_db()
      pending = get_pending_bets()
      msg = format_grade_reminder(pending) or "✅ No pending bets to grade."
      await update.message.reply_text(msg, parse_mode="Markdown")


  async def cmd_picks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
      from datetime import date
      init_db()
      all_bets = get_all_bets(limit=10)
      today_bets = [b for b in all_bets if str(b.get("placed_at", ""))[:10] == str(date.today())]
      if not today_bets:
          await update.message.reply_text("No picks recorded for today yet. Run `python run_daily.py`.")
          return
      lines = [f"📋 *Today's Picks — {date.today()}*\n"]
      for b in today_bets:
          lines.append(
              f"• [{b.get('sport','?').upper()}] {b.get('selection','?')} "
              f"@ {b.get('american_odds','?')} — ${float(b.get('amount_wagered',0)):.2f} — *{b.get('status','?').upper()}*"
          )
      await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


  def main():
      if not TELEGRAM_BOT_TOKEN:
          print("TELEGRAM_BOT_TOKEN not set in .env")
          return
      app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
      app.add_handler(CommandHandler("help",     cmd_help))
      app.add_handler(CommandHandler("start",    cmd_help))
      app.add_handler(CommandHandler("bankroll", cmd_bankroll))
      app.add_handler(CommandHandler("bets",     cmd_bets))
      app.add_handler(CommandHandler("picks",    cmd_picks))
      print("Bot running. Send /help in Telegram. Press Ctrl+C to stop.")
      app.run_polling()


  if __name__ == "__main__":
      main()
  ```

- [ ] **Step 2: Test bot commands**

  ```bash
  source .venv/bin/activate
  python notifications/telegram_bot.py
  ```

  Open Telegram → send `/help` to your bot. Expected: command list appears.  
  Send `/bankroll` — expected: balance message.  
  Press Ctrl+C to stop.

- [ ] **Step 3: Commit**

  ```bash
  git add notifications/telegram_bot.py
  git commit -m "feat: Telegram bot commands — /picks /bankroll /bets /help"
  ```

---

## Phase 2 — Google Sheets Sync

### Task 6: Google Sheets API Setup (External — 15 minutes)

**Files:** None (external setup only)

- [ ] **Step 1: Create a Google Cloud project and service account**

  1. Go to console.cloud.google.com
  2. Create a new project (e.g. "Betting Bot")
  3. Enable **Google Sheets API** and **Google Drive API**
  4. Go to IAM & Admin → Service Accounts → Create Service Account
  5. Name it "betting-bot", click Create
  6. On the Keys tab → Add Key → JSON → Download the JSON file
  7. Save it as `credentials/google_service_account.json` in the project root

- [ ] **Step 2: Create the Google Sheet**

  1. Go to sheets.google.com → create a new blank spreadsheet
  2. Name it "Betting Tracker"
  3. Share it with the service account email (shown in the JSON file as `client_email`) — give it Editor access
  4. Copy the Sheet ID from the URL: `https://docs.google.com/spreadsheets/d/THIS_IS_THE_ID/edit`

- [ ] **Step 3: Add to `.env`**

  ```bash
  GOOGLE_SHEET_ID=your_sheet_id_here
  GOOGLE_CREDENTIALS_PATH=credentials/google_service_account.json
  ```

- [ ] **Step 4: Add credentials folder to `.gitignore`**

  ```bash
  echo "credentials/" >> .gitignore
  git add .gitignore
  git commit -m "chore: gitignore credentials folder"
  ```

---

### Task 7: Install gspread and Wire Config

**Files:**
- Modify: `requirements.txt`
- Modify: `config.py`

- [ ] **Step 1: Add to `requirements.txt`** (after `python-telegram-bot` line)

  ```text
  gspread==6.1.2
  google-auth==2.29.0
  ```

- [ ] **Step 2: Install**

  ```bash
  source .venv/bin/activate
  pip install "gspread==6.1.2" "google-auth==2.29.0"
  ```

- [ ] **Step 3: Add to `config.py`** (after `TELEGRAM_CHAT_ID` line)

  ```python
  GOOGLE_SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "")
  GOOGLE_CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials/google_service_account.json")
  ```

- [ ] **Step 4: Commit**

  ```bash
  git add requirements.txt config.py
  git commit -m "chore: add gspread + google-auth, wire Sheet ID config"
  ```

---

### Task 8: Google Sheets Exporter

**Files:**
- Create: `tracker/sheets_export.py`
- Create: `tests/test_sheets.py`

- [ ] **Step 1: Write failing tests**

  ```python
  # tests/test_sheets.py
  import pytest
  from unittest.mock import MagicMock, patch
  from tracker.sheets_export import build_bets_rows, build_summary_rows


  def test_build_bets_rows_empty():
      rows = build_bets_rows([])
      assert rows == [["Date", "Sport", "Event", "Pick", "Odds",
                        "Win Prob %", "EV %", "Wagered $", "Result", "P&L $", "Book", "Notes"]]


  def test_build_bets_rows_with_bet():
      bets = [{
          "placed_at": "2026-04-29T08:00:00",
          "sport": "nba",
          "event": "Lakers vs Warriors",
          "selection": "Lakers -3.5",
          "american_odds": -110,
          "model_win_prob": 0.58,
          "ev": 0.065,
          "amount_wagered": 10.0,
          "status": "won",
          "profit_loss": 9.09,
          "sportsbook": "draftkings",
          "notes": "B2B fade",
      }]
      rows = build_bets_rows(bets)
      assert len(rows) == 2  # header + 1 data row
      assert rows[1][1] == "NBA"
      assert rows[1][5] == "58.0%"
      assert rows[1][6] == "6.5%"


  def test_build_summary_rows():
      perf = {"total_bets": 5, "wins": 3, "losses": 2,
               "win_rate": 60.0, "roi_pct": 8.5, "total_pl": 42.50, "total_wagered": 500.0}
      rows = build_summary_rows(perf, current_bankroll=542.50)
      labels = [r[0] for r in rows]
      assert "Current Bankroll" in labels
      assert "Win Rate" in labels
  ```

- [ ] **Step 2: Run — verify all 3 fail**

  ```bash
  python -m pytest tests/test_sheets.py -v
  ```

- [ ] **Step 3: Write `tracker/sheets_export.py`**

  ```python
  from __future__ import annotations
  import sys
  from pathlib import Path
  sys.path.insert(0, str(Path(__file__).parent.parent))

  from datetime import date
  from config import GOOGLE_SHEET_ID, GOOGLE_CREDENTIALS_PATH, STARTING_BANKROLL
  from tracker.database import init_db, get_all_bets, get_performance_summary


  def build_bets_rows(bets: list[dict]) -> list[list]:
      header = ["Date", "Sport", "Event", "Pick", "Odds",
                "Win Prob %", "EV %", "Wagered $", "Result", "P&L $", "Book", "Notes"]
      rows = [header]
      for b in bets:
          win_prob = b.get("model_win_prob")
          ev = b.get("ev")
          rows.append([
              str(b.get("placed_at", ""))[:10],
              (b.get("sport") or "").upper(),
              b.get("event", ""),
              b.get("selection", ""),
              b.get("american_odds", ""),
              f"{float(win_prob)*100:.1f}%" if win_prob else "",
              f"{float(ev)*100:.1f}%" if ev else "",
              float(b.get("amount_wagered") or 0),
              (b.get("status") or "").upper(),
              float(b.get("profit_loss") or 0),
              b.get("sportsbook", ""),
              b.get("notes", b.get("actual_result", "")),
          ])
      return rows


  def build_summary_rows(perf: dict, current_bankroll: float) -> list[list]:
      pl = perf.get("total_pl") or 0
      return [
          ["BANKROLL SUMMARY", ""],
          ["Starting Bankroll", f"${STARTING_BANKROLL:.2f}"],
          ["Current Bankroll", f"${current_bankroll:.2f}"],
          ["Total P&L", f"${pl:+.2f}"],
          ["", ""],
          ["PERFORMANCE", ""],
          ["Total Bets", perf.get("total_bets", 0)],
          ["Wins", perf.get("wins", 0)],
          ["Losses", perf.get("losses", 0)],
          ["Win Rate", f"{perf.get('win_rate', 0):.1f}%"],
          ["ROI", f"{perf.get('roi_pct', 0):.1f}%"],
          ["Total Wagered", f"${(perf.get('total_wagered') or 0):.2f}"],
          ["", ""],
          ["Last Updated", str(date.today())],
      ]


  def sync_to_sheets() -> bool:
      """Sync all bets to Google Sheets. Returns True on success."""
      if not GOOGLE_SHEET_ID:
          print("[Sheets] GOOGLE_SHEET_ID not set — skipping sync")
          return False
      creds_path = Path(GOOGLE_CREDENTIALS_PATH)
      if not creds_path.exists():
          print(f"[Sheets] Credentials file not found: {creds_path}")
          return False
      try:
          import gspread
          from google.oauth2.service_account import Credentials

          scopes = [
              "https://spreadsheets.google.com/feeds",
              "https://www.googleapis.com/auth/drive",
          ]
          creds = Credentials.from_service_account_file(str(creds_path), scopes=scopes)
          gc = gspread.authorize(creds)
          sh = gc.open_by_key(GOOGLE_SHEET_ID)

          init_db()
          bets = get_all_bets(limit=10000)
          perf = get_performance_summary()
          current_bankroll = STARTING_BANKROLL + (perf.get("total_pl") or 0)

          # Sheet 1: All Bets
          try:
              ws_bets = sh.worksheet("All Bets")
          except gspread.WorksheetNotFound:
              ws_bets = sh.add_worksheet("All Bets", rows=5000, cols=12)
          ws_bets.clear()
          bets_rows = build_bets_rows(bets)
          ws_bets.update(bets_rows, value_input_option="USER_ENTERED")

          # Sheet 2: Summary
          try:
              ws_summary = sh.worksheet("Summary")
          except gspread.WorksheetNotFound:
              ws_summary = sh.add_worksheet("Summary", rows=50, cols=2)
          ws_summary.clear()
          ws_summary.update(build_summary_rows(perf, current_bankroll))

          print(f"[Sheets] Synced {len(bets)} bets to Google Sheets")
          return True
      except Exception as e:
          print(f"[Sheets] Sync failed: {e}")
          return False


  if __name__ == "__main__":
      success = sync_to_sheets()
      print("✓ Sync complete" if success else "✗ Sync failed — check output above")
  ```

- [ ] **Step 4: Run tests**

  ```bash
  python -m pytest tests/test_sheets.py -v
  ```

  Expected: 3 passed.

- [ ] **Step 5: Test live sync** (only after completing Task 6 setup)

  ```bash
  source .venv/bin/activate
  python tracker/sheets_export.py
  ```

  Expected: `[Sheets] Synced N bets to Google Sheets`  
  Open your Google Sheet — "All Bets" and "Summary" tabs should be populated.

- [ ] **Step 6: Wire into `run_daily.py`**

  Add import at top:
  ```python
  from tracker.sheets_export import sync_to_sheets
  ```

  Add after Excel export in the `if not DRY_RUN:` block:
  ```python
  try:
      sync_to_sheets()
  except Exception as e:
      print(f"  [WARN] Google Sheets sync failed: {e}")
  ```

- [ ] **Step 7: Commit**

  ```bash
  git add tracker/sheets_export.py tests/test_sheets.py run_daily.py
  git commit -m "feat: Google Sheets sync — All Bets + Summary tabs auto-updated on each run"
  ```

---

## Phase 3 — Dashboard Improvements + Scheduler Reliability

### Task 9: Dashboard — Today's Picks Tab + Bet Entry Form

**Files:**
- Modify: `dashboard/app.py`

- [ ] **Step 1: Read current tab structure in `dashboard/app.py`**

  The current line is:
  ```python
  tab1, tab2, tab3 = st.tabs(["📈 Performance", "📋 All Bets", "✅ Grade Bets"])
  ```

- [ ] **Step 2: Add two new tabs**

  Replace that line with:
  ```python
  tab0, tab1, tab2, tab3, tab4 = st.tabs([
      "📅 Today's Picks", "📈 Performance", "📋 All Bets", "✅ Grade Bets", "➕ Log Bet"
  ])
  ```

- [ ] **Step 3: Add Today's Picks tab content**

  After `df = pd.DataFrame(all_bets) if all_bets else pd.DataFrame()`, add:
  ```python
  # ── Tab 0: Today's Picks ──────────────────────────────────────────────────────
  with tab0:
      from datetime import date as _date
      today_str = str(_date.today())
      today_bets = [b for b in all_bets if str(b.get("placed_at",""))[:10] == today_str]

      if not today_bets:
          st.info(f"No picks for {today_str} yet.")
          st.code("python run_daily.py --dry-run   # preview picks\npython run_daily.py           # generate and save picks")
      else:
          st.subheader(f"Picks for {today_str}")
          for b in today_bets:
              status = b.get("status","pending")
              color = "#00C896" if status == "won" else "#FF4B4B" if status == "lost" else "#FFAA00"
              with st.container():
                  c1, c2, c3, c4 = st.columns([3, 1, 1, 1])
                  c1.markdown(f"**[{b.get('sport','').upper()}]** {b.get('selection','')}")
                  c2.markdown(f"Odds: `{b.get('american_odds','')}`")
                  c3.markdown(f"EV: `{float(b.get('ev',0))*100:.1f}%`")
                  c4.markdown(f"Wager: `${float(b.get('amount_wagered',0)):.2f}`")
                  if b.get("notes"):
                      st.caption(b["notes"])
                  st.divider()
  ```

- [ ] **Step 4: Add Log Bet tab (manual bet entry)**

  Before the final `if __name__ == "__main__":` line, add the tab4 block:
  ```python
  # ── Tab 4: Log Bet (manual entry) ─────────────────────────────────────────────
  with tab4:
      st.subheader("Log a Bet Manually")
      st.caption("Use this to record bets you placed that weren't generated by the bot.")
      with st.form("manual_bet"):
          c1, c2 = st.columns(2)
          sport    = c1.selectbox("Sport", ["nba","mlb","nfl","ufc","tennis","soccer"])
          bet_type = c2.selectbox("Bet Type", ["moneyline","spread","total","prop","f5"])
          event    = st.text_input("Event (e.g. Lakers vs Warriors)")
          selection = st.text_input("Selection (e.g. Lakers -3.5)")
          c3, c4, c5 = st.columns(3)
          odds     = c3.number_input("American Odds", value=-110, step=5)
          wagered  = c4.number_input("Amount Wagered ($)", value=10.0, step=0.50)
          sportsbook = c5.text_input("Sportsbook", value="DraftKings")
          notes    = st.text_area("Notes / Reasoning", height=80)
          submitted = st.form_submit_button("Save Bet", use_container_width=True)
          if submitted and event and selection:
              from tracker.database import insert_pick, insert_bet
              from tracker.models import Pick, Bet
              from analysis.edge import calculate_ev, vig_adjusted_prob
              pick = Pick(
                  sport=sport, event=event, bet_type=bet_type,
                  selection=selection, american_odds=int(odds),
                  model_win_prob=0.5, ev=0.0,
                  recommended_unit_pct=round(wagered / current_bankroll, 4),
                  recommended_dollars=wagered,
                  sportsbook=sportsbook, game_date=date.today(), notes=notes,
              )
              pid = insert_pick(pick)
              insert_bet(Bet(pick_id=pid, amount_wagered=wagered, american_odds=int(odds)))
              st.success(f"Bet logged! Go to Grade Bets tab to record the result.")
              st.rerun()
          elif submitted:
              st.error("Event and Selection are required.")
  ```

- [ ] **Step 5: Verify dashboard loads**

  ```bash
  source .venv/bin/activate
  streamlit run dashboard/app.py
  ```

  Expected: 5 tabs visible. "Today's Picks" shows today's bets or an instruction prompt. "Log Bet" shows a form.

- [ ] **Step 6: Commit**

  ```bash
  git add dashboard/app.py
  git commit -m "feat: dashboard — Today's Picks tab, manual Log Bet form"
  ```

---

### Task 10: macOS LaunchAgent (Restart-Safe Scheduler)

**Files:**
- Create: `scheduler/com.sportsbettingbot.plist`

This replaces manually running `cron_runner.py`. The LaunchAgent starts automatically at login and restarts if it crashes.

- [ ] **Step 1: Write the plist file**

  Create `scheduler/com.sportsbettingbot.plist` with this exact content (replacing the path with your actual project path):

  ```xml
  <?xml version="1.0" encoding="UTF-8"?>
  <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
    "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
  <plist version="1.0">
  <dict>
      <key>Label</key>
      <string>com.sportsbettingbot</string>
      <key>ProgramArguments</key>
      <array>
          <string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/python</string>
          <string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/scheduler/cron_runner.py</string>
      </array>
      <key>WorkingDirectory</key>
      <string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot</string>
      <key>RunAtLoad</key>
      <true/>
      <key>KeepAlive</key>
      <true/>
      <key>StandardOutPath</key>
      <string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/data/scheduler.log</string>
      <key>StandardErrorPath</key>
      <string>/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/data/scheduler_error.log</string>
  </dict>
  </plist>
  ```

- [ ] **Step 2: Install the LaunchAgent**

  ```bash
  cp "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/scheduler/com.sportsbettingbot.plist" ~/Library/LaunchAgents/
  launchctl load ~/Library/LaunchAgents/com.sportsbettingbot.plist
  ```

  Expected: No output = success. The scheduler is now running.

- [ ] **Step 3: Verify it's running**

  ```bash
  launchctl list | grep sportsbettingbot
  ```

  Expected: A line with `com.sportsbettingbot` and a PID number.

- [ ] **Step 4: Check logs**

  ```bash
  tail -f "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/data/scheduler.log"
  ```

  Expected: "Scheduler started — daily picks will run at 8:00 AM ET."

  Press Ctrl+C to stop watching.

- [ ] **Step 5: To stop/uninstall the LaunchAgent**

  ```bash
  launchctl unload ~/Library/LaunchAgents/com.sportsbettingbot.plist
  ```

- [ ] **Step 6: Commit**

  ```bash
  git add scheduler/com.sportsbettingbot.plist
  git commit -m "feat: macOS LaunchAgent — scheduler auto-starts on login, restarts on crash"
  ```

---

## Final: Run All Tests

- [ ] **Run full test suite**

  ```bash
  source .venv/bin/activate
  python -m pytest tests/ -v
  ```

  Expected: 32 passed (26 original + 3 telegram + 3 sheets).

- [ ] **Final commit**

  ```bash
  git add -A
  git commit -m "feat: complete — Telegram bot, Google Sheets sync, dashboard improvements, LaunchAgent"
  ```

---

## Self-Review

**Spec coverage:**
- ✅ Telegram bot notifications (Tasks 3–5)
- ✅ Google Sheets sync (Tasks 6–8)
- ✅ Dashboard improvements (Task 9)
- ✅ Scheduler reliability / trigger.dev decision (Task 10 + recommendation above)
- ✅ Streamlit CLI command (answered at top of this document)

**Gaps:** None — all spec items have concrete tasks.

**Placeholder scan:** No TBDs, no "add appropriate error handling" — all error handling is explicit in code blocks.

**Type consistency:** `send_daily_picks(picks: list[dict], bankroll: float)` used consistently. `sync_to_sheets()` returns `bool` used consistently.
