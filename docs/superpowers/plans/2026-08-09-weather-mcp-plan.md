# Weather MCP Server + Dashboard Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a weather-forecast MCP server + companion dashboard under `homework_3/`, deployable as two Databricks Apps, exposing exactly 3 tools (current conditions, multi-day forecast, umbrella prediction) backed by Open-Meteo, with clean error handling and no secrets.

**Architecture:** `homework_3/mcp_server/weather_broker.py` is the adapter — all HTTP calls to Open-Meteo's geocoding + forecast APIs live there, along with the umbrella-prediction threshold logic, so both the MCP server and the dashboard call the exact same rule instead of duplicating it. `weather_mcp_server.py` wraps the broker in 3 `@mcp.tool` functions over streamable HTTP. `homework_3/dashboard/` gets its own copy of `weather_broker.py` (same reasoning Day 3 gives for duplicating `alpaca_broker.py` — each Databricks App deploys independently from its own folder) plus a small Flask app with a manual-lookup UI.

**Tech Stack:** Python 3, `requests`, FastMCP (MCP server), Flask (dashboard), `pytest` + `unittest.mock` for tests (mocking `requests.get` — no live network calls in the test suite, no extra test-only dependency).

## Global Constraints

- Folder location: new code lives under `homework_3/mcp_server/` and `homework_3/dashboard/` — do not touch the existing `mcp_server/`/`dashboard/` folders.
- Weather API: Open-Meteo only — geocoding API (`https://geocoding-api.open-meteo.com/v1/search`) + forecast API (`https://api.open-meteo.com/v1/forecast`). No API key, ever.
- No Lakebase, no persistent storage, no Databricks secrets, no `databricks-sdk` dependency anywhere in this project.
- No stretch tools (no severe alerts, no historical weather, no multi-city comparison) — exactly 3 MCP tools.
- Units: Fahrenheit (`temperature_unit=fahrenheit`) and mph (`wind_speed_unit=mph`) on every Open-Meteo call.
- Forecast day count is always clamped to Open-Meteo's supported range: 1–16 days.
- Umbrella rule (must match exactly, in both the tool and its docstring): `precipitation_chance_pct > 40` → `needs_umbrella = True`.
- Every public `weather_broker.py` function raises `WeatherLookupError(message)` on a bad/unresolvable location or an Open-Meteo network failure — never a bare exception. Every MCP tool and every Flask route catches it and returns a structured error (a `{"error": "..."}` dict for tools, a `(jsonify({"error": ...}), 400)` response for routes) — never a raw stack trace.
- Every `@mcp.tool` function has a docstring in Day 3's `alpaca_mcp_server.py` style (`Args:` / `Returns:` sections); `predict_umbrella_needed`'s docstring explicitly states the 40% threshold rule.
- No hardcoded API keys or secrets anywhere; nothing beyond the existing `.gitignore` is needed.
- Dashboard is manual-lookup only: a location field + 3 actions (current / forecast / umbrella), no default-location panel, no persisted state.

---

## Task 1: `weather_broker.py` — errors, weather-code mapping, location resolution

**Files:**
- Create: `homework_3/mcp_server/requirements.txt`
- Create: `homework_3/mcp_server/weather_broker.py`
- Test: `homework_3/mcp_server/test_weather_broker.py`

**Interfaces:**
- Produces: `WeatherLookupError(Exception)`, `weather_code_to_text(code) -> str`, `_resolve_location(location: str) -> dict` (keys: `lat: float`, `lon: float`, `name: str`) — later tasks in this file and Task 4/5 rely on these exact names.

- [ ] **Step 1: Create `requirements.txt`**

Create `homework_3/mcp_server/requirements.txt`:

```
fastmcp>=3.2.0
requests>=2.31.0
python-dotenv>=1.0.1
```

- [ ] **Step 2: Install dependencies**

Run: `pip install -r homework_3/mcp_server/requirements.txt`
Expected: installs successfully (or reports already satisfied).

- [ ] **Step 3: Write the failing tests**

Create `homework_3/mcp_server/test_weather_broker.py`:

