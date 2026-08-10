import os
from dotenv import load_dotenv

load_dotenv()

ODDS_API_KEY        = os.getenv("ODDS_API_KEY", "")
ANTHROPIC_API_KEY   = os.getenv("ANTHROPIC_API_KEY", "")
OPTIC_ODDS_API_KEY  = os.getenv("OPTIC_ODDS_API_KEY", "")
API_SPORTS_KEY      = os.getenv("API_SPORTS_KEY", "")  # legacy fallback fetchers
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

# Per-sport odds band overrides — (min_american, max_american)
SPORT_ODDS_OVERRIDES: dict[str, tuple[int, int]] = {
    "f1": (-200, 1000),                # podium props + longshot winners
}


def odds_band_for(sport: str) -> tuple[int, int]:
    """Return the (min, max) american-odds band for a sport, honoring overrides."""
    return SPORT_ODDS_OVERRIDES.get(sport.lower(), (ODDS_MIN_AMERICAN, ODDS_MAX_AMERICAN))

# Which sports the local runner actually fetches, prices, and reports.
# A sport NOT in this set is fully suppressed: never fetched, never scored, and
# never shown in the Telegram digest (not even a "skipped: off-season" line).
# This is the single knob for "which sports are we betting right now" — edit it
# as seasons change or as new real models come online. Names are lowercase and
# must match the keys used throughout run_daily.py / RunReport.
#   mlb — real Anchor+Alpha+Gate probability engine (in season)
# Off / parked until their season or a real model/API key lands:
#   nba (off-season; alpha built but unwired), nfl (off-season),
#   soccer (legacy LLM, no real model), ufc + tennis (need OPTIC_ODDS_API_KEY).
#   f1  — dropped 2026-08-09. Legacy LLM path with no real model, and BOTH
#         feedback legs are missing: auto_grade.py cannot grade F1 ("ESPN
#         grading not supported for this sport") and the legacy path emits no
#         coherent GameOdds context, so no 'pick' snapshot and therefore no
#         CLV. It produced picks that could never be scored, graded, or
#         learned from — 26 permanently-pending bets by the time it was cut.
#         Re-enable only alongside real grading + snapshot support.
ENABLED_SPORTS: set[str] = {"mlb"}


def is_sport_enabled(sport: str) -> bool:
    return sport.lower() in ENABLED_SPORTS


# The Odds API sport keys
SPORT_KEYS = {
    "nba":    "basketball_nba",
    "mlb":    "baseball_mlb",
    "nfl":    "americanfootball_nfl",
    "ufc":    "mma_mixed_martial_arts",
    "soccer": "soccer_usa_mls",
    "tennis": "tennis_atp_french_open",
}

ODDS_REGIONS = "us"
ODDS_BOOKMAKERS = "draftkings,fanduel,betmgm,caesars,pointsbet"

# Claude models
ORCHESTRATOR_MODEL = "claude-opus-4-7"
SUBAGENT_MODEL = "claude-haiku-4-5-20251001"

# ── Phase 2: Anchor + Alpha + Gate probability engine ─────────────────────────
# (docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §3)

# Per-sport weight of the alpha model in logit_blend(p_market, p_model, w).
# Sports without an entry (or weighted 0.0) run pure market anchor, which can
# never diverge from the books' own prices -> no picks for that sport until a
# real alpha model lands (Phase 4/5) — by design. Raise weights only on
# walk-forward backtest evidence (plan T4.2), never by hand-tuning.
BLEND_WEIGHTS: dict[str, float] = {"mlb": 0.25}

# Deterministic decision gate (analysis/decision.py): minimum EV at the best
# executable price. Replaces MIN_EV_THRESHOLD in the live path.
DECISION_MIN_EV = 0.03
