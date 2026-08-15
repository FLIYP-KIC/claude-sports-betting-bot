# Boxscore Bullpen Harvest — Plan

**Status:** PLAN (not started)
**Date:** 2026-08-13
**Supersedes for fitting:** the Baseball Reference weekly snapshots in
[2026-08-09-mlb-park-bullpen-totals.md](2026-08-09-mlb-park-bullpen-totals.md) §B1.
Those remain the **production** source; this replaces them for **fitting only**.

---

## 1. Why

The BR snapshot path drops **18.6% of 2025 relief innings** (2,292 of 12,295)
as unsplittable multi-team rows, and the loss is biased — deadline moves
concentrate on good relievers going to contenders. Fitting `k_bullpen` on that
would produce a confident number with a fifth of the signal missing in a known
direction.

Boxscores have no such failure: every appearance is already attributed to the
team the pitcher actually threw for.

## 2. Feasibility — measured 2026-08-13, not estimated

| Fact | Measured |
|---|---|
| Completed regular-season games / season | **2,428** (2024) |
| 4 seasons (2023–2026) | **~9,712 games** |
| `statsapi.boxscore_data` per call | **0.35s** |
| Season enumeration via `schedule` | 25s per season |
| Harvest, throttled 0.2s | **~90 min, one time** |

Per-pitcher fields confirmed present: `inningsPitched` (thirds notation, e.g.
`"4.1"` — `pipeline.bullpen._parse_innings` already handles it), `earnedRuns`,
`strikeOuts`, `baseOnBalls`, `homeRuns`. Home and away pitchers arrive in
separate lists, so **team attribution is exact**.

`gamesStarted` is `None` in boxscores, but `pitchers[0]` is the starter —
verified against the schedule's own recorded starter (Ben Lively / Trevor
Rogers, game 746607).

This hits **MLB's own API**, not Baseball Reference. BR is the source that
rate-limited us; statsapi has been used throughout this project without
trouble. Throttle anyway.

## 3. Store raw appearances, not aggregates

```sql
CREATE TABLE reliever_appearances (
    game_id      INTEGER NOT NULL,
    game_date    TEXT    NOT NULL,
    season       INTEGER NOT NULL,
    team         TEXT    NOT NULL,   -- full name, pipeline convention
    pitcher_id   INTEGER NOT NULL,
    pitcher_name TEXT,
    is_starter   INTEGER NOT NULL,   -- pitchers[0] for that side
    innings      REAL    NOT NULL,   -- parsed thirds -> true innings
    earned_runs  REAL, walks REAL, strikeouts REAL, home_runs REAL,
    PRIMARY KEY (game_id, pitcher_id)
);
```

Raw appearances rather than pre-aggregated FIP, deliberately: the aggregation
window, the innings floor, and any future leverage weighting all become pure
local re-derivations instead of a 90-minute re-harvest. The primary key makes
the harvest idempotent.

Starters are stored too (`is_starter=1`) — they cost nothing extra and are
exactly what §B3 needs to finally fit `k_starter`, which has never been
walk-forward validated.

## 4. Work

**H1. Harvest script** — `scripts/harvest_boxscores.py`, modelled on
`backfill_bullpen.py`, which already proved the pattern: throttled, resumable
by skipping stored `game_id`s, per-season progress, hard stop on repeated
failure. Regular season only (`game_type == "R"`), completed games only.

