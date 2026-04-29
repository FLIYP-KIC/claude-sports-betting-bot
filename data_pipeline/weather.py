from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import requests

BASE_URL = "https://api.open-meteo.com/v1/forecast"

STADIUMS: dict[str, tuple[float, float]] = {
    # NFL outdoor
    "Lambeau Field":            (44.5013, -88.0622),
    "Soldier Field":            (41.8623, -87.6167),
    "Gillette Stadium":         (42.0909, -71.2643),
    "MetLife Stadium":          (40.8135, -74.0745),
    "Arrowhead Stadium":        (39.0490, -94.4839),
    "Highmark Stadium":         (42.7738, -78.7870),
    "Acrisure Stadium":         (40.4468, -80.0158),
    "Cleveland Browns Stadium": (41.5061, -81.6995),
    "Empower Field":            (39.7439, -105.0201),
    "AT&T Stadium":             (32.7480, -97.0928),
    "Bank of America Stadium":  (35.2258, -80.8528),
    "Levi's Stadium":           (37.4032, -121.9698),
    "Lincoln Financial Field":  (39.9008, -75.1675),
    # MLB outdoor
    "Fenway Park":              (42.3467, -71.0972),
    "Wrigley Field":            (41.9484, -87.6553),
    "Nationals Park":           (38.8730, -77.0074),
    "Target Field":             (44.9817, -93.2779),
    "Kauffman Stadium":         (39.0517, -94.4803),
    "PNC Park":                 (40.4469, -80.0057),
    "Coors Field":              (39.7559, -104.9942),
    "Camden Yards":             (39.2839, -76.6218),
    "Globe Life Field":         (32.7473, -97.0822),
    "Angel Stadium":            (33.8003, -117.8827),
    "Oakland Coliseum":         (37.7516, -122.2005),
}


@dataclass
class GameWeather:
    venue: str
    temperature_f: float
    wind_speed_mph: float
    wind_direction_deg: float
    precipitation_mm: float
    description: str

    @property
    def is_significant_wind(self) -> bool:
        return self.wind_speed_mph >= 15

    @property
    def is_precipitation(self) -> bool:
        return self.precipitation_mm > 0.5


def get_game_weather(venue: str) -> Optional[GameWeather]:
    coords = STADIUMS.get(venue)
    if not coords:
        return None
    lat, lon = coords
    try:
        resp = requests.get(BASE_URL, params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,wind_speed_10m,wind_direction_10m,precipitation",
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "precipitation_unit": "mm",
            "timezone": "auto",
        }, timeout=10)
        resp.raise_for_status()
        current = resp.json()["current"]
        wind = current["wind_speed_10m"]
        precip = current["precipitation"]
        desc_parts = []
        if wind >= 20:
            desc_parts.append(f"Strong wind {wind:.0f}mph")
        elif wind >= 15:
            desc_parts.append(f"Wind {wind:.0f}mph")
        if precip > 0.5:
            desc_parts.append(f"Precipitation {precip:.1f}mm")
        return GameWeather(
            venue=venue,
            temperature_f=current["temperature_2m"],
            wind_speed_mph=wind,
            wind_direction_deg=current["wind_direction_10m"],
            precipitation_mm=precip,
            description=", ".join(desc_parts) or "Clear",
        )
    except Exception:
        return None
