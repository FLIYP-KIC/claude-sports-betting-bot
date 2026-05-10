/** Telegram Bot API — direct HTTP, no library needed */

const TOKEN   = () => process.env.AMILLI_BOT_TOKEN ?? "";
const CHAT_ID = () => process.env.AMILLI_CHAT_ID   ?? "";
const BASE    = () => `https://api.telegram.org/bot${TOKEN()}`;

export async function sendMessage(
  text: string,
  chatId: string = CHAT_ID(),
): Promise<void> {
  if (!TOKEN() || !chatId) return;
  try {
    await fetch(`${BASE()}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: chatId, text, parse_mode: "Markdown" }),
    });
  } catch (e) {
    console.error("[Telegram] sendMessage failed:", e);
  }
}

export async function sendTyping(chatId: string = CHAT_ID()): Promise<void> {
  if (!TOKEN() || !chatId) return;
  await fetch(`${BASE()}/sendChatAction`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: chatId, action: "typing" }),
  }).catch(() => {});
}

export async function getUpdates(offset = 0): Promise<any[]> {
  if (!TOKEN()) return [];
  try {
    const res  = await fetch(`${BASE()}/getUpdates?offset=${offset}&limit=20&timeout=0`);
    const data = (await res.json()) as any;
    return data.result ?? [];
  } catch {
    return [];
  }
}

export async function acknowledgeUpdates(updates: any[]): Promise<void> {
  if (!updates.length) return;
  const lastId = updates[updates.length - 1].update_id;
  await getUpdates(lastId + 1);
}
