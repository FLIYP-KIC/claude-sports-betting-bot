"""
Daily picks pipeline entry point.

Usage:
  python run_daily.py           — run picks for today
  python run_daily.py --dry-run — show picks without saving to tracker
"""
from __future__ import annotations
import sys
import json
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from analysis.edge import american_to_decimal
from config import (
    STARTING_BANKROLL,
    MAX_DAILY_EXPOSURE_PCT,
    MIN_UNIT_PCT,
    TELEGRAM_BOT_TOKEN,
    # Re-exported: both moved to config so analysis/budget.py can consult them
    # without importing run_daily. Existing run_daily.SPORT_ACTIVE_MONTHS /
    # run_daily.is_sport_in_season call sites keep working unchanged.
    SPORT_ACTIVE_MONTHS,
    is_sport_enabled,
    is_sport_in_season,
)
from pipeline.odds import OddsClient
from pipeline.run_report import RunReport
from pipeline.espn import get_schedule, get_news_headlines
from pipeline.nba import get_todays_games as nba_games
from pipeline.mlb import get_todays_games as mlb_games, get_pitcher_stats
from pipeline.weather import get_game_weather
from agents.orchestrator import orchestrate_daily_picks
from tracker.excel_export import export_to_excel
from tracker.clv_export import export_clv_tracker
from tracker.models import Pick, Bet

DRY_RUN    = "--dry-run" in sys.argv
CLOUD_MODE = "--cloud"   in sys.argv   # trigger.dev: uses Supabase + Google Sheets

if CLOUD_MODE:
    from tracker.supabase_db import init_db, insert_pick, insert_bet, get_performance_summary
else:
    from tracker.database import init_db, insert_pick, insert_bet, get_performance_summary
odds_client = OddsClient()

ET = ZoneInfo("America/New_York")

def today_et() -> date:
    return datetime.now(ET).date()


def _date_from_value_et(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        # Try compact YYYYMMDD format first (used by nba_api GAME_DATE field)
        if len(value) == 8 and value.isdigit():
            try:
                return datetime.strptime(value, "%Y%m%d").date()
            except ValueError:
                return None
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        # If the parsed datetime has no time component (bare date string like "2026-05-13"),
        # return the date directly without timezone conversion to avoid off-by-one errors.
        if dt.hour == 0 and dt.minute == 0 and dt.second == 0 and dt.tzinfo is None:
            return dt.date()
    else:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ET).date()


def is_game_on_date(game, target_date: date | None = None) -> bool:
    """Return true when a game's known date is on the target ET calendar day."""
    target = target_date or today_et()
    raw_date = None
    if isinstance(game, dict):
        raw_date = game.get("date") or game.get("game_date") or game.get("commence_time")
    else:
        raw_date = (
            getattr(game, "game_date", None)
            or getattr(game, "commence_time", None)
            or getattr(game, "date", None)
        )
    return _date_from_value_et(raw_date) == target


def filter_games_for_date(games: list, target_date: date | None = None) -> list:
    return [g for g in games if is_game_on_date(g, target_date)]


def _record_payload_counts(report: RunReport, sport: str, payload: dict) -> None:
    """Record games_found / odds_matched on the RunReport for a built payload.

    A game counts as odds-matched when its enriched entry carries a non-null
    home_ml (T0.2 heuristic — refined in later phases). Payloads that keep
    odds in a separate top-level list (nfl, soccer fallback) count that list
    instead, with a note explaining the different basis.
    """
    sr = report.sport(sport)
    games = payload.get("games") or []
    sr.games_found = len(games)
    ml_games = [g for g in games if isinstance(g, dict) and "home_ml" in g]
    if ml_games:
        sr.odds_matched = sum(1 for g in ml_games if g.get("home_ml") is not None)
    elif "odds" in payload:
        sr.odds_matched = len(payload.get("odds") or [])
        sr.note("odds counted from separate odds list (no per-game moneyline match)")
    if sr.games_found == 0:
        sr.note("no games today")


