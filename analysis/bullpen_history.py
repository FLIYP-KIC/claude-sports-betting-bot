"""As-of-date FIP derived from harvested boxscore appearances (plan H3).

Pure local aggregation over `reliever_appearances` — no network. Storing raw
appearances rather than pre-aggregated FIP is what makes this possible: the
window, the innings floor, and any future leverage weighting are all
re-derivations here instead of another 90-minute harvest.

STRICT AS-OF-DATE is the invariant that matters. Every query below uses
`game_date < as_of_date`, never `<=`. Including the date itself would leak the
outcome being predicted into the feature — the failure mode §2 of
docs/superpowers/plans/2026-08-09-mlb-park-bullpen-totals.md exists to prevent,
and one that produces a flattering backtest rather than an obvious error.

SEASON-SCOPED, always. Bullpen quality is a WITHIN-season concept: rosters turn
over between years through free agency, trades and injuries, so 2023 innings say
almost nothing about a 2026 bullpen. The first implementation omitted this and
summed every prior season — 1,911.7 IP instead of 65.3 IP for one team in April
2026. The H4 source comparison caught it as a 0.323-run pre-deadline
disagreement with Baseball Reference, which is season-scoped by construction.

Unlike the Baseball Reference path in pipeline/bullpen.py, a traded reliever
contributes to BOTH teams here, for exactly the innings he threw for each. That
is the whole point: BR collapses him into an unsplittable "Minnesota,New York"
row and drops him, losing 18.6% of 2025 relief innings in a biased direction.
"""
from __future__ import annotations

from tracker.database import get_connection

# Same constant as pipeline/mlb.py and pipeline/bullpen.py so starter and
# bullpen FIP stay on one scale and their difference is meaningful.
FIP_CONSTANT = 3.15

MIN_TEAM_BULLPEN_IP = 50.0
MIN_STARTER_IP = 20.0


def _season_of(as_of_date: str) -> int:
    """Season a date belongs to. MLB seasons do not span calendar years, so the
    year is the season."""
    return int(as_of_date[:4])


def _fip(innings: float, walks: float, strikeouts: float, home_runs: float) -> float:
    return (13 * home_runs + 3 * walks - 2 * strikeouts) / innings + FIP_CONSTANT


def bullpen_fip_as_of(team: str, as_of_date: str,
                      min_ip: float = MIN_TEAM_BULLPEN_IP) -> float | None:
    """Team bullpen FIP from appearances strictly before `as_of_date`.

    None when the team is under `min_ip` — abstain rather than emit a
    confident number off a handful of innings, matching mlb_alpha_prob's
    posture on a thin starter sample.
    """
    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT SUM(innings) ip, SUM(walks) bb,
                          SUM(strikeouts) so, SUM(home_runs) hr
                   FROM reliever_appearances
                   WHERE team = ? AND is_starter = 0
                     AND season = ? AND game_date < ?""",
                (team, _season_of(as_of_date), as_of_date),
            ).fetchone()
    except Exception:
        return None
    if row is None or not row["ip"] or row["ip"] < min_ip:
        return None
    return _fip(row["ip"], row["bb"] or 0, row["so"] or 0, row["hr"] or 0)


def starter_fip_as_of(pitcher_id: int, as_of_date: str,
                      min_ip: float = MIN_STARTER_IP) -> float | None:
    """One starter's FIP from his STARTS strictly before `as_of_date`.

    Relief outings by the same pitcher are excluded: a starter's relief work
    (a playoff-push bullpen game, a rehab appearance) is a different role and
    would blur the number the matchup term is trying to measure.
    """
    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT SUM(innings) ip, SUM(walks) bb,
                          SUM(strikeouts) so, SUM(home_runs) hr
                   FROM reliever_appearances
                   WHERE pitcher_id = ? AND is_starter = 1
                     AND season = ? AND game_date < ?""",
                (pitcher_id, _season_of(as_of_date), as_of_date),
            ).fetchone()
    except Exception:
        return None
    if row is None or not row["ip"] or row["ip"] < min_ip:
        return None
    return _fip(row["ip"], row["bb"] or 0, row["so"] or 0, row["hr"] or 0)