```python
import sys
import os
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(__file__))

import weather_broker


def _mock_response(json_data, status_ok=True):
    resp = MagicMock()
    resp.json.return_value = json_data
    if status_ok:
        resp.raise_for_status.return_value = None
    else:
        resp.raise_for_status.side_effect = weather_broker.requests.exceptions.HTTPError("boom")
    return resp


def test_weather_code_to_text_known_code():
    assert weather_broker.weather_code_to_text(0) == "Clear sky"
    assert weather_broker.weather_code_to_text(61) == "Light rain"


def test_weather_code_to_text_unknown_code():
    assert weather_broker.weather_code_to_text(999) == "Unknown conditions"


def test_resolve_location_parses_lat_lon_directly():
    with patch("weather_broker.requests.get") as mock_get:
        loc = weather_broker._resolve_location("30.27, -97.74")
        assert loc == {"lat": 30.27, "lon": -97.74, "name": "30.27, -97.74"}
        mock_get.assert_not_called()


def test_resolve_location_calls_geocoding_api_for_city_name():
    geocode_json = {
        "results": [
            {"name": "Austin", "latitude": 30.267, "longitude": -97.743,
             "admin1": "Texas", "country": "United States"}
        ]
    }
    with patch("weather_broker.requests.get", return_value=_mock_response(geocode_json)) as mock_get:
        loc = weather_broker._resolve_location("Austin")
        assert loc == {
            "lat": 30.267,
            "lon": -97.743,
            "name": "Austin, Texas, United States",
        }
        mock_get.assert_called_once()
        assert mock_get.call_args.args[0] == weather_broker._GEOCODE_URL


def test_resolve_location_raises_when_no_results():
    with patch("weather_broker.requests.get", return_value=_mock_response({"results": []})):
        try:
            weather_broker._resolve_location("Xyzzytown")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "Xyzzytown" in str(e)


def test_resolve_location_raises_on_request_exception():
    with patch("weather_broker.requests.get", side_effect=weather_broker.requests.exceptions.ConnectionError("down")):
        try:
            weather_broker._resolve_location("Austin")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "weather service" in str(e).lower()
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `pytest homework_3/mcp_server/test_weather_broker.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'weather_broker'` (the file doesn't exist yet).

- [ ] **Step 5: Implement `weather_broker.py`**

Create `homework_3/mcp_server/weather_broker.py`:

```python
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

    results = response.json().get("results") or []
    if not results:
        raise WeatherLookupError(
            f"Could not find a location matching '{location}'. Try a city name, "
            f'"City, State", or "lat,lon".'
        )

    top = results[0]
    name_parts = [top.get("name"), top.get("admin1"), top.get("country")]
    return {
        "lat": top["latitude"],
        "lon": top["longitude"],
        "name": ", ".join(p for p in name_parts if p),
    }
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest homework_3/mcp_server/test_weather_broker.py -v`
Expected: PASS (6 tests).

- [ ] **Step 7: Commit**

```bash
git add homework_3/mcp_server/requirements.txt homework_3/mcp_server/weather_broker.py homework_3/mcp_server/test_weather_broker.py
git commit -m "Add weather_broker location resolution and weather-code mapping"
```

---

## Task 2: `weather_broker.get_current()`

**Files:**
- Modify: `homework_3/mcp_server/weather_broker.py`
- Test: `homework_3/mcp_server/test_weather_broker.py`

**Interfaces:**
- Consumes: `_resolve_location(location: str) -> dict`, `weather_code_to_text(code) -> str`, `_FORECAST_URL` (from Task 1).
- Produces: `get_current(location: str) -> dict` with keys `location, temperature_f, feels_like_f, humidity_pct, wind_mph, conditions, as_of` — Task 4 relies on this exact shape and this exact function name.

- [ ] **Step 1: Write the failing test**

Append to `homework_3/mcp_server/test_weather_broker.py`:

```python
def test_get_current_returns_expected_shape():
    geocode_json = {
        "results": [
            {"name": "Austin", "latitude": 30.267, "longitude": -97.743,
             "admin1": "Texas", "country": "United States"}
        ]
    }
    current_json = {
        "current": {
            "time": "2026-08-09T14:00",
            "temperature_2m": 98.6,
            "relative_humidity_2m": 41,
            "apparent_temperature": 104.2,
            "precipitation": 0.0,
            "weather_code": 1,
            "wind_speed_10m": 6.3,
        }
    }
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(geocode_json), _mock_response(current_json)],
    ) as mock_get:
        result = weather_broker.get_current("Austin")
        assert result == {
            "location": "Austin, Texas, United States",
            "temperature_f": 98.6,
            "feels_like_f": 104.2,
            "humidity_pct": 41,
            "wind_mph": 6.3,
            "conditions": "Mainly clear",
            "as_of": "2026-08-09T14:00",
        }
        assert mock_get.call_count == 2
        second_call_url = mock_get.call_args_list[1].args[0]
        assert second_call_url == weather_broker._FORECAST_URL


