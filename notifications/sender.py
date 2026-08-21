"""
Telegram notification sender for the amilli sports betting bot (@amilli99_bot).

All outbound messages go through here. Each function is fire-and-forget —
failures are logged but never raise so the pipeline never crashes on a
failed notification.

Sends go DIRECTLY to the Telegram Bot HTTP API via `requests` — deliberately
NOT through python-telegram-bot. PTB 20.7 passes `proxies=` to httpx's
AsyncClient, which httpx >= 0.28 (required by the anthropic SDK) removed;
the first unattended launchd run (2026-07-17 09:00) died on exactly that
(`AsyncClient.__init__() got an unexpected keyword argument 'proxies'`) and
no message was delivered. Sending a message needs one POST — no PTB, no
asyncio, no dependency triangle.

PTB was removed from requirements.txt entirely on 2026-08-21. The
"interactive polling features" this once claimed to serve retired with the
Trigger.dev project, nothing imports `telegram` anywhere, and pinning it at
20.7 made requirements.txt uninstallable from scratch — it needs
httpx~=0.25.2 while supabase needs httpx>=0.26,<0.29.
"""
from __future__ import annotations
from datetime import date
from typing import TYPE_CHECKING

import requests

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

if TYPE_CHECKING:
    from pipeline.run_report import RunReport


# ── Formatters (pure functions — no I/O) ─────────────────────────────────────

def format_picks_message(picks: list[dict], bankroll: float) -> str:
    today = date.today().strftime("%a %b %d")
    if not picks:
        return (
            f"🎯 *amilli — {today}*\n\n"
            "No qualifying picks today. Minimum 4% EV threshold not met."
        )
    lines = [f"🎯 *Today's Picks — {today}*", f"Bankroll: ${bankroll:.2f}\n"]
    for i, p in enumerate(picks, 1):
        sport   = (p.get("sport") or "?").upper()
        ev_pct  = float(p.get("ev") or 0) * 100
        win_pct = float(p.get("model_win_prob") or 0) * 100
        dollars = float(p.get("recommended_dollars") or 0)
        reason  = p.get("reasoning") or p.get("notes") or ""
        lines.append(
            f"*{i}. [{sport}]* {p.get('event', '?')}\n"
            f"  Pick: `{p.get('selection', '?')}` @ `{p.get('american_odds', '?')}`\n"
            f"  EV: {ev_pct:.1f}%  |  Win: {win_pct:.1f}%\n"
            f"  Wager: ${dollars:.2f} on {p.get('sportsbook', '?')}\n"
            f"  _{reason}_"
        )
    total = sum(float(p.get("recommended_dollars") or 0) for p in picks)
    lines.append(f"\nTotal exposure: ${total:.2f}")
    return "\n".join(lines)


def format_picks_saved_confirmation(picks: list[dict], bankroll: float) -> str:
    """Compact confirmation sent after picks are saved to Supabase in cloud mode."""
    n = len(picks)
    total = sum(float(p.get("recommended_dollars") or 0) for p in picks)
    today = date.today().strftime("%a %b %d")
    return (
        f"✓ *amilli — {today}*\n"
        f"{n} pick{'s' if n != 1 else ''} saved · "
        f"${total:.2f} exposure · "
        f"bankroll ${bankroll:.2f}"
    )


