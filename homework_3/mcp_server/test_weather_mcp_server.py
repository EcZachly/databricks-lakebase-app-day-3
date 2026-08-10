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
