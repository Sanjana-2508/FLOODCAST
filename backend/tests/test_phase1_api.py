import unittest
import math
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from httpx import Request, Response

from app.main import app
from app.routers.predictions import get_predictions
from app.services.india_hydrology_service import (
    STALE_AFTER_DAYS,
    classify_cwc_reading,
    get_all_indian_stations,
    get_latest_station_observation,
    get_historical_data_status,
    get_india_data_summary,
)
from app.services.india_monitoring_service import get_station_monitoring
from app.services.india_weather_service import get_india_weather
from app.services.karnataka_discharge_service import (
    get_discharge_summary,
    get_discharge_observations,
)


class Phase1StatusTests(unittest.TestCase):
    def test_cwc_quality_status_mapping(self):
        cases = [
            (745.12, "FINITE_UNVERIFIED", "finite_unverified"),
            (None, "FINITE_UNVERIFIED", "unknown"),
            (float("nan"), "FINITE_UNVERIFIED", "unknown"),
            (float("inf"), "FINITE_UNVERIFIED", "unknown"),
            (float("-inf"), "FINITE_UNVERIFIED", "unknown"),
            ("not-a-number", "FINITE_UNVERIFIED", "unknown"),
            (-1.25, "NEGATIVE_REVIEW", "negative_review"),
            (-1001.0, "EXTREME_NEGATIVE_REVIEW", "extreme_negative_review"),
            (None, "MISSING_NONFINITE", "missing_nonfinite"),
            (None, "NON_NUMERIC_REVIEW", "non_numeric_review"),
            (745.12, "UNKNOWN", "unknown"),
            (745.12, None, "unknown"),
            (745.12, "NEGATIVE_REVIEW", "unknown"),
            (-1.25, "FINITE_UNVERIFIED", "unknown"),
            (745.12, "MISSING_NONFINITE", "unknown"),
            (745.12, "NON_NUMERIC_REVIEW", "unknown"),
        ]

        for numeric_reading, quality_flag, expected_status in cases:
            metadata = classify_cwc_reading(
                raw_reading=str(numeric_reading),
                numeric_reading=numeric_reading,
                quality_flag=quality_flag,
            )
            self.assertEqual(metadata["reading_status"], expected_status)
            self.assertEqual(metadata["measurement_convention"], "unknown")
            self.assertEqual(
                metadata["measurement_convention_status"],
                "unverified",
            )
            self.assertFalse(
                metadata["validated_for_flood_decisions"]
            )

    def test_latest_positive_finite_reading_is_unverified(self):
        stations = get_all_indian_stations()
        qualifying = []

        for station in stations:
            observation = get_latest_station_observation(
                station["station_id"]
            )
            if observation is None:
                continue

            numeric = observation.get("numeric_reading")
            if (
                isinstance(numeric, (int, float))
                and math.isfinite(float(numeric))
                and float(numeric) >= 0
                and observation.get("quality_flag") == "FINITE_UNVERIFIED"
            ):
                qualifying.append((station["station_id"], observation))

        self.assertTrue(
            qualifying,
            "Expected at least one positive finite FINITE_UNVERIFIED "
            "latest CWC observation in the test database.",
        )

        station_id, observation = qualifying[0]
        self.assertIsNotNone(observation["numeric_reading"])
        self.assertGreaterEqual(observation["numeric_reading"], 0)
        self.assertEqual(
            observation["reading_status"],
            "finite_unverified",
        )
        self.assertEqual(
            observation["measurement_convention"],
            "unknown",
        )
        self.assertEqual(
            observation["measurement_convention_status"],
            "unverified",
        )
        self.assertFalse(
            observation["validated_for_flood_decisions"]
        )

    def test_cwc_observation_endpoint_preserves_fields_and_adds_metadata(self):
        stations = get_all_indian_stations()
        cwc_station = next(
            (
                station for station in stations
                if station["station_id"]
            ),
            None,
        )
        self.assertIsNotNone(cwc_station)

        client = TestClient(app)
        response = client.get(
            "/api/india/stations/"
            f"{cwc_station['station_id']}/observations?limit=1"
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("observations", payload)
        self.assertIn("station_id", payload)
        self.assertIn("data_source", payload)
        self.assertIn("total_records", payload)
        self.assertEqual(
            payload["measurement_convention"],
            "unknown",
        )
        self.assertEqual(
            payload["measurement_convention_status"],
            "unverified",
        )
        self.assertFalse(
            payload["validated_for_flood_decisions"]
        )

        if payload["observations"]:
            observation = payload["observations"][0]
            for field in (
                "source_row",
                "station_id",
                "timestamp",
                "raw_reading",
                "numeric_reading",
                "quality_flag",
            ):
                self.assertIn(field, observation)
            self.assertIn(
                observation["reading_status"],
                {
                    "finite_unverified",
                    "negative_review",
                    "extreme_negative_review",
                    "missing_nonfinite",
                    "non_numeric_review",
                    "unknown",
                },
            )
            self.assertFalse(
                observation["validated_for_flood_decisions"]
            )

    @patch(
        "app.services.india_monitoring_service.get_india_weather",
        return_value={
            "source": "Open-Meteo",
            "current": {},
            "rainfall_accumulation": {},
        },
    )
    def test_cwc_monitoring_preserves_nested_structure(self, _mock_weather):
        stations = get_all_indian_stations()
        cwc_station = next(
            (
                station for station in stations
                if station["station_id"]
            ),
            None,
        )
        self.assertIsNotNone(cwc_station)

        result = get_station_monitoring(cwc_station["station_id"])
        self.assertIsNotNone(result)
        self.assertIn("station", result)
        self.assertIn("river_observation", result)
        self.assertIn("weather", result)
        river = result["river_observation"]
        self.assertIn("source", river)
        self.assertIn("classification", river)
        self.assertIn("observation", river)
        self.assertEqual(
            river["measurement_convention"],
            "unknown",
        )
        self.assertEqual(
            river["measurement_convention_status"],
            "unverified",
        )
        self.assertFalse(
            river["validated_for_flood_decisions"]
        )
        if river["observation"] is not None:
            observation = river["observation"]
            self.assertIn("reading_status", observation)
            self.assertIn("measurement_convention", observation)
            self.assertIn(
                "measurement_convention_status",
                observation,
            )
            self.assertIn(
                "validated_for_flood_decisions",
                observation,
            )
            self.assertFalse(
                observation["validated_for_flood_decisions"]
            )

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
            "Historical multi-agency water-level and discharge observations",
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

    def test_prediction_status_endpoint_reports_gate_without_503_error(self):
        client = TestClient(app)
        response = client.get("/api/predictions/status")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["http_gate_status"], 503)
        self.assertFalse(payload["operational_warnings_available"])
        self.assertTrue(payload["experimental_simulator_available"])
        self.assertEqual(payload["status"], "gated_unvalidated")
        self.assertFalse(payload["live_data"])


if __name__ == "__main__":
    unittest.main()
