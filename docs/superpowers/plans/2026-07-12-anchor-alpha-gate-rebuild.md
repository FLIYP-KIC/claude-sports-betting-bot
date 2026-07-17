# Anchor + Alpha + Gate — Model Rebuild Master Plan

**Created:** 2026-07-12
**Branch:** `claude/sports-bet-model-diagnosis-e9bc5a`
**Status:** APPROVED by user 2026-07-12 — Phases 0–2 in flight
**Supersedes:** the "Plan 2 Data Integrity / Plan 3 Diagnostics / Plan 5 Projection Overhaul" roadmap in `active_task.md` (2026-06-01). Those plans are absorbed into Phases 0–2 here.

> **Purpose of this document:** single source of truth for the model rebuild across sessions.
> Every phase has file-level tasks, acceptance criteria, and checkboxes. Update checkboxes and
> the Session Log as work lands. If a session ends mid-phase, the next session resumes from
> the first unchecked box.

---

## 1. Diagnosis (why the bot produces zero picks)

Full analysis in session transcript 2026-07-12. Compressed here for permanence.
The zero-picks symptom is **overdetermined** — four independent layers each sufficient:

| # | Layer | Failure | Evidence |
|---|-------|---------|----------|
| 0 | Delivery | Nothing is scheduled anywhere. Trigger.dev retired (May 23 decision), launchd never built. No cron/launchd/docker entry invokes this repo. `data/bets.db` has **0 picks ever**. | `crontab -l`, `launchctl list`, sqlite counts |
| 1 | Data | (a) `pipeline/odds.py` builds incoherent synthetic markets — best home & away prices taken independently across books; totals mix points/prices from different books; `sportsbook` field unreliable. (b) No sanity gates — placeholder lines (Detroit −10000) survive. (c) `get_pitcher_stats()` always returns `{}` (pybaseball broken for 2026). (d) `tennis_atp_french_open` key expired; `OPTIC_ODDS_API_KEY` empty → UFC/tennis dark. | `odds.py:81-97`, `mlb.py:41-60`, `config.py:57` |
| 2 | Model | **There is no probability engine.** `analysis/*_model.py` are dead code — nothing in the production path imports them. Haiku is prompted to *invent* `model_win_prob` and `ev` from a JSON blob whose only numeric signal (given empty pitcher stats) is the odds themselves → it echoes market-implied probabilities → EV ≈ −vig → returns `[]`. Gemini report §6 taxonomy: "Overcalibrated, Edge-Starved." | `prompts.py:48-49`, grep: no imports of sport models |
| 3 | Funnel | Even the dead-code models are circular (market prob ± ≤6pt nudge). Quarter-Kelly with the 1%-drop rule requires full Kelly ≥ 4% ⇒ needs ~+2% EV (heavy fav) to ~+6% EV (+150). A market echo produces ≈ −2.5% EV structurally. Gap unbridgeable by nudges. Also: $0-stake picks are NOT dropped (flow to Opus with `recommended_dollars: 0.0`); exposure hardcoded 0.10 in two places while config says 0.20. | `bankroll.py:37-44`, `orchestrator.py:97,104-114`, `run_daily.py:350` |

**Verdict on the "weights" hypothesis:** the tunable constants (0.06 pitcher multiplier,
4% B2B penalty, `SPORT_CONTEXTS` prose numbers) are either dead code or prompt suggestions.
Tuning them cannot fix a system whose base probability *is the market's own price* and whose
live path has no math at all. Fix = independent probability source + deterministic decision
path + data repair + a scheduler. Hence this plan.

---

## 2. Decisions locked (2026-07-12)

