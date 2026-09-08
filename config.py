import os
from datetime import date as _date
from datetime import datetime as _datetime
from zoneinfo import ZoneInfo as _ZoneInfo

from dotenv import load_dotenv

load_dotenv()

ODDS_API_KEY        = os.getenv("ODDS_API_KEY", "")
ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY", "")
STARTING_BANKROLL   = float(os.getenv("STARTING_BANKROLL", "500.00"))
SLACK_WEBHOOK_URL   = os.getenv("SLACK_WEBHOOK_URL", "")
TELEGRAM_BOT_TOKEN  = os.getenv("AMILLI_BOT_TOKEN", "")
TELEGRAM_CHAT_ID    = os.getenv("AMILLI_CHAT_ID", "")
GOOGLE_SHEET_ID     = os.getenv("GOOGLE_SHEET_ID", "")
GOOGLE_CREDENTIALS_PATH     = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials/google_service_account.json")
GOOGLE_SERVICE_ACCOUNT_B64  = os.getenv("GOOGLE_SERVICE_ACCOUNT_B64", "")
SUPABASE_URL                = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY                = os.getenv("SUPABASE_KEY", "")
LANGFUSE_PUBLIC_KEY         = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY         = os.getenv("LANGFUSE_SECRET_KEY", "")
LANGFUSE_HOST               = os.getenv("LANGFUSE_HOST") or os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")

# Bankroll management constants
MAX_UNIT_PCT = 0.03
MIN_UNIT_PCT = 0.01
MAX_DAILY_EXPOSURE_PCT = 0.20          # was 0.10
STOP_LOSS_PCT = 0.20
MIN_EV_THRESHOLD = 0.0                  # was 0.04 — Kelly + 1% floor now controls quality
MAX_PARLAY_LEGS = 3
MAX_PARLAY_EXPOSURE_PCT = 0.05

# Pick volume caps
MAX_PICKS_PER_SPORT = 5                 # was hard-coded 2 in orchestrator prompt
MAX_PICKS_PER_DAY = 12                  # was hard-coded 4 in orchestrator prompt

# Odds range — default band applied to any sport without an override
ODDS_MIN_AMERICAN = -200               # was -150
ODDS_MAX_AMERICAN = 300                # was +200

# Per-sport odds band overrides — (min_american, max_american). Empty today;
# F1's entry went with the F1 path (2026-08-17).
SPORT_ODDS_OVERRIDES: dict[str, tuple[int, int]] = {}


def odds_band_for(sport: str) -> tuple[int, int]:
    """Return the (min, max) american-odds band for a sport, honoring overrides."""
    return SPORT_ODDS_OVERRIDES.get(sport.lower(), (ODDS_MIN_AMERICAN, ODDS_MAX_AMERICAN))

# Which sports the local runner actually fetches, prices, and reports.
# A sport NOT in this set is fully suppressed: never fetched, never scored, and
# never shown in the Telegram digest (not even a "skipped: off-season" line).
# This is the single knob for "which sports are we betting right now". Names are
# lowercase and must match the keys used throughout run_daily.py / RunReport.
#
#   mlb — real Anchor+Alpha+Gate probability engine, in season
#   nba — fetcher only; its alpha was deleted 2026-08-16 as unwired. Season
#         starts in October, so it needs a real model before it is switched on.
#   nfl — the build in progress. Turn on only once it has an alpha, a
#         calibration map, grading, and odds snapshots (see CLAUDE.md
#         "Adding a New Sport").
#
# F1, soccer, tennis, and UFC were RETIRED 2026-08-17, not parked — their
# fetchers, payload builders, and config entries are deleted. F1 is the
# cautionary case: it shipped picks that could never be graded or CLV-measured,
# because auto_grade.py had no grader for it and its path emitted no odds
# snapshot. It produced 26 bets nobody could score. A sport needs BOTH feedback
# legs before it belongs in this set.
ENABLED_SPORTS: set[str] = {"mlb"}


def is_sport_enabled(sport: str) -> bool:
    return sport.lower() in ENABLED_SPORTS


# Calendar months in which each sport plays. A sport absent from this map is
# treated as always in season.
#
# This lives in config rather than run_daily because it is not a run_daily
# concern: analysis/budget.py must know whether a sport can spend a credit
# today, and importing run_daily from the analysis layer would invert the
# dependency direction (and circle back, since run_daily imports analysis).
# run_daily re-exports both names, so its own call sites are unchanged.
SPORT_ACTIVE_MONTHS: dict[str, set[int]] = {
    "nba":    {10, 11, 12, 1, 2, 3, 4, 5, 6},
    "mlb":    {4, 5, 6, 7, 8, 9, 10},
    "nfl":    {9, 10, 11, 12, 1, 2},
}


