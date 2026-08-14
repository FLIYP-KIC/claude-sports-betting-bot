"""Harvest per-pitcher appearances from MLB boxscores (plan 2026-08-13, H1/H2).

    .venv/bin/python scripts/harvest_boxscores.py --seasons 2023 2024 2025 2026
    .venv/bin/python scripts/harvest_boxscores.py --seasons 2024 --limit 50

WHY THIS EXISTS
---------------
The Baseball Reference path (pipeline/bullpen.py) drops 18.6% of relief innings
as unsplittable multi-team rows — a traded reliever's line reads
"Minnesota,New York" and cannot be attributed. The loss is biased: deadline
moves concentrate on good relievers going to contenders. Boxscores list home
and away pitchers separately, so every appearance is attributed to the team the
pitcher actually threw for and the bias disappears.

Stores RAW appearances rather than aggregated FIP, so the aggregation window,
the innings floor, and any future leverage weighting are local re-derivations
instead of a fresh 90-minute harvest.

COST — measured, not estimated
------------------------------
2,428 completed regular-season games per season, 0.35s per boxscore call,
~9,712 games across 2023-2026: roughly 90 minutes throttled, one time. This
hits MLB's own API, not Baseball Reference (the source that rate-limited this
project); throttled anyway.

Resumable: game_ids already stored are skipped, so an interrupted run continues
rather than restarting. Idempotent on (game_id, pitcher_id).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import statsapi

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.bullpen import _parse_innings  # noqa: E402
from tracker.database import harvested_game_ids, init_db, insert_appearances  # noqa: E402

DEFAULT_DELAY_SECONDS = 0.2
SEASON_START = "03/01/{season}"
SEASON_END = "11/15/{season}"

LAST_HARVEST_STATS: dict[str, int] = {"position_players_excluded": 0, "malformed": 0}


def _positions(player: dict) -> list[str]:
    return [
        (p or {}).get("abbreviation", "")
        for p in (player.get("allPositions") or [])
    ]


def parse_boxscore(boxscore: dict, game: dict) -> list[dict]:
    """Extract one row per pitcher. Never raises on malformed entries.

    `pitchers` is ordered by appearance, so index 0 is that side's starter —
    boxscores carry no gamesStarted field, and misreading this would file a
    starter's innings as bullpen work. Verified against the schedule's own
    recorded starters (game 746607: Ben Lively / Trevor Rogers).
    """
    rows: list[dict] = []
    for side, team in (("home", game["home_name"]), ("away", game["away_name"])):
        block = boxscore.get(side) or {}
        order = block.get("pitchers") or []
        players = block.get("players") or {}
        for index, pid in enumerate(order):
            player = players.get(f"ID{pid}")
            if not player:
                LAST_HARVEST_STATS["malformed"] += 1
                continue
            stats = ((player.get("stats") or {}).get("pitching")) or {}
            if "inningsPitched" not in stats:
                LAST_HARVEST_STATS["malformed"] += 1
                continue

            is_starter = index == 0

            # A position player mopping up a blowout is not bullpen quality,
            # and one ugly inning meaningfully skews a team FIP. Real case:
            # Enrique Hernandez (3B) pitched an inning in 2024, listed with
            # allPositions ['3B','P'].
            # Only NON-starters are filtered: a genuine two-way player who
            # starts is a real pitcher and must survive this rule.
            if not is_starter and any(p and p != "P" for p in _positions(player)):
                LAST_HARVEST_STATS["position_players_excluded"] += 1
                continue

            rows.append({
                "game_id": game["game_id"],
                "game_date": game["game_date"],
                "season": game["season"],
                "team": team,
                "pitcher_id": pid,
                "pitcher_name": (player.get("person") or {}).get("fullName"),
                "is_starter": 1 if is_starter else 0,
                "innings": _parse_innings(stats.get("inningsPitched", 0.0)),
                "earned_runs": float(stats.get("earnedRuns") or 0),
                "walks": float(stats.get("baseOnBalls") or 0),
                "strikeouts": float(stats.get("strikeOuts") or 0),
                "home_runs": float(stats.get("homeRuns") or 0),
            })
    return rows


def season_games(season: int, retries: int = 2) -> list[dict]:
    """Completed regular-season games, oldest first.

    Fetched MONTH BY MONTH rather than in one request. statsapi.schedule
    applies heavy default hydration (decisions, probablePitcher, linescore,
    broadcasts, media, seriesStatus) that we do not use, and a whole-season
    query is large enough to time out: the first full harvest died on
    "503 Server Error: first byte timeout" enumerating 2024, after 2023 had
    completed fine. Monthly chunks keep each request small, and one bad month
    costs a month rather than the season.
    """
    games: list[dict] = []
    seen: set[int] = set()

    for month in range(3, 12):                      # March..November
        last_day = 31 if month in (3, 5, 7, 8, 10) else 30
        start = f"{month:02d}/01/{season}"
        end = f"{month:02d}/{last_day}/{season}"

        chunk = None
        for attempt in range(retries + 1):
            try:
                chunk = statsapi.schedule(start_date=start, end_date=end)
                break
            except Exception as e:
                if attempt == retries:
                    print(f"  [warn] schedule {start}..{end} failed after "
                          f"{retries + 1} tries ({type(e).__name__}) — skipping month")
                else:
                    time.sleep(2 * (attempt + 1))   # brief backoff
        if not chunk:
            continue

        for g in chunk:
            if g.get("game_type") != "R":
                continue
            if g.get("status") not in ("Final", "Game Over"):
                continue
            gid = g.get("game_id")
            if gid in seen:                          # month boundaries can overlap
                continue
            seen.add(gid)
            games.append({
                "game_id": gid,
                "game_date": str(g.get("game_date") or "")[:10],
                "season": season,
                "home_name": g.get("home_name", ""),
                "away_name": g.get("away_name", ""),
            })

    games.sort(key=lambda g: (g["game_date"], g["game_id"]))
    return games


def harvest_season(season: int, delay: float = DEFAULT_DELAY_SECONDS,
                   limit: int | None = None) -> dict:
    """Harvest one season. Returns counters."""
    LAST_HARVEST_STATS["position_players_excluded"] = 0
    LAST_HARVEST_STATS["malformed"] = 0

    # Enumeration is a network call and can fail on its own. It escaping here
    # is what turned one transient 503 into "seasons 2025 and 2026 were never
    # attempted" on the first full run.
    try:
        games = season_games(season)
    except Exception as e:
        print(f"[{season}] enumeration failed ({type(e).__name__}: {str(e)[:80]}) "
              f"— skipping season, others continue")
        return {"season": season, "games": 0, "rows": 0, "failures": 0,
                "enumeration_failed": True}

    done = harvested_game_ids(season)
    todo = [g for g in games if g["game_id"] not in done]
    if limit:
        todo = todo[:limit]

    print(f"\n[{season}] {len(games)} completed games, {len(done)} already stored, "
          f"{len(todo)} to fetch (~{len(todo)*(0.35+delay)/60:.0f} min)")

    stats = {"season": season, "games": 0, "rows": 0, "failures": 0}
    consecutive_failures = 0

    for i, game in enumerate(todo, 1):
        try:
            box = statsapi.boxscore_data(game["game_id"])
            rows = parse_boxscore(box, game)
            stats["rows"] += insert_appearances(rows)
            stats["games"] += 1
            consecutive_failures = 0
        except Exception as e:
            stats["failures"] += 1
            consecutive_failures += 1
            print(f"  [{i}/{len(todo)}] game {game['game_id']} failed: "
                  f"{type(e).__name__}: {str(e)[:80]}")
            # A run of failures means the upstream is unhappy, not that these
            # particular games are odd. Stop rather than grind through
            # thousands of errors; the run resumes from here.
            if consecutive_failures >= 10:
                print("  [STOP] 10 consecutive failures — upstream problem. "
                      "Re-run later; stored games are kept.")
                break

        if i % 250 == 0:
            print(f"  [{i}/{len(todo)}] {stats['rows']:,} appearances stored")
        time.sleep(delay)

    print(f"[{season}] done: {stats['games']} games, {stats['rows']:,} appearances, "
          f"{LAST_HARVEST_STATS['position_players_excluded']} position-player "
          f"innings excluded, {stats['failures']} failures")
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seasons", type=int, nargs="+", required=True)
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY_SECONDS)
    parser.add_argument("--limit", type=int, default=None,
                        help="max games per season (for smoke tests)")
    args = parser.parse_args()

    init_db()
    print("=" * 62)
    print("  Boxscore appearance harvest")
    print("=" * 62)

    total_games = total_rows = 0
    for season in args.seasons:
        s = harvest_season(season, args.delay, args.limit)
        total_games += s["games"]
        total_rows += s["rows"]

    print("\n" + "=" * 62)
    print(f"  {total_games:,} games -> {total_rows:,} appearances stored")
    print("=" * 62)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
