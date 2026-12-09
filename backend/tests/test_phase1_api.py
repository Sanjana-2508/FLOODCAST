import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import Request, Response

from app.main import app
from app.routers.predictions import get_predictions
from app.services.india_hydrology_service import (
    STALE_AFTER_DAYS,
    get_historical_data_status,
    get_india_data_summary,
)
from app.services.india_weather_service import get_india_weather
from app.services.karnataka_discharge_service import (
    get_discharge_summary,
    get_discharge_observations,
)


class Phase1StatusTests(unittest.TestCase):
    def test_historical_status_distinguishes_fresh_stale_and_unavailable(self):
        now = datetime.now(timezone.utc)
        fresh = get_historical_data_status(
            (now - timedelta(days=STALE_AFTER_DAYS - 1)).isoformat()
        )
        stale = get_historical_data_status(
            (now - timedelta(days=STALE_AFTER_DAYS + 1)).isoformat()
        )
        unavailable = get_historical_data_status(None)

        self.assertEqual(fresh["data_type"], "historical_observation")
        self.assertEqual(fresh["freshness"], "fresh")
        self.assertFalse(fresh["live_data"])
        self.assertEqual(stale["freshness"], "stale")
        self.assertFalse(stale["live_data"])
        self.assertEqual(unavailable["freshness"], "unavailable")
        self.assertIsNone(unavailable["latest_observation"])

    def test_exact_stale_rule_is_30_calendar_days(self):
        now = datetime.now(timezone.utc)
        older = get_historical_data_status(
            (now - timedelta(days=30, seconds=1)).isoformat()
        )

        self.assertEqual(STALE_AFTER_DAYS, 30)
        self.assertEqual(older["freshness"], "stale")

    def test_cwc_summary_has_actual_period_and_historical_metadata(self):
        summary = get_india_data_summary()

        self.assertEqual(summary["period"], "2021-2025")
        self.assertIn("start", summary["actual_period"])
        self.assertIn("end", summary["actual_period"])
        self.assertEqual(summary["dataset_period"], "2021-2025")
        self.assertIn("actual_period.start", summary["dataset_period_note"])
        self.assertIn("actual_period.end", summary["dataset_period_note"])
        self.assertEqual(
            summary["data_type"],
            "Historical hourly water-level telemetry",
        )
        self.assertEqual(
            summary["observation_type"],
            "historical_observation",
        )
        self.assertFalse(summary["live_data"])
        self.assertEqual(summary["stale_after_days"], 30)

    def test_kwd_summary_has_actual_period_and_historical_metadata(self):
        summary = get_discharge_summary()

        self.assertIn("start", summary["actual_period"])
        self.assertIn("end", summary["actual_period"])
        self.assertEqual(summary["data_type"], "historical_observation")
        self.assertFalse(summary["live_data"])
        self.assertEqual(summary["stale_after_days"], 30)

    def test_unknown_kwd_observation_is_unavailable(self):
        result = get_discharge_observations(
            "UNKNOWN-KWD-STATION"
        )
        client = TestClient(app)
        response = client.get(
            "/api/india/discharge/stations/"
            "UNKNOWN-KWD-STATION/observations"
        )

        self.assertIsNone(result)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.json()["detail"],
            "Discharge station not found.",
        )


class Phase1WeatherTests(unittest.TestCase):
    @patch("app.services.india_weather_service.httpx.get")
    def test_rainfall_aliases_are_preserved(self, mock_get):
        mock_response = Response(
            200,
            request=Request("GET", "https://api.open-meteo.com/v1/forecast"),
            json={
                "latitude": 12.9716,
                "longitude": 77.5946,
                "timezone": "Asia/Kolkata",
                "current": {"time": "2026-12-09T12:00", "precipitation": 0},
                "hourly": {
                    "time": [
                        "2026-12-09T09:00",
                        "2026-12-09T10:00",
                        "2026-12-09T11:00",
                        "2026-12-09T12:00",
                    ],
                    "precipitation": [1.0, 2.0, 3.0, 4.0],
                },
                "hourly_units": {"precipitation": "mm"},
            },
        )
        mock_get.return_value = mock_response

        weather = get_india_weather(12.9716, 77.5946)
        accumulation = weather["rainfall_accumulation"]

        self.assertEqual(weather["data_type"], "provider_modelled_weather")
        self.assertEqual(weather["availability"], "available")
        self.assertEqual(accumulation["last_6_hours_mm"], 10.0)
        self.assertEqual(accumulation["last_6h_mm"], 10.0)
        self.assertEqual(accumulation["last_24_hours_mm"], 10.0)
        self.assertEqual(accumulation["last_24h_mm"], 10.0)
        self.assertEqual(weather["last_6h_mm"], 10.0)
        self.assertEqual(weather["last_24h_mm"], 10.0)


class Phase1PredictionTests(unittest.TestCase):
    def test_synthetic_prediction_endpoint_is_unavailable(self):
        client = TestClient(app)
        response = client.get("/api/predictions/")

        self.assertEqual(response.status_code, 503)
        detail = response.json()["detail"]
        self.assertEqual(detail["status"], "unavailable")
        self.assertEqual(detail["data_type"], "synthetic_development")
        self.assertFalse(detail["live_data"])
        self.assertIn("not an India flood prediction", detail["message"])

    def test_prediction_function_always_returns_unavailable(self):
        with self.assertRaises(HTTPException) as context:
            get_predictions()

        self.assertEqual(context.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
