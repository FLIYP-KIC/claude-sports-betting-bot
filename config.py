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
MAX_DAILY_EXPOSURE_PCT = 0.10
STOP_LOSS_PCT = 0.20
MIN_EV_THRESHOLD = 0.04
MAX_PARLAY_LEGS = 3
MAX_PARLAY_EXPOSURE_PCT = 0.05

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