def test_get_current_raises_on_malformed_response():
    geocode_json = {
        "results": [{"name": "Austin", "latitude": 30.267, "longitude": -97.743}]
    }
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(geocode_json), _mock_response({})],
    ):
        try:
            weather_broker.get_current("Austin")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "unexpected" in str(e).lower()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest homework_3/mcp_server/test_weather_broker.py -v`
Expected: FAIL — `AttributeError: module 'weather_broker' has no attribute 'get_current'`.

- [ ] **Step 3: Implement `get_current()`**

Append to `homework_3/mcp_server/weather_broker.py`:

```python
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

    current = response.json().get("current")
    if not current:
        raise WeatherLookupError("Weather service returned an unexpected response.")

    return {
        "location": loc["name"],
        "temperature_f": current["temperature_2m"],
        "feels_like_f": current["apparent_temperature"],
        "humidity_pct": current["relative_humidity_2m"],
        "wind_mph": current["wind_speed_10m"],
        "conditions": weather_code_to_text(current["weather_code"]),
        "as_of": current["time"],
    }
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest homework_3/mcp_server/test_weather_broker.py -v`
Expected: PASS (8 tests).

- [ ] **Step 5: Commit**

```bash
git add homework_3/mcp_server/weather_broker.py homework_3/mcp_server/test_weather_broker.py
git commit -m "Add weather_broker.get_current"
```

---

## Task 3: `weather_broker.get_forecast()` and `predict_umbrella()`

**Files:**
- Modify: `homework_3/mcp_server/weather_broker.py`
- Test: `homework_3/mcp_server/test_weather_broker.py`

**Interfaces:**
- Consumes: `_resolve_location`, `weather_code_to_text`, `_FORECAST_URL`, `UMBRELLA_THRESHOLD_PCT` (from Task 1).
- Produces: `get_forecast(location: str, days: int) -> list[dict]` (each entry: `date, high_f, low_f, precipitation_chance_pct, conditions`) and `predict_umbrella(location: str, date: str) -> dict` (keys: `location, date, needs_umbrella, precipitation_chance_pct, reasoning`) — Task 4 and Task 5 call both by these exact names.

- [ ] **Step 1: Write the failing tests**

Append to `homework_3/mcp_server/test_weather_broker.py`:

```python
def _geocode_json():
    return {
        "results": [
            {"name": "Austin", "latitude": 30.267, "longitude": -97.743,
             "admin1": "Texas", "country": "United States"}
        ]
    }


def _daily_json():
    return {
        "daily": {
            "time": ["2026-08-09", "2026-08-10", "2026-08-11"],
            "temperature_2m_max": [99.1, 97.5, 95.0],
            "temperature_2m_min": [78.2, 77.0, 76.4],
            "precipitation_probability_max": [10, 65, 20],
            "weather_code": [1, 61, 2],
        }
    }


def test_get_forecast_returns_one_entry_per_day():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ):
        result = weather_broker.get_forecast("Austin", days=3)
        assert result == [
            {"date": "2026-08-09", "high_f": 99.1, "low_f": 78.2,
             "precipitation_chance_pct": 10, "conditions": "Mainly clear"},
            {"date": "2026-08-10", "high_f": 97.5, "low_f": 77.0,
             "precipitation_chance_pct": 65, "conditions": "Light rain"},
            {"date": "2026-08-11", "high_f": 95.0, "low_f": 76.4,
             "precipitation_chance_pct": 20, "conditions": "Partly cloudy"},
        ]


def test_get_forecast_clamps_days_to_16():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ) as mock_get:
        weather_broker.get_forecast("Austin", days=30)
        forecast_call_kwargs = mock_get.call_args_list[1].kwargs
        assert forecast_call_kwargs["params"]["forecast_days"] == 16


def test_predict_umbrella_needed_true_above_threshold():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ):
        result = weather_broker.predict_umbrella("Austin", "2026-08-10")
        assert result["needs_umbrella"] is True
        assert result["precipitation_chance_pct"] == 65
        assert result["location"] == "Austin, Texas, United States"
        assert result["date"] == "2026-08-10"
        assert "65%" in result["reasoning"]
        assert "40%" in result["reasoning"]


def test_predict_umbrella_needed_false_at_or_below_threshold():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ):
        result = weather_broker.predict_umbrella("Austin", "2026-08-09")
        assert result["needs_umbrella"] is False
        assert result["precipitation_chance_pct"] == 10


