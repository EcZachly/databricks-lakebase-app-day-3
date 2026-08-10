"""
Open-Meteo weather adapter.

All HTTP calls to Open-Meteo (geocoding + forecast) and all response
parsing live here - no raw `requests` calls belong in weather_mcp_server.py.
Open-Meteo requires no API key and no signup, so there are no secrets
anywhere in this module.

Swap-in note: to point this at a different weather provider, keep the
same 3 public function signatures (get_current, get_forecast,
predict_umbrella) and replace the requests.get(...) calls inside each
with that provider's API - callers (weather_mcp_server.py, dashboard's
app.py) do not need to change.
"""

import requests

_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

UMBRELLA_THRESHOLD_PCT = 40

_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Freezing fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Light rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Light snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Light rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherLookupError(Exception):
    """Raised when a location can't be resolved or Open-Meteo can't be reached."""


def weather_code_to_text(code) -> str:
    """Map an Open-Meteo WMO weather code to a short human-readable string."""
    if code is None:
        return "Unknown conditions"
    return _WEATHER_CODES.get(int(code), "Unknown conditions")


def _resolve_location(location: str) -> dict:
    """
    Resolve a free-text location to {lat, lon, name}.

    Accepts a city name, "City, State", zip code, or "lat,lon". If the
    input parses as two comma-separated floats, it's used directly as
    coordinates. Otherwise it's resolved via Open-Meteo's Geocoding API.
    """
    location = location.strip()
    if not location:
        raise WeatherLookupError("Location is required.")

    parts = location.split(",")
    if len(parts) == 2:
        try:
            lat = float(parts[0].strip())
            lon = float(parts[1].strip())
            return {"lat": lat, "lon": lon, "name": location}
        except ValueError:
            pass  # not "lat,lon" - fall through to geocoding

    try:
        response = requests.get(
            _GEOCODE_URL, params={"name": location, "count": 1}, timeout=10
        )
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        raise WeatherLookupError(f"Could not reach the weather service: {e}") from e

    try:
        results = response.json().get("results") or []
    except (ValueError, KeyError, TypeError) as e:
        raise WeatherLookupError(f"Weather service returned an unexpected response: {e}") from e

    if not results:
        raise WeatherLookupError(
            f"Could not find a location matching '{location}'. Try a city name, "
            f'"City, State", or "lat,lon".'
        )

    try:
        top = results[0]
        name_parts = [top.get("name"), top.get("admin1"), top.get("country")]
        return {
            "lat": top["latitude"],
            "lon": top["longitude"],
            "name": ", ".join(p for p in name_parts if p),
        }
    except (KeyError, TypeError) as e:
        raise WeatherLookupError(f"Weather service returned an unexpected response: {e}") from e


def get_current(location: str) -> dict:
    """Fetch current conditions for a location from Open-Meteo."""
    loc = _resolve_location(location)
    params = {
        "latitude": loc["lat"],
        "longitude": loc["lon"],
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "precipitation,weather_code,wind_speed_10m",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "auto",
    }
    try:
        response = requests.get(_FORECAST_URL, params=params, timeout=10)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        raise WeatherLookupError(f"Could not reach the weather service: {e}") from e

    try:
        current = response.json().get("current")
    except (ValueError, KeyError, TypeError) as e:
        raise WeatherLookupError(f"Weather service returned an unexpected response: {e}") from e

    if not current:
        raise WeatherLookupError("Weather service returned an unexpected response.")

    try:
        return {
            "location": loc["name"],
            "temperature_f": current["temperature_2m"],
            "feels_like_f": current["apparent_temperature"],
            "humidity_pct": current["relative_humidity_2m"],
            "wind_mph": current["wind_speed_10m"],
            "conditions": weather_code_to_text(current["weather_code"]),
            "as_of": current["time"],
        }
    except (KeyError, TypeError, ValueError) as e:
        raise WeatherLookupError(f"Weather service returned an unexpected response: {e}") from e


def _fetch_daily(loc: dict, days: int) -> list[dict]:
    """Fetch the daily forecast block for an already-resolved location."""
    days = max(1, min(int(days), 16))
    params = {
        "latitude": loc["lat"],
        "longitude": loc["lon"],
        "daily": "temperature_2m_max,temperature_2m_min,"
                 "precipitation_probability_max,weather_code",
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "auto",
        "forecast_days": days,
    }
    try:
        response = requests.get(_FORECAST_URL, params=params, timeout=10)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        raise WeatherLookupError(f"Could not reach the weather service: {e}") from e

    try:
        daily = response.json().get("daily")
        if not daily:
            raise WeatherLookupError("Weather service returned an unexpected response.")
        return [
            {
                "date": date,
                "high_f": daily["temperature_2m_max"][i] if daily["temperature_2m_max"][i] is not None else 0,
                "low_f": daily["temperature_2m_min"][i] if daily["temperature_2m_min"][i] is not None else 0,
                "precipitation_chance_pct": daily["precipitation_probability_max"][i] if daily["precipitation_probability_max"][i] is not None else 0,
                "conditions": weather_code_to_text(daily["weather_code"][i]),
            }
            for i, date in enumerate(daily["time"])
        ]
    except WeatherLookupError:
        raise
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise WeatherLookupError(f"Weather service returned an unexpected response: {e}") from e


def get_forecast(location: str, days: int) -> list[dict]:
    """Fetch a multi-day forecast (1-16 days) for a location from Open-Meteo."""
    loc = _resolve_location(location)
    return _fetch_daily(loc, days)


def predict_umbrella(location: str, date: str) -> dict:
    """
    Decide whether an umbrella is needed on `date`, based on that day's
    forecasted precipitation chance. Applies an explicit threshold rule
    (precipitation_chance_pct > UMBRELLA_THRESHOLD_PCT) rather than just
    returning the raw forecast.
    """
    loc = _resolve_location(location)
    forecast = _fetch_daily(loc, days=16)
    day = next((entry for entry in forecast if entry["date"] == date), None)
    if day is None:
        raise WeatherLookupError(
            f"No forecast available for '{date}'. Open-Meteo only forecasts "
            f"up to 16 days ahead."
        )

    precip = day["precipitation_chance_pct"]
    needs_umbrella = precip > UMBRELLA_THRESHOLD_PCT
    verdict = (
        "bring an umbrella."
        if needs_umbrella
        else "you probably do not need an umbrella."
    )
    comparison = "above" if needs_umbrella else "at or below"
    reasoning = (
        f"Precipitation chance is {precip}%, which is {comparison} the "
        f"{UMBRELLA_THRESHOLD_PCT}% threshold — {verdict}"
    )
    return {
        "location": loc["name"],
        "date": date,
        "needs_umbrella": needs_umbrella,
        "precipitation_chance_pct": precip,
        "reasoning": reasoning,
    }
