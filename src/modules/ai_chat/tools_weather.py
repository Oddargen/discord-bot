"""Open-Meteo weather tool."""

from __future__ import annotations

import json
from typing import Any

import aiohttp

TIMEOUT = aiohttp.ClientTimeout(total=15)
WEATHER_CODES = {
    0: "ciel dégagé",
    1: "principalement dégagé",
    2: "partiellement nuageux",
    3: "couvert",
    45: "brouillard",
    48: "brouillard givrant",
    51: "bruine légère",
    53: "bruine modérée",
    55: "bruine dense",
    61: "pluie légère",
    63: "pluie modérée",
    65: "pluie forte",
    71: "neige légère",
    73: "neige modérée",
    75: "neige forte",
    80: "averses légères",
    81: "averses modérées",
    82: "averses fortes",
    95: "orage",
    96: "orage avec grêle",
    99: "orage violent avec grêle",
}


def _label(code: Any) -> str:
    try:
        return WEATHER_CODES.get(int(code), f"code météo {code}")
    except (TypeError, ValueError):
        return "conditions inconnues"


async def weather(
    location: str,
    days: int = 3,
    *,
    session_factory: Any = aiohttp.ClientSession,
) -> str:
    location = location.strip()
    if not location:
        return json.dumps({"error": "empty location"})
    days = max(1, min(int(days), 5))
    try:
        async with session_factory(timeout=TIMEOUT) as session:
            async with session.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": location, "count": 1, "language": "fr", "format": "json"},
            ) as response:
                response.raise_for_status()
                places = (await response.json()).get("results") or []
            if not places:
                return json.dumps({"error": f"Location not found: {location}"})
            place = places[0]
            async with session.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": place["latitude"],
                    "longitude": place["longitude"],
                    "current": ("temperature_2m,apparent_temperature,weather_code,wind_speed_10m"),
                    "daily": (
                        "weather_code,temperature_2m_max,temperature_2m_min,"
                        "precipitation_probability_max"
                    ),
                    "timezone": "auto",
                    "forecast_days": days,
                },
            ) as response:
                response.raise_for_status()
                forecast = await response.json()
    except Exception as exc:
        return json.dumps({"error": f"weather lookup failed: {exc}"})

    current = forecast.get("current") or {}
    daily = forecast.get("daily") or {}
    dates = daily.get("time") or []
    daily_rows = []
    for index, date in enumerate(dates):
        daily_rows.append(
            {
                "date": date,
                "condition": _label((daily.get("weather_code") or [])[index]),
                "min_c": (daily.get("temperature_2m_min") or [])[index],
                "max_c": (daily.get("temperature_2m_max") or [])[index],
                "rain_probability": (daily.get("precipitation_probability_max") or [])[index],
            }
        )
    return json.dumps(
        {
            "location": ", ".join(
                part
                for part in (place.get("name"), place.get("admin1"), place.get("country"))
                if part
            ),
            "current": {
                "temperature_c": current.get("temperature_2m"),
                "feels_like_c": current.get("apparent_temperature"),
                "condition": _label(current.get("weather_code")),
                "wind_kmh": current.get("wind_speed_10m"),
            },
            "daily": daily_rows,
        },
        ensure_ascii=False,
    )
