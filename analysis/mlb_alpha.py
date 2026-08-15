"""MLB v1 alpha model — the independent probability source for the blend.

Phase 2 of the Anchor + Alpha + Gate rebuild (T2.1, see
docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §3): log5 team
strength from statsapi standings (shrunk toward .500 for small samples), a
logit-space home-field shift, and a clamped starter-FIP adjustment.

Abstention contract: ``mlb_alpha_prob`` returns ``None`` — never a guess —
when team records or usable starter data are missing. Downstream,
``analysis.blend.logit_blend`` treats ``None`` as w=0 for that game: pure
market anchor, no divergence, no pick. "Never guess" is the data-integrity
property this module must preserve (risk register: statsapi schema drift).

ALL CONSTANTS ARE PROVISIONAL v1 HEURISTICS pending the Phase-4 walk-forward
fitting harness (plan §4, T4.1/T4.2). Do not hand-tune them; promotion
requires held-out log-loss evidence against the anchor-only baseline.

Design note (documented v1 choice): the pitcher FIP-gap delta is ADDITIVE in
probability space on top of the HFA-shifted log5 strength; the market/model
blend is the logit-space step and lives in analysis/blend.py. Phase 4 may
move the pitcher term into logit space if the backtest prefers it.
"""
from __future__ import annotations

import statsapi

from analysis.blend import logit, sigmoid

# ── v1 heuristic constants (provisional — see module docstring) ──────────────

HFA_HOME_PROB = 0.54            # baseline home-field advantage as a win prob
SHRINK_PRIOR_GAMES = 20         # pseudo-games of .500 ball mixed into W%
# UNFITTED HEURISTICS — both, still. Introduced in Phase 2 T2.1 explicitly as
# "v1 pending Phase-4 fit"; neither has ever been promoted by evidence.
#
# The H5 walk-forward fit (2026-08-14, 9,000 games, 3 folds) measured:
#     k_starter fitted [0.025, 0.015, 0.015]   vs 0.035 shipped
#     k_bullpen fitted [0.010, 0.000, 0.000]   vs 0.020 shipped
# Every fold preferred a SMALLER starter weight, but the held-out gains
# (0.076%, 0.135%, 0.324%) all sat inside the 0.5% noise floor, so
# should_promote_all_folds refused and nothing changed. Best estimate is
# ~0.02 +/- 0.01, which puts 0.035 just outside the plausible band rather
# than clearly refuted.
#
# Why this is not simply left alone: the error is ASYMMETRIC. Too high a k
# pushes the alpha further from the market, clearing the EV gate more often
# and producing MORE picks — some spurious. Under-weighting only costs missed
# bets. Do not hand-tune it; the fix the research report prescribes for
# systematic over-confidence is a calibration layer, not a tweaked
# coefficient (docs/research/README.md).
#
# RESOLVED 2026-08-14 — leave this constant alone. The calibration fit
# (docs/superpowers/plans/2026-08-14-calibration-live-pricing.md) measured the
# alpha's log-odds as ~43% too extreme overall (Platt slope a≈0.57, stable at
# 0.54-0.66 across four seasons, clearing the promotion floor on every fold).
# That is the same over-confidence H5 saw as "every fold wants a smaller k",
# and the calibration map corrects all of it at once. Lowering k_starter on
# top of a shipped map would double-correct.
PITCHER_K_PER_FIP_RUN = 0.035   # win-prob shift per run of starter FIP gap
BULLPEN_K_PER_FIP_RUN = 0.020   # same, for the relief corps (see bullpen_delta)
BULLPEN_DELTA_CLAMP = 0.04      # tighter than the starter clamp
PITCHER_DELTA_CLAMP = 0.06      # max |shift| the starter matchup may apply
MIN_STARTER_INNINGS = 20.0      # below this IP, season FIP is noise -> abstain

# log5 inputs and the final alpha are clamped so no single stat can push the
# model into delusional certainty territory.
_LOG5_INPUT_LO = 0.05
_LOG5_INPUT_HI = 0.95
_ALPHA_LO = 0.02
_ALPHA_HI = 0.98


# ── Pure math ─────────────────────────────────────────────────────────────────

def shrink_w_pct(w_pct: float, games_played: int) -> float:
    """Shrink a raw winning percentage toward .500 for small samples.

    Bayesian-style regression: mixes ``SHRINK_PRIOR_GAMES`` pseudo-games of
    .500 ball into the observed record, so a 6-1 April start doesn't read as
    an .857 team. Converges to the raw w_pct as games_played grows.
    """
    return (w_pct * games_played + 0.5 * SHRINK_PRIOR_GAMES) / (
        games_played + SHRINK_PRIOR_GAMES
    )


