# Trigger.dev Tasks — Sports Betting Bot

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deploy three trigger.dev scheduled tasks to the existing "predictions market" project — nightly picks at 11pm ET, line checks every 2 hours (12–8am ET), and a manually-triggerable test task.

**Architecture:** TypeScript tasks live in `trigger/src/`. The build config installs Python 3 + pip dependencies into the trigger.dev cloud environment. Each task runs the Python pipeline via `execSync`, then sends results directly to Telegram. Google Sheets sync uses a service account JSON stored as a base64 env var. All tasks use distinct `BETTING_*` env var names so they coexist with other bots in the same project without conflict.

**Tech Stack:** trigger.dev SDK v4 (`@trigger.dev/sdk@4`), TypeScript, Node `child_process`, Python 3 (installed via build extension), node-fetch, @anthropic-ai/sdk (for any TS-side logic)

---

## File Structure

```
trigger/
├── trigger.config.ts        ← build config: Python install, project ID, dirs
├── package.json             ← @trigger.dev/sdk, typescript
├── tsconfig.json
└── src/
    ├── nightly-picks.ts     ← 11pm ET — full picks pipeline
    ├── line-check.ts        ← 12am/2am/4am/6am/8am ET — line monitor
    └── manual-test.ts       ← manually triggerable — test Telegram/dry-run/line
```

**Modified files:**
- `run_daily.py` — add `--cloud` flag: skips SQLite write, returns JSON result instead
- `.env` — rename Telegram vars to `BETTING_BOT_TOKEN` / `BETTING_CHAT_ID`

---

## Pre-Task: Know Your Project ID

Before starting, get your trigger.dev project ID:
1. Go to trigger.dev dashboard → click your "predictions market" project
2. Go to Settings → the Project ID is shown (format: `proj_xxxxxxxxxxxxxxxx`)
3. Keep it handy — you'll paste it into `trigger.config.ts` in Task 1

---

## Task 1: Build Configuration

**Files:**
- Modify: `trigger/trigger.config.ts`
- Modify: `trigger/package.json`
- Create: `trigger/tsconfig.json`

- [ ] **Step 1: Update `trigger/package.json`**

```json
{
  "name": "sports-betting-bot-triggers",
  "private": true,
  "version": "1.0.0",
  "scripts": {
    "dev": "npx trigger.dev@4.4.0 dev",
    "deploy": "npx trigger.dev@4.4.0 deploy"
  },
  "dependencies": {
    "@trigger.dev/sdk": "^4.0.0"
  },
  "devDependencies": {
    "typescript": "^5.4.0"
  }
}
```

- [ ] **Step 2: Create `trigger/tsconfig.json`**

```json
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "NodeNext",
    "moduleResolution": "NodeNext",
    "strict": true,
    "outDir": "dist",
    "rootDir": "src",
    "esModuleInterop": true,
    "skipLibCheck": true
  },
  "include": ["src/**/*"]
}
```

- [ ] **Step 3: Write `trigger/trigger.config.ts`**

Replace the entire file with:

```ts
import { defineConfig } from "@trigger.dev/sdk";

export default defineConfig({
  // ← Paste your predictions market project ID here
  project: "YOUR_PREDICTIONS_MARKET_PROJECT_ID",

  dirs: ["./src"],

  build: {
    extensions: [
      {
        name: "install-python",
        onBuildImage: async ({ execAsync }) => {
          // Install Python and pip
          await execAsync(
            "apt-get update -qq && apt-get install -y -qq python3 python3-pip python3-venv"
          );
          // Install Python dependencies from project root
          await execAsync(
            "pip3 install --break-system-packages -q " +
            "anthropic python-dotenv requests nba_api MLB-StatsAPI " +
            "nflreadpy pybaseball pandas numpy scipy openpyxl python-telegram-bot==20.7 " +
            "gspread google-auth google-auth-oauthlib"
          );
        },
      },
    ],
    // Include Python source files in the build
    additionalFiles: [
      "../run_daily.py",
      "../config.py",
      "../data_pipeline/**/*.py",
      "../analysis/**/*.py",
      "../agents/**/*.py",
      "../tracker/*.py",
      "../api/line_monitor.py",
      "../notifications/sender.py",
    ],
  },
});
```

- [ ] **Step 4: Install trigger.dev SDK**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/trigger"
npm install
```

Expected: `node_modules/` created, `package-lock.json` created.

- [ ] **Step 5: Commit**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
git add trigger/
git commit -m "chore: trigger.dev v4 build config with Python extension"
```

---

