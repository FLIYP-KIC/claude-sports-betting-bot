# Architecture Decisions

Key choices made during build and the reasoning behind them. Read this before proposing changes — many of these decisions have specific tradeoffs worth understanding.

---

## Language: Python (not TypeScript)

**Chosen:** Python  
**Rejected:** TypeScript / Node.js

All sports analytics libraries (`nba_api`, `pybaseball`, `MLB-StatsAPI`, `nflreadpy`, `scipy`) only exist in Python. The statistical models (Kelly Criterion, Poisson distribution, normal distribution for props) map naturally to `scipy` and `numpy`. Building in TypeScript would require either wrapping Python subprocesses or rewriting the math from scratch.

---

## Database: SQLite Local + Supabase Cloud

**Chosen:** SQLite at `data/bets.db` for local runs; Supabase Postgres for Trigger.dev/cloud runs and shared tracking.

SQLite remains the fastest, lowest-friction local tracker and keeps tests simple because `DB_PATH` is monkeypatched to `tmp_path`. Supabase became necessary once scheduled Trigger.dev tasks needed a cloud-writeable system of record. Both implementations intentionally expose parallel helper functions so local workflows keep working while production tasks persist to cloud tables.

---

## Dashboard: Streamlit (not React / Next.js)

**Chosen:** Streamlit (`dashboard/app.py`)  
**Rejected:** React, Next.js, custom web app

The dashboard is a personal data viewer, not a product. Streamlit lets the entire UI live in one Python file with zero build tooling, zero JavaScript, and zero deployment overhead. The tradeoff is less design flexibility and no real-time updates — acceptable for a daily-run betting tool.

---

## Two-Tier Claude Agent Design

**Chosen:** `claude-haiku-4-5` sport sub-agents + `claude-opus-4-7` orchestrator  
**Rejected:** Single model for everything

Sport sub-agents run in parallel conceptually and each has a focused, narrow job (analyze one sport's data, return JSON candidates). Haiku is fast and cheap for this. The orchestrator has the hardest job — cross-sport comparison, bankroll reasoning, final selection — and benefits from opus's stronger judgment. Estimated cost per daily run: ~$0.25–$0.50.

Both agents fail gracefully: if the API key is missing or the call fails, the system returns the top-EV candidates directly rather than crashing.

---

## Odds Source: The Odds API + Optic Odds (not a single provider)

**Chosen:** The Odds API for moneyline/spread/total + Optic Odds for player props, UFC, Tennis, Soccer  
**Rejected:** Single provider for everything

The Odds API has a generous 500-credit free tier and is the most widely integrated odds source in open-source betting projects. Optic Odds covers player props and non-mainstream sports (UFC, Tennis) that The Odds API's free tier doesn't handle well. Optic Odds also has an MCP server built for Claude, making it the natural long-term choice for natural-language odds queries.

---

## Bankroll Sizing: 25% Fractional Kelly (not flat betting)

**Chosen:** 25% fractional Kelly, capped at 1–3% of bankroll  
**Rejected:** Flat unit betting, full Kelly

Full Kelly maximizes long-run growth mathematically but produces extreme variance and large drawdowns in practice — a 3-game losing streak can wipe 20–30% of bankroll on full Kelly. 25% fractional Kelly reduces variance by ~75% while retaining most of the growth advantage. The 1–3% hard cap prevents any single bet from exceeding $15 on a $500 bankroll, which is appropriate for the strategy development phase.

---

## Scheduler: Trigger.dev Cloud + Local Python Runner

**Chosen:** Trigger.dev for production scheduled tasks; `run_daily.py` for local/manual Python runs.

The project started as a local Python runner, but production reliability is better served by Trigger.dev: schedules run without keeping a local terminal open, each sport can have its own task, and cloud tasks can write directly to Telegram, Google Sheets, and Supabase. The local Python runner remains useful for dry runs, dashboard workflows, and development verification.

The Trigger package scripts pin the CLI to `4.4.5` to match `@trigger.dev/sdk` and `@trigger.dev/build`; using `npx trigger.dev@latest` can fail deployment when the latest CLI version differs from installed packages.

---

## API-Sports Replaced by Optic Odds

**Original:** `api-sports.io` (100 req/day free per sport)  
**Replaced with:** Optic Odds (`opticodds.com`)

The api-sports.io free tier was too restrictive (100 req/day shared across UFC + Soccer + Tennis) and the data quality for prop markets was limited. Optic Odds provides 200+ sportsbooks, player props, injuries, and live odds in one API with a cleaner structure. It also has an MCP server built specifically for Claude integration, making it the preferred long-term data partner.

The old `data_pipeline/ufc.py`, `soccer.py`, and `tennis.py` files still exist as fallbacks but `optic_odds.py:OpticOddsClient.build_sport_payload()` is the primary path when `OPTIC_ODDS_API_KEY` is set.

---

## EV Threshold: 4% Minimum

**Chosen:** `MIN_EV_THRESHOLD = 0.04` (4%)  
**Rationale:** A standard -110 line (pick a side at coinflip) has EV of approximately -4.5%. Requiring +4% EV means we need to identify roughly a 9% market inefficiency before placing a bet. This is aggressive enough to filter noise but achievable with the B2B fades, xFIP pitcher analysis, and surface-adjusted tennis models we've built. The threshold can be tuned in `config.py` — lower it to 0.02 to see more picks, raise it to 0.06 for tighter selection.

---

## CLV Feedback: Best-Effort Now, Snapshots Later

**Chosen:** Capture closing odds opportunistically during auto-grade and persist `closing_odds`, `clv_points`, and `closing_fetched`.

This gives immediate signal without needing a paid historical odds endpoint. The tradeoff is that The Odds API may stop returning a game after it starts or settles, so CLV will be blank for some bets. If too many rows miss closing odds, the next upgrade should snapshot lines before game start into Supabase or use a paid historical odds API.

---

## Observability: Langfuse, Best-Effort Only

**Chosen:** Langfuse tracing for Python and Trigger.dev Claude calls.

Langfuse provides prompt/response visibility by sport, model, and task without changing pick logic. Both wrappers are intentionally best-effort: if tracing setup, export, or flushing fails, betting tasks must continue. Trigger.dev uses an isolated `NodeTracerProvider` instead of `NodeSDK` because the Trigger runtime exposed a constructor interop issue with `@opentelemetry/sdk-node`.

---

## Next Build Priority: Pre-Game Odds Snapshots

**Chosen next:** Store pre-game odds snapshots in Supabase before building more model complexity.

The current system can record best-effort closing odds during auto-grade, but many odds feeds remove or settle lines after game start. That means CLV can be missing exactly when it is most useful. A snapshot table gives the project a stable market record and makes CLV, calibration, and model review more trustworthy. This should come before parlays, extra model knobs, or heavier dashboard work.