def maybe_add_sport_data(
    data_by_sport: dict,
    sport: str,
    builder,
    target_date: date,
    report: RunReport | None = None,
) -> None:
    if not is_sport_enabled(sport):
        # Fully suppressed: no fetch, no report entry, no digest line.
        return
    if not is_sport_in_season(sport, target_date):
        print(f"  [{sport.upper()}] skipped: off-season")
        if report is not None:
            report.sport(sport).note("skipped: off-season")
        return
    try:
        payload = builder()
        if report is not None:
            _record_payload_counts(report, sport, payload)
        if payload.get("games"):
            data_by_sport[sport] = payload
    except Exception as e:
        print(f"  [{sport.upper()}] skipped: {e}")
        if report is not None:
            report.sport(sport).note(f"skipped: {e}")


def _fetch_odds(sport_key: str) -> list:
    """Single named seam for run_daily's odds fetches — a plain passthrough.

    It holds no gate of its own. The credit budget lives in
    OddsClient.get_odds(), where scripts/capture_closing.py and
    monitor/line_monitor.py are covered by it too; a guard here would only
    bind the callers that happened to route through this module.
    """
    return odds_client.get_odds(sport_key)


# ── Data payload builders ────────────────────────────────────────────────────

def build_nba_payload() -> dict:
    print("  [NBA] Fetching games and odds...")
    games = filter_games_for_date(nba_games())
    odds = filter_games_for_date(_fetch_odds("basketball_nba"))
    odds_by_event = {f"{g.home_team} vs {g.away_team}": g for g in odds}
    enriched = []
    for g in games:
        key = f"{g.home_team} vs {g.away_team}"
        o = odds_by_event.get(key)
        enriched.append({
            "event": key,
            "home_b2b": g.is_home_b2b,
            "away_b2b": g.is_away_b2b,
            "home_ml": o.best_home_odds if o else None,
            "away_ml": o.best_away_odds if o else None,
            "spread": o.best_spread if o else None,
            "total": o.best_total if o else None,
            "sportsbook": o.sportsbook if o else "unknown",
        })
    return {
        "games": enriched,
        "news": get_news_headlines("nba", limit=5),
    }


def _collect_mlb_weather(games: list) -> int:
    """Record weather for every MLB game on the slate. Returns rows written.

    Runs unconditionally on every MLB run. The moneyline engine does not read
    weather — a totals model will, and Open-Meteo serves CURRENT conditions
    only, so a day not captured is a day lost forever. Collecting now means
    the totals model arrives with real history instead of an empty table.

    Entirely best-effort: any failure is logged and skipped. Weather must
    never be able to block a pick.
    """
    from pipeline.weather import get_venue_coordinates, get_weather_by_venue_id
    from tracker.database import insert_game_weather

    written = 0
    for g in games:
        venue_id = getattr(g, "venue_id", 0) or 0
        if not venue_id:
            continue
        try:
            w = get_weather_by_venue_id(venue_id)
            if w is None:
                continue
            coords = get_venue_coordinates(venue_id) or {}
            written += 1 if insert_game_weather({
                "game_date": getattr(g, "game_date", ""),
                "event": f"{g.home_team} vs {g.away_team}",
                "venue": g.venue,
                "venue_id": venue_id,
                "temperature_f": w.temperature_f,
                "wind_speed_mph": w.wind_speed_mph,
                "wind_direction_deg": w.wind_direction_deg,
                "azimuth_deg": coords.get("azimuth"),
                "elevation_ft": coords.get("elevation"),
                "precipitation_mm": w.precipitation_mm,
                "description": w.description,
            }) else 0
        except Exception as e:
            print(f"  [weather] skipped {getattr(g, 'venue', '?')}: {e}")
    if written:
        print(f"  [weather] recorded {written} venue observation(s)")
    return written


