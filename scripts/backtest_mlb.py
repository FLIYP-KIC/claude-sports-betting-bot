"""Walk-forward MLB backtest — Phase 4 (T4.1 entrypoint + T4.2 constant fit).

Fetches historical MLB schedules/results via statsapi for the requested
seasons (default 2023-2025), reconstructs PRE-GAME inputs only, walks forward
day-by-day per season scoring the alpha probability against the actual
winner, and compares against constant baselines. Grid-fits HFA_HOME_PROB and
SHRINK_PRIOR_GAMES on TRAIN folds only, evaluates on the held-out later
season, and prints + writes a promotion recommendation to
docs/backtests/mlb-YYYYMMDD.md. REPORT-ONLY: this script never edits
analysis/mlb_alpha.py constants or config.BLEND_WEIGHTS.

════════════════════════════════════════════════════════════════════════════
V1 LIMITATION — TEAM-ONLY ALPHA (read before trusting any number below)

The live model (analysis/mlb_alpha.py) is shrink + log5 + HFA **plus a
starter-FIP delta**. Historical per-game starter assignments and their
season-to-date FIP are NOT reconstructable from simple statsapi calls (the
schedule endpoint's probable-pitcher hydration is only populated near game
time, and season stat lines are full-season aggregates — using them pre-game
would leak the future). This backtest therefore runs the TEAM-ONLY alpha:

    shrunk W%  ->  log5  ->  HFA logit shift        (no pitcher_delta term)

so it validates and fits the team-strength core only. The pitcher delta
(PITCHER_K_PER_FIP_RUN, PITCHER_DELTA_CLAMP) remains an unfitted v1
heuristic until a pitcher-aware history source lands (Phase 5 candidate).

Also NOT evaluated here, and NOT PENDING EITHER: the market blend weight w
(config.BLEND_WEIGHTS["mlb"]). Historical closing odds are not available from
any free source we ingest — the anchor cannot be reconstructed, so the blend
cannot be backtested. The alpha is evaluated STANDALONE against ignorance
baselines (p=0.5 and home-rate constants).

This file used to promise a w recommendation "once odds_snapshots accumulates
a few hundred rows". BOTH HALVES OF THAT WERE WRONG, and the correction is
recorded here so nobody re-derives it:

  - odds_snapshots records only games that BECAME PICKS, a sample selected on
    |p_final - anchor| — the exact quantity w controls. It can never fit w,
    at any size.
  - "a few hundred" was off by roughly 20x. Measured recovery of a planted
    effective weight needs thousands of graded games (see
    docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md §2).

w is now a documented judgement call, not deferred work. See config.py.
════════════════════════════════════════════════════════════════════════════

Network: ONLY at runtime through fetch_season_schedule (statsapi). Every
internal function takes plain data; tests inject synthetic season fixtures
and a fake fetch function (tests/test_backtest_mlb.py) — no test touches the
network.

Run manually (from repo root):
    source .venv/bin/activate && python scripts/backtest_mlb.py
    python scripts/backtest_mlb.py --seasons 2022 2023 2024 2025
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path
from typing import Callable

sys.path.insert(0, str(Path(__file__).parent.parent))

import statsapi

from analysis.calibration import apply_isotonic, fit_isotonic
from analysis.mlb_alpha import (
    BULLPEN_DELTA_CLAMP,
    HFA_HOME_PROB,
    PITCHER_DELTA_CLAMP,
    SHRINK_PRIOR_GAMES,
    apply_hfa,
    team_strength_log5,
)
from analysis.walkforward import Fold, brier, log_loss, season_folds

# ── T4.2 fitting spec ────────────────────────────────────────────────────────

# Grid per the Phase-4 plan: HFA 0.50..0.60 step 0.01, shrink {10, 20, 40}.
HFA_GRID: list[float] = [round(0.50 + 0.01 * i, 2) for i in range(11)]
SHRINK_GRID: list[int] = [10, 20, 40]

# Phase B (§B3): k grids for the starter and bullpen FIP terms. Both include
# 0.0 so "this term does not help" is a candidate the search can actually
# return, and both bracket the current hand-set values (starter 0.035, bullpen
# 0.020) so the fit can move them in either direction.
#
# STATISTICAL POWER — measured, read before trusting a fitted k.
# Recovery test on synthetic games with a KNOWN planted k (0.045 / 0.030),
# three seeds each:
#     n= 4,000  k_starter [0.055, 0.045, 0.055]   k_bullpen [0.02, 0.03, 0.04]
#     n=12,000  k_starter [0.045, 0.045, 0.055]   k_bullpen [0.04, 0.03, 0.03]
#     n=40,000  k_starter [0.045, 0.045, 0.045]   k_bullpen [0.04, 0.03, 0.03]
# The search is correct — it converges on the truth — but binary outcomes make
# the log-loss surface flat in k, so it takes a LOT of games. 2023-2025 is
# ~7,300 regular-season games and 2026-to-date adds ~2,000, which puts the real
# fit in the noisiest band above: k_starter recoverable to roughly +/-0.01,
# k_bullpen barely separable from its neighbours.
# Expect should_promote_all_folds to REFUSE to move k_bullpen off its default.
# That is the guard working, not a failure — a k fitted from noise would look
# exactly like a k fitted from signal in the digest.
K_STARTER_GRID: list[float] = [0.0, 0.015, 0.025, 0.035, 0.045, 0.055]
K_BULLPEN_GRID: list[float] = [0.0, 0.010, 0.020, 0.030, 0.040]

# Promotion rule (report-only): recommend changing the live constants iff the
# grid-fit combo beats the current constants by MORE than 0.5% relative
# held-out log loss. Anything smaller is noise at these sample sizes.
PROMOTION_MIN_REL_IMPROVEMENT = 0.005

# Final-prob clamp — mirrors analysis.mlb_alpha's _ALPHA_LO/_ALPHA_HI so the
# backtested team-only alpha lives in the same numeric range as the live one.
ALPHA_CLAMP_LO = 0.02
ALPHA_CLAMP_HI = 0.98

DEFAULT_SEASONS = [2023, 2024, 2025]
DEFAULT_TRAIN_SEASONS = 2
DEFAULT_EMBARGO_DAYS = 0  # seasons sit months apart; embargo is a safety knob

CALIBRATION_BINS = 5

REPORT_DIR = Path(__file__).parent.parent / "docs" / "backtests"

# statsapi detailedState prefixes that mean "this game finished with a real
# result" (same family pipeline/mlb.py and scripts/auto_grade.py key on).
_FINAL_STATUS_PREFIXES = ("Final", "Game Over", "Completed Early")


# ── Fetch (NETWORK — runtime only, injectable everywhere below) ─────────────

def fetch_season_schedule(season: int) -> list[dict]:
    """One season of MLB games via statsapi.schedule. NETWORK CALL.

    March 1 - November 30 covers every regular-season game (international
    openers start mid-March; the World Series ends early November). Returns
    raw statsapi game dicts; build_season_rows does all filtering.

    Fetched MONTH BY MONTH. statsapi.schedule applies heavy default hydration
    (decisions, probablePitcher, linescore, broadcasts, media, seriesStatus)
    that none of this uses, and a whole-season request is large enough to time
    out — "503 Server Error: first byte timeout" killed both the boxscore
    harvest and the first fit run. Small requests, and one bad month costs a
    month rather than the season.
    """
    games: list[dict] = []
    seen: set = set()
    for month in range(3, 12):
        last = 31 if month in (3, 5, 7, 8, 10, 12) else 30
        chunk = None
        for attempt in range(3):
            try:
                chunk = statsapi.schedule(
                    start_date=f"{month:02d}/01/{season}",
                    end_date=f"{month:02d}/{last}/{season}",
                ) or []
                break
            except Exception:
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
        for g in chunk or []:
            gid = g.get("game_id")
            if gid in seen:                       # month boundaries can overlap
                continue
            seen.add(gid)
            games.append(g)
    return games


# ── Row construction: pre-game inputs only ───────────────────────────────────

def _coerce_int(value) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def build_season_rows(games: list[dict], season: int) -> list[dict]:
    """Regular-season finals -> chronological rows with PRE-GAME records.

    Walks the season's completed games in chronological order, tracking each
    team's cumulative W/L as results happen. Each emitted row carries the
    records BOTH teams held BEFORE that game — the exact information the live
    alpha would have had pre-game — plus the realized outcome:

        {"date", "season", "home_team", "away_team",
         "home_wins", "home_losses", "away_wins", "away_losses",
         "home_win": 0|1}

    Filters: game_type == "R" only (no spring training, All-Star, or
    postseason — postseason HFA and roster dynamics differ); final statuses
    only; ties and unparseable scores skipped; duplicate game_ids skipped
    (suspended games can appear on both their original and resume dates —
    the first chronological occurrence wins, an accepted approximation).
    Ordering uses scheduled game_datetime, which approximates completion
    order; a suspended game finished days later is counted at its original
    slot (rare enough to be noise at season scale).
    """
    finals = []
    for game in games:
        if not isinstance(game, dict):
            continue
        if str(game.get("game_type", "")) != "R":
            continue
        if not str(game.get("status", "")).startswith(_FINAL_STATUS_PREFIXES):
            continue
        home = game.get("home_name")
        away = game.get("away_name")
        home_score = _coerce_int(game.get("home_score"))
        away_score = _coerce_int(game.get("away_score"))
        if not home or not away or home_score is None or away_score is None:
            continue
        if home_score == away_score:  # rare called ties carry no W/L signal
            continue
        finals.append(game)

    finals.sort(key=lambda g: (
        str(g.get("game_date", "")),
        str(g.get("game_datetime", "")),
        str(g.get("game_id", "")),
    ))

    rows: list[dict] = []
    records: dict[str, list[int]] = {}  # team -> [wins, losses]
    seen_ids: set = set()
    for game in finals:
        game_id = game.get("game_id")
        if game_id is not None and game_id in seen_ids:
            continue
        if game_id is not None:
            seen_ids.add(game_id)

        home, away = game["home_name"], game["away_name"]
        home_score = _coerce_int(game.get("home_score"))
        away_score = _coerce_int(game.get("away_score"))
        home_rec = records.setdefault(home, [0, 0])
        away_rec = records.setdefault(away, [0, 0])

        rows.append({
            "date": str(game.get("game_date", "")),
            "season": season,
            "home_team": home,
            "away_team": away,
            "home_wins": home_rec[0],
            "home_losses": home_rec[1],
            "away_wins": away_rec[0],
            "away_losses": away_rec[1],
            "home_win": 1 if home_score > away_score else 0,
        })

        home_won = home_score > away_score
        home_rec[0 if home_won else 1] += 1
        away_rec[1 if home_won else 0] += 1
    return rows


# ── Team-only alpha (see module-docstring limitation) ────────────────────────

def shrunk_strength(wins: int, losses: int, prior_games: float) -> float:
    """W% shrunk toward .500 with ``prior_games`` pseudo-games of .500 ball.

    Same formula as analysis.mlb_alpha.shrink_w_pct, but parameterized on the
    prior (that function hard-reads the module constant, which is exactly
    what the T4.2 grid needs to vary) and expressed in raw wins/losses so a
    0-0 opening-day record cleanly yields 0.5 instead of 0/0.
    """
    denominator = wins + losses + prior_games
    if denominator <= 0:
        return 0.5
    return (wins + 0.5 * prior_games) / denominator


def alpha_prob_team_only(
    row: dict,
    hfa: float = HFA_HOME_PROB,
    shrink_prior: float = SHRINK_PRIOR_GAMES,
) -> float:
    """Home win probability from pre-game records: shrink -> log5 -> HFA.

    The live model's pitcher_delta term is deliberately absent (module
    docstring). Reuses analysis.mlb_alpha's own log5 and logit-space HFA so
    the backtest exercises the production math, and clamps into the same
    [0.02, 0.98] window.
    """
    home = shrunk_strength(row["home_wins"], row["home_losses"], shrink_prior)
    away = shrunk_strength(row["away_wins"], row["away_losses"], shrink_prior)
    p = apply_hfa(team_strength_log5(home, away), hfa)
    return max(ALPHA_CLAMP_LO, min(ALPHA_CLAMP_HI, p))


def alpha_prob_full(
    row: dict,
    hfa: float = HFA_HOME_PROB,
    shrink_prior: float = SHRINK_PRIOR_GAMES,
    k_starter: float = 0.0,
    k_bullpen: float = 0.0,
) -> float:
    """Team strength plus optional starter and bullpen FIP terms.

    Extends alpha_prob_team_only rather than replacing it: rows built before
    Phase B carry no FIP fields, and those must keep scoring exactly as they
    did — otherwise the 2023-2025 baseline the promotion rule compares against
    would silently shift under it.

    A term contributes only when BOTH sides are present. A difference term with
    one side missing would quietly treat the unknown side as league-average,
    which is an assumption the caller never made.

    Deltas are applied in probability space and clamped identically to
    analysis.mlb_alpha, so a promoted k transfers to production unchanged.
    """
    p = alpha_prob_team_only(row, hfa, shrink_prior)

    home_sp, away_sp = row.get("home_sp_fip"), row.get("away_sp_fip")
    if k_starter and home_sp is not None and away_sp is not None:
        delta = k_starter * (float(away_sp) - float(home_sp))
        p += max(-PITCHER_DELTA_CLAMP, min(PITCHER_DELTA_CLAMP, delta))

    home_bp, away_bp = row.get("home_bp_fip"), row.get("away_bp_fip")
    if k_bullpen and home_bp is not None and away_bp is not None:
        delta = k_bullpen * (float(away_bp) - float(home_bp))
        p += max(-BULLPEN_DELTA_CLAMP, min(BULLPEN_DELTA_CLAMP, delta))

    return max(ALPHA_CLAMP_LO, min(ALPHA_CLAMP_HI, p))


# ── Scoring ──────────────────────────────────────────────────────────────────

def _outcomes(rows: list[dict]) -> list[int]:
    return [int(row["home_win"]) for row in rows]


def score_alpha(rows: list[dict], hfa: float, shrink_prior: float) -> dict:
    """log loss + Brier of the team-only alpha over ``rows``."""
    probs = [alpha_prob_team_only(row, hfa, shrink_prior) for row in rows]
    outcomes = _outcomes(rows)
    return {"n": len(rows), "log_loss": log_loss(probs, outcomes), "brier": brier(probs, outcomes)}


def score_constant(rows: list[dict], p: float) -> dict:
    """log loss + Brier of a constant-probability baseline over ``rows``."""
    outcomes = _outcomes(rows)
    probs = [p] * len(outcomes)
    return {"n": len(rows), "log_loss": log_loss(probs, outcomes), "brier": brier(probs, outcomes)}


def home_win_rate(rows: list[dict]) -> float:
    """Observed home win rate; 0.5 on empty input."""
    if not rows:
        return 0.5
    return sum(_outcomes(rows)) / len(rows)


def grid_search(
    train_rows: list[dict],
    hfa_grid: list[float] = HFA_GRID,
    shrink_grid: list[int] = SHRINK_GRID,
) -> dict:
    """Best (hfa, shrink_prior) by TRAIN log loss. Deterministic: first-found
    wins ties, iterating hfa-major then shrink, so repeat runs agree."""
    best: dict | None = None
    for hfa in hfa_grid:
        for shrink_prior in shrink_grid:
            ll = score_alpha(train_rows, hfa, shrink_prior)["log_loss"]
            if best is None or ll < best["train_log_loss"]:
                best = {"hfa": hfa, "shrink_prior": shrink_prior, "train_log_loss": ll}
    if best is None:  # empty grids are a programming error, not a data state
        raise ValueError("grid_search requires non-empty hfa/shrink grids")
    return best


def score_alpha_full(rows: list[dict], hfa: float, shrink_prior: float,
                     k_starter: float, k_bullpen: float) -> dict:
    """log loss + Brier of the FIP-aware alpha over ``rows``."""
    probs = [alpha_prob_full(r, hfa, shrink_prior, k_starter, k_bullpen) for r in rows]
    outcomes = _outcomes(rows)
    return {"n": len(rows), "log_loss": log_loss(probs, outcomes),
            "brier": brier(probs, outcomes)}


def grid_search_full(
    train_rows: list[dict],
    hfa_grid: list[float] = HFA_GRID,
    shrink_grid: list[int] = SHRINK_GRID,
    k_starter_grid: list[float] = K_STARTER_GRID,
    k_bullpen_grid: list[float] = K_BULLPEN_GRID,
) -> dict:
    """Best (hfa, shrink_prior, k_starter, k_bullpen) by TRAIN log loss.

    Deterministic: first-found wins ties, iterating hfa -> shrink -> k_starter
    -> k_bullpen. Both k grids lead with 0.0, so when a term cannot help — or
    the rows carry no FIPs at all — the search returns the term switched OFF
    rather than an arbitrary value that merely ties.

    This is a 4-D search over three seasons of folds and it WILL find
    something. Nothing here promotes anything; see should_promote_all_folds.
    """
    if not hfa_grid or not shrink_grid or not k_starter_grid or not k_bullpen_grid:
        raise ValueError("grid_search_full requires non-empty grids")

    best: dict | None = None
    for hfa in hfa_grid:
        for shrink_prior in shrink_grid:
            for k_sp in k_starter_grid:
                for k_bp in k_bullpen_grid:
                    ll = score_alpha_full(train_rows, hfa, shrink_prior, k_sp, k_bp)["log_loss"]
                    if best is None or ll < best["train_log_loss"]:
                        best = {"hfa": hfa, "shrink_prior": shrink_prior,
                                "k_starter": k_sp, "k_bullpen": k_bp,
                                "train_log_loss": ll}
    return best  # type: ignore[return-value]


def should_promote_all_folds(
    per_fold: list[dict],
    min_rel_improvement: float = PROMOTION_MIN_REL_IMPROVEMENT,
) -> bool:
    """Promote only if the candidate beats the incumbent on EVERY held-out fold.

    The plan's guard against 4-D overfit (§B3). Averaging held-out log loss
    lets one lucky fold carry a candidate that is worse everywhere else, which
    is exactly the failure a 4-D grid over ~7,000 games invites. Requiring
    every fold makes a spurious win far less likely to survive.

    Empty input is False, not vacuously True: "no folds were evaluated" must
    never read as "the candidate passed".
    """
    if not per_fold:
        return False
    return all(
        should_promote(f["current_ll"], f["candidate_ll"], min_rel_improvement)
        for f in per_fold
    )


def should_promote(
    current_ll: float,
    candidate_ll: float,
    min_rel_improvement: float = PROMOTION_MIN_REL_IMPROVEMENT,
) -> bool:
    """Promotion rule: candidate must beat current held-out log loss by MORE
    than ``min_rel_improvement`` (relative). Report-only — the caller prints
    a recommendation; nobody auto-edits constants."""
    if current_ll <= 0.0:
        return False
    return (current_ll - candidate_ll) / current_ll > min_rel_improvement


def calibration_table(
    probs: list[float],
    outcomes: list[int],
    n_bins: int = CALIBRATION_BINS,
) -> list[dict]:
    """Quantile-binned predicted-vs-observed table (T4.3 report integration).

    Quantile bins (near-equal counts) rather than fixed-width [0,1] bins:
    team-only alpha probabilities cluster in roughly 0.35-0.70, so fixed
    bins would leave the tails empty and pile everything into one bucket.
    Returns up to ``n_bins`` dicts: {"n", "p_lo", "p_hi", "mean_pred",
    "obs_rate"}, ascending in predicted probability.
    """
    if len(probs) != len(outcomes):
        raise ValueError("probs and outcomes must be the same length")
    pairs = sorted(zip(probs, outcomes), key=lambda pair: pair[0])
    total = len(pairs)
    table: list[dict] = []
    for i in range(n_bins):
        chunk = pairs[(i * total) // n_bins:((i + 1) * total) // n_bins]
        if not chunk:
            continue
        chunk_probs = [p for p, _ in chunk]
        chunk_outcomes = [y for _, y in chunk]
        table.append({
            "n": len(chunk),
            "p_lo": min(chunk_probs),
            "p_hi": max(chunk_probs),
            "mean_pred": sum(chunk_probs) / len(chunk),
            "obs_rate": sum(chunk_outcomes) / len(chunk),
        })
    return table


# ── Orchestration (pure given an injected fetch function) ────────────────────

def run_backtest(
    seasons: list[int] = DEFAULT_SEASONS,
    train_seasons: int = DEFAULT_TRAIN_SEASONS,
    embargo_days: int = DEFAULT_EMBARGO_DAYS,
    fetch_fn: Callable[[int], list[dict]] = fetch_season_schedule,
) -> dict:
    """Fetch -> rows -> folds -> per-season scores -> grid fit -> verdict.

    Everything after ``fetch_fn`` is deterministic pure math. Raises
    ValueError when the data cannot form a single walk-forward fold (fewer
    than train_seasons + 1 seasons with usable games).
    """
    rows_by_season: dict[int, list[dict]] = {}
    for season in sorted(set(seasons)):
        rows_by_season[season] = build_season_rows(fetch_fn(season), season)

    all_rows = [row for rows in rows_by_season.values() for row in rows]
    folds = season_folds(all_rows, train_seasons=train_seasons, embargo_days=embargo_days)
    if not folds:
        raise ValueError(
            f"need at least {train_seasons + 1} seasons with games to form a "
            f"walk-forward fold; got usable rows for "
            f"{[s for s, r in rows_by_season.items() if r]}"
        )

    # Per-season descriptive table: alpha at CURRENT constants (a priori
    # heuristics, so no fitting leakage) vs p=0.5 vs that season's own home
    # rate (an in-hindsight "oracle" constant — the strongest constant
    # baseline, labeled as such in the report).
    per_season = []
    for season, rows in sorted(rows_by_season.items()):
        if not rows:
            continue
        rate = home_win_rate(rows)
        per_season.append({
            "season": season,
            "n": len(rows),
            "home_rate": rate,
            "baseline_half": score_constant(rows, 0.5),
            "baseline_home_rate": score_constant(rows, rate),
            "alpha_current": score_alpha(rows, HFA_HOME_PROB, SHRINK_PRIOR_GAMES),
        })
    overall_rows = [row for entry in per_season for row in rows_by_season[entry["season"]]]
    overall = {
        "n": len(overall_rows),
        "home_rate": home_win_rate(overall_rows),
        "baseline_half": score_constant(overall_rows, 0.5),
        "baseline_home_rate": score_constant(overall_rows, home_win_rate(overall_rows)),
        "alpha_current": score_alpha(overall_rows, HFA_HOME_PROB, SHRINK_PRIOR_GAMES),
    }

    # T4.2: per-fold grid fit on TRAIN only, evaluated on the held-out season.
    fold_results = [_evaluate_fold(fold) for fold in folds]

    # Promotion verdict comes from the FINAL fold — the most recent held-out
    # season, closest to the regime the live model faces.
    final = fold_results[-1]
    promote = should_promote(
        final["alpha_current"]["log_loss"], final["alpha_best"]["log_loss"]
    )

    return {
        "seasons": sorted(rows_by_season),
        "train_seasons": train_seasons,
        "embargo_days": embargo_days,
        "per_season": per_season,
        "overall": overall,
        "folds": fold_results,
        "promote": promote,
        "current_constants": {"hfa": HFA_HOME_PROB, "shrink_prior": SHRINK_PRIOR_GAMES},
    }


def _evaluate_fold(fold: Fold) -> dict:
    """Grid-fit on the fold's train rows; score everything on its test rows."""
    best = grid_search(fold.train_rows)
    train_rate = home_win_rate(fold.train_rows)

    # T4.3 integration: isotonic fitted on TRAIN alpha probs (current
    # constants), applied to TEST probs — pure out-of-sample calibration.
    train_probs = [alpha_prob_team_only(r) for r in fold.train_rows]
    test_probs = [alpha_prob_team_only(r) for r in fold.test_rows]
    test_outcomes = _outcomes(fold.test_rows)
    breakpoints = fit_isotonic(train_probs, _outcomes(fold.train_rows))
    iso_test_probs = [apply_isotonic(p, breakpoints) for p in test_probs]

    return {
        "test_season": fold.test_season,
        "train_seasons": list(fold.train_seasons),
        "n_train": len(fold.train_rows),
        "n_test": len(fold.test_rows),
        "best": best,
        "train_home_rate": train_rate,
        "baseline_half": score_constant(fold.test_rows, 0.5),
        "baseline_train_home_rate": score_constant(fold.test_rows, train_rate),
        "alpha_current": score_alpha(fold.test_rows, HFA_HOME_PROB, SHRINK_PRIOR_GAMES),
        "alpha_best": score_alpha(fold.test_rows, best["hfa"], best["shrink_prior"]),
        "isotonic": {
            "breakpoints": len(breakpoints),
            "log_loss": log_loss(iso_test_probs, test_outcomes),
            "brier": brier(iso_test_probs, test_outcomes),
        },
        "calibration_bins": calibration_table(test_probs, test_outcomes),
    }


