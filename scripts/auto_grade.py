"""Local auto-grader (T3.2) — ports the retired trigger.dev
`auto-grade-amilli.ts` task to a plain Python script for launchd.

Pipeline, once per run:
  1. Pull pending bets whose game_date has already arrived
     (tracker.database.get_gradable_bets).
  2. Group by sport; fetch today's ESPN scoreboard finals per sport
     (_fetch_final_scores — a small helper local to this script per the
     Phase-3 plan; it deliberately does NOT live in pipeline/espn.py).
  3. Match each bet's event to a finished game by team name, then grade
     W/L/push deterministically from the final score (moneyline, spread,
     total — see _grade_selection). Unlike the retired TS version, this
     never calls an LLM to decide the result: decision D3 (LLMs leave the
     probability/settlement path) applies to grading too, and a wrong grade
     costs real bankroll accuracy, so anything that can't be graded with
     confidence is left pending with a printed reason instead of guessed.
  4. Persist the result + profit/loss, best-effort attach probability-space
     CLV from odds_snapshots (tracker.database.update_bet_clv_from_snapshots),
     write a fresh bankroll snapshot, and print + optionally Telegram a
     summary.

Every network call is wrapped in try/except and degrades to "leave it
pending" — a broken ESPN fetch or a Telegram outage can never crash a
grading run or corrupt bet state.

Run manually:
    source .venv/bin/activate && python scripts/auto_grade.py
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent.parent))

from analysis.edge import american_to_decimal
from config import STARTING_BANKROLL
from notifications.sender import send_message
from pipeline.espn import SITE_API, SPORT_PATHS
from tracker.database import (
    get_all_bets,
    get_gradable_bets,
    get_performance_summary,
    init_db,
    update_bet_clv_from_snapshots,
    update_bet_result,
    upsert_snapshot,
)
from tracker.models import BankrollSnapshot

# Bet types gradable purely from a final score. Anything else (player props,
# first-5-innings, both-teams-to-score, method-of-victory, ...) needs more
# than the box score, so it is left pending rather than guessed.
_SUPPORTED_BET_TYPES = frozenset({"moneyline", "spread", "total"})

_POINT_RE = re.compile(r"[+-]?\d+(?:\.\d+)?")


# ── Team / selection text matching ────────────────────────────────────────────

def _selection_is_team(text_lower: str, team_name: str) -> bool:
    """True if `text_lower` appears to reference `team_name`.

    Selections/events may abbreviate to the team's nickname only
    ("Lakers -3.5" for the "Los Angeles Lakers") or spell out the full
    name, so this checks both: the last word of `team_name` (its nickname)
    and the full name as a substring. Deliberately does NOT match on
    leading city/state words alone (e.g. "New York"), since those are
    shared across multiple teams and would make grading ambiguous.
    """
    words = team_name.split()
    if not words:
        return False
    nickname = words[-1].lower()
    return nickname in text_lower or team_name.lower() in text_lower


def _teams_match(text_lower: str, home_team: str, away_team: str) -> bool:
    return _selection_is_team(text_lower, home_team) and _selection_is_team(text_lower, away_team)


def _match_game(event: str, finals: list[dict]) -> dict | None:
    """The one final game in `finals` whose home AND away teams both appear
    in `event`. None on zero or ambiguous (>1) matches — grading never
    guesses which game a pick belongs to."""
    event_lower = event.lower()
    matches = [g for g in finals if _teams_match(event_lower, g["home_team"], g["away_team"])]
    return matches[0] if len(matches) == 1 else None


def _extract_point(selection: str) -> float | None:
    """Last numeric token in `selection`, e.g. -3.5 in "76ers -3.5" or 220.5
    in "Over 220.5". Takes the LAST match (not the first) so a digit inside
    a team name — "76ers" — is never mistaken for the line when a real
    spread/total number follows it."""
    matches = _POINT_RE.findall(selection)
    return float(matches[-1]) if matches else None


# ── Deterministic grading (moneyline / spread / total only) ─────────────────

def _grade_moneyline(
    selection: str, home_team: str, away_team: str, home_score: int, away_score: int
) -> str | None:
    sel_lower = selection.lower()
    picked_home = _selection_is_team(sel_lower, home_team)
    picked_away = _selection_is_team(sel_lower, away_team)
    if picked_home == picked_away:
        return None  # neither side matched, or (pathologically) both did
    if home_score == away_score:
        return "push"  # rare (e.g. a soccer draw on a 2-way line)
    home_won = home_score > away_score
    return "won" if picked_home == home_won else "lost"


def _grade_spread(
    selection: str, home_team: str, away_team: str,
    home_score: int, away_score: int, point: float,
) -> str | None:
    sel_lower = selection.lower()
    picked_home = _selection_is_team(sel_lower, home_team)
    picked_away = _selection_is_team(sel_lower, away_team)
    if picked_home == picked_away:
        return None
    margin = (home_score - away_score) if picked_home else (away_score - home_score)
    adjusted = margin + point
    if adjusted > 0:
        return "won"
    if adjusted < 0:
        return "lost"
    return "push"


def _grade_total(selection: str, home_score: int, away_score: int) -> str | None:
    point = _extract_point(selection)
    if point is None:
        return None
    sel_lower = selection.lower()
    if "over" in sel_lower:
        wants_over = True
    elif "under" in sel_lower:
        wants_over = False
    else:
        return None
    total_score = home_score + away_score
    if total_score == point:
        return "push"
    return "won" if (total_score > point) == wants_over else "lost"


def _grade_selection(
    bet_type: str, selection: str, home_team: str, away_team: str,
    home_score: int, away_score: int,
) -> str | None:
    """Deterministically grade one selection against a final score.

    Returns "won" | "lost" | "push", or None when the bet can't be
    confidently graded — an unsupported bet_type (prop/f5/btts/
    method_of_victory need more than the final score) or a selection that
    doesn't clearly reference either team. Callers must treat None as
    "leave pending", never as a loss.
    """
    bt = (bet_type or "").strip().lower()

    if bt == "moneyline":
        return _grade_moneyline(selection, home_team, away_team, home_score, away_score)
    if bt == "spread":
        point = _extract_point(selection)
        if point is None:
            return None
        return _grade_spread(selection, home_team, away_team, home_score, away_score, point)
    if bt == "total":
        return _grade_total(selection, home_score, away_score)
    if bt:
        return None  # explicit, unsupported bet_type — never guess

    # No bet_type on record (defensive fallback for malformed legacy rows —
    # picks.bet_type is a required column, so real rows always hit a branch
    # above). Sniff from the selection text instead.
    sel_lower = selection.lower()
    if "over" in sel_lower or "under" in sel_lower:
        return _grade_total(selection, home_score, away_score)
    point = _extract_point(selection)
    if point is not None:
        return _grade_spread(selection, home_team, away_team, home_score, away_score, point)
    return _grade_moneyline(selection, home_team, away_team, home_score, away_score)


def _profit_loss(result: str, amount_wagered: float, american_odds: int) -> float:
    if result == "won":
        return round(amount_wagered * (american_to_decimal(american_odds) - 1.0), 2)
    if result == "lost":
        return round(-amount_wagered, 2)
    return 0.0  # push — stake returned, no P/L


# ── ESPN finals fetch (local to this script, not pipeline/espn.py) ──────────

def _fetch_final_scores(sport: str, session=None) -> list[dict]:
    """Today's ESPN scoreboard for `sport`, filtered to completed games with
    parsed final scores. Returns [] on any network/parse failure or unknown
    sport — grading simply finds nothing to match and leaves bets pending.

    `session` defaults to the `requests` module (anything with a matching
    `.get` works) so tests can inject a fake — no network in the test suite.
    """
    sport_path_league = SPORT_PATHS.get(sport)
    if not sport_path_league:
        return []
    sport_path, league = sport_path_league
    http = session if session is not None else requests
    try:
        resp = http.get(
            f"{SITE_API}/{sport_path}/{league}/scoreboard",
            params={"limit": 50},
            timeout=10,
        )
        resp.raise_for_status()
        events = resp.json().get("events", [])
    except Exception:
        return []

    finals: list[dict] = []
    for e in events:
        try:
            comp = (e.get("competitions") or [{}])[0]
            if not comp.get("status", {}).get("type", {}).get("completed"):
                continue
            competitors = comp.get("competitors", [])
            home = next((c for c in competitors if c.get("homeAway") == "home"), {})
            away = next((c for c in competitors if c.get("homeAway") == "away"), {})
            finals.append({
                "home_team": home.get("team", {}).get("displayName", ""),
                "away_team": away.get("team", {}).get("displayName", ""),
                "home_score": int(home.get("score")),
                "away_score": int(away.get("score")),
            })
        except (TypeError, ValueError, KeyError):
            continue  # one malformed event never drops the rest of the slate
    return finals


# ── Per-game evaluation grading (feeds the blend-weight fit) ────────────────

def _fetch_finals(game_date: str) -> list[dict]:
    """Completed MLB games for an ET calendar date, via statsapi. NETWORK CALL.

    Date-parameterised, unlike _fetch_final_scores, because the evaluation
    capture is graded from a backlog: a night the job did not run leaves rows
    that must still be gradable days later.
    """
    import statsapi

    iso = str(game_date)[:10]
    mm, dd, yyyy = iso[5:7], iso[8:10], iso[:4]
    games = statsapi.schedule(
        start_date=f"{mm}/{dd}/{yyyy}", end_date=f"{mm}/{dd}/{yyyy}"
    ) or []
    finals = []
    for g in games:
        if not str(g.get("status", "")).startswith(
            ("Final", "Game Over", "Completed Early")
        ):
            continue
        finals.append({
            "home_team": g.get("home_name", ""),
            "away_team": g.get("away_name", ""),
            "home_score": g.get("home_score"),
            "away_score": g.get("away_score"),
        })
    return finals


def grade_model_evaluations() -> int:
    """Attach realized outcomes to captured per-game evaluations.

    Separate from bet grading because the capture covers every game the engine
    priced, most of which were never bet. Returns rows graded. Best-effort:
    a statsapi failure leaves rows ungraded for the next run rather than
    raising — the dataset is cumulative, so a missed night costs nothing, but
    an exception here would take down the whole autograde job.
    """
    from tracker.database import (
        get_ungraded_model_evaluations,
        grade_model_evaluation,
    )

    pending = get_ungraded_model_evaluations()
    if not pending:
        return 0

    # One fetch per DATE, not per game — a 15-game night is one call.
    by_date: dict[str, list[dict]] = {}
    for row in pending:
        by_date.setdefault(row["game_date"], []).append(row)

    graded = 0
    for game_date, rows in sorted(by_date.items()):
        try:
            finals = _fetch_finals(game_date)
        except Exception as e:
            print(f"  [eval-grade] {game_date}: fetch failed ({e})")
            continue
        for row in rows:
            match = _match_game(row["event"], finals)
            if not match:
                continue
            home_score = match.get("home_score")
            away_score = match.get("away_score")
            # A tie has no home_win. Storing 0 would record it as a home loss.
            if home_score is None or away_score is None or home_score == away_score:
                continue
            grade_model_evaluation(
                row["event"], row["game_date"],
                home_win=1 if home_score > away_score else 0,
            )
            graded += 1
    if graded:
        print(f"  [eval-grade] graded {graded} evaluation(s)")
    return graded


# ── Bankroll snapshot + summary formatting ───────────────────────────────────

def _recent_clv_values(n: int) -> list[float]:
    bets = get_all_bets(limit=max(n * 4, 200))  # over-fetch: not every bet has CLV yet
    return [b["clv_points"] for b in bets if b.get("clv_points") is not None][:n]


def _write_bankroll_snapshot() -> BankrollSnapshot:
    """Recompute bankroll state from all graded bets and upsert today's
    snapshot. avg_clv_20 mirrors that column's existing (Phase D) semantics
    — a trailing 20-bet CLV average; the newer plan KPI (avg CLV of the
    last 30) is what notifications.sender.format_weekly_summary reports.
    """
    perf = get_performance_summary()
    total_pl = perf.get("total_pl") or 0.0
    recent_clv = _recent_clv_values(20)
    avg_clv_20 = round(sum(recent_clv) / len(recent_clv), 4) if recent_clv else None

    snapshot = BankrollSnapshot(
        snapshot_date=date.today(),
        balance=round(STARTING_BANKROLL + total_pl, 2),
        total_wagered=perf.get("total_wagered") or 0.0,
        total_profit_loss=total_pl,
        win_count=perf.get("wins") or 0,
        loss_count=perf.get("losses") or 0,
        roi_pct=perf.get("roi_pct") or 0.0,
        avg_clv_20=avg_clv_20,
    )
    upsert_snapshot(snapshot)
    return snapshot


def _push_results_to_sheet(results: list[dict]) -> int:
    """Mirror graded results into the Google Sheet. Returns rows updated.

    Local grading never touched the Sheet — only the Trigger.dev auto-grade
    task did — so retiring the cloud tasks would have left the Sheet showing
    every bet as pending forever.

    Isolated PER ROW on purpose: one selection that fails to match a Sheet row
    must not stop the remaining bets from being written. Never raises; the
    SQLite tracker is the source of truth and the Sheet is a mirror of it.
    """
    if not results:
        return 0

    updated = 0
    for r in results:
        selection = str(r.get("selection") or "")
        if not selection:
            continue
        try:
            from tracker.sheets_export import update_bet_result_in_sheet

            if update_bet_result_in_sheet(
                selection, str(r.get("result") or ""), r.get("closing_odds")
            ):
                updated += 1
        except Exception as e:  # noqa: BLE001 — a mirror must not fail grading
            print(f"[auto_grade] Sheet update failed for {selection}: {e}")
    if updated:
        print(f"[auto_grade] {updated} result(s) written to Google Sheets.")
    return updated


def _format_run_summary(results: list[dict]) -> str:
    if not results:
        return ""
    emoji = {"won": "✅", "lost": "❌", "push": "➖"}
    lines = [f"📊 *amilli — {len(results)} Bet{'s' if len(results) != 1 else ''} Graded*", ""]
    for r in results:
        clv_txt = f" | CLV {r['clv_points']:+.3f}" if r.get("clv_points") is not None else ""
        lines.append(
            f"{emoji.get(r['result'], '•')} [{r['sport'].upper()}] {r['selection']} "
            f"→ *{r['result'].upper()}* ({r['profit_loss']:+.2f}){clv_txt}"
        )
    return "\n".join(lines)


# ── Orchestration ─────────────────────────────────────────────────────────────

def run_auto_grade(send_telegram: bool = True) -> dict:
    """Grade every pending bet whose game has started (game_date <= today),
    write a fresh bankroll snapshot, and print + optionally Telegram a
    summary. Never raises: every network call is try/except'd and any bet
    that can't be confidently matched or graded is left pending with a
    printed reason (never guessed).
    """
    init_db()

    # BEFORE the no-bets early return, deliberately. The evaluation capture
    # exists to accumulate on days we do NOT bet — putting its grading after
    # the return would leave it dark for exactly the stretches it is for.
    # (capture_closing.py's identical early return is why the 2026-08-13 ->
    # 09-07 drought stored no closing lines at all.) Wrapped because
    # instrumentation must never take down the job that grades real money.
    try:
        grade_model_evaluations()
    except Exception as e:
        print(f"[auto_grade] evaluation grading failed: {e}")

    gradable = get_gradable_bets()
    if not gradable:
        print("[auto_grade] No gradable bets — nothing pending with game_date <= today.")
        return {"graded": 0, "skipped": 0, "results": []}

    by_sport: dict[str, list[dict]] = {}
    for bet in gradable:
        by_sport.setdefault(bet["sport"], []).append(bet)

    results: list[dict] = []
    skipped = 0

    for sport, bets in by_sport.items():
        if sport not in SPORT_PATHS:
            print(f"[auto_grade] {sport.upper()}: ESPN grading not supported for this "
                  f"sport — {len(bets)} bet(s) left pending.")
            skipped += len(bets)
            continue

        finals = _fetch_final_scores(sport)
        if not finals:
            print(f"[auto_grade] {sport.upper()}: no completed games found yet — "
                  f"{len(bets)} bet(s) left pending.")
            skipped += len(bets)
            continue

        for bet in bets:
            game = _match_game(bet["event"], finals)
            if game is None:
                print(f"[auto_grade] SKIP bet {bet['id']} ({bet['sport']} — "
                      f"{bet['selection']!r}): no unambiguous final-score match for "
                      f"event {bet['event']!r}.")
                skipped += 1
                continue

            result = _grade_selection(
                bet.get("bet_type", ""), bet["selection"],
                game["home_team"], game["away_team"],
                game["home_score"], game["away_score"],
            )
            if result is None:
                print(f"[auto_grade] SKIP bet {bet['id']} ({bet['selection']!r}): "
                      f"cannot deterministically grade bet_type={bet.get('bet_type')!r}.")
                skipped += 1
                continue

            profit_loss = _profit_loss(result, bet["amount_wagered"], bet["american_odds"])
            actual_result = (
                f"{game['away_team']} {game['away_score']} @ "
                f"{game['home_team']} {game['home_score']}"
            )
            update_bet_result(bet["id"], result, profit_loss, actual_result)

            clv_points = None
            try:
                clv_points = update_bet_clv_from_snapshots(bet["id"], bet["event"], bet["selection"])
            except Exception as e:  # noqa: BLE001 — CLV is best-effort, must not fail grading
                print(f"[auto_grade] CLV lookup failed for bet {bet['id']}: {e}")

            results.append({
                "bet_id": bet["id"], "sport": sport, "selection": bet["selection"],
                "result": result, "profit_loss": profit_loss, "clv_points": clv_points,
            })
            print(f"[auto_grade] {sport.upper()} {bet['selection']} -> {result.upper()} "
                  f"({profit_loss:+.2f})")

    snapshot = _write_bankroll_snapshot()
    print(f"[auto_grade] Bankroll snapshot: ${snapshot.balance:.2f} "
          f"({snapshot.win_count}W-{snapshot.loss_count}L, ROI {snapshot.roi_pct:.1f}%)")

    _push_results_to_sheet(results)

    summary_text = _format_run_summary(results)
    if summary_text:
        print(summary_text)
        if send_telegram:
            try:
                send_message(summary_text)
            except Exception as e:  # noqa: BLE001 — notification failure must not fail grading
                print(f"[auto_grade] Telegram summary failed: {e}")
    else:
        print("[auto_grade] No bets graded this run.")

    return {"graded": len(results), "skipped": skipped, "results": results}


if __name__ == "__main__":
    run_auto_grade()
