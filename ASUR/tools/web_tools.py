"""Live weather and webpage fetching tools for JARVIS."""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import urlparse

import httpx

WMO_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}


def get_weather(location: str) -> dict[str, Any]:
    """Fetch current live weather conditions for a city or location via Open-Meteo.

    Args:
        location: City or place name (e.g. 'Bengaluru', 'New York', 'London').
    """
    place = location.strip()
    if not place:
        return {"status": "error", "message": "Location cannot be empty."}

    try:
        with httpx.Client(timeout=10.0) as client:
            geo_resp = client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": place, "count": 1, "language": "en", "format": "json"},
            )
            geo_resp.raise_for_status()
            geo_data = geo_resp.json()
            results = geo_data.get("results") or []
            if not results:
                return {"status": "not_found", "message": f"Location '{place}' not found."}

            best = results[0]
            lat, lon = best["latitude"], best["longitude"]
            wx_resp = client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": (
                        "temperature_2m,apparent_temperature,relative_humidity_2m,"
                        "wind_speed_10m,weather_code"
                    ),
                    "timezone": "auto",
                },
            )
            wx_resp.raise_for_status()
            wx_data = wx_resp.json()
    except httpx.HTTPError as exc:
        return {"status": "error", "message": f"Weather request failed: {exc}"}

    current = wx_data.get("current", {})
    code = current.get("weather_code")
    return {
        "status": "ok",
        "location": f"{best.get('name')}, {best.get('country', '')}".strip(", "),
        "temperature_c": current.get("temperature_2m"),
        "feels_like_c": current.get("apparent_temperature"),
        "humidity_percent": current.get("relative_humidity_2m"),
        "wind_kmh": current.get("wind_speed_10m"),
        "condition": WMO_WEATHER_CODES.get(code, f"Weather code {code}"),
        "observed_at": current.get("time"),
    }


def _strip_html(raw_html: str) -> str:
    cleaned = re.sub(r"(?is)<(script|style|noscript).*?>.*?</\1>", " ", raw_html)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    cleaned = html.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def fetch_webpage(url: str, max_chars: int = 4000) -> dict[str, Any]:
    """Fetch and extract readable plain text from an HTTP/HTTPS webpage.

    Args:
        url: Webpage URL starting with http:// or https://.
        max_chars: Maximum number of text characters to return (capped at 8000).
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {"status": "error", "message": "URL must start with http:// or https://."}

    safe_limit = max(200, min(max_chars, 8000))
    try:
        with httpx.Client(timeout=12.0, follow_redirects=True) as client:
            resp = client.get(
                url.strip(),
                headers={"User-Agent": "JARVIS-Agent/1.0"},
            )
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        return {"status": "error", "message": f"Failed to fetch URL: {exc}"}

    text = _strip_html(resp.text)
    return {
        "status": "ok",
        "url": str(resp.url),
        "content_length": len(text),
        "excerpt": text[:safe_limit],
    }
