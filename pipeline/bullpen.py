"""As-of-date team bullpen quality (Phase B, plan 2026-08-09 §B1).

Starters average ~5 1/3 innings, so roughly 40% of every game was unmodeled by
the alpha. This module supplies the missing half.

Source: ``pybaseball.pitching_stats_range`` — Baseball Reference pitching over
an ARBITRARY DATE RANGE, which is what makes the feature as-of-date by
construction rather than by careful bookkeeping. ``GS == 0`` isolates pure
relievers. Verified against 2024: Cleveland best at 2.46 bullpen FIP (the
Clase-era Guardians), Toronto worst at 4.88.

Three hazards in the raw feed, each handled explicitly below because each one
fails SILENTLY if ignored:

  1. BR identifies teams by CITY. "Chicago", "Los Angeles" and "New York" each
     cover two franchises — 27 distinct names for 30 teams. Aggregating on the
     name alone merges the Yankees and Mets into one bullpen. The league column
     ('Maj-AL'/'Maj-NL') disambiguates, and (Tm, Lev) yields exactly 30.
  2. Traded players emit combined rows ("Minnesota,New York"). A combined line
     cannot be split back to its constituent teams from this table, so the row
     is dropped — and counted, because an uncounted drop hides a bias that
     grows as the trade deadline passes.
  3. Small samples produce nonsense (1.2 IP -> FIP 39.8). A team under the
     innings floor abstains rather than emitting a confident wrong number, the
     same posture as mlb_alpha_prob abstaining on a sub-20-IP starter.

Best-effort throughout: any upstream failure returns {} and the alpha simply
proceeds without a bullpen term. Bullpen data must never block a pick.
"""
from __future__ import annotations

import warnings
from typing import Any

from pybaseball import pitching_stats_range

from pipeline import cache

# FIP constant matches pipeline/mlb.py::get_pitcher_stats so starter and
# bullpen FIP are on the same scale and their deltas are comparable.
FIP_CONSTANT = 3.15

# Minimum team bullpen innings before a number is trustworthy. 50 IP left 27 of
# 30 teams reporting at an early-June date; below this the FIP is noise.
MIN_TEAM_BULLPEN_IP = 50.0

# Bullpen composition changes slowly and the underlying feed is a daily
# scrape — 12h keeps a second run of the day free without going stale.
TTL_BULLPEN = 12 * 3600

# (Baseball Reference city, league) -> the full team name used everywhere else
# in this pipeline (Odds API / statsapi convention). The league component is
# what keeps same-city franchises apart; see hazard 1 above.
BR_TEAM_TO_FULL: dict[tuple[str, str], str] = {
    ("Arizona", "Maj-NL"):       "Arizona Diamondbacks",
    ("Atlanta", "Maj-NL"):       "Atlanta Braves",
    ("Baltimore", "Maj-AL"):     "Baltimore Orioles",
    ("Boston", "Maj-AL"):        "Boston Red Sox",
    ("Chicago", "Maj-AL"):       "Chicago White Sox",
    ("Chicago", "Maj-NL"):       "Chicago Cubs",
    ("Cincinnati", "Maj-NL"):    "Cincinnati Reds",
    ("Cleveland", "Maj-AL"):     "Cleveland Guardians",
    ("Colorado", "Maj-NL"):      "Colorado Rockies",
    ("Detroit", "Maj-AL"):       "Detroit Tigers",
    ("Houston", "Maj-AL"):       "Houston Astros",
    ("Kansas City", "Maj-AL"):   "Kansas City Royals",
    ("Los Angeles", "Maj-AL"):   "Los Angeles Angels",
    ("Los Angeles", "Maj-NL"):   "Los Angeles Dodgers",
    ("Miami", "Maj-NL"):         "Miami Marlins",
    ("Milwaukee", "Maj-NL"):     "Milwaukee Brewers",
    ("Minnesota", "Maj-AL"):     "Minnesota Twins",
    ("New York", "Maj-AL"):      "New York Yankees",
    ("New York", "Maj-NL"):      "New York Mets",
    # The A's have no stable city label: Oakland through 2024, Sacramento from
    # 2025, and statsapi now reports name "Athletics" with locationName
    # "Sacramento". Baseball Reference's label varies by season, and an
    # unmapped label silently drops the whole team's bullpen — so every known
    # form maps to the one name the rest of the pipeline uses.
    ("Oakland", "Maj-AL"):       "Athletics",
    ("Athletics", "Maj-AL"):     "Athletics",
    ("Sacramento", "Maj-AL"):    "Athletics",
    ("Philadelphia", "Maj-NL"):  "Philadelphia Phillies",
    ("Pittsburgh", "Maj-NL"):    "Pittsburgh Pirates",
    ("San Diego", "Maj-NL"):     "San Diego Padres",
    ("San Francisco", "Maj-NL"): "San Francisco Giants",
    ("Seattle", "Maj-AL"):       "Seattle Mariners",
    ("St. Louis", "Maj-NL"):     "St. Louis Cardinals",
    ("Tampa Bay", "Maj-AL"):     "Tampa Bay Rays",
    ("Texas", "Maj-AL"):         "Texas Rangers",
    ("Toronto", "Maj-AL"):       "Toronto Blue Jays",
    ("Washington", "Maj-NL"):    "Washington Nationals",
}

