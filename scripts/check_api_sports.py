"""Verify an API-Sports.io key: quota, reachability, and data sanity.

Run after putting your key in .env as API_SPORTS_KEY:

    .venv/bin/python scripts/check_api_sports.py

Checks, in order:
  1. /status  — plan, requests used vs daily limit. Per API-Sports docs this
     call does NOT count against the daily quota, so it is always safe.
  2. Per-sport reachability for the subdomains this repo uses.
  3. Data sanity on baseball (MLB is the only ENABLED_SPORT): pulls today's
     games and today's standings and prints them for eyeball comparison
     against a known source, rather than asserting the API is right.

Read-only. Never writes to the database. Budgeted: at most ~4 quota-counting
calls per run, which matters on the free plan's 100/day.

Rate-limit headers returned on every call (docs):
    x-ratelimit-requests-limit      daily allowance
    x-ratelimit-requests-remaining  daily remaining
    X-RateLimit-Limit               per-minute cap
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import API_SPORTS_KEY  # noqa: E402

TIMEOUT = 20

# Per-sport subdomains. Only the ones this repo has code for or plausibly wants.
HOSTS = {
    "baseball": "https://v1.baseball.api-sports.io",
    "mma":      "https://v1.mma.api-sports.io",
    "tennis":   "https://v1.tennis.api-sports.io",
    "nba":      "https://v2.nba.api-sports.io",
    "football": "https://v3.football.api-sports.io",   # soccer
}

MLB_LEAGUE_ID = 1   # api-sports baseball: MLB


def _headers() -> dict:
    return {"x-apisports-key": API_SPORTS_KEY}


def _get(host: str, path: str, params: dict | None = None) -> tuple[dict | None, dict]:
    """GET returning (json, rate_headers). Never raises."""
    try:
        r = requests.get(f"{host}{path}", headers=_headers(), params=params or {}, timeout=TIMEOUT)
    except Exception as e:
        print(f"    [ERROR] request failed: {e}")
        return None, {}
    rate = {
        "limit_day": r.headers.get("x-ratelimit-requests-limit"),
        "remaining_day": r.headers.get("x-ratelimit-requests-remaining"),
        "per_minute": r.headers.get("X-RateLimit-Limit"),
    }
    if r.status_code != 200:
        print(f"    [ERROR] HTTP {r.status_code}: {r.text[:200]}")
        return None, rate
    try:
        return r.json(), rate
    except Exception as e:
        print(f"    [ERROR] bad JSON: {e}")
        return None, rate


def check_status() -> bool:
    """Plan + quota. Does not count against the daily allowance."""
    print("\n[1] /status — account, plan, and quota")
    data, rate = _get(HOSTS["baseball"], "/status")
    if not data:
        return False
    resp = data.get("response") or {}
    if not resp:
        print(f"    [ERROR] empty response — key likely invalid. Errors: {data.get('errors')}")
        return False

    acct = resp.get("account", {}) or {}
    sub = resp.get("subscription", {}) or {}
    req = resp.get("requests", {}) or {}
    email = acct.get("email") or ""
    masked = ("*" * max(0, email.find("@")) + email[email.find("@"):]) if "@" in email else "(hidden)"

    print(f"    account       : {masked}")
    print(f"    plan          : {sub.get('plan')}   active: {sub.get('active')}   ends: {sub.get('end')}")
    print(f"    requests today: {req.get('current')} / {req.get('limit_day')}")
    if rate.get("per_minute"):
        print(f"    per-minute cap: {rate['per_minute']}")

    used, limit = req.get("current"), req.get("limit_day")
    if isinstance(used, int) and isinstance(limit, int) and limit:
        left = limit - used
        print(f"    remaining     : {left}")
        if left < 20:
            print("    [WARN] low remaining quota — probes below will be skipped if it hits 0")
    return True


def check_reachability() -> None:
    """Confirm the key is accepted on each sport subdomain. Uses /status (free)."""
    print("\n[2] per-sport reachability (via free /status on each host)")
    for sport, host in HOSTS.items():
        data, _ = _get(host, "/status")
        ok = bool(data and (data.get("response") or {}))
        errs = (data or {}).get("errors") or {}
        print(f"    {sport:9} {'OK' if ok else 'NOT AVAILABLE'}" + (f"   {errs}" if errs and not ok else ""))


def check_mlb_data() -> None:
    """Sanity-check real baseball data. Prints for human verification."""
    today = date.today().isoformat()
    season = date.today().year
    print(f"\n[3] MLB data sanity — games for {today} (league={MLB_LEAGUE_ID}, season={season})")

    data, rate = _get(HOSTS["baseball"], "/games",
                      {"league": MLB_LEAGUE_ID, "season": season, "date": today})
    if data:
        games = data.get("response") or []
        print(f"    games returned: {len(games)}")
        for g in games[:5]:
            teams = g.get("teams", {}) or {}
            scores = g.get("scores", {}) or {}
            status = ((g.get("status") or {}).get("long")) or "?"
            home = (teams.get("home") or {}).get("name", "?")
            away = (teams.get("away") or {}).get("name", "?")
            hs = (scores.get("home") or {}).get("total")
            as_ = (scores.get("away") or {}).get("total")
            print(f"      {away} @ {home}  [{status}]  {as_}-{hs}")
        if not games:
            print("      (none — off-day, or season/date outside coverage)")
        if rate.get("remaining_day"):
            print(f"    quota remaining after this call: {rate['remaining_day']}")

    print(f"\n    standings spot-check (league={MLB_LEAGUE_ID}, season={season})")
    data, _ = _get(HOSTS["baseball"], "/standings",
                   {"league": MLB_LEAGUE_ID, "season": season})
    if data:
        groups = data.get("response") or []
        flat = [t for grp in groups for t in (grp if isinstance(grp, list) else [grp])]
        print(f"    teams in standings: {len(flat)}")
        for t in flat[:5]:
            name = (t.get("team") or {}).get("name", "?")
            games_ = t.get("games") or {}
            w = (games_.get("win") or {}).get("total")
            losses = (games_.get("lose") or {}).get("total")
            pos = t.get("position")
            print(f"      #{pos} {name}: {w}-{losses}")
        print("\n    ^ Compare the above against MLB.com/ESPN. The API being")
        print("      reachable does not make it correct — verify by eye.")


def main() -> int:
    print("=" * 62)
    print("  API-Sports.io key verification")
    print("=" * 62)
    if not API_SPORTS_KEY:
        print("\n[ERROR] API_SPORTS_KEY is empty.")
        print("Add your key to .env (the placeholder line is already there):")
        print("    API_SPORTS_KEY=your_key_here")
        print("Then re-run this script. Never paste the key into chat.")
        return 1
    print(f"\nkey loaded: {len(API_SPORTS_KEY)} chars, ending ...{API_SPORTS_KEY[-4:]}")

    if not check_status():
        print("\n[FAIL] /status did not return an account — key invalid or blocked.")
        return 1
    check_reachability()
    check_mlb_data()
    print("\n" + "=" * 62)
    print("  done")
    print("=" * 62)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