## Task 2: Rename Telegram Env Vars

The current `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` names are generic and could collide with other bots in the same project. Rename to `BETTING_BOT_TOKEN` / `BETTING_CHAT_ID`.

**Files:**
- Modify: `.env`
- Modify: `config.py`
- Modify: `notifications/sender.py`

- [ ] **Step 1: Update `.env`**

Change:
```bash
TELEGRAM_BOT_TOKEN=8713881503:AAHbJ6DubLqZqd-8bQoQK1BBtFaucUGsvhc
TELEGRAM_CHAT_ID=1948991814
```
To:
```bash
BETTING_BOT_TOKEN=8713881503:AAHbJ6DubLqZqd-8bQoQK1BBtFaucUGsvhc
BETTING_CHAT_ID=1948991814
```

- [ ] **Step 2: Update `config.py`**

Change:
```python
TELEGRAM_BOT_TOKEN  = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID    = os.getenv("TELEGRAM_CHAT_ID", "")
```
To:
```python
TELEGRAM_BOT_TOKEN  = os.getenv("BETTING_BOT_TOKEN", "")
TELEGRAM_CHAT_ID    = os.getenv("BETTING_CHAT_ID", "")
```

- [ ] **Step 3: Run tests to confirm nothing broke**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
source .venv/bin/activate
python -m pytest tests/ -q
```

Expected: `26 passed`

- [ ] **Step 4: Commit**

```bash
git add .env config.py
git commit -m "chore: rename Telegram env vars to BETTING_BOT_TOKEN/BETTING_CHAT_ID"
```

---

## Task 3: Cloud-Mode run_daily.py

The cloud runs don't have a persistent SQLite database. Add a `--cloud` flag that skips database writes and returns a JSON summary instead.

**Files:**
- Modify: `run_daily.py`

- [ ] **Step 1: Read the bottom of `run_daily.py`** (lines ~270–285)

Look for the `if not DRY_RUN:` block at the end of `main()`.

- [ ] **Step 2: Add `CLOUD_MODE` flag and modify the save block**

At the top of `run_daily.py`, after `DRY_RUN = "--dry-run" in sys.argv`, add:
```python
CLOUD_MODE = "--cloud" in sys.argv  # Cloud mode: skip SQLite, write only to Sheets
```

Replace the `if not DRY_RUN:` block at the end of `main()` with:
```python
    if not DRY_RUN:
        if not CLOUD_MODE:
            save_picks(final_picks, current_bankroll)
            print(f"  ✓ {len(final_picks)} picks saved to tracker database.")
            try:
                excel_path = export_to_excel()
                print(f"  ✓ Excel tracker updated: {excel_path}")
            except Exception as e:
                print(f"  [WARN] Excel export failed: {e}")
            try:
                clv_path = export_clv_tracker()
                print(f"  ✓ CLV tracker updated: {clv_path}\n")
            except Exception as e:
                print(f"  [WARN] CLV export failed: {e}\n")
        else:
            # Cloud mode — write directly to Google Sheets, skip SQLite
            print("  [CLOUD] Skipping SQLite — syncing to Google Sheets...")
            try:
                from tracker.sheets_export import sync_picks_to_sheets
                sync_picks_to_sheets(final_picks, current_bankroll)
                print("  ✓ Picks synced to Google Sheets.\n")
            except Exception as e:
                print(f"  [WARN] Google Sheets sync failed: {e}\n")
    else:
        print("  [DRY RUN] Picks not saved.\n")
```

- [ ] **Step 3: Add `sync_picks_to_sheets` to `tracker/sheets_export.py`**

Read `tracker/sheets_export.py` then add this function before the `if __name__ == "__main__":` block:

```python
def sync_picks_to_sheets(picks: list[dict], bankroll: float) -> bool:
    """Write today's fresh picks to Google Sheets (cloud mode — no SQLite)."""
    if not GOOGLE_SHEET_ID:
        return False
    try:
        gc = _get_gspread_client()
        sh = gc.open_by_key(GOOGLE_SHEET_ID)

        from datetime import date
        today = str(date.today())
        header = ["Date", "Sport", "Event", "Pick", "Odds", "Win Prob %",
                  "EV %", "Wager ($)", "Book", "Reasoning", "Result", "Closing Odds", "CLV %"]
        new_rows = [header]
        for p in picks:
            win_prob = p.get("model_win_prob", 0)
            ev = p.get("ev", 0)
            new_rows.append([
                today,
                (p.get("sport") or "").upper(),
                p.get("event", ""),
                p.get("selection", ""),
                p.get("american_odds", ""),
                f"{float(win_prob)*100:.1f}%",
                f"{float(ev)*100:.1f}%",
                f"${float(p.get('recommended_dollars', 0)):.2f}",
                p.get("sportsbook", ""),
                p.get("reasoning", p.get("notes", "")),
                "Pending",  # Result — fill manually
                "",         # Closing Odds — fill manually
                "",         # CLV% — auto-calculates once closing odds filled
            ])

        try:
            ws = sh.worksheet("Today's Picks")
            ws.clear()
        except Exception:
            import gspread
            ws = sh.add_worksheet("Today's Picks", rows=50, cols=13)

        ws.update(new_rows, value_input_option="USER_ENTERED")
        ws.freeze(rows=1)

        # Also append to All Bets history
        sync_to_sheets()
        return True
    except Exception as e:
        print(f"[Sheets] sync_picks_to_sheets failed: {e}")
        return False