def team_strength_log5(home_w_pct: float, away_w_pct: float) -> float:
    """Bill James log5 head-to-head win probability for the home side.

    Inputs are expected to be pre-shrunk (see shrink_w_pct) and are clamped
    into [0.05, 0.95] here so degenerate records cannot produce a 0/1.
    """
    h = max(_LOG5_INPUT_LO, min(_LOG5_INPUT_HI, home_w_pct))
    a = max(_LOG5_INPUT_LO, min(_LOG5_INPUT_HI, away_w_pct))
    numerator = h * (1.0 - a)
    return numerator / (numerator + a * (1.0 - h))


def apply_hfa(p: float, hfa: float = HFA_HOME_PROB) -> float:
    """Shift a neutral-site win probability by home-field advantage.

    Works in logit space: ``sigmoid(logit(p) + logit(hfa))``, so hfa=0.5 is
    the exact identity and the shift is odds-proportional rather than a flat
    percentage-point bump that could push extreme p out of [0, 1].
    """
    return sigmoid(logit(p) + logit(hfa))


def pitcher_delta(home_fip: float, away_fip: float) -> float:
    """Win-probability shift from the starting-pitcher matchup.

    Lower FIP is better, so ``away_fip > home_fip`` (home has the better
    starter) yields a POSITIVE delta that helps the home side. Clamped to
    ±PITCHER_DELTA_CLAMP so one outlier FIP gap can't dominate the model.
    """
    delta = PITCHER_K_PER_FIP_RUN * (away_fip - home_fip)
    return max(-PITCHER_DELTA_CLAMP, min(PITCHER_DELTA_CLAMP, delta))


def bullpen_delta(home_fip: float, away_fip: float) -> float:
    """Win-probability shift from the relief-corps matchup.

    Same shape as pitcher_delta — a clamped, k-scaled difference — so a single
    fitting procedure covers both terms (plan §B3). Starters average ~5 1/3
    innings, so this covers roughly the other 40% of the game.

    BULLPEN_K_PER_FIP_RUN is initialised BELOW the starter's k because a
    bullpen's innings are split across many arms and leverage states, so a
    given FIP gap moves a game less than the same gap between starters. Both
    k values are placeholders until the walk-forward fit in §B3 — see the
    warning on PITCHER_K_PER_FIP_RUN.
    """
    delta = BULLPEN_K_PER_FIP_RUN * (away_fip - home_fip)
    return max(-BULLPEN_DELTA_CLAMP, min(BULLPEN_DELTA_CLAMP, delta))


def _bullpen_fip(bullpen: dict | None) -> float | None:
    """Extract a usable FIP, or None. Never raises on malformed input."""
    if not bullpen:
        return None
    value = bullpen.get("fip")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _pitcher_usable(pitcher: dict | None) -> bool:
    """True when a pitcher dict carries a trustworthy season FIP.

    Requires a non-None ``fip`` and at least MIN_STARTER_INNINGS innings.
    Missing keys, empty dicts, and unparseable innings all read as unusable —
    the caller abstains rather than guessing.
    """
    if not pitcher:
        return False
    if pitcher.get("fip") is None:  # covers both a missing key and fip=None
        return False
    try:
        innings = float(pitcher.get("innings") or 0.0)
    except (TypeError, ValueError):
        return False
    return innings >= MIN_STARTER_INNINGS


def mlb_alpha_prob(
    home_record: dict | None,
    away_record: dict | None,
    home_pitcher: dict | None,
    away_pitcher: dict | None,
    home_bullpen: dict | None = None,
    away_bullpen: dict | None = None,
) -> float | None:
    """Home win probability from team records + starter FIPs, or None (abstain).

    Args:
        home_record / away_record: ``{"w_pct": float, "gp": int}`` (see
            fetch_mlb_team_records). A missing/incomplete record => abstain.
        home_pitcher / away_pitcher: pitcher stat dicts as returned by
            pipeline.mlb.get_pitcher_stats — only ``fip`` and ``innings`` are
            read here. Falsy dict, missing/None fip, or innings below
            MIN_STARTER_INNINGS => abstain.

    Returns:
        Probability clamped to [0.02, 0.98], or None when abstaining.
    """
    if not home_record or not away_record:
        return None
    home_w, home_gp = home_record.get("w_pct"), home_record.get("gp")
    away_w, away_gp = away_record.get("w_pct"), away_record.get("gp")
    if home_w is None or home_gp is None or away_w is None or away_gp is None:
        return None
    if not _pitcher_usable(home_pitcher) or not _pitcher_usable(away_pitcher):
        return None

    home_strength = shrink_w_pct(float(home_w), int(home_gp))
    away_strength = shrink_w_pct(float(away_w), int(away_gp))
    p = apply_hfa(team_strength_log5(home_strength, away_strength))
    p = p + pitcher_delta(float(home_pitcher["fip"]), float(away_pitcher["fip"]))

    # Bullpen degrades to zero rather than abstaining — deliberately ASYMMETRIC
    # with the starter rule above. An unknown starter means an unknown matchup;
    # an unknown bullpen just means the model is back to what it was shipping
    # before this term existed. Abstaining here would turn a Baseball Reference
    # outage into a betting outage. Both sides are required, because a
    # DIFFERENCE term with one side missing would silently assume the other is
    # league-average.
    home_bp, away_bp = _bullpen_fip(home_bullpen), _bullpen_fip(away_bullpen)
    if home_bp is not None and away_bp is not None:
        p = p + bullpen_delta(home_bp, away_bp)

    return max(_ALPHA_LO, min(_ALPHA_HI, p))


