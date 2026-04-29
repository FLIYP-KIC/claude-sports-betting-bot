# Architecture Decisions

Key choices made during build and the reasoning behind them. Read this before proposing changes — many of these decisions have specific tradeoffs worth understanding.

---

## Language: Python (not TypeScript)

**Chosen:** Python  
**Rejected:** TypeScript / Node.js

All sports analytics libraries (`nba_api`, `pybaseball`, `MLB-StatsAPI`, `nflreadpy`, `scipy`) only exist in Python. The statistical models (Kelly Criterion, Poisson distribution, normal distribution for props) map naturally to `scipy` and `numpy`. Building in TypeScript would require either wrapping Python subprocesses or rewriting the math from scratch.

---

## Database: SQLite (not PostgreSQL / Supabase)

**Chosen:** SQLite at `data/bets.db`  
**Rejected:** PostgreSQL, Supabase, any cloud DB

This is a single-user local tool with low write volume (4–6 rows/day). SQLite requires zero infrastructure, zero monthly cost, and the DB file can be opened directly in any DB viewer. The `DB_PATH` variable is monkeypatched in tests so the production file is never touched during testing. Migrate to Postgres if this ever becomes multi-user.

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

## Scheduler: APScheduler (not trigger.dev)

**Chosen:** APScheduler (Python, runs locally)  
**Rejected:** trigger.dev (TypeScript, requires cloud account)

trigger.dev is a cloud-based job scheduler with a TypeScript SDK — it would require a separate cloud account, network connectivity, and TypeScript wrappers around Python scripts. APScheduler runs as a Python process on the same machine, requires no external accounts, and integrates directly with the existing Python codebase. The tradeoff is that the scheduler only runs while the process is alive — not a concern for a personal daily-run tool.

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