def _collect_bullpen_stats(run_date: date) -> dict[str, dict]:
    """Capture and store today's as-of-date team bullpen quality.

    The window runs from opening day to YESTERDAY — strictly before today's
    games, which is what keeps the feature free of the outcomes it will be
    used to predict (plan 2026-08-09 §2).

    Stored on every run for provenance (an immutable record of what the model
    saw), resilience (Baseball Reference has broken before; a local row keeps
    the model running), and speed. Returns the stats so a caller can use them
    directly. Best-effort — never blocks a pick.
    """
    from pipeline.bullpen import LAST_DROP_STATS, fetch_bullpen_stats
    from tracker.database import get_latest_bullpen_stats, upsert_bullpen_stats

    season = run_date.year
    window_start = f"{season}-03-01"          # before any opening day
    as_of = (run_date - timedelta(days=1)).isoformat()
    try:
        stats = fetch_bullpen_stats(window_start, as_of)
        if stats:
            written = upsert_bullpen_stats(as_of, season, window_start, stats)
            dropped = LAST_DROP_STATS.get("multi_team_rows", 0)
            print(f"  [bullpen] {written} teams as of {as_of}"
                  + (f" ({dropped} traded-player rows dropped)" if dropped else ""))
            return stats

        # Upstream unavailable (BR rate-limits with a 429 that pybaseball
        # surfaces as an IndexError). Fall back to the last good capture
        # rather than silently dropping the bullpen term — this is the whole
        # reason the daily table exists (plan §5b, "resilience").
        stale_date, stale = get_latest_bullpen_stats()
        if stale:
            print(f"  [bullpen] upstream unavailable — using stored capture "
                  f"from {stale_date} ({len(stale)} teams)")
            return stale
        print("  [bullpen] upstream unavailable and no stored capture — "
              "alpha will run without a bullpen term")
        return {}
    except Exception as e:
        print(f"  [bullpen] skipped: {e}")
        return {}


def _calibration_params(sport: str) -> dict:
    """Read the live map's (method, a, b) for provenance. Never raises.

    Stored beside every captured evaluation so a row stays interpretable
    after the map is re-fitted — without it, `alpha_cal_home` would be a
    number produced by a map nobody can identify after the fact.
    """
    import json

    from analysis.calibration import CALIBRATION_MAP_DIR
    try:
        payload = json.loads((CALIBRATION_MAP_DIR / f"{sport}.json").read_text())
        params = payload.get("params") or {}
        return {
            "method": payload.get("method"),
            "a": params.get("a"),
            "b": params.get("b"),
        }
    except Exception:
        return {"method": None, "a": None, "b": None}


def _capture_evaluation(odds, anchor, alpha_raw, alpha_cal, p_final, w) -> None:
    """Persist one evaluated game, bet or not.

    Best-effort BY CONTRACT: this is instrumentation for fitting
    BLEND_WEIGHTS, and instrumentation must never be able to stop the pipeline
    that produces picks. Every failure is printed and swallowed.
    """
    try:
        from tracker import database
        from tracker.models import ModelEvaluation

        params = _calibration_params("mlb")
        database.insert_model_evaluation(ModelEvaluation(
            sport="mlb",
            event=f"{odds.home_team} vs {odds.away_team}",
            game_date=today_et().isoformat(),
            home_team=odds.home_team,
            away_team=odds.away_team,
            commence_time=str(odds.commence_time),
            anchor_home=float(anchor),
            alpha_raw_home=None if alpha_raw is None else float(alpha_raw),
            alpha_cal_home=None if alpha_cal is None else float(alpha_cal),
            p_final_home=float(p_final),
            blend_weight=float(w),
            calibration_method=params.get("method"),
            calibration_a=params.get("a"),
            calibration_b=params.get("b"),
            became_pick=0,
            captured_at=datetime.now(timezone.utc).isoformat(),
        ))
    except Exception as e:
        print(f"  [WARN] evaluation capture failed for {odds.home_team}: {e}")


