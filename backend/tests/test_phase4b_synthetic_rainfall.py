import csv
import tempfile
import unittest
from pathlib import Path

from app.services.hybrid_data_provenance import (
    validate_synthetic_dataset,
    validate_timestamp,
    validate_unit,
)
from app.services.synthetic_rainfall_scenarios import (
    SCENARIO_PROFILES,
    generate_synthetic_rainfall_scenario,
    write_synthetic_rainfall_scenario,
)


class Phase4BSyntheticRainfallTests(unittest.TestCase):
    def test_all_three_scenarios_generate(self):
        for scenario_id in SCENARIO_PROFILES:
            records = generate_synthetic_rainfall_scenario(
                scenario_id
            )
            self.assertEqual(len(records), 48)
            self.assertEqual(
                records[0]["scenario_id"],
                scenario_id,
            )

    def test_same_seed_is_reproducible(self):
        first = generate_synthetic_rainfall_scenario(
            "heavy_rainfall",
            seed=98765,
        )
        second = generate_synthetic_rainfall_scenario(
            "heavy_rainfall",
            seed=98765,
        )
        self.assertEqual(first, second)

    def test_scenarios_have_distinguishable_profiles(self):
        normal = generate_synthetic_rainfall_scenario(
            "normal_monsoon"
        )
        heavy = generate_synthetic_rainfall_scenario(
            "heavy_rainfall"
        )
        extreme = generate_synthetic_rainfall_scenario(
            "extreme_rainfall"
        )

        normal_mean = sum(
            row["numeric_value"] for row in normal
        ) / len(normal)
        heavy_mean = sum(
            row["numeric_value"] for row in heavy
        ) / len(heavy)
        extreme_mean = sum(
            row["numeric_value"] for row in extreme
        ) / len(extreme)

        self.assertLess(normal_mean, heavy_mean)
        self.assertLess(heavy_mean, extreme_mean)

    def test_timestamps_units_and_numeric_values_are_valid(self):
        records = generate_synthetic_rainfall_scenario(
            "normal_monsoon"
        )
        validation = validate_synthetic_dataset(records)
        self.assertTrue(validation["valid"])

        for record in records:
            self.assertTrue(
                validate_timestamp(record["timestamp"])
            )
            self.assertTrue(
                validate_unit(record["unit"])
            )
            self.assertEqual(record["unit"], "mm")
            self.assertGreaterEqual(
                record["numeric_value"],
                0.0,
            )
            self.assertLess(
                record["numeric_value"],
                100.0,
            )

    def test_required_synthetic_provenance_is_present(self):
        records = generate_synthetic_rainfall_scenario(
            "extreme_rainfall"
        )
        for record in records:
            self.assertEqual(
                record["data_origin"],
                "synthetic",
            )
            self.assertEqual(
                record["validation_status"],
                "scenario_only",
            )
            self.assertEqual(
                record["quality_status"],
                "scenario_only",
            )
            self.assertEqual(
                record["random_seed"],
                SCENARIO_PROFILES[
                    record["scenario_id"]
                ]["seed"],
            )
            self.assertTrue(
                record["generator_version"]
            )
            self.assertTrue(
                record["scenario_id"]
            )
            self.assertTrue(
                record["assumptions"]
            )

    def test_invalid_values_and_missing_metadata_are_rejected(self):
        with self.assertRaises(ValueError):
            generate_synthetic_rainfall_scenario(
                "unknown_scenario"
            )
        with self.assertRaises(ValueError):
            generate_synthetic_rainfall_scenario(
                "normal_monsoon",
                hours=0,
            )

        records = generate_synthetic_rainfall_scenario(
            "normal_monsoon"
        )
        invalid = dict(records[0])
        invalid["numeric_value"] = float("nan")
        validation = validate_synthetic_dataset([invalid])
        self.assertFalse(validation["valid"])

        missing = dict(records[0])
        missing["scenario_id"] = None
        validation = validate_synthetic_dataset([missing])
        self.assertFalse(validation["valid"])

    def test_mixed_synthetic_storage_paths_are_rejected(self):
        records = generate_synthetic_rainfall_scenario(
            "normal_monsoon",
            hours=2,
        )
        records[1]["storage_path"] = (
            "data/processed/india/incorrect.csv"
        )
        validation = validate_synthetic_dataset(records)
        self.assertFalse(validation["valid"])
        self.assertTrue(
            any(
                "storage_path" in error
                for error in validation["errors"]
            )
        )

    def test_generation_does_not_modify_real_dataset(self):
        with tempfile.TemporaryDirectory() as temp_directory:
            root = Path(temp_directory)
            real_path = root / "real_observation.csv"
            real_path.write_text(
                "station_id,numeric_reading\n"
                "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR,471.337\n",
                encoding="utf-8",
            )
            before = real_path.read_bytes()

            result = write_synthetic_rainfall_scenario(
                "heavy_rainfall",
                root=root,
            )

            self.assertEqual(
                real_path.read_bytes(),
                before,
            )
            output = Path(result["path"])
            self.assertTrue(
                "data/synthetic" in output.as_posix()
            )
            self.assertTrue(output.exists())
            with output.open(
                "r",
                encoding="utf-8",
                newline="",
            ) as input_file:
                rows = list(csv.DictReader(input_file))
            self.assertEqual(len(rows), 48)


if __name__ == "__main__":
    unittest.main()