def all_bullpen_fip_as_of(as_of_date: str,
                          min_ip: float = MIN_TEAM_BULLPEN_IP) -> dict[str, float]:
    """Every team's bullpen FIP as of a date, in one query.

    The fit scores thousands of games; calling bullpen_fip_as_of per team per
    game would issue millions of queries. Callers should load one map per
    distinct date and reuse it.
    """
    out: dict[str, float] = {}
    try:
        with get_connection() as conn:
            rows = conn.execute(
                """SELECT team, SUM(innings) ip, SUM(walks) bb,
                          SUM(strikeouts) so, SUM(home_runs) hr
                   FROM reliever_appearances
                   WHERE is_starter = 0 AND season = ? AND game_date < ?
                   GROUP BY team""",
                (_season_of(as_of_date), as_of_date),
            ).fetchall()
    except Exception:
        return {}
    for r in rows:
        if r["ip"] and r["ip"] >= min_ip:
            out[r["team"]] = _fip(r["ip"], r["bb"] or 0, r["so"] or 0, r["hr"] or 0)
    return out


def enrich_rows_with_fips(rows: list[dict],
                          min_bp_ip: float = MIN_TEAM_BULLPEN_IP,
                          min_sp_ip: float = MIN_STARTER_IP) -> dict:
    """Add home/away starter and bullpen FIPs to backtest rows, in place.

    One chronological pass over every appearance rather than a query per row:
    the fit scores ~9,700 games and a per-team-per-game lookup would be
    millions of round trips. Accumulators hold state STRICTLY BEFORE the date
    being written, which is what keeps the feature free of its own outcome.

    Rows without enough history keep their FIP keys absent, so alpha_prob_full
    falls back to team-strength for them rather than inventing a number.
    """
    with get_connection() as conn:
        apps = conn.execute(
            """SELECT season, game_date, team, pitcher_id, is_starter,
                      innings, walks, strikeouts, home_runs
               FROM reliever_appearances ORDER BY season, game_date"""
        ).fetchall()

    by_date: dict[tuple[int, str], list] = {}
    starter_of: dict[tuple[str, str], int] = {}
    for a in apps:
        by_date.setdefault((a["season"], a["game_date"]), []).append(a)
        if a["is_starter"]:
            starter_of[(a["game_date"], a["team"])] = a["pitcher_id"]

    # season -> team -> [ip, bb, so, hr]; reset per season (rosters turn over)
    bp: dict[int, dict[str, list[float]]] = {}
    sp: dict[int, dict[int, list[float]]] = {}

    def _agg(store, key, season):
        return store.setdefault(season, {}).setdefault(key, [0.0, 0.0, 0.0, 0.0])

    def _fip_or_none(v, floor):
        return _fip(v[0], v[1], v[2], v[3]) if v[0] >= floor else None

    rows_by_date: dict[tuple[int, str], list[dict]] = {}
    for r in rows:
        rows_by_date.setdefault((r["season"], r["date"][:10]), []).append(r)

    stats = {"rows": len(rows), "with_bullpen": 0, "with_starter": 0}

    for key in sorted(set(by_date) | set(rows_by_date)):
        season, date = key
        # Write features FIRST — accumulators still hold only prior dates.
        for r in rows_by_date.get(key, []):
            for side in ("home", "away"):
                team = r[f"{side}_team"]
                v = bp.get(season, {}).get(team)
                f = _fip_or_none(v, min_bp_ip) if v else None
                if f is not None:
                    r[f"{side}_bp_fip"] = f
                pid = starter_of.get((date, team))
                if pid is not None:
                    v = sp.get(season, {}).get(pid)
                    f = _fip_or_none(v, min_sp_ip) if v else None
                    if f is not None:
                        r[f"{side}_sp_fip"] = f
            stats["with_bullpen"] += int("home_bp_fip" in r and "away_bp_fip" in r)
            stats["with_starter"] += int("home_sp_fip" in r and "away_sp_fip" in r)

        # THEN fold this date's appearances in, for subsequent dates.
        for a in by_date.get(key, []):
            store = sp if a["is_starter"] else bp
            k = a["pitcher_id"] if a["is_starter"] else a["team"]
            acc = _agg(store, k, season)
            acc[0] += a["innings"] or 0.0
            acc[1] += a["walks"] or 0.0
            acc[2] += a["strikeouts"] or 0.0
            acc[3] += a["home_runs"] or 0.0

    return stats