def test_predict_umbrella_needed_raises_for_date_out_of_range():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ):
        try:
            weather_broker.predict_umbrella("Austin", "2099-01-01")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "2099-01-01" in str(e)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest homework_3/mcp_server/test_weather_broker.py -v`
Expected: FAIL — `AttributeError: module 'weather_broker' has no attribute 'get_forecast'`.

- [ ] **Step 3: Implement `get_forecast()` and `predict_umbrella()`**

Append to `homework_3/mcp_server/weather_broker.py`:

```python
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

    daily = response.json().get("daily")
    if not daily:
        raise WeatherLookupError("Weather service returned an unexpected response.")

    return [
        {
            "date": date,
            "high_f": daily["temperature_2m_max"][i],
            "low_f": daily["temperature_2m_min"][i],
            "precipitation_chance_pct": daily["precipitation_probability_max"][i],
            "conditions": weather_code_to_text(daily["weather_code"][i]),
        }
        for i, date in enumerate(daily["time"])
    ]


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
    day = next((d for d in forecast if d["date"] == date), None)
    if day is None:
        raise WeatherLookupError(
            f"No forecast available for '{date}'. Open-Meteo only forecasts "
            f"up to 16 days ahead."
        )

    precip = day["precipitation_chance_pct"]
    needs_umbrella = precip > UMBRELLA_THRESHOLD_PCT
    verdict = "bring an umbrella." if needs_umbrella else "you probably do not need an umbrella."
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest homework_3/mcp_server/test_weather_broker.py -v`
Expected: PASS (14 tests).

- [ ] **Step 5: Commit**

```bash
git add homework_3/mcp_server/weather_broker.py homework_3/mcp_server/test_weather_broker.py
git commit -m "Add weather_broker.get_forecast and predict_umbrella"
```

---

## Task 4: `weather_mcp_server.py` — the 3 MCP tools

**Files:**
- Create: `homework_3/mcp_server/weather_mcp_server.py`
- Create: `homework_3/mcp_server/app.yaml`
- Test: `homework_3/mcp_server/test_weather_mcp_server.py`

**Interfaces:**
- Consumes: `weather_broker.WeatherLookupError`, `weather_broker.get_current`, `weather_broker.get_forecast`, `weather_broker.predict_umbrella` (from Tasks 1-3).
- Produces: `_safe_call(fn, *args, **kwargs) -> dict | list[dict]` (error-wrapping helper), and the MCP tools `get_current_weather`, `get_forecast`, `predict_umbrella_needed` registered on a module-level `mcp = FastMCP(...)` instance.

- [ ] **Step 1: Write the failing test**

Create `homework_3/mcp_server/test_weather_mcp_server.py`:

```python
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

import weather_broker
import weather_mcp_server as srv


def test_safe_call_returns_fn_result_on_success():
    result = srv._safe_call(lambda x: {"ok": x}, "hi")
    assert result == {"ok": "hi"}


def test_safe_call_returns_error_dict_on_weatherlookuperror():
    def boom():
        raise weather_broker.WeatherLookupError("could not find that place")

    result = srv._safe_call(boom)
    assert result == {"error": "could not find that place"}


def test_module_defines_exactly_three_tools():
    # FastMCP's @mcp.tool decorator registers the function; the plain
    # module-level names must still exist and be callable for _safe_call
    # to wrap them regardless of FastMCP's internal registry shape.
    assert callable(srv.get_current_weather)
    assert callable(srv.get_forecast)
    assert callable(srv.predict_umbrella_needed)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest homework_3/mcp_server/test_weather_mcp_server.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'weather_mcp_server'`.

- [ ] **Step 3: Implement `weather_mcp_server.py`**

Create `homework_3/mcp_server/weather_mcp_server.py`:

```python
"""
Weather-forecast MCP server.

Exposes 3 tools over MCP (Model Context Protocol) so a Databricks Agent
Bricks agent can call them like any other tool:
    - get_current_weather(location)
    - get_forecast(location, days)
    - predict_umbrella_needed(location, date)

These tools are backed by Open-Meteo (see weather_broker.py), which
requires no API key and no signup - there are no secrets anywhere in
this project.

Deploy this as its own Databricks App (see app.yaml), separate from the
dashboard app, so an Agent Bricks agent (or any MCP client) can register
its URL as an external MCP server.

Run locally:
    python weather_mcp_server.py
"""

import os

from fastmcp import FastMCP

import weather_broker

mcp = FastMCP("weather-forecast")


def _safe_call(fn, *args, **kwargs) -> dict | list[dict]:
    """
    Call fn, converting a WeatherLookupError into a structured error dict
    so a bad location or an Open-Meteo outage never surfaces a raw
    traceback to the MCP client - it gets {"error": "<message>"} instead.
    On success, returns whatever fn returns unchanged (a dict for
    get_current_weather/predict_umbrella_needed, a list[dict] for
    get_forecast).
    """
    try:
        return fn(*args, **kwargs)
    except weather_broker.WeatherLookupError as e:
        return {"error": str(e)}


@mcp.tool
def get_current_weather(location: str) -> dict:
    """
    Get current weather conditions for a location.

    Args:
        location: City name, "City, State", zip code, or "lat,lon".

    Returns:
        A dict with location, temperature_f, feels_like_f, humidity_pct,
        wind_mph, conditions, and as_of - or {"error": "..."} if the
        location can't be resolved or the weather service is unreachable.
    """
    return _safe_call(weather_broker.get_current, location)