def build_mlb_candidates(report: RunReport | None = None) -> list[dict]:
    """MLB candidates via the deterministic engine (Phase 2, T2.4).

    anchor (consensus no-vig) -> alpha (log5 + FIP, may abstain) ->
    calibration -> logit blend -> EV/Kelly gate. No LLM anywhere in this path;
    Haiku no longer sees MLB data (plan decision D3).

    The calibration stage maps the raw alpha through a shipped calibration map
    (analysis/calibration_maps/mlb.json) before it reaches the blend. Alpha is
    the only place the map can be honestly fitted — calibrating the blended
    price would need historical market anchors, which no free source gives us
    (see scripts/fit_calibration.py). With no map shipped the stage is the
    exact identity and pricing is unchanged.
    """
    from analysis.blend import logit_blend
    from analysis.calibration import calibrate_alpha, calibration_status
    from analysis.decision import evaluate_game_detailed
    from analysis.mlb_alpha import (
        fetch_mlb_team_records,
        lookup_team_record,
        mlb_alpha_prob,
    )
    from config import BLEND_WEIGHTS

    print("  [MLB] Deterministic engine: anchor → alpha → blend → gate...")
    games = filter_games_for_date(mlb_games())
    odds = filter_games_for_date(_fetch_odds("baseball_mlb"))
    odds_by_event = {f"{g.home_team} vs {g.away_team}": g for g in odds}
    records = fetch_mlb_team_records()

    _collect_mlb_weather(games)
    # Bullpen stats are COLLECTED but deliberately NOT priced. The return value
    # is discarded and mlb_alpha_prob is called below without bullpen args, so
    # bullpen_delta stays dormant. That is intentional: the H5 fit
    # (2026-08-14) put k_bullpen at or near zero on every fold and the
    # promotion rule refused to move it, so wiring the term in would ship an
    # unjustified coefficient. Collection continues because history cannot be
    # backfilled cheaply and the totals model will need it.
    _collect_bullpen_stats(today_et())

    sr = report.sport("mlb") if report is not None else None
    if sr is not None:
        sr.games_found = len(games)
        # A budget-blocked fetch renders as "N games, 0 odds, 0 picks", which
        # is byte-identical to an API outage or a devig regression. Name the
        # cause in the digest so the operator is not left guessing.
        if odds_client.last_block_reason:
            sr.note(odds_client.last_block_reason)
        # Always narrated, calibrated or not. An unnoticed missing map is not a
        # neutral failure — the raw alpha is over-confident, so it would widen
        # every divergence from the market and produce MORE picks.
        sr.note(f"calibration: {calibration_status('mlb')}")
        if not games:
            sr.note("no games today")
        if not records:
            sr.note("standings fetch failed — alpha will abstain on all games")

    candidates: list[dict] = []
    rejections: list = []
    matched = 0
    for g in games:
        key = f"{g.home_team} vs {g.away_team}"
        o = odds_by_event.get(key)
        if o is None:
            continue
        anchor = o.consensus_home_prob
        if anchor is None:
            continue
        matched += 1
        _SNAPSHOT_CTX[key] = {
            "home_team": o.home_team,
            "anchor_home": anchor,
            "commence_time": o.commence_time,
        }
        alpha_raw = mlb_alpha_prob(
            lookup_team_record(records, g.home_team),
            lookup_team_record(records, g.away_team),
            get_pitcher_stats(g.home_pitcher),
            get_pitcher_stats(g.away_pitcher),
        )
        if alpha_raw is None and sr is not None:
            sr.note(f"alpha abstained: {key} (missing records/starter data)")
        # None passes through untouched — calibration never invents an opinion.
        alpha = calibrate_alpha("mlb", alpha_raw)
        w = BLEND_WEIGHTS.get("mlb", 0.0)
        p_final = logit_blend(anchor, alpha, w)
        # Capture BEFORE the gate. A game that produces no pick carries just as
        # much information about how much the alpha deserves to move a price as
        # one that does — capturing only picks is exactly what made
        # odds_snapshots unusable for fitting w.
        _capture_evaluation(o, anchor, alpha_raw, alpha, p_final, w)
        priced, rejected = evaluate_game_detailed(
            "mlb", o, p_final,
            p_anchor_home=anchor, alpha_home=alpha, alpha_raw_home=alpha_raw,
        )
        candidates.extend(priced)
        rejections.extend(rejected)
    if sr is not None:
        sr.odds_matched = matched
        # Without these the digest renders "0 dropped EV-floor, 0 dropped
        # $0-stake" on a slate where a +4.36% EV bet was killed by the 1%
        # stake floor (2026-08-24). A zero that means "never measured" reads
        # as "nothing was close", which is the opposite of the truth.
        sr.dropped_ev_floor = sum(1 for r in rejections if r.reason == "ev_gate")
        sr.dropped_zero_stake = sum(
            1 for r in rejections if r.reason == "stake_floor"
        )
        if rejections:
            best = max(rejections, key=lambda r: r.ev)
            sr.best_rejected_ev = best.ev
            if best.reason == "stake_floor":
                # Name the survivor explicitly: this is the bet the operator
                # would otherwise never learn existed.
                sr.note(
                    f"stake floor dropped {best.selection} @ "
                    f"{best.american_odds:+d}: EV {best.ev:+.2%} but "
                    f"quarter-Kelly {best.quarter_kelly:.2%} < "
                    f"{MIN_UNIT_PCT:.2%} (needs EV >= "
                    f"{4 * (american_to_decimal(best.american_odds) - 1) * MIN_UNIT_PCT:.2%} "
                    f"at this price)"
                )
    return candidates