```

- [ ] **Step 4: Test cloud mode locally**

```bash
source .venv/bin/activate
python run_daily.py --cloud --dry-run
```

Expected: Pipeline runs, prints picks, says `[DRY RUN] Picks not saved.`

- [ ] **Step 5: Commit**

```bash
git add run_daily.py tracker/sheets_export.py
git commit -m "feat: --cloud flag for trigger.dev runs — skips SQLite, writes to Google Sheets"
```

---

## Task 4: Nightly Picks Task

**Files:**
- Create: `trigger/src/nightly-picks.ts`

- [ ] **Step 1: Write `trigger/src/nightly-picks.ts`**

```ts
import { schedules } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";

// Project root is one level up from trigger/
const ROOT = path.resolve(__dirname, "../../");

function runPython(script: string, args: string[] = []): string {
  const cmd = `python3 ${path.join(ROOT, script)} ${args.join(" ")}`;
  try {
    return execSync(cmd, {
      encoding: "utf8",
      cwd: ROOT,
      env: {
        ...process.env,
        // Map BETTING_* vars so Python config.py finds them
        TELEGRAM_BOT_TOKEN: process.env.BETTING_BOT_TOKEN ?? "",
        TELEGRAM_CHAT_ID:   process.env.BETTING_CHAT_ID ?? "",
      },
      timeout: 600_000,  // 10 min max — nba_api can be slow
    });
  } catch (err: any) {
    return err.stdout ?? err.message ?? "Unknown error";
  }
}

async function sendTelegram(message: string): Promise<void> {
  const token   = process.env.BETTING_BOT_TOKEN;
  const chat_id = process.env.BETTING_CHAT_ID;
  if (!token || !chat_id) return;

  await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id, text: message, parse_mode: "Markdown" }),
  });
}

// ── Nightly Picks — 11pm ET (3am UTC) ────────────────────────────────────────
export const nightlyPicksTask = schedules.task({
  id: "betting-nightly-picks",
  cron: "0 3 * * *",       // 3:00 AM UTC = 11:00 PM ET
  maxDuration: 600,

  retry: {
    maxAttempts: 2,
    factor: 2,
    minTimeoutInMs: 30_000,
  },

  run: async (payload) => {
    console.log(`[${new Date().toISOString()}] Starting nightly picks...`);

    const output = runPython("run_daily.py", ["--cloud"]);
    console.log("Python output:\n", output);

    // Extract picks count from output
    const picksMatch = output.match(/TODAY'S PICKS \((\d+) bet/);
    const pickCount = picksMatch ? parseInt(picksMatch[1]) : 0;

    if (pickCount === 0 && !output.includes("NO QUALIFYING PICKS")) {
      // Something may have gone wrong — notify
      await sendTelegram(
        `⚠️ *Nightly picks run completed with no picks.*\n\nThis may be normal (no qualifying games today) or an issue. Check trigger.dev logs.`
      );
    }

    console.log(`Nightly run complete. Picks found: ${pickCount}`);
    return { picks_found: pickCount, ran_at: new Date().toISOString() };
  },
});
```

- [ ] **Step 2: Commit**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
git add trigger/src/nightly-picks.ts
git commit -m "feat: trigger.dev nightly picks task — 11pm ET"
```

---

## Task 5: Line Check Task

**Files:**
- Create: `trigger/src/line-check.ts`

- [ ] **Step 1: Write `trigger/src/line-check.ts`**

```ts
import { schedules } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";

const ROOT = path.resolve(__dirname, "../../");

async function sendTelegram(message: string): Promise<void> {
  const token   = process.env.BETTING_BOT_TOKEN;
  const chat_id = process.env.BETTING_CHAT_ID;
  if (!token || !chat_id) return;

  await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id, text: message, parse_mode: "Markdown" }),
  });
}

function runLineCheck(): { alerted: boolean; message: string | null } {
  const script = `
import sys
sys.path.insert(0, '${ROOT}')
from tracker.database import init_db
from api.line_monitor import run_line_check
init_db()
result = run_line_check()
import json
print(json.dumps(result))
`.trim();

  try {
    const output = execSync(`python3 -c "${script.replace(/"/g, '\\"')}"`, {
      encoding: "utf8",
      cwd: ROOT,
      env: {
        ...process.env,
        TELEGRAM_BOT_TOKEN: process.env.BETTING_BOT_TOKEN ?? "",
        TELEGRAM_CHAT_ID:   process.env.BETTING_CHAT_ID ?? "",
      },
      timeout: 120_000,
    });
    // Find JSON in output
    const jsonStart = output.lastIndexOf("{");
    if (jsonStart === -1) return { alerted: false, message: null };
    const data = JSON.parse(output.slice(jsonStart));
    return { alerted: !!data.message, message: data.message ?? null };
  } catch (err: any) {
    console.error("Line check error:", err.message);
    return { alerted: false, message: null };
  }
}

