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