# ── Report rendering ─────────────────────────────────────────────────────────

def _fmt(value: float) -> str:
    return f"{value:.4f}"


def build_report(results: dict) -> str:
    """Render the full markdown report (also printed to stdout by main)."""
    current = results["current_constants"]
    lines = [
        f"# MLB walk-forward backtest — {date.today().isoformat()}",
        "",
        f"Seasons: {results['seasons']} · train window: {results['train_seasons']} "
        f"season(s) · embargo: {results['embargo_days']} day(s)",
        "",
        "## LIMITATION: TEAM-ONLY alpha",
        "",
        "This backtest runs shrink + log5 + HFA **without the starter-FIP "
        "delta** — historical per-game starter assignments and their "
        "season-to-date FIP are not reconstructable from simple statsapi "
        "calls (full-season stat lines would leak the future). Results "
        "validate the team-strength core only; the pitcher term "
        "(PITCHER_K_PER_FIP_RUN, PITCHER_DELTA_CLAMP) stays an unfitted v1 "
        "heuristic.",
        "",
        "Blend weight w is NOT evaluated here and is NOT pending: historical "
        "closing odds are unavailable, so the market anchor cannot be "
        "reconstructed and this harness can never speak to w. The alpha is "
        "scored standalone vs ignorance baselines. w was CLOSED as a "
        "judgement call on 2026-08-15 — odds_snapshots cannot fit it (it "
        "records only games that became picks, a sample selected on the very "
        "quantity w controls), and the power needed is thousands of "
        "market-anchored graded games, not the 'few hundred' this section "
        "used to promise.",
        "",
        "## Per-season scores (alpha at current constants "
        f"HFA={current['hfa']}, shrink={current['shrink_prior']})",
        "",
        "Lower is better. log(2) ≈ 0.6931 is the coin-flip log loss; 0.25 is "
        "the coin-flip Brier. 'Home-rate' is that season's own home win rate "
        "used as a constant — an in-hindsight oracle baseline.",
        "",
        "| Season | Games | Home rate | LL 0.5 | LL home-rate | LL alpha | "
        "Brier 0.5 | Brier home-rate | Brier alpha |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for entry in results["per_season"] + [dict(results["overall"], season="**Overall**")]:
        lines.append(
            f"| {entry['season']} | {entry['n']} | {entry['home_rate']:.3f} "
            f"| {_fmt(entry['baseline_half']['log_loss'])} "
            f"| {_fmt(entry['baseline_home_rate']['log_loss'])} "
            f"| {_fmt(entry['alpha_current']['log_loss'])} "
            f"| {_fmt(entry['baseline_half']['brier'])} "
            f"| {_fmt(entry['baseline_home_rate']['brier'])} "
            f"| {_fmt(entry['alpha_current']['brier'])} |"
        )

    lines += ["", "## Held-out evaluation (T4.2 grid fit on train folds only)", ""]
    for fold in results["folds"]:
        best = fold["best"]
        current_ll = fold["alpha_current"]["log_loss"]
        best_ll = fold["alpha_best"]["log_loss"]
        rel = (current_ll - best_ll) / current_ll if current_ll > 0 else 0.0
        lines += [
            f"### Test season {fold['test_season']} "
            f"(train: {fold['train_seasons']}, n_train={fold['n_train']}, "
            f"n_test={fold['n_test']})",
            "",
            f"Grid best on train: HFA={best['hfa']}, shrink={best['shrink_prior']} "
            f"(train LL {_fmt(best['train_log_loss'])})",
            "",
            "| Model | Held-out LL | Held-out Brier |",
            "|---|---|---|",
            f"| p=0.5 baseline | {_fmt(fold['baseline_half']['log_loss'])} "
            f"| {_fmt(fold['baseline_half']['brier'])} |",
            f"| Train home-rate ({fold['train_home_rate']:.3f}) constant "
            f"| {_fmt(fold['baseline_train_home_rate']['log_loss'])} "
            f"| {_fmt(fold['baseline_train_home_rate']['brier'])} |",
            f"| Alpha current (HFA={current['hfa']}, shrink={current['shrink_prior']}) "
            f"| {_fmt(current_ll)} | {_fmt(fold['alpha_current']['brier'])} |",
            f"| Alpha grid-best (HFA={best['hfa']}, shrink={best['shrink_prior']}) "
            f"| {_fmt(best_ll)} | {_fmt(fold['alpha_best']['brier'])} |",
            "",
            f"Grid-best vs current on held-out LL: {rel:+.3%} "
            f"(promotion needs > {PROMOTION_MIN_REL_IMPROVEMENT:.1%})",
            "",
            f"Isotonic (fit on train, applied to test): "
            f"{fold['isotonic']['breakpoints']} breakpoints, "
            f"LL {_fmt(fold['isotonic']['log_loss'])}, "
            f"Brier {_fmt(fold['isotonic']['brier'])} "
            f"(raw alpha LL {_fmt(current_ll)})",
            "",
            "Calibration, held-out season (quantile bins, raw alpha at "
            "current constants):",
            "",
            "| Bin | n | Predicted range | Mean predicted | Observed |",
            "|---|---|---|---|---|",
        ]
        for i, bin_ in enumerate(fold["calibration_bins"], start=1):
            lines.append(
                f"| {i} | {bin_['n']} | {bin_['p_lo']:.3f}-{bin_['p_hi']:.3f} "
                f"| {bin_['mean_pred']:.3f} | {bin_['obs_rate']:.3f} |"
            )
        lines.append("")

    final = results["folds"][-1]
    best = final["best"]
    lines += ["## Verdict", ""]
    if results["promote"]:
        lines += [
            f"**PROMOTE (recommendation only):** grid-fit HFA={best['hfa']}, "
            f"shrink={best['shrink_prior']} beat the current constants "
            f"(HFA={current['hfa']}, shrink={current['shrink_prior']}) by more "
            f"than {PROMOTION_MIN_REL_IMPROVEMENT:.1%} relative held-out log "
            f"loss on {final['test_season']}. Update analysis/mlb_alpha.py "
            "constants MANUALLY after review — this script never edits code.",
        ]
    else:
        lines += [
            f"**KEEP current constants** (HFA={current['hfa']}, "
            f"shrink={current['shrink_prior']}): the grid-fit combo did not "
            f"beat them by more than {PROMOTION_MIN_REL_IMPROVEMENT:.1%} "
            f"relative held-out log loss on {final['test_season']}. "
            "No change recommended.",
        ]
    lines += [
        "",
        "config.BLEND_WEIGHTS['mlb']: NOT DEFERRED — CLOSED as a judgement "
        "call (2026-08-15). This backtest has no market anchor and so can "
        "never speak to w; the power to fit it needs thousands of "
        "market-anchored graded games. Live w*a = 0.127 sits inside the band "
        "the evidence cannot distinguish. Do not raise w on this report, and "
        "do not open a task to fit it. See config.py and "
        "docs/superpowers/plans/2026-08-15-blend-weight-joint-fit.md.",
        "",
    ]
    return "\n".join(lines)


def write_report(text: str, out_dir: Path = REPORT_DIR) -> Path:
    """Write the report to <out_dir>/mlb-YYYYMMDD.md, creating dirs as needed."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"mlb-{date.today().strftime('%Y%m%d')}.md"
    path.write_text(text)
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seasons", nargs="+", type=int, default=DEFAULT_SEASONS,
                        help="seasons to fetch, oldest first (default: 2023 2024 2025)")
    parser.add_argument("--train-seasons", type=int, default=DEFAULT_TRAIN_SEASONS,
                        help="seasons per training window (default: 2)")
    parser.add_argument("--embargo-days", type=int, default=DEFAULT_EMBARGO_DAYS,
                        help="embargo days before each test season (default: 0)")
    parser.add_argument("--out-dir", type=Path, default=REPORT_DIR,
                        help="report directory (default: docs/backtests)")
    args = parser.parse_args(argv)

    print(f"Fetching {len(args.seasons)} season(s) from statsapi — network calls…")
    results = run_backtest(
        seasons=args.seasons,
        train_seasons=args.train_seasons,
        embargo_days=args.embargo_days,
    )
    report = build_report(results)
    print()
    print(report)
    path = write_report(report, args.out_dir)
    print(f"Report written: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