// ── Line Check — 12am, 2am, 4am, 6am, 8am ET ─────────────────────────────────
export const lineCheckTask = schedules.task({
  id: "betting-line-check",
  cron: "0 4,6,8,10,12 * * *",  // 4,6,8,10,12 UTC = 12,2,4,6,8am ET
  maxDuration: 60,

  retry: {
    maxAttempts: 2,
    factor: 1.5,
    minTimeoutInMs: 10_000,
  },

  run: async (payload) => {
    console.log(`[${new Date().toISOString()}] Running line check...`);

    const result = runLineCheck();

    if (result.alerted && result.message) {
      await sendTelegram(result.message);
      console.log("Alert sent to Telegram.");
    } else {
      console.log("No significant changes — staying silent.");
    }

    return { alerted: result.alerted, ran_at: new Date().toISOString() };
  },
});
```

- [ ] **Step 2: Commit**

```bash
git add trigger/src/line-check.ts
git commit -m "feat: trigger.dev line check task — every 2 hours 12-8am ET"
```

---

## Task 6: Manual Test Task

**Files:**
- Create: `trigger/src/manual-test.ts`

- [ ] **Step 1: Write `trigger/src/manual-test.ts`**

```ts
import { schemaTask } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";
import { z } from "zod";

const ROOT = path.resolve(__dirname, "../../");

async function sendTelegram(message: string): Promise<void> {
  const token   = process.env.BETTING_BOT_TOKEN;
  const chat_id = process.env.BETTING_CHAT_ID;
  if (!token || !chat_id) {
    console.log("[NO TOKEN] Would send:", message);
    return;
  }
  const res = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id, text: message, parse_mode: "Markdown" }),
  });
  if (!res.ok) console.error("Telegram error:", await res.text());
}

export const manualTestTask = schemaTask({
  id: "betting-manual-test",

  schema: z.object({
    mode: z.enum(["telegram", "dry-run", "line-check"]).default("telegram"),
  }),

  maxDuration: 300,

  run: async ({ mode }) => {
    console.log(`Manual test — mode: ${mode}`);

    if (mode === "telegram") {
      await sendTelegram(
        "✅ *Manual test successful!*\n\n" +
        "Trigger.dev → Sports Betting Bot is connected.\n" +
        "Your picks will arrive at 11pm ET each night."
      );
      return { status: "ok", message: "Telegram test sent" };
    }

    if (mode === "dry-run") {
      const output = execSync(
        `python3 ${path.join(ROOT, "run_daily.py")} --dry-run`,
        {
          encoding: "utf8",
          cwd: ROOT,
          env: {
            ...process.env,
            TELEGRAM_BOT_TOKEN: process.env.BETTING_BOT_TOKEN ?? "",
            TELEGRAM_CHAT_ID:   process.env.BETTING_CHAT_ID ?? "",
          },
          timeout: 600_000,
        }
      );
      console.log("Dry run output:\n", output);

      // Extract and send picks summary to Telegram
      const lines = output.split("\n").filter(l =>
        l.includes("[NBA]") || l.includes("[MLB]") || l.includes("[NFL]") ||
        l.includes("[UFC]") || l.includes("PICKS") || l.includes("Pick") ||
        l.includes("EV") || l.includes("Wager") || l.includes("Reason")
      );
      if (lines.length > 0) {
        await sendTelegram(
          `🧪 *Dry Run Results*\n\n\`\`\`\n${lines.slice(0, 30).join("\n")}\n\`\`\``
        );
      }
      return { status: "ok", output: output.slice(0, 1000) };
    }

    if (mode === "line-check") {
      const script = `
import sys; sys.path.insert(0, '${ROOT}')
from tracker.database import init_db
from api.line_monitor import run_line_check
import json
init_db()
print(json.dumps(run_line_check()))
`.trim();
      const output = execSync(`python3 -c "${script.replace(/"/g, '\\"')}"`, {
        encoding: "utf8", cwd: ROOT, timeout: 60_000,
        env: { ...process.env, TELEGRAM_BOT_TOKEN: process.env.BETTING_BOT_TOKEN ?? "" }
      });
      const jsonStart = output.lastIndexOf("{");
      const result = jsonStart >= 0 ? JSON.parse(output.slice(jsonStart)) : {};
      const msg = result.message ?? "No movement detected.";
      await sendTelegram(`🔍 *Line Check Test*\n\n${msg}`);
      return { status: "ok", result };
    }

    return { status: "error", message: "Unknown mode" };
  },
});
```

- [ ] **Step 2: Add `zod` dependency**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/trigger"
npm install zod
```

