import unittest
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import app
from app.services.pachegaon_rainfall_service import (
    align_pachegaon_historical_rainfall,
    get_pachegaon_historical_rainfall_status,
    validate_historical_rainfall_value,
)


class PachegaonPhase3BRainfallTests(unittest.TestCase):
    def test_rainfall_status_exposes_real_grid_summary(self):
        status = get_pachegaon_historical_rainfall_status()
        self.assertEqual(status["status"], "available")
        self.assertEqual(status["source"], "India Meteorological Department")
        self.assertEqual(status["units"], "mm")
        self.assertEqual(len(status["observations"]), 366)
        self.assertFalse(status["used_in_forecast"])

    def test_rainfall_timestamp_alignment_status_has_no_values(self):
        timestamp = datetime(2026, 3, 1, 13, 0)
        status = align_pachegaon_historical_rainfall(
            timestamp
        )
        self.assertEqual(status["status"], "unavailable")
        self.assertEqual(
            status["observation_timestamp"],
            "2026-03-01T13:00:00",
        )
        self.assertEqual(status["observations"], [])

    def test_missing_timestamp_is_unavailable(self):
        status = align_pachegaon_historical_rainfall(None)
        self.assertEqual(status["status"], "unavailable")
        self.assertIsNone(status["observation_timestamp"])
        self.assertEqual(status["observations"], [])

    def test_invalid_rainfall_values_are_rejected(self):
        for value in (
            None,
            "",
            "not-a-number",
            float("nan"),
            float("inf"),
            -1.0,
            True,
        ):
            with self.subTest(value=value):
                self.assertFalse(
                    validate_historical_rainfall_value(value)
                )
        self.assertTrue(
            validate_historical_rainfall_value("12.5")
        )
        self.assertTrue(
            validate_historical_rainfall_value(12.5)
        )

    def test_rainfall_endpoint_is_isolated_and_unavailable(self):
        client = TestClient(app)
        response = client.get(
            "/api/experimental/pachegaon/rainfall"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "unavailable")
        self.assertFalse(payload["used_in_forecast"])
        self.assertEqual(payload["observations"], [])


if __name__ == "__main__":
    unittest.main()