| # | Decision | Rationale |
|---|----------|-----------|
| D1 | **Runner = launchd on the Mac mini.** Not trigger.dev (retired), not the docker+codex container (that container serves a different bot; docker on macOS adds a Desktop dependency and still needs a host scheduler; launchd is native, zero new infra, direct `.venv`/credentials access). Containerization deferred to Phase 5 as an optional portability move. | User confirmed 2026-07-12 |
| D2 | **MLB first** for the alpha model (only fully live sport in July; richest free data via statsapi; both research reports endorse MLB moneyline as MVP). NBA alpha lands before October tip-off (Phase 4). | User confirmed 2026-07-12 |
| D3 | **LLMs leave the probability path.** Haiku → structured news/lineup **veto flags** only. One Claude call → prose reasoning for Telegram. Probabilities, EV, sizing, selection = pure Python. Opus selection stage disabled by default (deterministic `apply_caps` path); prompt path retained behind env flag `ORCHESTRATOR_LLM=1` for A/B later. | Both reports: agents orchestrate/validate/explain, never price |
| D4 | **Anchor + Alpha + Gate** architecture (below). Market consensus = calibrated baseline; small mechanistic per-sport models supply independent divergence; deterministic gate decides. GBM/deep models deferred until the Phase-4 walk-forward harness exists (avoid unvalidatable training). | Gemini "Model plus Market Baseline"; OpenAI "market as benchmark + hybrid" |
| D5 | **Success metric for first ~200 picks = positive CLV trend + sane calibration, not ROI.** Paper-trading discipline continues; no stake increases before 30-day green run + positive CLV. | Both reports |
| D6 | Commit style: conventional commits, no attribution trailers (user's global git rules). Subagents implement; main agent reviews, integrates, commits. | User rules |

---

## 3. Target architecture

```
The Odds API (regions=us, h2h+totals, all listed books)
      │
      ▼
┌──────────────────────────────────────────────────────────────┐
│ ANCHOR — pipeline/odds.py (rewritten)                        │
│  GameOdds{ h2h: [BookQuote], totals: [TotalsQuote] }         │
│  Gates: |odds|≤1000; both sides same book; ≥2 books;         │
│         commence_time > now                                  │
│  Derived: consensus_home_prob (median of per-book power-     │
│  devigged probs), best executable price per side             │
└──────────────────────────────────────────────────────────────┘
      │
      ▼
┌──────────────────────────────────────────────────────────────┐
│ ALPHA — analysis/mlb_alpha.py (new; per-sport, independent)  │
│  MLB v1: log5 team strength (statsapi standings W%) with     │
│  HFA=0.54 baseline ⊕ starter FIP-gap adjustment (clamped),   │
│  in logit space. Abstains (returns None) when starters       │
│  unknown or <20 IP — abstention means w=0 for that game.     │
└──────────────────────────────────────────────────────────────┘
      │
      ▼
p_final = logit_blend(p_market, p_model, w)      w: config.BLEND_WEIGHTS["mlb"]=0.25,
      │                                          raised only on Phase-4 backtest evidence
      ▼
┌──────────────────────────────────────────────────────────────┐
│ GATE — analysis/decision.py (new, deterministic)             │
│  For EVERY coherent h2h market: EV_side = p·d_best − 1       │
│  Bet iff  EV ≥ DECISION_MIN_EV (0.03)                        │
│       AND quarter-Kelly ≥ MIN_UNIT_PCT (existing drop rule)  │
│       AND data-quality gates passed                          │
│  Then odds band, caps, exposure (existing, config-driven)    │
└──────────────────────────────────────────────────────────────┘
      │
      ├── Haiku veto sweep: news/injuries → [{event, flag, severity}] — may VETO/annotate, never price
      ├── Claude explainer: one call → reasoning strings for the Telegram card (template fallback)
      ▼
Telegram picks card + RunReport digest (EVERY run) + odds snapshot logged for CLV
```

**KPIs (checked weekly once Phase 3 ships):** digest received for ≥95% of scheduled runs;
avg CLV of last 30 picks > 0; calibration bins monotone-ish; Odds API credits remaining > 50.

---

## 4. Phases

### Phase 0 — See clearly (instrumentation + funnel fixes)  `[DONE 2026-07-12 — 189 tests green]`

Files: `pipeline/run_report.py` (NEW), `notifications/sender.py`, `agents/orchestrator.py`,
`run_daily.py`, `tests/test_run_report.py` (NEW), `tests/test_orchestrator_funnel.py` (NEW).

- [x] T0.1 `RunReport`/`SportReport` dataclasses: per-sport counters `games_found, odds_matched, candidates, dropped_zero_stake, dropped_odds_band, final_picks, best_rejected_ev, notes[]`; `to_text()` renders a compact Telegram/stdout digest that always states WHY zero (e.g. "12 games, 0 ≥ EV gate, best rejected +1.9%").
- [x] T0.2 `format_pipeline_digest(report)` in `sender.py`; `run_daily.main()` builds the report through all stages and ALWAYS emits it — Telegram in live/cloud mode, stdout in dry-run or when token missing. A run that ends with "No sport data available" still emits.
- [x] T0.3 Orchestrator: drop candidates where `size_bet(...) == 0.0` **before** they reach selection; count into report. Fix hardcoded `0.10` → `MAX_DAILY_EXPOSURE_PCT` at `orchestrator.py:97` and `run_daily.py:350`.
- [x] T0.4 Funnel integration test (no network, no LLM — `ANTHROPIC_API_KEY=""` deterministic path): candidate with p=0.58 @ −110 passes and is sized; candidate with p=0.53 @ −110 is dropped as $0 stake; candidate @ +450 dropped by odds band; caps respected. Assert report counters.
- [x] T0.5 Full suite green (`pytest tests/ -q` from worktree with main `.venv`).

**Acceptance:** running `python run_daily.py --dry-run` prints a per-sport digest with stage
counts even when zero picks; $0-stake picks never reach selection; suite green.

### Phase 1 — Trust the data  `[DONE 2026-07-12 — sport_keys wiring into run_daily lands with Phase 2 T2.4]`

Files: `pipeline/odds.py` (REWRITE, keep back-compat facade), `analysis/edge.py` (add devig),
`pipeline/mlb.py` (statsapi), `pipeline/sport_keys.py` (NEW), `tests/test_odds_ingest.py` (NEW),
`tests/test_devig.py` (NEW), `tests/test_pitcher_stats.py` (NEW), `tests/test_sport_keys.py` (NEW).

- [x] T1.1 `analysis/edge.py`: add `novig_power(imp_a, imp_b)` (solve Σ πᵢ^(1/k) = 1, bisection, fall back to multiplicative on non-convergence) and `consensus_probs(book_probs: list[tuple]) -> tuple` (median). Keep existing functions untouched (tests depend).
- [x] T1.2 `pipeline/odds.py` rewrite: `BookQuote{book, home_odds, away_odds}`, `TotalsQuote{book, point, over_odds, under_odds}`, `GameOdds{...,h2h:[BookQuote], totals:[TotalsQuote]}` with derived `consensus_home_prob/consensus_away_prob` (median of per-book power-devig), `best_home (book,odds)`, `best_away`. **Coherence rule: a BookQuote exists only if BOTH sides come from the SAME bookmaker.** Gates: drop quote if |odds|>1000 or a side missing; drop game if <2 valid books or commence_time ≤ now (UTC).
- [x] T1.3 Back-compat facade on `GameOdds`: properties `best_home_odds, best_away_odds, best_total, best_over_odds, best_under_odds, sportsbook` so `run_daily.py` payload builders work UNCHANGED this phase (rewired in Phase 2). `OddsClient.get_odds()` signature unchanged.
- [x] T1.4 `pipeline/mlb.py::get_pitcher_stats` → MLB-StatsAPI (`statsapi`, already installed): `lookup_player` → `player_stat_data(group="pitching", type="season")` → `{era, whip, k_per_9, bb_per_9, hr_per_9, innings, fip}` with FIP = (13·HR + 3·BB − 2·K)/IP + 3.15. Per-run memo cache. `{}` on any failure (never raise). Remove pybaseball path.
- [x] T1.5 `pipeline/sport_keys.py` (NEW): `get_active_tennis_keys()` querying `/v4/sports` (free endpoint) for active tennis tournament keys; `resolve_sport_keys()` merging static `SPORT_KEYS` with dynamic tennis. (Wired into `run_daily` in Phase 2 — do NOT edit run_daily here.)
- [x] T1.6 Tests: devig math known-values; frankenline scenario (stale −10000 book) excluded from consensus; totals coherence; started-game exclusion; pitcher stats with mocked statsapi (hit + miss + exception); tennis key parsing with mocked response.

**Acceptance:** dry-run shows coherent per-book markets, a consensus probability, real pitcher
FIP numbers; the −10000-style placeholder cannot influence any consensus; suite green.

### Phase 2 — Real probability engine, MLB first  `[DONE 2026-07-17 — validated live, merged to main]`

Files: `analysis/mlb_alpha.py` (NEW), `analysis/blend.py` (NEW), `analysis/decision.py` (NEW),
`agents/veto.py` (NEW), `agents/explainer.py` (NEW), `config.py`, `run_daily.py`,
`agents/orchestrator.py`, `tests/test_mlb_alpha.py`, `tests/test_blend.py`,
`tests/test_decision.py`, `tests/test_planted_edge_e2e.py` (NEW — THE regression test).

- [x] T2.1 `analysis/mlb_alpha.py`: `team_strength_log5(home_w_pct, away_w_pct, hfa=0.54)`; `pitcher_delta(home_fip, away_fip, k=0.035, clamp=0.06)` (per-run-of-FIP heuristic, documented as v1 pending Phase-4 fit); `mlb_alpha_prob(inputs) -> float | None` combining in logit space; returns **None** (abstain) when either starter unknown/<20 IP. Data fetch helpers pull standings W% via statsapi with per-run cache.
- [x] T2.2 `analysis/blend.py`: `logit_blend(p_market, p_model, w)`; `p_model=None → p_market`. `config.BLEND_WEIGHTS = {"mlb": 0.25}` (all other sports 0.0 until their alpha exists → pure anchor → no picks, by design, until Phase 4/5 models land).
- [x] T2.3 `analysis/decision.py`: `evaluate_game(game_odds, p_final) -> list[Candidate]` — EV per side at best executable price; gate `DECISION_MIN_EV = 0.03` (new config constant; legacy `MIN_EV_THRESHOLD` retired from the live path) AND quarter-Kelly ≥ `MIN_UNIT_PCT`; emits orchestrator-schema dicts (`sport,event,bet_type,selection,american_odds,model_win_prob,ev,sportsbook,reasoning` where reasoning = structured facts: anchor %, alpha %, blend %, FIP gap, EV, book).
- [x] T2.4 `run_daily.py` MLB path: GameOdds → alpha inputs (pitcher stats from payload) → blend → `evaluate_game` for EVERY coherent market → candidates. **Haiku number-generation removed for MLB.** Other sports keep legacy path temporarily but their candidates route through the same $0-drop/band/caps funnel.
- [x] T2.5 `agents/veto.py`: one Haiku call per sport over ESPN headlines + today's events → strict JSON `[{event, flag, action: "veto"|"note", reason}]`; parse errors ⇒ no vetoes (fail open, log to report). Applied post-gate, pre-selection; counted in RunReport.
- [x] T2.6 `agents/explainer.py`: one call (SUBAGENT_MODEL) rendering final picks into human reasoning strings; deterministic template fallback on any failure.
- [x] T2.7 Orchestrator: deterministic path becomes the default (drawdown halt → $0 drop → band → caps). Opus prompt path only when `ORCHESTRATOR_LLM=1`.
- [x] T2.8 `tests/test_planted_edge_e2e.py`: synthetic 2-book coherent odds where books price home at 50% but alpha inputs imply 58% ⇒ with w=0.25 blend ≈ 52% ⇒ EV at −102 ≈ +3.0% ⇒ **exactly one pick emerges end-to-end** (no network, no LLM). Plus: neutral-alpha scenario ⇒ zero picks (proves no-edge honesty). This is the test that would have caught the original circularity.
- [x] T2.9 Live `--dry-run` executed 2026-07-17 (post All-Star break, real slate). Result: **MLB behaved correctly** — 15 games, 15 coherent odds matches, alpha computed real probabilities on 12/15 (3 abstained on missing starter data, confirmed one is a doubleheader nightcap with genuinely blank probable-pitcher fields), zero cleared the +3% EV gate → **zero MLB picks, correctly explained in the digest** (this is the intended "no forced bets" behavior, not a malfunction — the backtest already showed the alpha has real skill; a single day not clearing the bar on an efficient market is expected). Legacy LLM-driven sports (F1/soccer — untouched by this rebuild) produced real picks and, in doing so, **exposed one genuine bug**: `agents/explainer.py`'s `{event: sentence}` response schema collided when two picks shared an event string (two F1 podium props both under "Belgian Grand Prix 2026"), silently misattributing one pick's reasoning onto another. Numeric fields (odds/EV/win_prob/stake) were never affected — reasoning text only. Fixed same-day (commit `ad74c64`): explainer now matches sentences by array position, which cannot collide; added a permanent regression test; re-ran the dry run against the same live slate and confirmed each pick now carries its own correct reasoning. 597/597 tests.

**Acceptance:** on a real slate the digest shows per-game anchor/alpha/blend/EV and either
justified picks or "closest miss +X%"; planted-edge e2e test locks the property forever.

### Phase 3 — Run it and close the loop  `[IN FLIGHT 2026-07-12 — branch claude/phase-3-ops-loop, stacked PR onto Phase 2]`

- [x] T3.1 launchd: `scripts/launchd/com.amilli.picks-morning.plist` (10:00 ET daily → `run_daily.py`), `com.amilli.digest-noon.plist` (12:00 ET safety-net/digest), weekend F1/UFC variants per status.md §7 table; `scripts/install_launchd.sh` (idempotent bootstrap/print-status); logs to `data/logs/`.
- [x] T3.2 Local auto-grade port (from retired TS): ESPN finals → grade `bets` → `bankroll_snapshots`; nightly launchd job.
- [x] T3.3 `odds_snapshots` (SQLite + Supabase migration) captured at pick time + T-close; `clv_points` on grade; weekly Telegram summary (ROI, avg CLV last 30, calibration bins).
- [x] T3.4 Credit guard: skip odds fetch + alert when remaining credits < 50.
- [x] T3.5 Heartbeat: digest doubles as heartbeat; missing digest = incident.

### Phase 4 — Prove it  `[CODE COMPLETE 2026-07-14 — 596 tests; alpha VALIDATED out-of-sample]`

- [x] T4.1 Walk-forward harness `scripts/backtest_mlb.py`: statsapi historical seasons 2023–2025, chronological folds, embargo, log-loss/Brier vs anchor-only baseline.
- [x] T4.2 Fit `k` (pitcher delta), HFA, and `w` on walk-forward folds; promotion rule: raise `w` only if blend beats anchor on held-out log loss.
- [x] T4.3 Isotonic calibration layer once ≥ few hundred backtest samples; activate `analysis/calibration.py` properly.
- [x] T4.4 NBA alpha (net-rating + rest/B2B + availability) before October tip-off, same template.

### Phase 5 — Extend  `[LATER]`
LightGBM challenger vs structural champion · Optic Odds key → UFC/tennis/props · Dixon-Coles soccer · totals models (Poisson sim) · dashboard rebuild (Sub-project C) · optional containerization.

---

## 5. Subagent execution protocol (this session and future ones)

- Partition by file — agents NEVER edit files outside their manifest. Overlaps route through the main agent.
- TDD (repo rule): tests first, red → green. Run scoped tests: `"/Users/foleyfamily/Documents/Projects/Claude OS/Trading Bots/Claude Sports Betting Bot/.venv/bin/python" -m pytest tests/<file> -q` from the worktree root. Main agent runs the full suite before each commit.
- Agents do NOT commit. Main agent reviews diffs, integrates, commits per task (`feat:`/`fix:`/`docs:`, no attribution trailers).
- Wave 1 (parallel, running now): **A** = Phase 0 (run_report/sender/orchestrator/run_daily/tests) · **B** = T1.1–T1.3 + odds tests (odds.py/edge.py) · **C** = T1.4–T1.6 (mlb.py/sport_keys.py + tests). Wave 2 after merge: Phase 2 (D: alpha+blend+decision; E: veto+explainer+rewire), then Phase 3.

## 6. Risk register

| Risk | Mitigation |
|------|------------|
| MLB moneylines efficient → few/small edges | Expected. KPI = CLV + calibration, not ROI (D5). Volume rises with Phase 4/5 sports & markets. |
| All-Star break (~Jul 13–16) = no slate to smoke-test | Use for Phase 2/3 build; live dry-run validation ≈ Jul 17. |
| statsapi unofficial, schema drift | Data gates: missing inputs ⇒ alpha abstains ⇒ anchor-only ⇒ no pick. Never guess. |
| Odds API 500 credits/mo | ~7 calls/day now; T3.4 guard at 50. |
| LLM JSON brittleness | LLMs out of math path (D3); veto/explainer fail open with template fallback. |
| v1 constants (k=0.035, HFA=0.54, w=0.25) are heuristics | Documented as provisional; Phase 4 fits them on walk-forward data before any weight increase. |

## 7. Session log

- **2026-07-12** — Diagnosis completed (4-layer failure; see §1). Both research reports read in full. Plan approved. D1–D6 locked. Wave-1 subagents dispatched (A: Phase 0, B: odds/devig, C: statsapi/sport-keys).

- **2026-07-12 (later)** — Wave-1 agents were killed mid-flight by an API monthly spend limit;
  A and B's work survived on disk and was reviewed, one funnel-test expectation corrected
  (exposure cap binds before day cap at 3%-cap stakes), suite 143/143 green. Committed:
  RunReport instrumentation (T0.1/T0.4 + orchestrator half of T0.3) and coherent odds
  ingestion (T1.1–T1.3). Branch pushed; origin/main fast-forward-synced (was 21 behind);
  **PR #1 opened: https://github.com/FLIYP-KIC/claude-sports-betting-bot/pull/1** (living PR
  for the rebuild). Agent A resumed for run_daily wiring (T0.2 + run_daily half of T0.3 +
  T0.5); Agent C resumed for T1.4–T1.6 (it had written nothing pre-crash). Phase 2 wave
  dispatches after those land.

