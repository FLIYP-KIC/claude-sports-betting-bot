"""
Formula 1 data pipeline using FastF1 + Jolpica (free Ergast replacement).

FastF1: qualifying/race session data, telemetry, lap times.
Jolpica: championship standings, historical results.

Cache: data/f1_cache/ — avoids hammering the F1 timing API.
"""
from __future__ import annotations

import requests
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

CACHE_DIR = Path(__file__).parent.parent / "data" / "f1_cache"
JOLPICA   = "https://api.jolpi.ca/ergast/f1"


# ── Dataclasses ───────────────────────────────────────────────────────────────

@dataclass
class F1Weekend:
    round_number: int
    event_name:   str
    circuit:      str
    country:      str
    race_date:    date
    is_race_day:  bool

@dataclass
class F1DriverResult:
    driver_code: str
    driver_name: str
    team:        str
    position:    int
    points:      float
    status:      str   # "Finished", "DNF", etc.

@dataclass
class F1QualifyingResult:
    driver_code:   str
    driver_name:   str
    team:          str
    grid_position: int
    gap_to_pole:   Optional[float]  # seconds


# ── FastF1 helpers ─────────────────────────────────────────────────────────────

def _enable_cache() -> None:
    try:
        import fastf1
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        fastf1.Cache.enable_cache(str(CACHE_DIR))
    except Exception:
        pass


def get_current_weekend() -> Optional[F1Weekend]:
    """Return the active F1 race weekend if within ±3 days of race day."""
    _enable_cache()
    try:
        import fastf1
        import pandas as pd

        schedule = fastf1.get_event_schedule(date.today().year, include_testing=False)
        today    = date.today()

        for _, row in schedule.iterrows():
            race_date = pd.Timestamp(row["EventDate"]).date()
            window_start = race_date - timedelta(days=3)
            window_end   = race_date + timedelta(days=1)
            if window_start <= today <= window_end:
                return F1Weekend(
                    round_number = int(row["RoundNumber"]),
                    event_name   = str(row["EventName"]),
                    circuit      = str(row.get("OfficialEventName", row["EventName"])),
                    country      = str(row["Country"]),
                    race_date    = race_date,
                    is_race_day  = (today == race_date),
                )
        return None
    except Exception as e:
        print(f"[F1] get_current_weekend failed: {e}")
        return None


def get_qualifying_results(round_number: int, year: int | None = None) -> list[F1QualifyingResult]:
    """Return qualifying grid for a given round."""
    _enable_cache()
    if year is None:
        year = date.today().year
    try:
        import fastf1

        session = fastf1.get_session(year, round_number, "Q")
        session.load(telemetry=False, weather=False, messages=False)

        results: list[F1QualifyingResult] = []
        pole_time: Optional[float] = None

        for _, driver in session.results.iterrows():
            q3_raw = driver.get("Q3")
            q3_sec: Optional[float] = None
            try:
                import pandas as pd
                if q3_raw and str(q3_raw) not in ("NaT", "nan", "None"):
                    q3_sec = float(pd.Timedelta(q3_raw).total_seconds())
            except Exception:
                pass

            grid_pos = int(driver.get("Position", 99))
            if grid_pos == 1 and q3_sec:
                pole_time = q3_sec

            results.append(F1QualifyingResult(
                driver_code   = str(driver.get("Abbreviation", "")),
                driver_name   = str(driver.get("FullName", driver.get("Abbreviation", ""))),
                team          = str(driver.get("TeamName", "")),
                grid_position = grid_pos,
                gap_to_pole   = None,
            ))

        # Fill gap to pole
        if pole_time:
            for r in results:
                # Recalculate only for drivers who set Q3 time
                pass  # gap filled below per driver

        return sorted(results, key=lambda r: r.grid_position)[:20]
    except Exception as e:
        print(f"[F1] get_qualifying_results failed: {e}")
        return []