def build_nfl_payload() -> dict:
    print("  [NFL] Fetching schedule and odds...")
    schedule = filter_games_for_date(get_schedule("nfl", limit=10))
    odds = filter_games_for_date(_fetch_odds("americanfootball_nfl"))
    weather_data = {}
    for g in schedule:
        venue = g.get("venue", "")
        if venue:
            w = get_game_weather(venue)
            if w:
                weather_data[venue] = {
                    "wind_mph": w.wind_speed_mph,
                    "precip_mm": w.precipitation_mm,
                    "temp_f": w.temperature_f,
                    "description": w.description,
                }
    return {
        "games": schedule,
        "odds": [vars(o) for o in odds],
        "weather": weather_data,
    }


# ── Bankroll helpers ─────────────────────────────────────────────────────────

def get_current_bankroll() -> float:
    perf = get_performance_summary()
    total_pl = perf.get("total_pl") or 0.0
    return round(STARTING_BANKROLL + total_pl, 2)


def save_picks(picks: list[dict], bankroll: float) -> tuple[int, int]:
    """Persist picks + bets. Idempotent per (sport, event, selection, today).

    Both scheduled jobs (picks-morning 07:00 and digest-noon 09:00 local) run
    this live daily — without this guard the second run would re-save every
    pick the first run already took. A pick whose (sport, event, selection)
    already exists for today's game_date is skipped, not duplicated.

    Returns (saved_count, skipped_count).
    """
    from analysis.bankroll import BankrollState
    from tracker.database import todays_pick_keys

    state_for_ref = BankrollState(current=bankroll, starting=STARTING_BANKROLL)
    try:
        existing = todays_pick_keys(date.today())
    except Exception as e:
        print(f"  [WARN] idempotency lookup failed ({e}) — saving without guard")
        existing = set()

    saved = 0
    skipped = 0
    for p in picks:
        key = (
            str(p.get("sport", "")).lower(),
            str(p.get("event", "")),
            str(p.get("selection", "")),
        )
        if key in existing:
            skipped += 1
            print(f"  [SKIP] already saved today: {key[1]} — {key[2]}")
            continue
        try:
            pick = Pick(
                sport=p["sport"],
                event=p["event"],
                bet_type=p.get("bet_type", "moneyline"),
                selection=p["selection"],
                american_odds=int(p["american_odds"]),
                model_win_prob=float(p["model_win_prob"]),
                ev=float(p["ev"]),
                recommended_unit_pct=float(p.get("recommended_unit_pct", 0.02)),
                recommended_dollars=float(p.get("recommended_dollars", 10.0)),
                sportsbook=p.get("sportsbook", "unknown"),
                game_date=date.today(),
                notes=p.get("reasoning", ""),
            )
            pick_id = insert_pick(pick)
            bet = Bet(
                pick_id=pick_id,
                amount_wagered=pick.recommended_dollars,
                american_odds=pick.american_odds,
            )
            insert_bet(bet)
            existing.add(key)  # guard against duplicates within this same run
            saved += 1
        except (KeyError, ValueError) as e:
            print(f"  [WARN] Skipped malformed pick: {e}")
    return saved, skipped


