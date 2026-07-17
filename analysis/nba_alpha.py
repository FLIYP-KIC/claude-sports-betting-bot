"""NBA v1 alpha model — the independent probability source for the blend.

Phase 4 of the Anchor + Alpha + Gate rebuild (T4.4, see
docs/superpowers/plans/2026-07-12-anchor-alpha-gate-rebuild.md §4): log5 team
strength from nba_api season records (shrunk toward .500 for small samples),
a logit-space home-court shift, a clamped season net-rating adjustment, and a
back-to-back rest penalty (pipeline.nba.NBAGame supplies the b2b flags).

NOT WIRED INTO THE LIVE PATH YET — by design. ``config.BLEND_WEIGHTS`` has no
"nba" key and ``run_daily.py`` has no deterministic NBA path; an absent blend
weight means w=0, so the gate sees pure market anchor and emits no NBA picks.
Activation (BLEND_WEIGHTS["nba"] + run_daily wiring) happens at October
season start, only after the Phase-4 walk-forward backtest validates these
constants (plan §12 governance: promotion requires held-out log-loss
evidence against the anchor-only baseline).

Abstention contract: ``nba_alpha_prob`` returns ``None`` — never a guess —
when team records are missing, either team has fewer than MIN_GAMES_PLAYED
games (early-season records are noise), or either season net rating is
unavailable. Downstream, ``analysis.blend.logit_blend`` treats ``None`` as
w=0 for that game: pure market anchor, no divergence, no pick. "Never guess"
is the data-integrity property this module must preserve.

ALL CONSTANTS ARE PROVISIONAL v1 HEURISTICS pending the Phase-4 walk-forward
fitting harness (plan §4, T4.1/T4.2). Do not hand-tune them; promotion
requires held-out log-loss evidence against the anchor-only baseline.

Design note (documented v1 choice, mirroring analysis/mlb_alpha.py): the
net-rating and back-to-back deltas are ADDITIVE in probability space on top
of the HFA-shifted log5 strength; the market/model blend is the logit-space
step and lives in analysis/blend.py. Phase 4 may move these terms into logit
space if the backtest prefers it.
"""
from __future__ import annotations

from datetime import date

# Shared sport-agnostic pure math — imported from the MLB alpha (the Phase-2
# template this module mirrors) rather than duplicated. log5 is parameter-free
# and apply_hfa takes the HFA as an argument, so both transfer to NBA as-is.
from analysis.mlb_alpha import apply_hfa, team_strength_log5
from analysis.mlb_alpha import lookup_team_record as _lookup_shared

# ── v1 heuristic constants (provisional — see module docstring) ──────────────

HFA_HOME_PROB = 0.60            # NBA home-court edge runs larger than MLB's
SHRINK_PRIOR_GAMES = 15         # pseudo-games of .500 ball mixed into W%
B2B_PENALTY = 0.035             # win-prob deduction for the back-to-back side
NET_RATING_K = 0.025            # win-prob shift per point of net-rating gap
NET_RATING_CLAMP = 0.12         # max |shift| the net-rating gap may apply
MIN_GAMES_PLAYED = 10           # below this GP, season records are noise -> abstain

# The final alpha is clamped so no stat stack can push the model into
# delusional certainty territory (same bounds as the MLB alpha).
_ALPHA_LO = 0.02
_ALPHA_HI = 0.98

_SEASON_START_MONTH = 10        # NBA seasons tip off in October


# ── Pure math ─────────────────────────────────────────────────────────────────

def shrink_w_pct(w_pct: float, games_played: int) -> float:
    """Shrink a raw winning percentage toward .500 for small samples.

    Same Bayesian-style regression as analysis.mlb_alpha.shrink_w_pct, but
    re-stated here (not imported) because the MLB version closes over MLB's
    SHRINK_PRIOR_GAMES=20 while the NBA's 82-game season warrants a lighter
    15-game prior. Converges to the raw w_pct as games_played grows.
    """
    return (w_pct * games_played + 0.5 * SHRINK_PRIOR_GAMES) / (
        games_played + SHRINK_PRIOR_GAMES
    )


def net_rating_delta(home_net: float, away_net: float) -> float:
    """Win-probability shift from the season net-rating gap.

    Positive when the home team owns the better net rating. Clamped to
    ±NET_RATING_CLAMP so a blowout-inflated rating gap can't dominate the
    model (a 4.8-point gap already saturates the clamp at v1 constants).
    """
    delta = NET_RATING_K * (home_net - away_net)
    return max(-NET_RATING_CLAMP, min(NET_RATING_CLAMP, delta))


def b2b_adjustment(home_b2b: bool, away_b2b: bool) -> float:
    """Net win-probability shift from back-to-back scheduling.

    The side playing the second night of a back-to-back is penalized by
    B2B_PENALTY, expressed as a shift on the HOME probability: home on a b2b
    ⇒ −B2B_PENALTY, away on a b2b ⇒ +B2B_PENALTY. Both sides tired (or both
    rested) nets to zero.
    """
    if home_b2b and not away_b2b:
        return -B2B_PENALTY
    if away_b2b and not home_b2b:
        return B2B_PENALTY
    return 0.0