def is_sport_in_season(sport: str, on_date: "_date | None" = None) -> bool:
    """Return whether a sport should be considered by the local runner.

    Defaults to today's ET calendar date, matching run_daily.today_et(): the
    whole pipeline dates its slate by ET, so a sport's season must roll over
    on the same clock the picks do.
    """
    check_date = on_date or _datetime.now(_ZoneInfo("America/New_York")).date()
    active_months = SPORT_ACTIVE_MONTHS.get(sport.lower())
    if active_months is None:
        return True
    return check_date.month in active_months


# The Odds API sport keys
SPORT_KEYS = {
    "nba":    "basketball_nba",
    "mlb":    "baseball_mlb",
    "nfl":    "americanfootball_nfl",
}

ODDS_REGIONS = "us"

# ── Sharp anchor vs executable price ──────────────────────────────────────────
# The whole architecture rests on the market anchor being the best available
# estimate of true probability, with the alpha nudging it (BLEND_WEIGHTS). An
# anchor built only from retail books measures our edge against the SOFT line
# and measures CLV against a soft close. Pinnacle is the reference sharp book:
# low margin, high limits, and it moves on money rather than on public flow.
#
# SHARP_BOOKS price the anchor. EXECUTABLE_BOOKS are where a bet can actually
# be placed — Pinnacle does not serve US retail customers, so it must NEVER be
# offered as the executable price or the pipeline would recommend a number
# that cannot be taken.
SHARP_BOOKS = ("pinnacle", "lowvig", "betonlineag")
EXECUTABLE_BOOKS = ("draftkings", "fanduel", "betmgm", "caesars", "pointsbet")

# Requested markets. 'spreads' was dropped 2026-08-09: it was fetched on every
# call but no decision path ever read it (analysis/decision.py evaluates the
# moneyline only), and The Odds API bills per market. Dropping it more than
# funds adding Pinnacle — measured live: this config costs 2 credits/call
# against the previous 3, while gaining the sharp book.
ODDS_MARKETS = "h2h,totals"

# The bookmakers param takes precedence over regions and does not multiply
# cost by region count, so listing Pinnacle here reaches it without paying for
# the 'eu' region.
ODDS_BOOKMAKERS = ",".join(EXECUTABLE_BOOKS + SHARP_BOOKS)

# Claude models
ORCHESTRATOR_MODEL = "claude-opus-4-7"
SUBAGENT_MODEL = "claude-haiku-4-5-20251001"

# ── Phase 2: Anchor + Alpha + Gate probability engine ─────────────────────────
# (docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §3)

# Per-sport weight of the alpha model in logit_blend(p_market, p_model, w).
# Sports without an entry (or weighted 0.0) run pure market anchor, which can
# never diverge from the books' own prices -> no picks for that sport until a
# real alpha model lands (Phase 4/5) — by design.
#
# ── mlb: 0.25 IS A JUDGEMENT CALL, AND STAYS ONE (decided 2026-08-15) ────────
#
# This used to read "raise weights only on walk-forward backtest evidence".
# That instruction cannot be followed. The walk-forward harness reconstructs
# history from statsapi and has no market anchor for 2023-2025, so it is
# structurally incapable of producing evidence about w — the rule could never
# be satisfied, only ignored.
#
# What w is actually worth is the PRODUCT w * a, where a is the calibration
# map's Platt slope (analysis/calibration_maps/mlb.json). Live that is
# 0.25 * 0.5097 = 0.127. Fitting it means regressing outcomes on
# [logit(anchor), logit(alpha_raw)], and the power was measured rather than
# guessed (docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md §2):
#
#     n=  400  recovered values STRADDLE ZERO   n= 3200  spread 0.183
#     n= 1600  spread 0.212                     n=12800  spread 0.062
#
# At ~9 usable games/day that is 2-4 MLB seasons. Meanwhile 0.127 sits
# squarely inside the band those intervals cannot distinguish, so there is no
# evidence it is wrong — only no evidence it is right. Unlike k_starter, no
# fold points anywhere in particular.
#
# THEREFORE: do not hand-tune this, and do not open a task to fit it. Revisit
# only if a market-anchored dataset of several thousand graded games appears.
# tests/test_mlb_deterministic_path.py guards the PRODUCT, because re-fitting
# the calibration map moves it without touching this line.
BLEND_WEIGHTS: dict[str, float] = {"mlb": 0.25}