# ── Odds snapshots (Phase 3 wiring — CLV 'pick' leg) ─────────────────────────

# Per-run context captured by build_mlb_candidates so pick-time snapshots can
# record the market consensus + commence time without altering candidate dicts
# (decision.py schema stays orchestrator-exact).
_SNAPSHOT_CTX: dict[str, dict] = {}


def _sync_picks_to_sheets_best_effort(final_picks: list[dict], bankroll: float) -> bool:
    """Mirror today's picks into the Google Sheet. Never raises.

    Production runs LOCALLY via launchd, but this call used to live only in
    the --cloud branch, so the Sheet was fed exclusively by the Trigger.dev
    tasks. Retiring those would have frozen it without any error appearing.

    Sheets is an export, not a dependency: an outage, a quota error, or a
    revoked credential must cost the Sheet an update, never the run its
    picks — the SQLite tracker and the Excel exports remain the source of
    truth.
    """
    if not final_picks:
        return False
    try:
        from tracker.sheets_export import sync_picks_to_sheets

        if sync_picks_to_sheets(final_picks, bankroll):
            print(f"  ✓ {len(final_picks)} pick(s) synced to Google Sheets.")
            return True
        print("  [WARN] Google Sheets sync returned false (no GOOGLE_SHEET_ID?)")
    except Exception as e:
        print(f"  [WARN] Google Sheets sync failed: {e}")
    return False


def _write_pick_snapshots(final_picks: list[dict]) -> int:
    """Persist a phase='pick' odds snapshot for each final pick (local DB).

    Feeds tracker.database.update_bet_clv_from_snapshots at grade time
    (scripts/auto_grade.py); the 'close' leg is scripts/capture_closing.py.
    Best-effort: any failure is printed, never raised. Returns rows written.
    """
    from tracker.database import insert_odds_snapshot
    from tracker.models import OddsSnapshot

    written = 0
    for p in final_picks:
        try:
            ctx = _SNAPSHOT_CTX.get(str(p.get("event", "")))
            if ctx is None:
                # Legacy-path picks (soccer/F1 Haiku sports) carry no coherent
                # GameOdds context — no consensus prob, no commence_time — and
                # OddsSnapshot.commence_time rightly rejects "". CLV's pick
                # leg is only meaningful for engine picks; skip, don't warn-spam
                # (first live run 2026-07-17 hit exactly this on soccer picks).
                continue
            is_home = str(p.get("selection", "")).startswith(ctx["home_team"])
            consensus = ctx["anchor_home"] if is_home else 1.0 - ctx["anchor_home"]
            insert_odds_snapshot(OddsSnapshot(
                sport=str(p.get("sport", "")),
                event=str(p.get("event", "")),
                market=str(p.get("bet_type", "moneyline")),
                selection=str(p.get("selection", "")),
                sportsbook=str(p.get("sportsbook", "unknown")),
                american_odds=int(p.get("american_odds", 0)),
                consensus_prob=consensus,
                commence_time=str(ctx["commence_time"]),
                fetched_at=datetime.now(timezone.utc).isoformat(),
                phase="pick",
            ))
            written += 1
        except Exception as e:
            print(f"  [WARN] pick snapshot failed for {p.get('event')}: {e}")
    return written


# ── Pipeline digest ──────────────────────────────────────────────────────────

