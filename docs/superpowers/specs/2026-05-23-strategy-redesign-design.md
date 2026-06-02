# Strategy Redesign — Design Spec

**Date:** 2026-05-23
**Sub-project:** A (Strategy Redesign)
**Status:** Approved — Plan 1 shipped; revised for A-local architecture (see banner)
**Author:** Brainstorm session with user

---

## ⚠️ ARCHITECTURE REVISION — 2026-05-23 (supersedes Trigger.dev sections below)

**Discovery during Plan 2 prep:** The cloud pipeline was a **separate TypeScript reimplementation**
(`trigger/src/lib/*.ts`, 1,658 lines) that never ran the Python code. Plan 1's Python changes
affected only local runs; the deployed bot still used the old funnel + Kelly floor bug. The
`amilli-daily-picks.ts` task called a `/run-picks` Python webhook that did not exist, and the
project had already tried-and-abandoned Python-on-Trigger (commit 11ed24f → 921346c).

**Decision (A-local):**

- **One brain: Python.** The TypeScript brain in `trigger/src/` is retired and deleted.
- **Scheduling: local `launchd` cron** on the always-on Mac mini — not Trigger.dev. Per-sport
  timing from §3 still applies, implemented as `launchd` jobs running `python run_daily.py --cloud`.
- **Telegram: sent directly by Python** (`notifications/sender.py`) — Trigger.dev not in the path.
- **Storage: Supabase retained** (cloud backup + dashboard source + historical-stats backtesting).
  Local cron runs in `--cloud` mode so picks land in Supabase.
- **No paid host, no webhook, no `silent_digest`.** The digest is sent at the end of the run by Python.

**What this supersedes:** §3 "Trigger.dev" cron table → reinterpret as `launchd` jobs (same times).
§4 references to `/run-picks` `silent_digest` and "noon safety-net task" → the noon run is just
another `launchd` job; the digest is sent inline by Python. Everything else in this spec stands.

---

---

## Problem

The bot is not producing picks reliably, and when it does, the strategy doesn't meet the user's needs:

1. **NBA picks fire the night before** (11pm ET prev day) — payload is stale by tipoff (no game-day lineups, injuries, line movement).
2. **The funnel is too tight** — 4% EV minimum + odds capped to −150/+200 + max 2 picks/sport + max 4/day nukes most candidates on quiet days.
3. **Failures are silent** — when a sport returns zero picks, there's no signal *why* (no games? no odds? missing API key? all filtered?).
4. **Heuristics are static guesses** — hand-coded rules ("−4% B2B fade," "+5% grappler bonus") are the actual edge-finding mechanism, and they're unvalidated and in some cases inapplicable (no B2Bs in NBA playoffs).
5. **UFC went dark** last weekend — task only runs Sat 6pm ET *and* requires `OPTIC_ODDS_API_KEY` which isn't set.

## Goals

- Pick on game-day at sport-appropriate times, not night-before.
- Widen the funnel so real candidates aren't over-filtered; let Kelly sizing manage quality instead of a hard EV gate.
- Always know pipeline health via a daily Telegram digest, including zero-pick days.
- Replace bullet-point heuristics with numerical projection inputs so Claude reasons against baselines.
- Fix the Kelly floor bug that over-sizes weak edges.

## Non-Goals (deferred to other sub-projects)

- **Sub-Project B** — UFC/Tennis/Soccer data coverage (Optic Odds key onboarding, ESPN UFC card fetcher). This spec ships projection scaffolding that degrades gracefully until B lands.
- **Sub-Project C** — Dashboard rebuild.
- **Sub-Project D** — Feedback loop (CLV capture + calibration). Queued as the **next** spec after this one ships.

---

## Architecture

No new layers. Same pipeline: `pipeline → analysis → agents → tracker → notifications`. Changes are localized and additive. The one structural addition is an `analysis/projections/` package and a `pipeline/fetchers/` subfolder for new stat-source clients.