- **2026-07-12 (wave 1 complete)** — Phases 0 and 1 DONE: run_daily digest wiring (Agent A resumed),
  statsapi pitcher stats + sport_keys (Agent C resumed). Suite 189/189. Four feat commits on PR #1.
  Wave 2 dispatched: Agent D builds mlb_alpha/blend/decision + planted-edge e2e (T2.1-T2.3, T2.8);
  Agent E builds veto/explainer + ORCHESTRATOR_LLM flag (T2.5-T2.7). T2.4 (run_daily MLB rewiring +
  sport_keys tennis wiring) reserved for the coordinator after D+E land.

- **2026-07-12 (wave 2 complete)** — Phase 2 CODE COMPLETE. Agent E (veto/explainer/deterministic
  default) landed in full (84 tests). Agent D died a 3rd time on the spend limit but left
  blend/mlb_alpha/decision + 89 tests complete on disk; coordinator reviewed, wrote the missing
  T2.8 planted-edge e2e (4 tests — planted edge => exactly 1 pick; neutral => 0; abstain => 0),
  and did T2.4 run_daily integration + 3 path tests. Suite: 369/369. PR #1 now has 7 feat commits.
  sport_keys tennis wiring intentionally deferred: run_daily has no Odds-API tennis fetch path
  until tennis gets an alpha (Phase 5) — wiring now would be dead code.
  NEXT SESSION: T2.9 live --dry-run on first post-break slate (≈Jul 17), then Phase 3
  (launchd + auto-grade + CLV snapshots) per §4.