# ── Standings fetch (statsapi) ───────────────────────────────────────────────

# Per-process memo cache, same convention as pipeline.mlb's pitcher cache.
# None = not fetched yet; a dict (possibly empty from a weird-but-non-raising
# payload) = cached. Exceptions are NOT cached so a transient statsapi hiccup
# can recover on the next call within the same run.
_RECORDS_CACHE: dict[str, dict] | None = None


def _clear_records_cache() -> None:
    """Force the next fetch to go upstream (test/ops hook).

    Standings are cached at two levels — the in-process memo below and the
    cross-process disk cache in fetch_mlb_team_records(). Both must be dropped
    or "force a refetch" silently wouldn't.
    """
    global _RECORDS_CACHE
    _RECORDS_CACHE = None
    try:
        from datetime import date as _date

        from pipeline.cache import _path_for

        _path_for(f"mlb_standings:{_date.today().isoformat()}").unlink(missing_ok=True)
    except Exception:
        pass


def _parse_standings(data: object) -> dict[str, dict]:
    """Map statsapi.standings_data() payload -> {full team name: record}.

    Expected shape: ``{div_id: {"teams": [{"name", "w", "l", ...}]}}``.
    Iterates defensively — malformed divisions/teams are skipped, never raised
    on, so one odd entry can't blank the whole league.
    """
    records: dict[str, dict] = {}
    if not isinstance(data, dict):
        return records
    for division in data.values():
        if not isinstance(division, dict):
            continue
        for team in division.get("teams", []) or []:
            if not isinstance(team, dict):
                continue
            name = team.get("name")
            try:
                wins = int(team.get("w"))
                losses = int(team.get("l"))
            except (TypeError, ValueError):
                continue
            games_played = wins + losses
            if not name or games_played <= 0:
                continue
            records[name] = {"w_pct": wins / games_played, "gp": games_played}
    return records


def fetch_mlb_team_records() -> dict[str, dict]:
    """Current-season records via statsapi standings, memo-cached per process.

    Returns ``{full team name: {"w_pct": float, "gp": int}}`` — names match
    The Odds API's full-name convention (e.g. "Detroit Tigers"). Returns
    ``{}`` on ANY failure (never raises): missing records simply make the
    alpha model abstain downstream.
    """
    global _RECORDS_CACHE
    if _RECORDS_CACHE is not None:
        return {name: dict(record) for name, record in _RECORDS_CACHE.items()}
    try:
        # Disk TTL cache on top of the in-process memo: picks-morning,
        # digest-noon, and close-capture are separate processes that would
        # otherwise each re-pull the same standings on the same day. Standings
        # move at most once a day, so a 6h TTL is conservative. Any cache
        # failure degrades to the live statsapi call (see pipeline/cache.py).
        from pipeline.cache import TTL_STANDINGS, cached_call
        from datetime import date as _date

        records = cached_call(
            f"mlb_standings:{_date.today().isoformat()}",
            TTL_STANDINGS,
            lambda: _parse_standings(statsapi.standings_data()),
        )
    except Exception:
        return {}
    if not records:
        return {}
    _RECORDS_CACHE = records
    return {name: dict(record) for name, record in records.items()}


def lookup_team_record(records: dict[str, dict], team_name: str) -> dict | None:
    """Find a team's record by exact, then unique case-insensitive substring match.

    The Odds API uses full names ("Detroit Tigers") that match statsapi
    standings names exactly, but this stays defensive: either string may
    contain the other. Ambiguous needles (e.g. "Sox") return None rather than
    guessing between teams.
    """
    if not records or not team_name:
        return None
    if team_name in records:
        return records[team_name]
    needle = str(team_name).strip().lower()
    if not needle:
        return None
    matches = [
        name
        for name in records
        if needle in name.lower() or name.lower() in needle
    ]
    if len(matches) == 1:
        return records[matches[0]]
    return None