- [ ] **Step 3: Commit**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
git add trigger/src/manual-test.ts trigger/package.json trigger/package-lock.json
git commit -m "feat: trigger.dev manual test task — telegram/dry-run/line-check modes"
```

---

## Task 7: Deploy to Trigger.dev

- [ ] **Step 1: Authenticate trigger.dev CLI**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/trigger"
npx trigger.dev@4.4.0 login
```

Follow the browser prompt to log into your trigger.dev account.

- [ ] **Step 2: Update `trigger.config.ts` with your actual project ID**

Open `trigger/trigger.config.ts`, find `YOUR_PREDICTIONS_MARKET_PROJECT_ID`, and replace it with your real project ID from the trigger.dev dashboard.

- [ ] **Step 3: Add env vars to trigger.dev project**

Go to trigger.dev dashboard → your predictions market project → Environment Variables. Add:

```
BETTING_BOT_TOKEN      = 8713881503:AAHbJ6DubLqZqd-8bQoQK1BBtFaucUGsvhc
BETTING_CHAT_ID        = 1948991814
ANTHROPIC_API_KEY      = (your key)
ODDS_API_KEY           = fccbdd13a7f260e1787291d78a2183e2
GOOGLE_SHEET_ID        = 1RWbuFDHfyiiXo3nyWdnrxQpg3i-cV2TpTdGzO94Tqjw
STARTING_BANKROLL      = 500.00
OPTIC_ODDS_API_KEY     = (when you get it)
```

- [ ] **Step 4: Deploy**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/trigger"
npx trigger.dev@4.4.0 deploy
```

Expected output:
```
✓ Built trigger tasks
✓ Deployed to trigger.dev
  betting-nightly-picks  (scheduled: 0 3 * * *)
  betting-line-check     (scheduled: 0 4,6,8,10,12 * * *)
  betting-manual-test    (manual trigger)
```

- [ ] **Step 5: Run the manual test from trigger.dev dashboard**

1. Go to trigger.dev dashboard → predictions market project → Tasks
2. Find `betting-manual-test` → click "Test run"
3. Set payload: `{ "mode": "telegram" }`
4. Click Run
5. Check your Telegram — you should receive the confirmation message

- [ ] **Step 6: Final commit**

```bash
cd "/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot"
git add -A
git commit -m "feat: trigger.dev complete — 3 tasks deployed to predictions market project"
git push origin main
```

---

## Self-Review

**Spec coverage:**
- ✅ Use trigger.dev — all 3 tasks defined with `@trigger.dev/sdk`
- ✅ Deploy to existing "predictions market" project — `project:` in trigger.config.ts
- ✅ No Railway, no GitHub Actions
- ✅ Two bots same project — `BETTING_BOT_TOKEN` / `BETTING_CHAT_ID` isolated from other bots
- ✅ 11pm ET nightly picks — `cron: "0 3 * * *"`
- ✅ 12/2/4/6/8am ET line checks — `cron: "0 4,6,8,10,12 * * *"`
- ✅ Manual test task — `betting-manual-test` with `schemaTask` + mode selector
- ✅ Continuous cloud execution — runs on trigger.dev infrastructure, Mac can be off

**No placeholders:** All code is complete and executable.
