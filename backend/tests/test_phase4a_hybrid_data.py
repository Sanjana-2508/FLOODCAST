import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app.services.hybrid_data_provenance import (
    reproducible_seed,
    synthetic_storage_path,
    validate_synthetic_storage_path,
    validate_numeric,
    validate_provenance,
    validate_real_synthetic_mixing,
    validate_synthetic_dataset,
    validate_timestamp,
    validate_unit,
)


class HybridDataProvenanceTests(unittest.TestCase):
    def real_record(self):
        return {
            "data_origin": "real",
            "source_name": "CWC",
            "source_reference": "data/raw/india/rwl_tel_hr_cwc_006_2021_2025.csv",
            "variable": "River water level",
            "unit": "m",
            "station_id": "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
            "timestamp": "2026-03-01T13:00:00",
            "numeric_value": 471.2,
            "quality_status": "unverified",
            "validation_status": "unverified",
            "generated_at": "2026-03-01T13:30:00Z",
        }

    def synthetic_record(self):
        record = self.real_record()
        record.update({
            "data_origin": "synthetic",
            "source_name": "FloodCast scenario generator",
            "source_reference": "data/synthetic/scenario.json",
            "quality_status": "unknown",
            "validation_status": "scenario_only",
            "generated_at": "2026-03-01T13:30:00Z",
            "random_seed": 42,
            "generator_version": "phase4a-test-1",
            "scenario_id": "pachegaon-demo",
            "assumptions": "Illustrative scenario only",
            "storage_path": "data/synthetic/scenario.json",
        })
        return record

    def test_real_provenance_validation(self):
        result = validate_provenance(self.real_record())
        self.assertTrue(result["valid"])
        self.assertEqual(result["data_origin"], "real")

    def test_synthetic_provenance_requires_synthetic_metadata(self):
        record = self.synthetic_record()
        record["random_seed"] = None
        result = validate_provenance(record)
        self.assertFalse(result["valid"])
        self.assertTrue(
            any("Synthetic provenance fields" in error for error in result["errors"])
        )

    def test_invalid_timestamp_numeric_and_unit_are_rejected(self):
        record = self.real_record()
        record["timestamp"] = "not-a-timestamp"
        record["numeric_value"] = float("inf")
        record["unit"] = "rivers"
        result = validate_provenance(record)
        self.assertFalse(result["valid"])
        self.assertFalse(validate_timestamp("not-a-timestamp"))
        self.assertFalse(validate_numeric(float("nan")))
        self.assertFalse(validate_unit("rivers"))

    def test_missing_observation_not_replaced_by_zero(self):
        record = self.real_record()
        record["numeric_value"] = None
        result = validate_provenance(record)
        self.assertFalse(result["valid"])
        self.assertIn(
            "numeric_value is missing or invalid",
            result["errors"],
        )

    def test_reproducible_seed_is_deterministic(self):
        first = reproducible_seed(12345)
        second = reproducible_seed(12345)
        self.assertEqual(first, second)

    def test_synthetic_dataset_must_not_mix_real_records(self):
        result = validate_synthetic_dataset([
            self.synthetic_record(),
            self.real_record(),
        ])
        self.assertFalse(result["valid"])
        self.assertTrue(
            any("synthetic records only" in error for error in result["errors"])
        )

    def test_mixed_synthetic_storage_paths_are_rejected(self):
        first = self.synthetic_record()
        second = self.synthetic_record()
        second["storage_path"] = "data/raw/india/not-synthetic.csv"
        result = validate_synthetic_dataset([first, second])
        self.assertFalse(result["valid"])
        self.assertTrue(
            any("storage_path" in error for error in result["errors"])
        )

    def test_real_record_cannot_use_scenario_only(self):
        record = self.real_record()
        record["quality_status"] = "scenario_only"
        record["validation_status"] = "scenario_only"
        result = validate_provenance(record)
        self.assertFalse(result["valid"])
        self.assertTrue(
            any("scenario_only" in error for error in result["errors"])
        )

    def test_mixing_is_blocked_by_default(self):
        result = validate_real_synthetic_mixing([
            self.real_record(),
            self.synthetic_record(),
        ])
        self.assertFalse(result["valid"])
        self.assertTrue(result["mixed"])

        explicit = validate_real_synthetic_mixing(
            [self.real_record(), self.synthetic_record()],
            allow_explicit_mixing=True,
        )
        self.assertTrue(explicit["valid"])
        self.assertTrue(explicit["mixed"])

    def test_synthetic_storage_is_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = synthetic_storage_path(
                "phase4a.json",
                root=root,
            )
            self.assertEqual(
                path,
                root / "data" / "synthetic" / "phase4a.json",
            )
            self.assertFalse(path.exists())

    def test_absolute_storage_path_outside_synthetic_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside" / "scenario.json"
            result = validate_synthetic_storage_path(
                outside,
                root=root,
            )
            self.assertFalse(result["valid"])

    def test_storage_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = validate_synthetic_storage_path(
                "data/synthetic/../../outside/scenario.json",
                root=root,
            )
            self.assertFalse(result["valid"])

    def test_misleading_substring_storage_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = validate_synthetic_storage_path(
                "other/data/synthetic/not-under-root.json",
                root=root,
            )
            self.assertFalse(result["valid"])


if __name__ == "__main__":
    unittest.main()