- **2026-07-12 (Phase 3 start)** — Branch `claude/phase-3-ops-loop` off the Phase-2 branch; stacked
  PR #2 targets the Phase-2 branch (auto-retargets to main when PR #1 merges post-break). Merge
  order after All-Star break: PR #1 (validated by T2.9 live dry-run) then PR #2. Wave 3 dispatched:
  Agent F = T3.1 launchd plists + install script, T3.4 credit guard, T3.5 heartbeat note;
  Agent G = T3.2 local auto-grade entrypoint, T3.3 odds_snapshots + CLV + weekly summary.

- **2026-07-12 (wave 3 complete)** — Phase 3 code complete on PR #2: launchd plists (installer NOT run — user executes install_launchd.sh on the Mac mini after merge; verify MST-vs-Denver DST note in plist headers), credit guard (<50 -> skip fetches), auto-grade + odds_snapshots + CLV. Suite 455/455. REMAINING WIRING (next session): write 'pick'/'close' snapshots from run_daily/line-monitor call sites to feed CLV (storage+math shipped); then T2.9 live dry-run ~Jul 17; merge PR #1 then PR #2.

---

## 8. Post-merge runbook (USER-AUTHORIZED 2026-07-12 — Claude executes)

Trigger: PR #1 and PR #2 merged to main after the T2.9 live dry-run validates (~Jul 17).
The user has explicitly authorized Claude to install and configure scheduling at that point
("I need you to run the scripts/install_launchd.sh and implement the scheduling config").
Execute from the MAIN checkout (not a worktree):