**H2. Guards, each of which silently corrupts if missed:**
- **Position players pitching.** Common in blowouts and disastrous for FIP
  (a position player's inning is not bullpen quality). Exclude via the
  player's listed position, and **count the exclusions** — the drop-counter
  lesson from PR #4 applies.
- **Openers.** A reliever "starting" one inning ahead of a bulk pitcher is
  `pitchers[0]` and will be classed as a starter. This matches BR's `GS==0`
  convention, so the two sources stay comparable. Note it; do not silently
  reclassify.
- **Doubleheaders** — distinct `game_id`s, handled by the PK.
- **Suspended/resumed games** — may appear on two dates; the PK keeps one row.

**H3. Derivation** — `bullpen_fip_as_of(team, date)` aggregating appearances
strictly before `date`, reusing the existing FIP constant and innings floor.
Pure local computation, no network.

**H4. Validation — a falsifiable prediction, not a smoke test.**
Compare boxscore-derived team bullpen FIP against the BR snapshots already
stored for the same dates:
- **Pre-deadline dates: they should agree closely** (BR's loss is only a few
  percent there).
- **Post-deadline dates: they should diverge**, with boxscores showing the
  fuller picture.

If they agree everywhere, the harvest is not actually fixing the bias and
something is wrong. If they disagree *pre-deadline*, one of the two
implementations has a bug. Either outcome is informative; agreement everywhere
would mean this phase was unnecessary.

**H5. Fit** — extend `build_season_rows()` to join each game to
`bullpen_fip_as_of(team, game_date)` for both sides plus the starters' own
FIPs, then run `grid_search_full` and `should_promote_all_folds`.

## 5. What to expect from the fit

Per the power analysis in §B3, ~9,700 games sits in the noisiest band: `k_starter`
recoverable to roughly ±0.01, `k_bullpen` barely separable from its neighbours.
**The promotion rule will probably still refuse to move `k_bullpen`,** and that
remains the correct outcome.

The difference this harvest makes is that the refusal will mean *"the signal is
genuinely too weak to measure at this sample size"* rather than *"we could not
tell, because a fifth of the data was missing in a biased direction."* Those
are different findings, and only the first one is worth acting on.

## 6. Order

```
H1 harvest ──► H3 derive ──► H4 validate ──► H5 fit
      └─ H2 guards land with H1
```

Production is unaffected throughout: `pipeline/bullpen.py` and the daily
`bullpen_stats` capture keep running on the BR path, whose pre-deadline bias is
small. This is a fitting-data project, not a production change.

---

## OUTCOME — 2026-08-14

**H1–H5 complete. Phase B ships NO constant change.**

| Step | Result |
|---|---|
| H1 harvest | 9,100 games, 77,408 appearances, 2023–2026, 0 failures |
| H2 guards | 211 position-player innings excluded across four seasons |
| H3 derive | as-of-date bullpen + starter FIP, season-scoped, strictly `< date` |
| H4 validate | **CONFIRMED** — pre-deadline 0.085 vs post-deadline 0.150 runs (1.8×) |
| H5 fit | **KEEP CURRENT** — nothing promoted |

### The fit
```
k_starter  fitted [0.025, 0.015, 0.015]   shipped 0.035
k_bullpen  fitted [0.010, 0.000, 0.000]   shipped 0.020
held-out relative gains: 0.076%, 0.135%, 0.324%  (threshold 0.5%)
```
Every fold preferred the fitted values; none cleared the noise floor.

### What this phase actually bought

It did **not** achieve its stated goal. Read honestly:

- **Gained:** a reusable 77k-appearance dataset; starter FIP history that never
  existed; three real production bug fixes (cache crashing on DataFrames, drop
  counters lying on cache hits, whole-season 503 timeouts — which bit twice);
  and a definitive answer that bullpen signal is unmeasurable at 9,000 games.
- **Gained, unexpectedly:** first evidence on `k_starter`, live since Phase 2
  and never validated. All three folds want it LOWER than 0.035.
- **Not gained:** any improvement to live pricing. `bullpen_delta` is wired,
  tested, and deliberately dormant.

### Two bugs H4 caught that would have poisoned the fit

1. **No season filter** in H3 — summed every prior season (1,911.7 IP instead
   of 65.3 for one team in April 2026).
2. **A false alarm in the validator itself** — it compared two legitimately
   different methodologies and called the difference a bug. BR's `GS == 0`
   excludes swingmen's relief innings entirely; the harvest classifies each
   appearance by role. Neutralising that alone took disagreement 0.166 → 0.076.

The lesson worth keeping: the falsifiable prediction earned its cost. A smoke
test would have passed silently on leaked cross-season data.

### Open items this leaves

- **`k_starter` is probably too high.** Not promoted, but the error is
  asymmetric — too high produces MORE picks, some spurious. Re-fit as the
  sample grows.
- ~~**Calibration is not wired into live pricing.**~~ **DONE 2026-08-14** —
  see [2026-08-14-calibration-live-pricing.md](2026-08-14-calibration-live-pricing.md).
  The calibration stage now sits between alpha and blend. Two findings worth
  carrying forward: isotonic was REFUSED by the walk-forward (raw PAV went
  backwards on a held-out fold; ~2,400 training games is too few for a step
  function), and the Platt fit that replaced it measured the alpha's log-odds
  at ~43% too extreme — which is exactly the `k_starter` symptom below, now
  explained and corrected in one place. Do not also lower `k_starter`.
- **`pipeline/bullpen.py` (the BR path) is now redundant** for accuracy —
  boxscores have no traded-player bias and no rate-limit exposure. Retire it
  in a focused follow-up; it currently still feeds the daily capture.