# Populated on every compute so callers (and the RunReport) can see how much
# data the guards discarded. Module-level rather than returned so the happy
# path signature stays a plain {team: stats} mapping.
LAST_DROP_STATS: dict[str, Any] = {
    "multi_team_rows": 0,
    "multi_team_innings": 0.0,
    "unmapped_rows": 0,
    "unmapped_names": set(),
}


def _is_multi(value: Any) -> bool:
    return "," in str(value)


def _parse_innings(raw: Any) -> float:
    """Convert baseball innings-pitched notation to true innings.

    IP is NOT decimal: ".1" is one THIRD of an inning and ".2" is two thirds,
    so 27.1 means 27 1/3. Summing the raw floats understates innings, and FIP
    divides by innings, so the error lands directly in the feature. This was
    caught in review by a team total of 178.6 IP appearing in real output —
    .6 cannot exist in thirds notation, which proved the sum was wrong.

    Relievers take far more 1/3- and 2/3-inning appearances than starters, so
    the bias is systematic rather than noise, and it varies by bullpen usage
    pattern — exactly the kind of error that survives a plausibility check.
    """
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0.0
    whole = int(value)
    thirds = round((value - whole) * 10)
    if thirds not in (0, 1, 2):
        # Not thirds notation (already-converted decimals, or bad data).
        # Trust the value as-is rather than corrupting it further.
        return value
    return whole + thirds / 3.0


def compute_bullpen_from_frame(df, min_ip: float = MIN_TEAM_BULLPEN_IP) -> dict[str, dict]:
    """Aggregate a pitching_stats_range frame into per-team bullpen quality.

    Returns ``{full team name: {"fip", "innings", "pitchers"}}``, omitting any
    team under `min_ip`. Split out from the fetch so the guards are testable
    without touching the network.
    """
    LAST_DROP_STATS["multi_team_rows"] = 0
    LAST_DROP_STATS["multi_team_innings"] = 0.0
    LAST_DROP_STATS["unmapped_rows"] = 0
    LAST_DROP_STATS["unmapped_names"] = set()

    totals: dict[str, dict] = {}
    for row in df.itertuples():
        if int(getattr(row, "GS", 0) or 0) != 0:
            continue                      # starters excluded — bullpen only
        team, lev = getattr(row, "Tm", ""), getattr(row, "Lev", "")
        if _is_multi(team) or _is_multi(lev):
            LAST_DROP_STATS["multi_team_rows"] += 1
            LAST_DROP_STATS["multi_team_innings"] += _parse_innings(getattr(row, "IP", 0.0))
            continue
        full = BR_TEAM_TO_FULL.get((str(team), str(lev)))
        if full is None:
            # Drop, never guess — but COUNT it. A silent drop is how a
            # franchise rename (see the A's) becomes an invisible missing
            # bullpen instead of a visible problem.
            LAST_DROP_STATS["unmapped_rows"] += 1
            LAST_DROP_STATS["unmapped_names"].add(str(team))
            continue
        acc = totals.setdefault(full, {"ip": 0.0, "bb": 0.0, "so": 0.0, "hr": 0.0, "n": 0})
        acc["ip"] += _parse_innings(getattr(row, "IP", 0.0))
        acc["bb"] += float(getattr(row, "BB", 0.0) or 0.0)
        acc["so"] += float(getattr(row, "SO", 0.0) or 0.0)
        acc["hr"] += float(getattr(row, "HR", 0.0) or 0.0)
        acc["n"] += 1

    out: dict[str, dict] = {}
    for full, a in totals.items():
        ip = a["ip"]
        if ip <= 0 or ip < min_ip:
            continue                      # abstain rather than emit noise
        out[full] = {
            "fip": (13 * a["hr"] + 3 * a["bb"] - 2 * a["so"]) / ip + FIP_CONSTANT,
            "innings": ip,
            "pitchers": a["n"],
        }
    return out