1. `git pull` on main; `source .venv/bin/activate`; `python -m pytest tests/ -q` (all green).
2. Verify clock semantics FIRST: `date` — if the Mac reports fixed MST year-round, keep the
   EDT-mapped hours below through ~Nov, then switch to the EST column (plist headers document
   both). If it reports America/Denver (DST-observing), use a constant 2h offset year-round.
3. `bash scripts/install_launchd.sh` — bootstraps gui/$UID, idempotent; then verify with
   `launchctl list | grep com.amilli` (expect 4 jobs) and check `data/logs/` after first fires.
4. Exact schedule (from the build — status.md §7 + Phase 3 plists):
   | Job | ET | Runs |
   |---|---|---|
   | com.amilli.picks-morning | 10:00 daily | run_daily.py (MLB engine + legacy sports; digest always) |
   | com.amilli.digest-noon | 12:00 daily | run_daily.py safety-net (idempotent digest) |
   | com.amilli.autograde-nightly | 01:30 daily | scripts/auto_grade.py (grade + bankroll + CLV) |
   | com.amilli.picks-f1 | Sat 16:00 | run_daily.py (F1 race weekends; FastF1 auto-detects) |
   Tennis 08:00 ET and UFC Sat 12:00 ET plists are DEFERRED until those sports get alpha
   models + the Optic key (Phase 5) — do not schedule sports the engine prices as anchor-only.
