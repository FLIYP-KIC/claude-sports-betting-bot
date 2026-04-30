/**
 * amilli — Telegram Interactive Bot (polling)
 * Runs every minute. Checks for new messages from @amilli99_bot.
 * Handles: game research, bet placement logging, picks/bankroll queries.
 *
 * Message formats handled:
 *   /picks              → today's picks
 *   /bankroll           → balance + ROI
 *   /bets               → pending bets to grade
 *   /help               → command list
 *   "placed X at Y $Z"  → log bet to Google Sheets
 *   anything else       → Claude game research + strategy Q&A
 */
import { schedules } from "@trigger.dev/sdk";
import { execSync } from "child_process";
import path from "path";

const ROOT = path.resolve(__dirname, "../../");
const TOKEN = process.env.AMILLI_BOT_TOKEN ?? "";
const CHAT_ID = process.env.AMILLI_CHAT_ID ?? "";
const TG_API = `https://api.telegram.org/bot${TOKEN}`;

// ── Telegram helpers ──────────────────────────────────────────────────────────

async function getUpdates(offset: number = 0): Promise<any[]> {
  if (!TOKEN) return [];
  const res = await fetch(`${TG_API}/getUpdates?offset=${offset}&limit=10&timeout=0`);
  if (!res.ok) return [];
  const data: any = await res.json();
  return data.result ?? [];
}

async function sendMessage(text: string, chatId: string = CHAT_ID): Promise<void> {
  if (!TOKEN || !chatId) return;
  await fetch(`${TG_API}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId, text, parse_mode: "Markdown" }),
  });
}

async function sendTyping(chatId: string = CHAT_ID): Promise<void> {
  if (!TOKEN || !chatId) return;
  await fetch(`${TG_API}/sendChatAction`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId, action: "typing" }),
  });
}

// ── Python runner ─────────────────────────────────────────────────────────────

function runPythonScript(script: string): string {
  try {
    return execSync(`python3 -c "${script.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`, {
      encoding: "utf8",
      cwd: ROOT,
      env: {
        ...process.env,
        TELEGRAM_BOT_TOKEN: TOKEN,
        TELEGRAM_CHAT_ID:   CHAT_ID,
      },
      timeout: 60_000,
    });
  } catch (err: any) {
    return (err.stdout ?? "") + (err.stderr ?? err.message ?? "");
  }
}

function extractResult(output: string, marker: string = "|||RESULT|||"): string {
  const idx = output.indexOf(marker);
  return idx >= 0 ? output.slice(idx + marker.length).trim() : output.trim().slice(0, 500);
}

// ── Message handlers ──────────────────────────────────────────────────────────

async function handleCommand(cmd: string): Promise<string> {
  if (cmd === "/picks") {
    const out = runPythonScript(
      `import sys; sys.path.insert(0,'${ROOT}'); from agents.chat_agent import get_todays_picks_summary; print('|||RESULT|||' + get_todays_picks_summary())`
    );
    return extractResult(out);
  }

  if (cmd === "/bankroll") {
    const out = runPythonScript(
      `import sys; sys.path.insert(0,'${ROOT}'); from agents.chat_agent import get_bankroll_summary; print('|||RESULT|||' + get_bankroll_summary())`
    );
    return extractResult(out);
  }

  if (cmd === "/bets") {
    const out = runPythonScript(
      `import sys; sys.path.insert(0,'${ROOT}')
from tracker.database import init_db, get_pending_bets
from notifications.sender import format_grade_reminder
init_db()
pending = get_pending_bets()
msg = format_grade_reminder(pending) or '✅ No pending bets to grade.'
print('|||RESULT|||' + msg)`
    );
    return extractResult(out);
  }

  if (cmd === "/help" || cmd === "/start") {
    return (
      "🎯 *amilli Sports Betting Bot*\n\n" +
      "*Commands:*\n" +
      "/picks — today's picks\n" +
      "/bankroll — balance & ROI\n" +
      "/bets — pending results to grade\n" +
      "/help — this message\n\n" +
      "*Research:* Ask about any game or team\n" +
      "_e.g. 'what about the Lakers tonight?'_\n\n" +
      "*Log a bet:* Tell me what you placed\n" +
      "_e.g. 'placed Lakers -3.5 at -112 for $12'_"
    );
  }

  return `Unknown command: ${cmd}`;
}

async function handleBetPlacement(message: string): Promise<string> {
  const out = runPythonScript(
    `import sys; sys.path.insert(0,'${ROOT}')
from notifications.bet_logger import parse_bet_placement, log_placed_bet
placed = parse_bet_placement(${JSON.stringify(message)})
if placed:
    result = log_placed_bet(placed)
    print('|||RESULT|||' + result)
else:
    print('|||RESULT|||NOT_A_BET')`
  );
  const result = extractResult(out);
  if (result === "NOT_A_BET") return "";
  return result;
}

async function handleGameQuestion(message: string): Promise<string> {
  const out = runPythonScript(
    `import sys; sys.path.insert(0,'${ROOT}')
from agents.chat_agent import answer_question
answer = answer_question(${JSON.stringify(message)})
print('|||RESULT|||' + answer)`
  );
  return extractResult(out);
}

// ── Message router ────────────────────────────────────────────────────────────

async function processMessage(update: any): Promise<void> {
  const msg = update.message ?? update.channel_post;
  if (!msg?.text) return;

  const text: string = msg.text.trim();
  const chatId: string = String(msg.chat?.id ?? CHAT_ID);

  // Only respond to our chat
  if (CHAT_ID && chatId !== CHAT_ID) return;

  console.log(`[amilli] Message: "${text.slice(0, 80)}"`);

  // Commands
  if (text.startsWith("/")) {
    const cmd = text.split(" ")[0].toLowerCase();
    await sendMessage(await handleCommand(cmd), chatId);
    return;
  }

  // Bet placement detection
  const betKeywords = ["placed", "put ", "took ", "locked ", "wagered"];
  const isBetMsg = betKeywords.some(kw => text.toLowerCase().includes(kw));
  if (isBetMsg) {
    await sendTyping(chatId);
    const result = await handleBetPlacement(text);
    if (result) {
      await sendMessage(result, chatId);
      return;
    }
    // Fall through to Q&A if not parsed as a bet
  }

  // Game research / Q&A
  await sendTyping(chatId);
  const answer = await handleGameQuestion(text);
  if (answer) {
    await sendMessage(answer, chatId);
  }
}

// ── Scheduled polling task ────────────────────────────────────────────────────

export const telegramPollAmilli = schedules.task({
  id: "amilli-telegram-poll",
  cron: "* * * * *",   // every minute
  maxDuration: 50,      // must complete within 50s

  run: async () => {
    if (!TOKEN) {
      console.log("[amilli] AMILLI_BOT_TOKEN not set — skipping poll");
      return { processed: 0 };
    }

    // Get all pending updates (Telegram auto-tracks what we've seen)
    const updates = await getUpdates(0);
    if (updates.length === 0) {
      return { processed: 0 };
    }

    console.log(`[amilli] ${updates.length} new message(s)`);

    for (const update of updates) {
      await processMessage(update);
    }

    // Acknowledge updates by confirming the last one
    const lastId = updates[updates.length - 1].update_id;
    await getUpdates(lastId + 1);  // marks all as read

    return { processed: updates.length };
  },
});