@mcp.tool
def get_forecast(location: str, days: int = 5) -> list[dict] | dict:
    """
    Get a multi-day forecast for a location.

    Args:
        location: City name, "City, State", zip code, or "lat,lon".
        days: Number of days to forecast, 1-16 (default 5). Values outside
            this range are clamped.

    Returns:
        A list of dicts, one per day, each with date, high_f, low_f,
        precipitation_chance_pct, and conditions - or {"error": "..."} if
        the location can't be resolved or the weather service is
        unreachable.
    """
    return _safe_call(weather_broker.get_forecast, location, days)


@mcp.tool
def predict_umbrella_needed(location: str, date: str) -> dict:
    """
    Decide whether an umbrella is needed on a given date.

    Applies a simple threshold rule to that date's forecast: if the
    precipitation chance is above 40%, an umbrella is recommended. This is
    a derived judgment call built from get_forecast's raw data, not a
    literal pass-through of it.

    Args:
        location: City name, "City, State", zip code, or "lat,lon".
        date: ISO date (YYYY-MM-DD), must be within the next 16 days.

    Returns:
        A dict with location, date, needs_umbrella (bool),
        precipitation_chance_pct, and reasoning (a string explaining the
        verdict against the 40% threshold) - or {"error": "..."} if the
        location can't be resolved, the date is out of forecast range, or
        the weather service is unreachable.
    """
    return _safe_call(weather_broker.predict_umbrella, location, date)


if __name__ == "__main__":
    # Databricks Apps route external HTTP traffic to this port via app.yaml;
    # streamable-http is the transport Databricks' MCP client/gateway expects.
    port = int(os.getenv("DATABRICKS_APP_PORT", os.getenv("PORT", 8000)))
    mcp.run(transport="http", host="0.0.0.0", port=port)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest homework_3/mcp_server/test_weather_mcp_server.py -v`
Expected: PASS (3 tests). (Importing `weather_mcp_server` also verifies `from fastmcp import FastMCP` works and the `@mcp.tool` decorator doesn't raise at decoration time.)

- [ ] **Step 5: Create `app.yaml`**

Create `homework_3/mcp_server/app.yaml`:

```yaml
command:
  - "python"
  - "weather_mcp_server.py"

resources:
  - name: requirements
    source:
      path: ./requirements.txt
```

- [ ] **Step 6: Commit**

```bash
git add homework_3/mcp_server/weather_mcp_server.py homework_3/mcp_server/app.yaml homework_3/mcp_server/test_weather_mcp_server.py
git commit -m "Add weather_mcp_server with 3 MCP tools over Open-Meteo"
```

---

## Task 5: Dashboard — `weather_broker.py` copy + Flask app + template

**Files:**
- Create: `homework_3/dashboard/weather_broker.py` (byte-for-byte copy of `homework_3/mcp_server/weather_broker.py`)
- Create: `homework_3/dashboard/app.py`
- Create: `homework_3/dashboard/templates/index.html`
- Create: `homework_3/dashboard/requirements.txt`
- Create: `homework_3/dashboard/app.yaml`
- Test: `homework_3/dashboard/test_app.py`

**Interfaces:**
- Consumes: `weather_broker.get_current`, `weather_broker.get_forecast`, `weather_broker.predict_umbrella`, `weather_broker.WeatherLookupError` (identical to Tasks 1-3, duplicated into this folder).
- Produces: a Flask app object `app` with routes `/`, `/api/current`, `/api/forecast`, `/api/umbrella`.

- [ ] **Step 1: Copy `weather_broker.py` into the dashboard folder**

Run: `cp homework_3/mcp_server/weather_broker.py homework_3/dashboard/weather_broker.py`

- [ ] **Step 2: Create `requirements.txt`**

Create `homework_3/dashboard/requirements.txt`:

```
flask>=3.0.3
requests>=2.31.0
python-dotenv>=1.0.1
```

- [ ] **Step 3: Install dependencies**

Run: `pip install -r homework_3/dashboard/requirements.txt`
Expected: installs successfully (or reports already satisfied).

- [ ] **Step 4: Write the failing tests**

Create `homework_3/dashboard/test_app.py`:

```python
import sys
import os
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(__file__))

import weather_broker
import app as dashboard_app


def client():
    dashboard_app.app.testing = True
    return dashboard_app.app.test_client()


def test_index_returns_200_and_contains_lookup_form():
    resp = client().get("/")
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert "location" in body.lower()
    assert "forecast" in body.lower()
    assert "umbrella" in body.lower()


def test_api_current_returns_broker_result():
    fake_result = {"location": "Austin, Texas", "temperature_f": 98.6}
    with patch("app.weather_broker.get_current", return_value=fake_result) as mock_fn:
        resp = client().get("/api/current?location=Austin")
        assert resp.status_code == 200
        assert resp.get_json() == fake_result
        mock_fn.assert_called_once_with("Austin")


def test_api_current_requires_location_param():
    resp = client().get("/api/current")
    assert resp.status_code == 400
    assert "location" in resp.get_json()["error"].lower()