def nba_alpha_prob(
    home_record: dict | None,
    away_record: dict | None,
    home_net_rating: float | None,
    away_net_rating: float | None,
    home_b2b: bool,
    away_b2b: bool,
) -> float | None:
    """Home win probability from records + net ratings + rest, or None (abstain).

    Args:
        home_record / away_record: ``{"w_pct": float, "gp": int}`` (see
            fetch_nba_team_stats). A missing/incomplete record => abstain.
        home_net_rating / away_net_rating: season net ratings (points per 100
            possessions). Either None => abstain.
        home_b2b / away_b2b: True when that side plays the second night of a
            back-to-back (pipeline.nba.NBAGame.is_home_b2b / is_away_b2b).

    Returns:
        Probability clamped to [0.02, 0.98], or None when abstaining —
        including when either team has fewer than MIN_GAMES_PLAYED games
        (plan §12 governance: abstain early in the season, never guess).
    """
    if not home_record or not away_record:
        return None
    home_w, home_gp = home_record.get("w_pct"), home_record.get("gp")
    away_w, away_gp = away_record.get("w_pct"), away_record.get("gp")
    if home_w is None or home_gp is None or away_w is None or away_gp is None:
        return None
    if int(home_gp) < MIN_GAMES_PLAYED or int(away_gp) < MIN_GAMES_PLAYED:
        return None
    if home_net_rating is None or away_net_rating is None:
        return None

    home_strength = shrink_w_pct(float(home_w), int(home_gp))
    away_strength = shrink_w_pct(float(away_w), int(away_gp))
    p = apply_hfa(team_strength_log5(home_strength, away_strength), HFA_HOME_PROB)
    p = p + net_rating_delta(float(home_net_rating), float(away_net_rating))
    p = p + b2b_adjustment(home_b2b, away_b2b)
    return max(_ALPHA_LO, min(_ALPHA_HI, p))


def current_nba_season(today: date | None = None) -> str:
    """nba_api season string ("2026-27") for the season containing ``today``.

    Seasons are labeled by their October start year; before October the most
    recent (possibly just-completed) season is returned, which is the right
    stats vintage for any pre-tip-off fetch.
    """
    d = today or date.today()
    start_year = d.year if d.month >= _SEASON_START_MONTH else d.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


# ── Team stats fetch (nba_api) ───────────────────────────────────────────────

# Per-process memo cache keyed by season string, same convention as
# analysis.mlb_alpha's standings cache: a cached dict (possibly empty from a
# weird-but-non-raising payload) is returned as copies; exceptions are NOT
# cached so a transient nba_api hiccup can recover on the next call within
# the same run.
_STATS_CACHE: dict[str, dict[str, dict]] = {}


def _clear_stats_cache() -> None:
    """Empty the team-stats memo cache (test hook)."""
    _STATS_CACHE.clear()


def _coerce_float(value) -> float | None:
    """float(value), or None for None/''/unparseable input."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _coerce_int(value) -> int | None:
    """int(value), or None for None/''/unparseable input."""
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _fetch_raw_team_rows(season: str) -> list[dict]:
    """Uncached nba_api call -> list of leaguedashteamstats Advanced rows.

    nba_api is imported inside the function — it is a heavy import chain
    (pandas et al.) and this keeps module import cheap for the pure-math
    consumers. NOTE: in nba_api 1.11.x the measure-type kwarg is named
    ``measure_type_detailed_defense`` (verified against the installed
    package), despite selecting the offensive/Advanced stat set.
    """
    from nba_api.stats.endpoints import leaguedashteamstats

    endpoint = leaguedashteamstats.LeagueDashTeamStats(
        season=season,
        measure_type_detailed_defense="Advanced",
        per_mode_detailed="PerGame",
        timeout=30,
    )
    return endpoint.get_data_frames()[0].to_dict("records")


def _parse_team_stats(rows: object) -> dict[str, dict]:
    """Map leaguedashteamstats Advanced rows -> {full team name: stats}.

    Expected row shape: ``{"TEAM_NAME", "GP", "W", "W_PCT", "NET_RATING", …}``.
    Iterates defensively — rows missing a name, a positive GP, a parseable
    NET_RATING, or any winning-percentage signal are skipped, never raised
    on, so one odd entry can't blank the whole league. W_PCT is preferred;
    W/GP is the fallback when W_PCT is absent.
    """
    stats: dict[str, dict] = {}
    if not isinstance(rows, list):
        return stats
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("TEAM_NAME")
        games_played = _coerce_int(row.get("GP"))
        net_rating = _coerce_float(row.get("NET_RATING"))
        if not name or games_played is None or games_played <= 0 or net_rating is None:
            continue
        w_pct = _coerce_float(row.get("W_PCT"))
        if w_pct is None:
            wins = _coerce_int(row.get("W"))
            if wins is None:
                continue
            w_pct = wins / games_played
        stats[str(name)] = {
            "w_pct": float(w_pct),
            "gp": games_played,
            "net_rating": float(net_rating),
        }
    return stats


def fetch_nba_team_stats(season: str | None = None) -> dict[str, dict]:
    """Season team stats via nba_api leaguedashteamstats, memo-cached per process.

    Returns ``{full team name: {"w_pct": float, "gp": int, "net_rating":
    float}}`` — names match The Odds API's full-name convention (e.g.
    "Boston Celtics"). ``season`` defaults to current_nba_season(). Returns
    ``{}`` on ANY failure (never raises): missing stats simply make the
    alpha model abstain downstream.
    """
    season_key = season or current_nba_season()
    if season_key in _STATS_CACHE:
        return {name: dict(rec) for name, rec in _STATS_CACHE[season_key].items()}
    try:
        stats = _parse_team_stats(_fetch_raw_team_rows(season_key))
    except Exception:
        return {}
    _STATS_CACHE[season_key] = stats
    return {name: dict(rec) for name, rec in stats.items()}


def lookup_team_stats(stats: dict[str, dict], team_name: str) -> dict | None:
    """Find a team's stats by exact, then unique case-insensitive substring match.

    Delegates to analysis.mlb_alpha.lookup_team_record — the matching logic
    is sport-agnostic (shared origin, kept single-sourced to avoid drift).
    Ambiguous needles (e.g. "Los Angeles" hitting both the Lakers and the
    Clippers) return None rather than guessing between teams.
    """
    return _lookup_shared(stats, team_name)