```
pipeline/
  fetchers/            NEW — Statcast, UFCStats scraper, tennisabstract scraper, understat scraper
  run_report.py        NEW — RunReport / SportStatus dataclasses
analysis/
  projections/         NEW — per-sport numeric projection builders
    types.py           BaseProjection + confidence buckets
    nba.py mlb.py ufc.py f1.py tennis.py soccer.py
  bankroll.py          MODIFIED — Kelly floor fix
agents/
  orchestrator.py      MODIFIED — config-driven caps + per-sport odds bands
  prompts.py           MODIFIED — projection-based prompts
config.py              MODIFIED — thresholds, caps, per-sport odds overrides
run_daily.py           MODIFIED — RunReport wiring, idempotency, projection payloads
notifications/sender.py MODIFIED — format_pipeline_digest()
supabase/migrations/   NEW — pipeline_runs table
trigger/src/           MODIFIED — new crons + silent_digest
```

---

## Design Detail

### 1. Funnel & Bankroll Changes

`config.py`:

```python
# Bankroll
MAX_UNIT_PCT = 0.03               # unchanged
MIN_UNIT_PCT = 0.01               # unchanged
MAX_DAILY_EXPOSURE_PCT = 0.20     # was 0.10
STOP_LOSS_PCT = 0.20              # unchanged
MIN_EV_THRESHOLD = 0.0            # was 0.04

# Odds range (default band)
ODDS_MIN_AMERICAN = -200          # was -150
ODDS_MAX_AMERICAN = 300           # was +200

# Per-sport odds overrides — (min, max) american
SPORT_ODDS_OVERRIDES: dict[str, tuple[int, int]] = {
    "f1": (-200, 1000),           # podium props + longshot winners
}

def odds_band_for(sport: str) -> tuple[int, int]:
    return SPORT_ODDS_OVERRIDES.get(sport.lower(), (ODDS_MIN_AMERICAN, ODDS_MAX_AMERICAN))

# Pick volume caps (were hard-coded in prompt)
MAX_PICKS_PER_SPORT = 5           # was 2
MAX_PICKS_PER_DAY = 12            # was 4
```

**Why EV ≥ 0 works:** at/near EV = 0, `kelly_fraction()` returns ≤ 0, so the pick is dropped at sizing. Picks that size to ≥ 1% of bankroll are those where Kelly sees real positive edge. The 1% floor in `size_bet()` is the actual quality control — *not* the EV gate.

### 2. Kelly Floor Bug Fix

`analysis/bankroll.py::size_bet()` currently floors sub-1% Kelly bets *up* to 1%, over-sizing weak edges. Fix:

```python
def size_bet(win_prob, american_odds, state, kelly_fraction_cap=0.25):
    kf = kelly_fraction(win_prob, american_odds)
    if kf <= 0:
        return 0.0
    fractional = kf * kelly_fraction_cap
    if fractional < MIN_UNIT_PCT:
        return 0.0                       # drop — don't floor up
    pct = min(MAX_UNIT_PCT, fractional)  # cap at 3%
    return round(state.current * pct, 2)
```

This makes "EV ≥ 0 + Kelly controls quality" internally consistent.

### 3. Per-Sport Pick Timing (Trigger.dev)

| Task | New cron (UTC) | ET | Rationale |
|---|---|---|---|
| `amilli-nba-picks` | `0 14 * * *` | 10am daily | Game-day lineups out; playoff games only remain |
| `amilli-mlb-picks` | `0 14 * * *` | 10am daily | Starting pitchers confirmed |
| `amilli-ufc-picks` | `0 16 * * 6` | Sat 12pm | Post weigh-in; catches morning withdrawals |
| `amilli-f1-picks` | `0 20 * * 6` | Sat 4pm | Post-qualifying; grid penalties announced |
| `amilli-tennis-picks` | `0 12 * * *` | 8am daily | Order of play posted |
| `amilli-soccer-picks` | `0 14 * * *` | 10am daily | Injury news firmed up |
| `amilli-daily-picks` | `0 16 * * *` | 12pm daily | Safety-net + digest source-of-truth |

Per-sport tasks call `/run-picks` with `silent_digest=true`. They still save picks and send the pick-confirmation Telegram, but do not send the digest. The noon `amilli-daily-picks` pass runs any sport that hasn't run yet (idempotency) and sends ONE digest built from `pipeline_runs`.

Schedule budget: 6 sport tasks + daily safety-net + line-check + auto-grade + telegram-poll = **10/10** on Trigger.dev free tier. No headroom.