def fetch_bullpen_stats(
    start_date: str,
    end_date: str,
    min_ip: float = MIN_TEAM_BULLPEN_IP,
) -> dict[str, dict]:
    """Team bullpen quality over [start_date, end_date]. ``{}`` on any failure.

    Dates are ``YYYY-MM-DD``. For as-of-date use, pass an `end_date` strictly
    BEFORE the game being scored — that is what keeps the feature free of the
    outcome it is predicting (plan §2).
    """
    def _produce():
        # Cache the COMPUTED result, not the raw frame: a DataFrame is not
        # JSON-serializable, so caching it would silently never persist.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            df = pitching_stats_range(start_date, end_date)
        if df is None or len(df) == 0:
            return {}
        teams = compute_bullpen_from_frame(df, min_ip=min_ip)
        # Carry the drop counters INTO the cached value. They are produced by
        # compute_bullpen_from_frame, which only runs on a cache miss, so a
        # cached fetch used to report zeros — defeating the whole point of
        # counting unmapped teams and traded-player drops. Found by measuring
        # the traded-innings bias after a backfill and getting 0 from a run
        # whose own log had recorded 76. Sets are not JSON-serializable, so
        # the unmapped names travel as a sorted list.
        return {
            "teams": teams,
            "drops": {
                "multi_team_rows": LAST_DROP_STATS["multi_team_rows"],
                "multi_team_innings": LAST_DROP_STATS["multi_team_innings"],
                "unmapped_rows": LAST_DROP_STATS["unmapped_rows"],
                "unmapped_names": sorted(LAST_DROP_STATS["unmapped_names"]),
            },
        }

    try:
        payload = cache.cached_call(
            f"bullpen:v2:{start_date}:{end_date}:{min_ip}", TTL_BULLPEN, _produce
        ) or {}
        if not payload:
            return {}
        drops = payload.get("drops") or {}
        LAST_DROP_STATS["multi_team_rows"] = drops.get("multi_team_rows", 0)
        LAST_DROP_STATS["multi_team_innings"] = drops.get("multi_team_innings", 0.0)
        LAST_DROP_STATS["unmapped_rows"] = drops.get("unmapped_rows", 0)
        LAST_DROP_STATS["unmapped_names"] = set(drops.get("unmapped_names") or [])
        return payload.get("teams") or {}
    except Exception as e:
        print(f"  [bullpen] fetch failed ({start_date}..{end_date}): {_explain(e)}")
        return {}


def _explain(e: Exception) -> str:
    """Translate pybaseball's opaque failures into something actionable.

    Baseball Reference rate-limits aggressively and pybaseball does not check
    the status code — a 429 arrives here as ``IndexError: list index out of
    range`` from parsing an error page as a stats table. Confirmed by hitting
    the underlying URL directly and getting HTTP 429 while every
    pitching_stats_range call, including ones that had succeeded minutes
    earlier, failed identically.

    Once-a-day collection is comfortably inside BR's limits; this fires when
    something is looping (a backfill, or a burst of manual calls).
    """
    if isinstance(e, IndexError):
        return ("Baseball Reference returned no parseable table — this is "
                "almost always HTTP 429 rate limiting. Back off and retry "
                "later; the stored capture will be used meanwhile.")
    return f"{type(e).__name__}: {e}"
