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
