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


def test_resolve_location_raises_on_malformed_json():
    resp = MagicMock()
    resp.raise_for_status.return_value = None
    resp.json.side_effect = ValueError("Expecting value")
    with patch("weather_broker.requests.get", return_value=resp):
        try:
            weather_broker._resolve_location("Austin")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "unexpected response" in str(e).lower()


def test_resolve_location_raises_on_missing_latitude():
    geocode_json = {
        "results": [
            {"name": "Austin", "longitude": -97.743,
             "admin1": "Texas", "country": "United States"}
        ]
    }
    with patch("weather_broker.requests.get", return_value=_mock_response(geocode_json)):
        try:
            weather_broker._resolve_location("Austin")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "unexpected response" in str(e).lower()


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


def test_get_current_raises_on_non_numeric_weather_code():
    geocode_json = {
        "results": [{"name": "Austin", "latitude": 30.267, "longitude": -97.743}]
    }
    current_json = {
        "current": {
            "time": "2026-08-09T14:00",
            "temperature_2m": 98.6,
            "relative_humidity_2m": 41,
            "apparent_temperature": 104.2,
            "precipitation": 0.0,
            "weather_code": "N/A",
            "wind_speed_10m": 6.3,
        }
    }
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(geocode_json), _mock_response(current_json)],
    ):
        try:
            weather_broker.get_current("Austin")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "unexpected" in str(e).lower()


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


def test_predict_umbrella_true_above_threshold():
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


def test_predict_umbrella_false_at_or_below_threshold():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ):
        result = weather_broker.predict_umbrella("Austin", "2026-08-09")
        assert result["needs_umbrella"] is False
        assert result["precipitation_chance_pct"] == 10


def test_predict_umbrella_raises_for_date_out_of_range():
    with patch(
        "weather_broker.requests.get",
        side_effect=[_mock_response(_geocode_json()), _mock_response(_daily_json())],
    ):
        try:
            weather_broker.predict_umbrella("Austin", "2099-01-01")
            assert False, "expected WeatherLookupError"
        except weather_broker.WeatherLookupError as e:
            assert "2099-01-01" in str(e)
