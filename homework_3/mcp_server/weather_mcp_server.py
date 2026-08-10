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