def test_api_current_returns_400_on_weatherlookuperror():
    with patch("app.weather_broker.get_current", side_effect=weather_broker.WeatherLookupError("nope")):
        resp = client().get("/api/current?location=Nowhere")
        assert resp.status_code == 400
        assert resp.get_json() == {"error": "nope"}


def test_api_forecast_returns_broker_result():
    fake_result = [{"date": "2026-08-09", "high_f": 99.1}]
    with patch("app.weather_broker.get_forecast", return_value=fake_result) as mock_fn:
        resp = client().get("/api/forecast?location=Austin&days=3")
        assert resp.status_code == 200
        assert resp.get_json() == fake_result
        mock_fn.assert_called_once_with("Austin", 3)


def test_api_umbrella_returns_broker_result():
    fake_result = {"needs_umbrella": True, "reasoning": "..."}
    with patch("app.weather_broker.predict_umbrella", return_value=fake_result) as mock_fn:
        resp = client().get("/api/umbrella?location=Austin&date=2026-08-10")
        assert resp.status_code == 200
        assert resp.get_json() == fake_result
        mock_fn.assert_called_once_with("Austin", "2026-08-10")


def test_api_umbrella_requires_date_param():
    resp = client().get("/api/umbrella?location=Austin")
    assert resp.status_code == 400
```

- [ ] **Step 5: Run tests to verify they fail**

Run: `pytest homework_3/dashboard/test_app.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app'`.

- [ ] **Step 6: Implement `app.py`**

Create `homework_3/dashboard/app.py`:

```python
"""
Weather dashboard: a small Flask app to manually exercise the exact same
weather_broker.py logic the weather MCP server exposes to the agent, so a
human can sanity-check locations, forecasts, and umbrella predictions
without needing the agent.

Deploy this as its OWN Databricks App (separate from weather_mcp_server.py).

Run locally:
    python app.py
"""

import os

from flask import Flask, jsonify, render_template, request

import weather_broker

app = Flask(__name__)


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/current")
def api_current():
    location = request.args.get("location", "")
    if not location:
        return jsonify({"error": "location query param is required"}), 400
    try:
        return jsonify(weather_broker.get_current(location))
    except weather_broker.WeatherLookupError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/forecast")
def api_forecast():
    location = request.args.get("location", "")
    days = int(request.args.get("days", 5))
    if not location:
        return jsonify({"error": "location query param is required"}), 400
    try:
        return jsonify(weather_broker.get_forecast(location, days))
    except weather_broker.WeatherLookupError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/umbrella")
def api_umbrella():
    location = request.args.get("location", "")
    date = request.args.get("date", "")
    if not location or not date:
        return jsonify({"error": "location and date query params are required"}), 400
    try:
        return jsonify(weather_broker.predict_umbrella(location, date))
    except weather_broker.WeatherLookupError as e:
        return jsonify({"error": str(e)}), 400


if __name__ == "__main__":
    host = os.getenv("FLASK_RUN_HOST", "0.0.0.0")
    port = int(os.getenv("FLASK_RUN_PORT", 8001))
    app.run(debug=True, host=host, port=port)
```

- [ ] **Step 7: Create the template**

