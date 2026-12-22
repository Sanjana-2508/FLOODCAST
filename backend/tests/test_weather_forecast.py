import unittest
from unittest.mock import MagicMock, patch

from app.services.india_weather_service import get_india_weather


def _mock_open_meteo_response(hourly_times, precip_values, current_time="2026-12-22T14:30"):
    mock_resp = MagicMock()
    mock_resp.raise_for_status.return_value = None
    mock_resp.json.return_value = {
        "latitude": 19.5079,
        "longitude": 74.8064,
        "timezone": "Asia/Kolkata",
        "current": {
            "time": current_time,
            "temperature_2m": 26.5,
            "relative_humidity_2m": 40,
            "precipitation": 0.0,
            "wind_speed_10m": 8.0,
        },
        "hourly": {
            "time": hourly_times,
            "precipitation": precip_values,
        },
        "hourly_units": {"precipitation": "mm"},
    }
    return mock_resp


class IndiaWeatherForecastTests(unittest.TestCase):
    @patch("app.services.india_weather_service.httpx.get")
    def test_genuine_zero_precipitation_preserved_as_zero(self, mock_get):
        times = [f"2026-12-22T{h:02d}:00" for h in range(24)]
        precip = [0.0] * 24
        mock_get.return_value = _mock_open_meteo_response(times, precip)

        result = get_india_weather(19.5353, 74.8336)

        self.assertEqual(result["location"]["timezone"], "Asia/Kolkata")
        self.assertEqual(result["availability"], "available")
        self.assertEqual(result["rainfall_accumulation"]["last_6_hours_mm"], 0.0)
        self.assertEqual(result["rainfall_accumulation"]["last_24_hours_mm"], 0.0)

        call_params = mock_get.call_args.kwargs["params"]
        self.assertEqual(call_params["latitude"], 19.5353)
        self.assertEqual(call_params["longitude"], 74.8336)
        self.assertEqual(call_params["timezone"], "Asia/Kolkata")
        self.assertEqual(call_params["forecast_days"], 7)

    @patch("app.services.india_weather_service.httpx.get")
    def test_missing_none_precipitation_returns_none_not_zero(self, mock_get):
        times = [f"2026-12-22T{h:02d}:00" for h in range(24)]
        precip = [None] * 24
        mock_get.return_value = _mock_open_meteo_response(times, precip)

        result = get_india_weather(19.5353, 74.8336)

        self.assertIsNone(result["rainfall_accumulation"]["last_6_hours_mm"])
        self.assertIsNone(result["rainfall_accumulation"]["last_24_hours_mm"])

    @patch("app.services.india_weather_service.httpx.get")
    def test_multihour_precipitation_aggregation(self, mock_get):
        times = [f"2026-12-22T{h:02d}:00" for h in range(16)]
        precip = [0.5] * 10 + [1.0, 2.0, None, 3.0, 4.0, 0.0]
        mock_get.return_value = _mock_open_meteo_response(
            times, precip, current_time="2026-12-22T15:00"
        )

        result = get_india_weather(34.0837, 74.7973)

        # Last 6 hours (indices 10..15): 1.0 + 2.0 + None + 3.0 + 4.0 + 0.0 = 10.0
        self.assertEqual(result["rainfall_accumulation"]["last_6_hours_mm"], 10.0)
        # All 16 hours: 5.0 + 10.0 = 15.0
        self.assertEqual(result["rainfall_accumulation"]["last_24_hours_mm"], 15.0)


if __name__ == "__main__":
    unittest.main()