# Deterministic decision gate (analysis/decision.py): minimum EV at the best
# executable price. Replaces MIN_EV_THRESHOLD in the live path.
DECISION_MIN_EV = 0.03
# ...but this is NOT the bar that actually binds. The gate also requires
# quarter-Kelly >= MIN_UNIT_PCT, and quarter-Kelly is EV/(4b), so the stake
# floor imposes EV >= 4b*MIN_UNIT_PCT on top:
#
#     price   required EV     reachable by this model?
#      -150      3.00%        yes
#      +100      4.00%        yes
#      +120      4.80%        yes (just)
#      +160      6.40%        NO
#      +200      8.00%        NO
#
# The best EV across all 10 MLB picks ever shipped is 4.90% (measured
# 2026-09-07), so no price longer than about +122 has ever been reachable.
# Read the real bar off analysis.decision.required_ev(), never off this
# constant alone. Open question 5 in MASTER_NOTES asks whether that is the
# intended bar; it is deliberately unresolved pending a count.

# ── Odds API credit budget (P0a) ──────────────────────────────────────────────
# The free tier allows 500 credits/month, resetting on the calendar month.
# Measured burn ran far above what that affords, exhausting the allowance around
# the 23rd. These constants pace the whole month instead. They replaced an
# emergency FLOOR in run_daily (stop below 50 credits), which is now deleted:
# once pacing was in place the balance crossed 50 with most of the month still
# affordable, so the floor only halted picks early.

# Measured directly from the x-requests-last header by scripts/probe_books.py
# on 2026-08-16: one get_odds() call with markets='h2h,totals' and regions='us'
# costs exactly 2 credits, matching the documented markets x regions formula.
ODDS_CREDITS_PER_CALL = 2

# Share of each day's affordable calls per sport. Keys are lowercase sport
# names. A sport absent from this map gets ZERO calls — that is the mechanism
# by which a disabled or unfunded sport cannot spend credits at all.
ODDS_SPORT_ALLOCATION: dict[str, float] = {
    "mlb": 0.60,
    "nfl": 0.40,
}

# Calls per sport per day held for the CLV closing capture. The close leg is
# what makes a pick measurable at all — an ungradeable pick teaches nothing,
# and CLV is the only metric that converges on a single season's sample — so
# it is reserved off the top rather than left to whoever calls first.
# picks-morning runs at 07:00 and close-capture at 15:45, so without a
# reservation the morning job takes the whole allowance every single day.
#
# RAISED 1 -> 2 on 2026-09-07 for the day-game capture. There are now TWO
# close passes: 08:45 local (11:45 ET, ahead of the 12:05 ET earliest first
# pitch) and 15:45 local (18:45 ET, for night games). Each spends one call,
# so a reserve of 1 would starve the later pass silently — it would store
# nothing and raise nothing, the same failure recorded on 2026-08-16.
# tests/test_launchd_plists.py pins reserve >= number of close passes.
#
# Why a second pass was needed: measured over every MLB bet ever placed
# (n=10), the 4 without a closing line are exactly the 4 day games. CLV was
# missing on 40% of bets, and that 40% was a selected subset, not a random
# one. See MASTER_NOTES 2026-09-07.
ODDS_CLOSE_RESERVE = 2

# ── Futures / outrights: a FIXED line item, NOT part of apportionment ────
# apportion_calls() exists to divide a scarce VARIABLE pool across sports'
# game slates, where the right share depends on how many games each has. A
# preseason futures capture is a different kind of cost: one call, once a day,
# regardless of the slate. Modelling it as a fixed line item keeps it out of
# the picks/close reserve logic that protects MLB's CLV capture — the code
# whose failure already cost this repo five silent days.
#
# It also means NFL futures can be captured WITHOUT adding "nfl" to
# ENABLED_SPORTS, which would switch on NFL pick-making before a model exists.
ODDS_FUTURES_DAILY_CALLS = 1

# Measured 2026-08-20: an outrights call with one region and one market costs
# 1 credit, not the 2 that a game-odds call costs.
ODDS_FUTURES_CREDITS_PER_CALL = 1

# The Odds API exposes exactly three NFL keys and NONE of them is a season
# win-totals market (every probe returned 422, verified 2026-08-20). Super
# Bowl outrights are the available market-implied team-strength signal.
NFL_FUTURES_SPORT_KEY = "americanfootball_nfl_super_bowl_winner"

# Daily through the preseason, weekly once the season is under way. The board
# moves most before Week 1, which is exactly when it matters as a prior.
NFL_SEASON_OPENER = "2026-09-09"


# Reverse of SPORT_KEYS, for turning an Odds API sport key back into our
# lowercase sport name. Needed by the credit budget, which allocates per sport
# while OddsClient.get_odds() is called with the API's key.
SPORT_KEY_TO_SPORT: dict[str, str] = {v: k for k, v in SPORT_KEYS.items()}


def sport_for_key(sport_key: str) -> str:
    """Our sport name for an Odds API sport key, or '' if unrecognised.

    An empty result means 'no allocation', so an unrecognised key spends
    nothing — the safe direction for a budget.
    """
    return SPORT_KEY_TO_SPORT.get(str(sport_key or "").strip(), "")