def _emit_digest(report: RunReport) -> None:
    """ALWAYS emit the pipeline digest at the end of a run (T0.2).

    Dry-run — or a missing Telegram token — prints to stdout; live/cloud mode
    sends via Telegram with a stdout fallback so the digest is never lost.
    """
    from notifications.sender import format_pipeline_digest, send_message

    digest = format_pipeline_digest(report)
    if DRY_RUN or not TELEGRAM_BOT_TOKEN:
        print(f"\n{digest}\n")
        return
    try:
        delivered = send_message(digest)
    except Exception as e:  # send_message shouldn't raise, but the digest must survive
        print(f"  [WARN] Telegram digest failed: {e}")
        delivered = False
    if not delivered:
        # send_message reports failure via its return value (it never raises) —
        # the stdout fallback keeps the digest visible in the launchd log.
        print(f"\n{digest}\n")


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    print(f"\n{'='*55}")
    print(f"  CLAUDE SPORTS BETTING BOT — {date.today()}")
    print(f"{'='*55}")

    init_db()
    current_bankroll = get_current_bankroll()
    credits = odds_client.get_remaining_credits()
    credits_str = f"{credits} credits remaining" if credits is not None else "unknown"
    print(f"\n  Bankroll : ${current_bankroll:.2f}")
    print(f"  Odds API : {credits_str}")
    print(f"  Mode     : {'DRY RUN' if DRY_RUN else 'LIVE'}\n")

    run_date = today_et()
    report = RunReport(
        run_date=run_date,
        mode="dry-run" if DRY_RUN else ("cloud" if CLOUD_MODE else "live"),
        bankroll=current_bankroll,
        credits_remaining=credits,
    )

    print("[1/3] Fetching sport data...")
    data_by_sport = {}

    maybe_add_sport_data(data_by_sport, "nba", build_nba_payload, run_date, report)
    maybe_add_sport_data(data_by_sport, "nfl", build_nfl_payload, run_date, report)

    # MLB: deterministic engine, no LLM in the probability path (T2.4)
    mlb_candidates: list[dict] = []
    if not is_sport_enabled("mlb"):
        pass  # fully suppressed — no fetch, no report entry
    elif is_sport_in_season("mlb", run_date):
        try:
            mlb_candidates = build_mlb_candidates(report)
        except Exception as e:
            print(f"  [MLB] engine failed: {e}")
            report.sport("mlb").note(f"engine failed: {e}")
    else:
        print("  [MLB] skipped: off-season")
        report.sport("mlb").note("skipped: off-season")

    if mlb_candidates:
        # Haiku may VETO or annotate on concrete news risk — never price (D3)
        from agents.veto import apply_vetoes, run_veto_sweep
        headlines = get_news_headlines("mlb", limit=5)
        vetoes = run_veto_sweep(
            "mlb", [c["event"] for c in mlb_candidates], headlines
        )
        mlb_candidates, vetoed_count, veto_msgs = apply_vetoes(mlb_candidates, vetoes)
        report.sport("mlb").vetoed = vetoed_count
        for msg in veto_msgs:
            report.sport("mlb").note(msg)

    if not data_by_sport and not mlb_candidates:
        # Derived from the funnel this run actually observed, never asserted.
        # "No sport data available today" used to be printed on a slate with
        # 10 games, 6 priced anchors and a +4.36% EV bet the stake floor had
        # just killed (2026-08-24) — it sent the investigation to the
        # fetchers, which were fine.
        print(f"\n[INFO] No picks today — {report.no_picks_reason()}. Exiting.")
        _emit_digest(report)
        return

    print(f"\n[2/3] Collecting candidates ({len(data_by_sport)} sport payload(s))...")
    # Every sport prices deterministically now (anchor -> alpha -> blend ->
    # gate). The LLM sport-agent path was deleted 2026-08-17; no LLM has been
    # in the probability path since rebuild decision D3.
    candidates: dict[str, list[dict]] = {}
    if is_sport_enabled("mlb"):
        candidates["mlb"] = mlb_candidates
    total = sum(len(v) for v in candidates.values())
    print(f"  Total candidates: {total}")
    for sport, picks in candidates.items():
        report.sport(sport).candidates = len(picks)

    print("\n[3/3] Orchestrating final picks...")
    final_picks = orchestrate_daily_picks(candidates, current_bankroll, report=report)
    report.final_picks_total = len(final_picks)

    from agents.explainer import explain_picks
    final_picks = explain_picks(final_picks)  # prose only; never alters numbers

    print(f"\n{'='*55}")
    if not final_picks:
        print("  NO QUALIFYING PICKS TODAY")
        print(f"  {report.no_picks_reason()}")
        print(f"{'='*55}\n")
        _emit_digest(report)
        return

    print(f"  TODAY'S PICKS ({len(final_picks)} bet{'s' if len(final_picks) > 1 else ''})")
    print(f"{'='*55}")
    total_exposure = 0.0
    for i, pick in enumerate(final_picks, 1):
        dollars = float(pick.get("recommended_dollars", 0))
        total_exposure += dollars
        print(f"\n  {i}. [{pick.get('sport','?').upper()}] {pick.get('event','?')}")
        print(f"     Pick   : {pick.get('selection','?')} @ {pick.get('american_odds','?')}")
        print(f"     EV     : {float(pick.get('ev',0)):.1%}  |  Win Prob: {float(pick.get('model_win_prob',0)):.1%}")
        print(f"     Wager  : ${dollars:.2f}  |  Book: {pick.get('sportsbook','?')}")
        print(f"     Reason : {pick.get('reasoning', pick.get('notes',''))}")

    print(f"\n  Total exposure today: ${total_exposure:.2f} / ${current_bankroll * MAX_DAILY_EXPOSURE_PCT:.2f} max")
    print(f"{'='*55}\n")

    if not DRY_RUN:
        if not CLOUD_MODE:
            saved, skipped = save_picks(final_picks, current_bankroll)
            print(f"  ✓ {saved} picks saved to tracker database"
                  + (f" ({skipped} already saved earlier today)." if skipped else "."))
            if skipped:
                report.sport("all").note(
                    f"{skipped} pick(s) skipped as already saved today (idempotency guard)"
                )
            snaps = _write_pick_snapshots(final_picks)
            if snaps:
                print(f"  ✓ {snaps} pick-time odds snapshots stored (CLV leg 1).")
            if saved > 0:
                # Same story as the picks card below: this was cloud-only, so
                # the Sheet was fed by Trigger.dev alone. Local runs now keep
                # it current on their own.
                _sync_picks_to_sheets_best_effort(final_picks, current_bankroll)
                # The picks card was previously cloud-mode-only — local runs
                # sent just the counts digest, never the actual picks.
                try:
                    from notifications.sender import (
                        format_picks_saved_confirmation,
                        send_message,
                    )
                    if send_message(
                        format_picks_saved_confirmation(final_picks, current_bankroll)
                    ):
                        print("  ✓ Telegram picks card sent.")
                except Exception as e:
                    print(f"  [WARN] Telegram picks card failed: {e}")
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
            print("  [CLOUD] Saving picks to Supabase + Google Sheets...")
            save_picks(final_picks, current_bankroll)
            print(f"  ✓ {len(final_picks)} picks saved to Supabase.")
            try:
                from notifications.sender import send_message, format_picks_saved_confirmation
                send_message(format_picks_saved_confirmation(final_picks, current_bankroll))
                print("  ✓ Telegram confirmation sent.")
            except Exception as e:
                print(f"  [WARN] Telegram confirmation failed: {e}")
            try:
                from tracker.sheets_export import sync_picks_to_sheets
                sync_picks_to_sheets(final_picks, current_bankroll)
                print(f"  ✓ {len(final_picks)} picks synced to Google Sheets.\n")
            except Exception as e:
                print(f"  [WARN] Google Sheets sync failed: {e}\n")
    else:
        print("  [DRY RUN] Picks not saved.\n")

    _emit_digest(report)


if __name__ == "__main__":
    main()