5. First-week watch: Telegram digest daily (missing digest = incident), credits > 50,
   auto-grade writing bankroll_snapshots, first CLV rows after snapshot wiring lands.

Remaining before this runbook fires: (a) wire 'pick'/'close' odds-snapshot writes into
run_daily + a pre-start capture (finishes Phase 3, stays on PR #2); (b) T2.9 live dry-run.

- **2026-07-13** — Phase 3 FULLY complete: pick/close snapshot writes wired (run_daily pick leg; scripts/capture_closing.py close leg w/ ET-date cutoff fix for the MST-evening edge; com.amilli.close-capture plist 18:45 ET). CLV loop closed e2e (test proves pick->close->clv>0). Suite 459/459. Phase 4 opens next on stacked branch claude/phase-4-prove-it (PR #3): T4.1 walk-forward harness, T4.2 constant fits, T4.3 isotonic calibration, T4.4 NBA alpha.

- **2026-07-13 (T4.4 done)** — NBA alpha landed (57 tests): net-rating + B2B + shared log5/HFA, abstains <10 GP, DELIBERATELY unwired (no BLEND_WEIGHTS[nba]) until October backtest. PUNCH LIST for October wiring: (1) pipeline/nba.py fetch_team_advanced_stats passes measure_type_detailed= which is NOT in installed nba_api 1.11.4 signature (needs measure_type_detailed_defense=) — currently silently returns {} live; (2) pipeline/nba.py CURRENT_SEASON hardcoded 2025-26 — use analysis.nba_alpha.current_nba_season(); (3) backtest NBA alpha via walkforward harness, then add BLEND_WEIGHTS[nba] + run_daily path.

- **2026-07-14 (Phase 4 complete)** — Backtest harness ran REAL 2023-25 data (7,289 games, free
  statsapi): held-out 2025 LL 0.6861 (alpha, current 0.54/20) vs 0.6904 (home-rate) vs 0.6931
  (coin) — the team-only alpha carries real out-of-sample signal. Promotion rule correctly did
  NOT trigger (grid-best +0.169% < 0.5% bar): constants KEPT, now evidence-backed. Isotonic
  (+0.25%, mild tail overconfidence) shipped, activate after live sample accrues. Blend w fit
  deferred until our own odds_snapshots accumulate (no free historical odds). Report artifact:
  docs/backtests/mlb-20260714.md. PUNCH LIST add: scripts/calibrate_models.py legacy template
  would CLOBBER the isotonic functions if rerun — update its template before any future use.
  Suite 596/596. PR #3 complete. Whole stack ready for post-break sequence (§8 runbook).

---

## 9. DEPLOYED — 2026-07-17

All three PRs merged to `main` in order and launchd installed on the Mac mini. The system is
now live and autonomous.

| Step | Result |
|---|---|
| T2.9 live dry-run | PASS (see Phase 2 note above) — 1 real bug found (explainer event-collision) and fixed same-day, commit `ad74c64` |
| PR #1 merge | `60661e1` — 2026-07-17 14:51 UTC |
| PR #2 merge | (retargeted to main) — 2026-07-17 14:52 UTC |
| PR #3 merge | (retargeted to main) — 2026-07-17 14:52 UTC |
| main suite (real checkout, real .venv) | 597/597 green |
| launchd install | 5/5 jobs bootstrapped — **fixed a gap found during deploy**: `install_launchd.sh`'s `LABELS` array (used by `--uninstall`/status) predated `com.amilli.close-capture.plist` and would have orphaned it on a future uninstall; added before running |

**Live schedule (this Mac, fixed-MST clock, EDT-period mapping active through ~Nov):**

| Job | Local time | ET target | Fires |
|---|---|---|---|
| com.amilli.picks-morning | 07:00 daily | 10:00 | run_daily.py |
| com.amilli.digest-noon | 09:00 daily | 12:00 | run_daily.py (safety-net digest) |
| com.amilli.autograde-nightly | 22:30 daily | 01:30 | scripts/auto_grade.py |
| com.amilli.close-capture | 15:45 daily | 18:45 | scripts/capture_closing.py |
| com.amilli.picks-f1 | Sat 13:00 | Sat 16:00 | run_daily.py (race weekends) |

Today's 07:00 window had already passed when installed (07:54 at install time) — first fully
unattended run is picks-morning tomorrow; digest-noon (09:00) and close-capture (15:45) both
fire later TODAY, giving same-day unattended validation. Reminder for ~early November: EST
period begins, add +1h to every Hour value per each plist's own header, re-run the installer.

**What's next:** watch the digest for a few days (≥95% of scheduled runs should produce one),
confirm first CLV rows once a pick both saves and closes, then Phase 5 (Optic Odds key →
UFC/tennis/props, soccer/totals models, NBA activation after October backtest, dashboard
rebuild) whenever there's appetite — nothing in Phase 5 blocks daily operation.
