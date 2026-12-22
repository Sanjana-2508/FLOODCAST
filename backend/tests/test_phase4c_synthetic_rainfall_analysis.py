import tempfile
import unittest
from pathlib import Path

from app.services.synthetic_rainfall_analysis import (
    ILLUSTRATIVE_INTENSITY_BANDS,
    analyze_all_synthetic_scenarios,
    calculate_synthetic_rainfall_metrics,
)
from app.services.synthetic_rainfall_scenarios import (
    generate_synthetic_rainfall_scenario,
)


class Phase4CSyntheticRainfallAnalysisTests(unittest.TestCase):
    def test_existing_phase4b_inputs_pass(self):
        project_root = Path(__file__).resolve().parents[2]
        analysis = analyze_all_synthetic_scenarios(project_root)
        self.assertEqual(
            analysis["analysis_status"],
            "available",
        )
        for scenario in analysis["scenarios"].values():
            self.assertEqual(scenario["status"], "available")
    def test_calculations_for_known_values(self):
        records = [
            self.record("2026-06-01T00:00:00", 0.0),
            self.record("2026-06-01T01:00:00", 2.0),
            self.record("2026-06-01T02:00:00", 4.0),
            self.record("2026-06-01T03:00:00", 6.0),
        ]
        metrics = calculate_synthetic_rainfall_metrics(records)
        self.assertEqual(
            metrics["total_cumulative_rainfall_mm"],
            12.0,
        )
        self.assertEqual(
            metrics["mean_hourly_rainfall_mm"],
            3.0,
        )
        self.assertEqual(
            metrics["maximum_hourly_rainfall_mm"],
            6.0,
        )
        self.assertEqual(
            metrics["maximum_rolling_3_hour_mm"],
            12.0,
        )
        self.assertEqual(
            metrics["maximum_rolling_6_hour_mm"],
            None,
        )
        self.assertEqual(
            metrics["zero_rainfall_hours"],
            1,
        )

    def record(self, timestamp, value, scenario_id="normal_monsoon"):
        return {
            "data_origin": "synthetic",
            "source_name": "FloodCast Synthetic Scenario Generator",
            "source_reference":
                f"data/synthetic/{scenario_id}_hourly_rainfall.csv",
            "variable": "hourly_rainfall",
            "unit": "mm",
            "station_id": "SYNTHETIC_INDIA_CATCHMENT",
            "timestamp": timestamp,
            "numeric_value": value,
            "quality_status": "scenario_only",
            "validation_status": "scenario_only",
            "generated_at": "2026-01-01T00:00:00Z",
            "random_seed": 41001,
            "generator_version":
                "floodcast-synthetic-rainfall-1.0",
            "scenario_id": scenario_id,
            "assumptions": "Illustrative test data",
            "storage_path":
                f"data/synthetic/{scenario_id}_hourly_rainfall.csv",
        }

    def test_rolling_windows_are_past_and_current_only(self):
        records = [
            self.record(
                f"2026-06-01T{hour:02d}:00:00",
                float(hour + 1),
            )
            for hour in range(6)
        ]
        metrics = calculate_synthetic_rainfall_metrics(records)
        self.assertEqual(
            metrics["maximum_rolling_3_hour_mm"],
            15.0,
        )
        self.assertEqual(
            metrics["maximum_rolling_6_hour_mm"],
            21.0,
        )

    def test_missing_timestamp_is_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0),
            self.record(None, 2.0),
        ]
        with self.assertRaises(ValueError):
            calculate_synthetic_rainfall_metrics(records)

    def test_missing_hours_are_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0),
            self.record("2026-06-01T02:00:00", 2.0),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "exactly one hour",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_thirty_minute_intervals_are_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0),
            self.record("2026-06-01T00:30:00", 2.0),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "Sub-hour",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_ninety_minute_intervals_are_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0),
            self.record("2026-06-01T01:30:00", 2.0),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "Non-hourly",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_duplicate_timestamps_are_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0),
            self.record("2026-06-01T00:00:00", 2.0),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "Duplicate timestamps",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_out_of_order_timestamps_are_rejected(self):
        records = [
            self.record("2026-06-01T01:00:00", 1.0),
            self.record("2026-06-01T00:00:00", 2.0),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "strictly increasing",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_mixed_scenario_ids_are_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0, "normal_monsoon"),
            self.record("2026-06-01T01:00:00", 2.0, "heavy_rainfall"),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "Mixed scenario IDs",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_missing_scenario_id_is_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", 1.0),
        ]
        records[0]["scenario_id"] = None
        with self.assertRaisesRegex(
            ValueError,
            "scenario_id",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_missing_rainfall_is_not_treated_as_zero(self):
        records = [
            self.record("2026-06-01T00:00:00", None),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "missing rainfall",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_negative_rainfall_is_rejected(self):
        records = [
            self.record("2026-06-01T00:00:00", -1.0),
        ]
        with self.assertRaisesRegex(
            ValueError,
            "negative rainfall",
        ):
            calculate_synthetic_rainfall_metrics(records)

    def test_incorrect_unit_and_real_origin_are_rejected(self):
        records = generate_synthetic_rainfall_scenario(
            "normal_monsoon",
            hours=2,
        )
        incorrect_unit = dict(records[0])
        incorrect_unit["unit"] = "m"
        with self.assertRaises(ValueError):
            calculate_synthetic_rainfall_metrics([
                incorrect_unit,
                records[1],
            ])

        real_record = dict(records[0])
        real_record["data_origin"] = "real"
        with self.assertRaises(ValueError):
            calculate_synthetic_rainfall_metrics([
                real_record,
                records[1],
            ])

    def test_scenario_comparison_is_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data" / "synthetic").mkdir(
                parents=True,
                exist_ok=True,
            )

            for scenario_id in (
                "normal_monsoon",
                "heavy_rainfall",
                "extreme_rainfall",
            ):
                records = generate_synthetic_rainfall_scenario(
                    scenario_id
                )
                import csv
                path = (
                    root
                    / "data"
                    / "synthetic"
                    / f"{scenario_id}_hourly_rainfall.csv"
                )
                with path.open(
                    "w",
                    encoding="utf-8",
                    newline="",
                ) as output_file:
                    writer = csv.DictWriter(
                        output_file,
                        fieldnames=records[0].keys(),
                    )
                    writer.writeheader()
                    writer.writerows(records)

            first = analyze_all_synthetic_scenarios(root)
            second = analyze_all_synthetic_scenarios(root)
            self.assertEqual(first, second)
            normal = first["scenarios"][
                "normal_monsoon"
            ]["metrics"]
            heavy = first["scenarios"][
                "heavy_rainfall"
            ]["metrics"]
            extreme = first["scenarios"][
                "extreme_rainfall"
            ]["metrics"]
            self.assertLess(
                normal["total_cumulative_rainfall_mm"],
                heavy["total_cumulative_rainfall_mm"],
            )
            self.assertLess(
                heavy["total_cumulative_rainfall_mm"],
                extreme["total_cumulative_rainfall_mm"],
            )

    def test_configurable_bands_are_illustrative(self):
        records = [
            self.record("2026-06-01T00:00:00", 2.0),
            self.record("2026-06-01T01:00:00", 6.0),
        ]
        bands = {"custom_over_5": 5.0}
        metrics = calculate_synthetic_rainfall_metrics(
            records,
            bands=bands,
        )
        self.assertEqual(
            metrics["illustrative_intensity_band_counts"],
            {"custom_over_5": 1},
        )


if __name__ == "__main__":
    unittest.main()
