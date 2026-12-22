import csv
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.services.imd_real_rainfall_service import (
    PACHEGAON_GRID_STATION_ID,
    validate_real_rainfall_record,
)
from app.services.imd_real_rainfall_service import (
    load_pachegaon_imd_rainfall,
)
from app.services.pachegaon_rainfall_service import (
    get_pachegaon_historical_rainfall_status,
)


class Phase4DRealRainfallTests(unittest.TestCase):
    fields = [
        "data_origin",
        "source_name",
        "source_reference",
        "variable",
        "unit",
        "station_id",
        "timestamp",
        "numeric_value",
        "quality_status",
        "validation_status",
        "generated_at",
        "latitude",
        "longitude",
        "cadence",
        "spatial_resolution",
        "missing_value",
    ]

    def valid_record(self):
        return {
            "data_origin": "real",
            "source_name": "India Meteorological Department",
            "source_reference":
                "https://www.imdpune.gov.in/cmpg/Griddata/"
                "RF25.php?RF25=2024",
            "variable": "daily_grid_rainfall",
            "unit": "mm",
            "station_id": PACHEGAON_GRID_STATION_ID,
            "timestamp": "2024-06-01T00:00:00",
            "numeric_value": 12.5,
            "quality_status": "verified",
            "validation_status": "source_verified",
            "generated_at": "2026-01-01T00:00:00Z",
            "latitude": "19.50",
            "longitude": "74.75",
        }

    def test_valid_real_rainfall_record_passes(self):
        result = validate_real_rainfall_record(
            self.valid_record()
        )
        self.assertTrue(result["valid"], result["errors"])

    def test_missing_and_invalid_values_are_rejected(self):
        for numeric in (
            None,
            "not-a-number",
            float("nan"),
            float("inf"),
            -1.0,
            True,
        ):
            record = self.valid_record()
            record["numeric_value"] = numeric
            result = validate_real_rainfall_record(record)
            if numeric is None:
                self.assertFalse(result["valid"])
            else:
                self.assertFalse(result["valid"])

    def test_negative_rainfall_is_rejected(self):
        record = self.valid_record()
        record["numeric_value"] = -0.1
        result = validate_real_rainfall_record(record)
        self.assertFalse(result["valid"])
        self.assertTrue(
            any(
                "negative rainfall" in error
                for error in result["errors"]
            )
        )

    def test_timestamp_ordering_and_unit_validation(self):
        record = self.valid_record()
        record["timestamp"] = "not-a-timestamp"
        result = validate_real_rainfall_record(record)
        self.assertFalse(result["valid"])

        record = self.valid_record()
        record["unit"] = "m"
        result = validate_real_rainfall_record(record)
        self.assertFalse(result["valid"])

    def test_geographic_identity_is_required(self):
        record = self.valid_record()
        record["latitude"] = "not-a-coordinate"
        record["longitude"] = "not-a-coordinate"
        result = validate_real_rainfall_record(record)
        self.assertFalse(result["valid"])

    def test_real_synthetic_separation(self):
        record = self.valid_record()
        record["data_origin"] = "synthetic"
        record["validation_status"] = "scenario_only"
        result = validate_real_rainfall_record(record)
        self.assertFalse(result["valid"])

    def test_missing_source_file_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.csv"
            result = load_pachegaon_imd_rainfall(missing)
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["observations"], [])

    def test_missing_source_status_is_honest(self):
        status = get_pachegaon_historical_rainfall_status(
            datetime(2025, 1, 1)
        )
        self.assertIn(
            status["status"],
            {"available", "unavailable"},
        )
        if status["status"] == "available":
            self.assertTrue(
                status["observations"]
                == []
                or all(
                    observation["unit"] == "mm"
                    for observation in status["observations"]
                )
            )

    def test_exact_daily_alignment(self):
        status = get_pachegaon_historical_rainfall_status(
            datetime(2024, 6, 1)
        )
        self.assertEqual(status["status"], "available")
        self.assertEqual(
            status["cadence"],
            "daily",
        )
        self.assertEqual(
            len(status["observations"]),
            1,
        )
        self.assertEqual(
            status["observations"][0]["timestamp"],
            "2024-06-01T00:00:00",
        )

    def test_rainfall_endpoint_returns_real_or_unavailable(self):
        client = TestClient(app)
        response = client.get(
            "/api/experimental/pachegaon/rainfall"
            "?observation_timestamp=2024-06-01T00:00:00"
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn(
            payload["status"],
            {"available", "unavailable"},
        )
        self.assertFalse(
            payload.get("used_in_forecast", True)
        )

    def test_production_prediction_endpoint_remains_503(self):
        client = TestClient(app)
        response = client.get("/api/predictions/")
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