def format_bankroll_message(
    current: float,
    starting: float,
    win_rate: float,
    roi: float,
) -> str:
    pl    = current - starting
    sign  = "+" if pl >= 0 else ""
    emoji = "📈" if pl >= 0 else "📉"
    return (
        f"{emoji} *amilli Bankroll*\n\n"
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
        sport = (b.get("sport") or "?").upper()
        lines.append(f"• [{sport}] {b.get('selection', '?')} @ {b.get('american_odds', '?')}")
    lines.append("\nOpen dashboard → Grade Bets tab, or reply W/L to @amilli99\\_bot")
    return "\n".join(lines)


def format_pipeline_digest(report: "RunReport") -> str:
    """Prefix a RunReport's to_text() digest with a title for Telegram/stdout.

    Emitted at the end of every `run_daily.py` run — including runs that end
    with zero picks — so the funnel is always visible instead of silent.
    """
    title = f"📊 *Pipeline Digest — {report.run_date}*"
    return f"{title}\n\n{report.to_text()}"


def format_weekly_summary(perf: dict, clv_rows: list[dict]) -> str:
    """Weekly ops digest: graded volume, ROI, and closing-line-value trend.

    `perf` is the dict shape returned by tracker.database.get_performance_summary()
    (total_bets, wins, losses, total_wagered, total_pl, roi_pct, win_rate).
    "Graded" is read from total_bets rather than wins+losses so pushes (which
    count toward total_bets but neither win nor lose) are not silently
    dropped from the count.

    `clv_rows` is a list of bet dicts (e.g. from tracker.database.get_all_bets(),
    which orders most-recent-first) already scoped by the caller to whatever
    window is being summarized. Only rows with a non-null "clv_points"
    contribute, and at most the leading 30 are used for the "avg CLV" line —
    the plan's KPI is avg CLV of the last 30 picks > 0
    (docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §3).
    """
    total_bets = int(perf.get("total_bets") or 0)
    wins = int(perf.get("wins") or 0)
    losses = int(perf.get("losses") or 0)
    roi = float(perf.get("roi_pct") or 0.0)

    clv_values = [
        row["clv_points"] for row in clv_rows
        if isinstance(row, dict) and row.get("clv_points") is not None
    ][:30]

    lines = [
        "📅 *amilli — Weekly Summary*",
        "",
        f"Graded: {total_bets} ({wins}W-{losses}L)",
        f"ROI: {roi:+.1f}%",
    ]
    if clv_values:
        avg_clv = sum(clv_values) / len(clv_values)
        lines.append(f"Avg CLV (last {len(clv_values)}): {avg_clv:+.3f}")
        lines.append(f"Best CLV: {max(clv_values):+.3f}  |  Worst CLV: {min(clv_values):+.3f}")
    else:
        lines.append("Avg CLV: n/a (no closing lines captured yet)")

    return "\n".join(lines)


# ── Send (direct Bot API — see module docstring for why not PTB) ─────────────

_BOT_API_URL = "https://api.telegram.org/bot{token}/sendMessage"
_SEND_TIMEOUT_SECONDS = 15
_TELEGRAM_MAX_CHARS = 4096


def send_message(text: str) -> bool:
    """Send any text message to the configured Telegram chat.

    Returns True when Telegram acknowledged the message (HTTP 200 + ok:true),
    False otherwise. Never raises. Messages longer than Telegram's 4096-char
    limit are truncated with a marker rather than rejected.

    Markdown parse mode is attempted first (our formatters use *bold*); if
    Telegram rejects the entity parsing (HTTP 400 — e.g. an unescaped
    underscore in a team name), the message is retried once as plain text so
    formatting quirks can never cost us a notification.
    """
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[Telegram] Token or Chat ID not configured — skipping notification")
        return False

    if len(text) > _TELEGRAM_MAX_CHARS:
        text = text[: _TELEGRAM_MAX_CHARS - 15] + "\n…[truncated]"

    url = _BOT_API_URL.format(token=TELEGRAM_BOT_TOKEN)
    for parse_mode in ("Markdown", None):
        payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        try:
            resp = requests.post(url, json=payload, timeout=_SEND_TIMEOUT_SECONDS)
            if resp.status_code == 200 and resp.json().get("ok"):
                return True
            if resp.status_code == 400 and parse_mode:
                continue  # entity-parse rejection — retry as plain text
            print(f"[Telegram] Send failed: HTTP {resp.status_code} {resp.text[:200]}")
            return False
        except Exception as e:
            print(f"[Telegram] Send failed: {e}")
            return False
    return False


# ── Convenience senders ───────────────────────────────────────────────────────

def send_daily_picks(picks: list[dict], bankroll: float) -> None:
    send_message(format_picks_message(picks, bankroll))


def send_grade_reminder(pending: list[dict]) -> None:
    msg = format_grade_reminder(pending)
    if msg:
        send_message(msg)


def send_bankroll_update(
    current: float,
    starting: float,
    win_rate: float,
    roi: float,
) -> None:
    send_message(format_bankroll_message(current, starting, win_rate, roi))
