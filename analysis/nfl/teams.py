"""The 32 NFL franchises, and the abbreviation traps around them.

WHY THIS EXISTS. `load_teams()` returns 36 rows, not 32 (measured 2026-08-20).
The extras are historical and alias abbreviations:

    OAK   Raiders before the 2020 move to Las Vegas   -> LV
    SD    Chargers before the 2017 move to LA         -> LAC
    STL   Rams before the 2016 move back to LA        -> LA
    LAR   an alias for the Rams, alongside LA         -> LA

None of those four appear anywhere in `load_pbp()` — nflverse normalises play
data to the CURRENT abbreviation across all 27 seasons, so franchise history is
continuous. A 2019 Raiders play is already tagged `LV` even though the team
played that season in Oakland, which is what makes a prior-2-season rating for
Las Vegas correctly include the Oakland years.

The trap is joining on `load_teams()` and silently gaining four phantom teams
that can never match a play. Use CURRENT_FRANCHISES, and let
assert_current_franchises() fail loudly if a frame disagrees.
"""
from __future__ import annotations

# The 32 franchises as nflverse tags them in play-by-play.
CURRENT_FRANCHISES: frozenset[str] = frozenset({
    "ARI", "ATL", "BAL", "BUF", "CAR", "CHI", "CIN", "CLE",
    "DAL", "DEN", "DET", "GB", "HOU", "IND", "JAX", "KC",
    "LA", "LAC", "LV", "MIA", "MIN", "NE", "NO", "NYG",
    "NYJ", "PHI", "PIT", "SEA", "SF", "TB", "TEN", "WAS",
})

# Legacy or alias tags that must never reach a rating. Mapped to the franchise
# they belong to, so a stray value can be corrected rather than dropped.
LEGACY_ABBREVIATIONS: dict[str, str] = {
    "OAK": "LV",    # Oakland -> Las Vegas, 2020
    "SD": "LAC",    # San Diego -> Los Angeles, 2017
    "STL": "LA",    # St. Louis -> Los Angeles, 2016
    "LAR": "LA",    # alias for the Rams
}


def canonical(abbr: str) -> str:
    """The current franchise tag for ``abbr``, mapping legacy tags forward."""
    return LEGACY_ABBREVIATIONS.get(abbr, abbr)


def assert_current_franchises(abbrs) -> None:
    """Raise unless ``abbrs`` is exactly the 32 current franchises.

    Loud rather than lenient: a rating table with 31 teams means a franchise
    silently vanished from a join, and one with 33 usually means a null slipped
    through as its own group. Both produce plausible-looking output.
    """
    got = set(abbrs)
    missing = sorted(CURRENT_FRANCHISES - got)
    extra = sorted(got - CURRENT_FRANCHISES)
    if missing or extra:
        raise ValueError(
            f"expected the 32 current franchises; missing={missing} "
            f"extra={extra}. Legacy tags map forward via "
            f"teams.canonical(); see analysis/nfl/teams.py."
        )