### 4. Diagnostics & Daily Digest

New `pipeline/run_report.py`:

```python
@dataclass(frozen=True)
class SportStatus:
    sport: str
    reason: str    # success | no_games | no_odds | missing_api_key | off_season
                   # | all_filtered_ev | all_filtered_odds_range | kelly_zero
                   # | already_ran_today | fetch_error
    games_seen: int = 0
    candidates: int = 0
    picks_taken: int = 0
    detail: str = ""

@dataclass
class RunReport:
    started_at: datetime
    bankroll: float = 0.0
    odds_credits_remaining: int | None = None
    sports: list[SportStatus] = field(default_factory=list)
    total_picks: int = 0
    total_exposure: float = 0.0
    def add(self, status: SportStatus) -> None: ...
```

`run_daily.py` builders refactor to return `tuple[dict, SportStatus]`. Each run inserts one `pipeline_runs` row per sport.

New Supabase table:

```sql
create table if not exists pipeline_runs (
  id          bigserial primary key,
  run_date    date not null,
  sport       text not null,
  reason      text not null,
  games_seen  int  default 0,
  candidates  int  default 0,
  picks_taken int  default 0,
  detail      text default '',
  created_at  timestamptz default now()
);
create index on pipeline_runs (run_date, sport);
```

`notifications/sender.py::format_pipeline_digest(report)` — sent once daily at noon. Example:

```
📊 amilli — Wed, May 20
Bankroll: $487.50  |  Odds credits: 287
✅ NBA   | 3 games → 7 candidates → 2 picks ($14.62)
✅ MLB   | 8 games → 5 candidates → 3 picks ($21.10)
⏭️ UFC   | skipped: missing OPTIC_ODDS_API_KEY
⏭️ F1    | skipped: not a race weekend
❌ TENNIS| 4 matches → 0 candidates (all filtered: EV<0)
⏭️ SOCCER| off-season
Total: 5 picks, $35.72 exposure (7.3% of bankroll)
```

The noon digest reads `select * from pipeline_runs where run_date = <today ET>` so it reflects every sport that ran earlier, not just the noon pass.

### 5. Heuristic Overhaul (Deep)

Replace bullet-rule `SPORT_CONTEXTS` with numeric projection inputs each sport's model computes. Claude reasons against numbers, not rule names.

New `analysis/projections/` package. `types.py` defines `BaseProjection` with `model_implied_prob` and `confidence_bucket` (`high`/`medium`/`low` from data completeness). Each sport module exposes `build_projection(game_or_match) -> SportProjection` (frozen dataclass).

Projection inputs per sport:

| Sport | Replaces | New numeric inputs |
|---|---|---|
| NBA (playoffs) | −4% B2B fade (inapplicable) | series game #, home/away pattern, must-win flag; rest differential; off/def rating diff; pace; star availability; ATS streak last 5 in series |
| MLB | F5 xFIP<3.50 | per-pitcher xFIP, K/9, BB/9, HR/9, wOBA-against last 30d; bullpen fatigue (IP last 3d); park factor; wind direction vs home plate; umpire K% |
| UFC | +5% grappler | striking differential (landed/min − absorbed/min); reach + height advantage (in); layoff days (decay >12mo); takedown defense %; finish rate; stance matchup |
| F1 | P1 wins ~35% | grid position; quali gap to pole (s); FP3 long-run pace delta; constructor points share; DNF rate last 8; weather tag; wet-pace rank |
| Tennis | surface specialist +4-8% | surface ELO; 1st-serve %; break-point conversion last 10; return pts won %; fatigue/layoff days |
| Soccer | BTTS both xG>1.3 | xG-for / xG-against rolling (last 10); set-piece goals share; home-advantage league multiplier; key player availability; PPG last 5 |

Prompt style shifts from rule lists to: "Treat model_implied_prob as your prior. For each candidate, state which projection inputs diverge from the market price and by how much. Reject candidates where divergence < 1.5 SD of the input's noise. Output JSON in the existing schema."

New stat-source clients in `pipeline/fetchers/`:

- MLB: Statcast (advanced pitcher splits); ESPN (umpires)
- UFC: UFCStats.com scraper (striking/TD stats) — no clean API
- Tennis: tennisabstract.com scraper (surface ELO, serve stats)
- Soccer: understat.com scraper (xG)
- NBA: extend existing `nba_api` usage (off/def ratings, rest)
- F1: extend existing FastF1 integration (practice/quali timing)

**Graceful degradation:** UFC/Tennis/Soccer share the `OPTIC_ODDS_API_KEY` blocker. Until Sub-Project B lands the key, these ship projection scaffolding but fall back to ESPN-only with `confidence_bucket="low"`.

### 6. Orchestrator Changes

`agents/orchestrator.py`:

- `filter_picks_by_odds_range()` reads `odds_band_for(pick["sport"])` per pick instead of a single global pair.
- Caps read from `config.MAX_PICKS_PER_SPORT` / `MAX_PICKS_PER_DAY` instead of hard-coded prompt values.
- EV gate uses `config.MIN_EV_THRESHOLD` (now 0.0).
- Daily exposure check uses `config.MAX_DAILY_EXPOSURE_PCT` (now 0.20).

`agents/prompts.py` orchestrator system prompt updated to reflect new EV/odds/cap rules and projection-divergence reasoning.

---

## Testing

| Test file | Covers |
|---|---|
| `tests/test_funnel_thresholds.py` | New odds bands inclusive at boundaries; per-sport override for F1; EV gate at 0.0 |
| `tests/test_bankroll_floor_fix.py` | Sub-1% Kelly → $0; 1–3% floors to 1%; >3% caps at 3% |
| `tests/test_run_report.py` | SportStatus reason codes round-trip; frozen immutability |
| `tests/test_pipeline_digest.py` | All reason codes render; zero-pick day renders; off-season icon |
| `tests/test_idempotency.py` | `success` row for (sport, today) → noon pass returns `already_ran_today` |
| `tests/test_volume_caps.py` | Orchestrator respects 5/sport, 12/day, 20% exposure |
| `tests/test_projections_*.py` | Per-sport: fixture inputs → known projection outputs; payload contains projection block |

Manual E2E:

1. `python run_daily.py --dry-run` — digest renders to stdout, zero-pick day still outputs
2. `python run_daily.py --cloud` — `pipeline_runs` rows land in Supabase; digest fires to Telegram
3. Trigger.dev — deploy; manually fire a sport task (confirms `silent_digest`); fire `amilli-daily-picks` (confirms digest)

All tests use `monkeypatch` on `tracker.database.DB_PATH` per existing convention.

---

## Rollout Order

Each step is its own commit, independently revertible.

1. `supabase/migrations/20260523_pipeline_runs.sql`
2. `config.py` — thresholds, caps, `SPORT_ODDS_OVERRIDES`, `odds_band_for()`
3. `analysis/bankroll.py` — Kelly floor fix + tests
4. `analysis/projections/types.py` + `pipeline/fetchers/` scaffolding
5. `analysis/projections/{nba,mlb,ufc,f1,tennis,soccer}.py` + tests (sport by sport)
6. `pipeline/run_report.py` + tests
7. `run_daily.py` — builders return `(dict, SportStatus)`, thread RunReport, idempotency, projection payloads
8. `agents/prompts.py` — projection prompts + orchestrator system prompt
9. `agents/orchestrator.py` — config-driven caps + per-sport odds bands
10. `notifications/sender.py` — `format_pipeline_digest()` + tests
11. FastAPI `/run-picks` — `silent_digest` param
12. `trigger/src/amilli-*-picks.ts` — new crons + `silent_digest: true`; `amilli-daily-picks` reads `pipeline_runs` + sends digest

**Rollback:** reverting commits 2, 8, 9 restores the old funnel/prompts. New tables/modules are additive and harmless if unused.

---

## Open Items (not blocking)

- NBA 10am ET still misses occasional late scratches (5pm news, 7pm tip). A sub-30-min pre-tip pass could be added later as a line-check extension.
- F1 `SPORT_ODDS_OVERRIDES` pattern extends naturally to UFC dogs later if desired.
- Heuristic *weights* (the divergence thresholds) remain judgment calls until Sub-Project D's feedback loop can calibrate them against graded results.