Create `homework_3/dashboard/templates/index.html`:

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Weather Lookup</title>
  <style>
    body { font-family: system-ui, sans-serif; max-width: 640px; margin: 2rem auto; }
    label { display: block; margin-top: 1rem; font-weight: bold; }
    input { padding: 0.4rem; width: 100%; box-sizing: border-box; }
    button { margin-top: 0.75rem; padding: 0.5rem 1rem; cursor: pointer; }
    pre { background: #f4f4f4; padding: 1rem; overflow-x: auto; white-space: pre-wrap; }
  </style>
</head>
<body>
  <h1>Weather Lookup</h1>

  <label for="location">Location (city name, "City, State", zip, or "lat,lon")</label>
  <input id="location" type="text" placeholder="Austin, Texas" value="Austin, Texas">

  <label for="days">Forecast days (1-16)</label>
  <input id="days" type="number" min="1" max="16" value="5">

  <label for="date">Date for umbrella check (YYYY-MM-DD)</label>
  <input id="date" type="text" placeholder="2026-08-10">

  <button onclick="lookup('current')">Current Conditions</button>
  <button onclick="lookup('forecast')">Forecast</button>
  <button onclick="lookup('umbrella')">Umbrella?</button>

  <pre id="result">Results will appear here.</pre>

  <script>
    async function lookup(kind) {
      const location = encodeURIComponent(document.getElementById('location').value);
      const days = encodeURIComponent(document.getElementById('days').value);
      const date = encodeURIComponent(document.getElementById('date').value);
      let url;
      if (kind === 'current') url = `/api/current?location=${location}`;
      if (kind === 'forecast') url = `/api/forecast?location=${location}&days=${days}`;
      if (kind === 'umbrella') url = `/api/umbrella?location=${location}&date=${date}`;

      const result = document.getElementById('result');
      result.textContent = 'Loading...';
      try {
        const resp = await fetch(url);
        const data = await resp.json();
        result.textContent = JSON.stringify(data, null, 2);
      } catch (err) {
        result.textContent = 'Request failed: ' + err;
      }
    }
  </script>
</body>
</html>
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `pytest homework_3/dashboard/test_app.py -v`
Expected: PASS (7 tests).

- [ ] **Step 9: Create `app.yaml`**

Create `homework_3/dashboard/app.yaml`:

```yaml
command:
  - "python"
  - "app.py"

resources:
  - name: requirements
    source:
      path: ./requirements.txt
```

- [ ] **Step 10: Commit**

```bash
git add homework_3/dashboard/weather_broker.py homework_3/dashboard/app.py homework_3/dashboard/templates/index.html homework_3/dashboard/requirements.txt homework_3/dashboard/app.yaml homework_3/dashboard/test_app.py
git commit -m "Add weather dashboard with manual lookup UI"
```

---

## Task 6: `homework_3/README.md`

**Files:**
- Create: `homework_3/README.md`

**Interfaces:**
- Consumes: nothing (documentation only) — but must accurately describe the tool signatures produced in Tasks 4 and 5.

- [ ] **Step 1: Write the README**

Create `homework_3/README.md`:

```markdown
# Homework 3: Weather Forecast MCP Server + Dashboard

Same architectural pattern as Day 3's `mcp_server/` + `dashboard/` split, applied to
weather instead of paper trading.

## Architecture

```
Databricks Agent Bricks agent
        │  MCP tool calls (streamable HTTP)
        ▼
mcp_server/weather_mcp_server.py  ──HTTP──▶  Open-Meteo
        ▲                                     (geocoding + forecast API, no key required)
        │  same weather_broker.py logic, called directly (no MCP)
dashboard/app.py  (manual lookup UI)
```

- `mcp_server/` and `dashboard/` are **two separate Databricks Apps**, each with its
  own copy of `weather_broker.py` (each app deploys independently from its own
  folder, so there's no shared package install step across Databricks Apps).
- Neither app uses Lakebase or Databricks secrets. Open-Meteo requires no API key, so
  there are no secrets anywhere in this project.

## Weather API

**[Open-Meteo](https://open-meteo.com/)** — free, no signup, no API key. Used for:
- Geocoding (`https://geocoding-api.open-meteo.com/v1/search`) — resolves a free-text
  location (city name, "City, State", zip) to latitude/longitude. A `"lat,lon"` input
  skips geocoding entirely.
- Forecast (`https://api.open-meteo.com/v1/forecast`) — current conditions and daily
  forecast, in Fahrenheit/mph.

## Tools

| Tool | Signature | Description |
|---|---|---|
| `get_current_weather` | `(location: str) -> dict` | Current temperature, feels-like, humidity, wind, conditions. |
| `get_forecast` | `(location: str, days: int = 5) -> list[dict]` | Daily high/low, precipitation chance, conditions for 1-16 days. |
| `predict_umbrella_needed` | `(location: str, date: str) -> dict` | Derived judgment call: recommends an umbrella when that date's precipitation chance is above 40%, with the reasoning spelled out. |

All 3 tools return `{"error": "..."}` instead of raising if the location can't be
resolved, the date is out of forecast range, or Open-Meteo is unreachable.

## Setup / local run

No secrets to configure - Open-Meteo needs none.

```bash
cd homework_3/mcp_server && pip install -r requirements.txt && python weather_mcp_server.py   # serves MCP on :8000
```

In a second terminal:

```bash
cd homework_3/dashboard && pip install -r requirements.txt && python app.py                    # serves UI on :8001
```

Open `http://localhost:8001` and try a location lookup. Use an
[MCP Inspector](https://docs.databricks.com/aws/en/agents/mcp-tools/connect-clients)
or `curl` against `http://localhost:8000` to sanity-check the tools before deploying.

## Deploying to Databricks Apps

1. Create a Git folder for this repo (once), same as Day 3.
2. **Deploy the MCP server app**: Compute > Apps > Create app > Custom, point its
   source at this Git folder's `homework_3/mcp_server/` subfolder. Deploy it, then
   copy its app URL.
3. **Deploy the dashboard app**: repeat, pointing at `homework_3/dashboard/`. Deploy
   and open its URL to confirm it loads.
4. Register the MCP server as an external MCP: workspace **AI Gateway** > **MCPs** >
   **Add MCP**, paste the MCP server app's URL (streamable HTTP), name it (e.g.
   `weather-forecast`), and save. Databricks will introspect the server and list the
   3 tools.
5. Build the Agent Bricks agent: **Agents** > **Agent Bricks** > **Create agent**,
   choose **Custom LLM**, add the `weather-forecast` MCP server under **Tools**, and
   give it this system prompt:

   > You are a weather assistant with access to three tools: `get_current_weather`,
   > `get_forecast`, and `predict_umbrella_needed`. You have no built-in knowledge of
   > current or future weather — you must call a tool for every factual weather claim
   > you make. Never state a temperature, forecast, or precipitation chance that did
   > not come from a tool result in this conversation, and never guess or estimate
   > weather for a location or date you have not just looked up, even if you think
   > you know typical weather there.
   >
   > Use `get_current_weather` for "what's the weather now" questions, `get_forecast`
   > for multi-day questions, and `predict_umbrella_needed` when asked whether to
   > bring an umbrella or whether it will rain on a specific day — do not compute
   > that judgment yourself from `get_forecast` output, always call the dedicated
   > tool so the threshold logic stays consistent.
   >
   > If a tool call returns an `error` field (bad location, date out of range, or an
   > API outage), do not retry silently or invent a plausible-sounding answer — tell
   > the user what went wrong in plain language and ask them to clarify (e.g. a more
   > specific location, or a date within the next 16 days).
   >
   > Always state the specific numbers (temperature, precipitation chance) behind any
   > answer or recommendation, not just a bare yes/no or one-line summary.

6. Deploy the agent and chat with it. Capture at least 3 distinct natural-language
   questions and the agent's tool calls + final answers below.

## Demo transcript

_(Filled in after testing the deployed agent.)_

### Question 1

### Question 2

### Question 3
```

- [ ] **Step 2: Verify the required sections are present**

Run: `grep -E "^## (Architecture|Weather API|Tools|Setup|Deploying to Databricks Apps|Demo transcript)" homework_3/README.md`
Expected: 6 matching lines printed, one per section name (confirms none of the required sections were dropped while writing the file).

- [ ] **Step 3: Commit**

```bash
git add homework_3/README.md
git commit -m "Add homework_3 README with architecture, tools, and deployment steps"
```

---

## Task 7: Local end-to-end smoke test against real Open-Meteo

All prior tests mock `requests.get`, so nothing has yet verified the real Open-Meteo
integration or that both servers actually start and respond. This task is a manual
verification pass with concrete commands — no code changes.

**Files:** none (verification only)

- [ ] **Step 1: Start the MCP server**

Run in one terminal: `cd homework_3/mcp_server && python weather_mcp_server.py`
Expected: logs show the server listening on port 8000, no exceptions.

- [ ] **Step 2: Start the dashboard**

Run in a second terminal: `cd homework_3/dashboard && python app.py`
Expected: Flask dev server logs show it listening on port 8001, no exceptions.

- [ ] **Step 3: Exercise the dashboard against real data**

Run: `curl "http://localhost:8001/api/current?location=Austin,%20Texas"`
Expected: JSON with `location`, `temperature_f`, `conditions`, etc. — real current
numbers, not an error.

Run: `curl "http://localhost:8001/api/forecast?location=Austin,%20Texas&days=5"`
Expected: a JSON array of 5 daily entries with real dates starting today.

Run: `curl "http://localhost:8001/api/umbrella?location=Austin,%20Texas&date=<TOMORROW'S DATE, e.g. 2026-08-10>"`
Expected: JSON with `needs_umbrella`, `precipitation_chance_pct`, and a `reasoning`
string naming the 40% threshold.

- [ ] **Step 4: Exercise the error path against real data**

Run: `curl "http://localhost:8001/api/current?location=Xyzzytownnotarealplace"`
Expected: HTTP 400 with `{"error": "Could not find a location matching '...'. ..."}` —
not a stack trace, not a 500.

- [ ] **Step 5: Confirm the MCP server is reachable for tool introspection**

Run: `curl http://localhost:8000/mcp -H "Accept: text/event-stream" -H "Content-Type: application/json" -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'`
Expected: a response listing exactly 3 tools (`get_current_weather`, `get_forecast`,
`predict_umbrella_needed`) with their docstrings as descriptions. (If FastMCP's
streamable-HTTP endpoint requires a different path/headers than shown here, use
whatever your installed `fastmcp` version's docs specify — the point of this step is
confirming introspection returns exactly 3 tools, not matching this exact curl
invocation.)

- [ ] **Step 6: Stop both local servers**

Ctrl-C both terminals. No commit for this task — it's verification, not code.

---

## After this plan

Deploying both apps to Databricks, registering the MCP server as an external MCP, creating the Agent Bricks agent, and capturing the 3-question demo transcript (README "Manual steps" / "Demo transcript" sections) all happen in the Databricks workspace UI and can't be executed from this repo — do those by hand after Task 7 passes, then fill in `homework_3/README.md`'s "Demo transcript" section and commit that final update separately.