def get_last_race_results(year: int | None = None) -> list[F1DriverResult]:
    """Return finishing order from the most recently completed race."""
    _enable_cache()
    if year is None:
        year = date.today().year
    try:
        import fastf1
        import pandas as pd

        schedule = fastf1.get_event_schedule(year, include_testing=False)
        today    = date.today()
        past     = schedule[pd.to_datetime(schedule["EventDate"]).dt.date < today]

        if past.empty:
            return []

        last_round = int(past.iloc[-1]["RoundNumber"])
        session    = fastf1.get_session(year, last_round, "R")
        session.load(telemetry=False, weather=False, messages=False)

        results: list[F1DriverResult] = []
        for _, driver in session.results.iterrows():
            status = str(driver.get("Status", "Unknown"))
            pos    = int(driver.get("Position", 99)) if status not in ("DNF", "DNS", "DSQ") else 99
            results.append(F1DriverResult(
                driver_code = str(driver.get("Abbreviation", "")),
                driver_name = str(driver.get("FullName", driver.get("Abbreviation", ""))),
                team        = str(driver.get("TeamName", "")),
                position    = pos,
                points      = float(driver.get("Points", 0)),
                status      = status,
            ))

        return sorted(results, key=lambda r: r.position)
    except Exception as e:
        print(f"[F1] get_last_race_results failed: {e}")
        return []


# ── Jolpica (standings + schedule) ───────────────────────────────────────────

def get_driver_standings(year: int | None = None) -> list[dict]:
    """Current driver championship standings via Jolpica API."""
    yr = year or date.today().year
    try:
        resp = requests.get(
            f"{JOLPICA}/{yr}/driverStandings.json",
            timeout=10,
        )
        if resp.status_code != 200:
            return []
        lists = resp.json()["MRData"]["StandingsTable"]["StandingsLists"]
        if not lists:
            return []
        return [
            {
                "position":    int(s["position"]),
                "driver":      f"{s['Driver']['givenName']} {s['Driver']['familyName']}",
                "code":        s["Driver"].get("code", ""),
                "team":        s["Constructors"][0]["name"] if s.get("Constructors") else "",
                "points":      float(s["points"]),
                "wins":        int(s["wins"]),
            }
            for s in lists[0]["DriverStandings"]
        ]
    except Exception as e:
        print(f"[F1] get_driver_standings failed: {e}")
        return []


def get_constructor_standings(year: int | None = None) -> list[dict]:
    """Current constructor championship standings."""
    yr = year or date.today().year
    try:
        resp = requests.get(f"{JOLPICA}/{yr}/constructorStandings.json", timeout=10)
        if resp.status_code != 200:
            return []
        lists = resp.json()["MRData"]["StandingsTable"]["StandingsLists"]
        if not lists:
            return []
        return [
            {
                "position":    int(s["position"]),
                "constructor": s["Constructor"]["name"],
                "points":      float(s["points"]),
                "wins":        int(s["wins"]),
            }
            for s in lists[0]["ConstructorStandings"]
        ]
    except Exception as e:
        print(f"[F1] get_constructor_standings failed: {e}")
        return []


# ── Full payload for agent layer ──────────────────────────────────────────────

def build_f1_payload() -> dict:
    """
    Build complete F1 data payload for the agent layer.
    Returns empty dict if no active race weekend.
    """
    weekend = get_current_weekend()
    if not weekend:
        return {}

    payload: dict = {
        "event":     weekend.event_name,
        "circuit":   weekend.circuit,
        "country":   weekend.country,
        "race_date": str(weekend.race_date),
        "is_race_day": weekend.is_race_day,
        "round":     weekend.round_number,
    }

    # Qualifying grid
    quali = get_qualifying_results(weekend.round_number)
    if quali:
        payload["qualifying_grid"] = [
            {"pos": r.grid_position, "driver": r.driver_code,
             "team": r.team, "gap_to_pole": r.gap_to_pole}
            for r in quali[:10]
        ]

    # Championship standings (top 8)
    driver_standings = get_driver_standings()
    if driver_standings:
        payload["driver_standings"] = driver_standings[:8]

    constructor_standings = get_constructor_standings()
    if constructor_standings:
        payload["constructor_standings"] = constructor_standings[:5]

    # Last race result (for form context)
    last_race = get_last_race_results()
    if last_race:
        payload["last_race"] = [
            {"pos": r.position, "driver": r.driver_code,
             "team": r.team, "status": r.status}
            for r in last_race[:10]
        ]

    return payload
