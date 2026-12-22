from datetime import date
import gc
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import (
    hybrid_station_service,
    karnataka_discharge_service,
)


def _create_kwd_fixture(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE stations (
                station_id TEXT PRIMARY KEY,
                agency TEXT,
                state TEXT,
                district TEXT,
                district_lgd_code TEXT,
                latitude REAL,
                longitude REAL,
                station_type TEXT,
                river TEXT,
                basin TEXT
            )
            """
        )
        con.execute(
            """
            CREATE TABLE observations (
                station_id TEXT,
                timestamp TEXT,
                discharge REAL,
                source_count INTEGER,
                quality_flag TEXT
            )
            """
        )
        con.executemany(
            "INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("Test_Unverified_River", "KWD", "Karnataka", "Belagavi", "527", 16.0, 74.5, "UNVERIFIED_WATER_STATION", "-", "Krishna"),
                ("Verified_Natural_Gauge", "KWD", "Karnataka", "Kodagu", "528", 12.4, 75.8, "NATURAL_RIVER_GAUGE", "Cauvery", "Cauvery"),
                ("GLBC Main Canal (GLBC)", "KWD", "Karnataka", "Belgaum", "527", 16.01, 74.51, "CANAL_OR_REGULATOR", "-", "Krishna"),
                ("Main canal Regulator (GLBC)(U/S)", "KWD", "Karnataka", "Belgaum", "527", 16.02, 74.52, "CANAL_OR_REGULATOR", "-", "Krishna"),
                ("R-2 (HR of DBC) U/S (ADVM)", "KWD", "Karnataka", "Davanagere", "535", 14.5, 75.9, "CANAL_OR_REGULATOR", "-", "Krishna"),
            ],
        )
        con.executemany(
            "INSERT INTO observations VALUES (?, ?, ?, ?, ?)",
            [
                ("Test_Unverified_River", "2024-09-30 10:00:00", 12.0, 1, "POSITIVE_UNVERIFIED"),
                ("Test_Unverified_River", "2024-09-30 11:00:00", 0.0, 1, "ZERO_REVIEW"),
                ("Test_Unverified_River", "2024-09-30 12:00:00", -45.92, 1, "NEGATIVE_REVIEW"),
                ("Test_Unverified_River", "2024-09-30 13:00:00", 14.5, 1, "POSITIVE_UNVERIFIED"),
                ("Test_Unverified_River", "2024-09-30 14:00:00", 2165013.8, 1, "POSITIVE_UNVERIFIED"),
                ("GLBC Main Canal (GLBC)", "2024-09-30 13:00:00", 50.0, 1, "POSITIVE_UNVERIFIED"),
                ("GLBC Main Canal (GLBC)", "2024-09-30 14:00:00", 55.0, 1, "POSITIVE_UNVERIFIED"),
                ("GLBC Main Canal (GLBC)", "2024-09-30 15:00:00", 60.0, 1, "POSITIVE_UNVERIFIED"),
            ],
        )
        con.commit()
    finally:
        con.close()


class Phase7A1KwdDataQualityTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.kwd_db = Path(self._tmpdir.name) / "kwd_7a1.sqlite3"
        _create_kwd_fixture(self.kwd_db)

    def tearDown(self):
        gc.collect()
        self._tmpdir.cleanup()

    def _patch_db(self):
        return patch.object(karnataka_discharge_service, "DATABASE", self.kwd_db)

    def test_plausibility_classification_rules_and_non_universal_note(self):
        normal = karnataka_discharge_service.classify_kwd_discharge_plausibility(125.4, "POSITIVE_UNVERIFIED")
        self.assertEqual(normal["plausibility_status"], "plausible_unverified")
        self.assertTrue(normal["plausibility_eligible_for_calculations"])
        self.assertIn("not a universal", normal["plausibility_reason"].lower())

        zero = karnataka_discharge_service.classify_kwd_discharge_plausibility(0.0, "ZERO_REVIEW")
        self.assertEqual(zero["plausibility_status"], "zero_review")
        self.assertTrue(zero["plausibility_eligible_for_calculations"])

        neg = karnataka_discharge_service.classify_kwd_discharge_plausibility(-10.5, "NEGATIVE_REVIEW")
        self.assertEqual(neg["plausibility_status"], "invalid_negative")
        self.assertFalse(neg["plausibility_eligible_for_calculations"])

        extreme = karnataka_discharge_service.classify_kwd_discharge_plausibility(2165013.8, "POSITIVE_UNVERIFIED")
        self.assertEqual(extreme["plausibility_status"], "suspicious_extreme_high")
        self.assertFalse(extreme["plausibility_eligible_for_calculations"])
        self.assertIn("suspicious", extreme["plausibility_reason"].lower())

        # Configurable threshold works without mutating raw data
        custom = karnataka_discharge_service.classify_kwd_discharge_plausibility(
            750.0, "POSITIVE_UNVERIFIED", max_plausible_discharge_m3s=500.0
        )
        self.assertEqual(custom["plausibility_status"], "suspicious_extreme_high")
        self.assertEqual(custom["plausibility_threshold_m3s"], 500.0)

        missing = karnataka_discharge_service.classify_kwd_discharge_plausibility(None, "POSITIVE_UNVERIFIED")
        self.assertEqual(missing["plausibility_status"], "missing_nonfinite")
        self.assertFalse(missing["plausibility_eligible_for_calculations"])

    def test_station_category_separation_preserves_original_station_type(self):
        with self._patch_db():
            all_stations = karnataka_discharge_service.get_discharge_stations()
            non_canal = karnataka_discharge_service.get_discharge_stations(exclude_canal_regulator=True)

        self.assertEqual(len(all_stations), 5)
        self.assertEqual(len(non_canal), 2)
        by_id = {s["station_id"]: s for s in all_stations}

        self.assertEqual(by_id["GLBC Main Canal (GLBC)"]["station_category"], "canal")
        self.assertTrue(by_id["GLBC Main Canal (GLBC)"]["is_canal_or_regulator"])
        self.assertEqual(by_id["GLBC Main Canal (GLBC)"]["station_type"], "CANAL_OR_REGULATOR")

        self.assertEqual(by_id["Main canal Regulator (GLBC)(U/S)"]["station_category"], "regulator")
        self.assertTrue(by_id["Main canal Regulator (GLBC)(U/S)"]["is_canal_or_regulator"])

        self.assertEqual(by_id["R-2 (HR of DBC) U/S (ADVM)"]["station_category"], "regulator")
        self.assertTrue(by_id["R-2 (HR of DBC) U/S (ADVM)"]["is_canal_or_regulator"])

        self.assertEqual(by_id["Test_Unverified_River"]["station_category"], "unverified_water_station")
        self.assertFalse(by_id["Test_Unverified_River"]["is_canal_or_regulator"])
        self.assertFalse(by_id["Test_Unverified_River"]["natural_river_eligible"])
        self.assertEqual(by_id["Test_Unverified_River"]["station_type"], "UNVERIFIED_WATER_STATION")

        self.assertEqual(by_id["Verified_Natural_Gauge"]["station_category"], "natural_river_gauge")
        self.assertTrue(by_id["Verified_Natural_Gauge"]["natural_river_eligible"])

    def test_extreme_and_negative_readings_preserved_but_excluded_from_status_hybrid_and_projections(self):
        with self._patch_db():
            obs = karnataka_discharge_service.get_discharge_observations("Test_Unverified_River", limit=10)
            status = karnataka_discharge_service.get_discharge_station_status("Test_Unverified_River")
            hybrid = hybrid_station_service.get_hybrid_station_series(
                "KWD", "Test_Unverified_River", limit=10, include_modelled=True
            )
            proj = hybrid_station_service.get_station_short_term_projections("KWD", "Test_Unverified_River")

        # Raw observation values and original quality_flag remain untouched
        by_ts = {r["timestamp"]: r for r in obs["observations"]}
        self.assertEqual(by_ts["2024-09-30 14:00:00"]["discharge"], 2165013.8)
        self.assertEqual(by_ts["2024-09-30 14:00:00"]["quality_flag"], "POSITIVE_UNVERIFIED")
        self.assertEqual(by_ts["2024-09-30 14:00:00"]["plausibility_status"], "suspicious_extreme_high")
        self.assertFalse(by_ts["2024-09-30 14:00:00"]["plausibility_eligible_for_calculations"])
        self.assertEqual(by_ts["2024-09-30 12:00:00"]["discharge"], -45.92)
        self.assertEqual(by_ts["2024-09-30 12:00:00"]["plausibility_status"], "invalid_negative")
        self.assertEqual(by_ts["2024-09-30 11:00:00"]["plausibility_status"], "zero_review")

        # Latest plausible status skips extreme 2,165,013.8 and selects 14.5
        self.assertEqual(status["latest_value"], 14.5)
        self.assertEqual(status["latest_plausibility_status"], "plausible_unverified")
        self.assertTrue(status["latest_observation"].startswith("2024-09-30T13:00:00"))

        # Hybrid series nulls extreme & negative numeric values while retaining raw_reading and flags
        h_by_ts = {r["timestamp"]: r for r in hybrid["real_observations"]}
        self.assertIsNone(h_by_ts["2024-09-30 14:00:00"]["value"])
        self.assertEqual(h_by_ts["2024-09-30 14:00:00"]["raw_reading"], "2165013.8")
        self.assertEqual(h_by_ts["2024-09-30 14:00:00"]["plausibility_status"], "suspicious_extreme_high")
        self.assertIsNone(h_by_ts["2024-09-30 12:00:00"]["value"])
        self.assertEqual(h_by_ts["2024-09-30 11:00:00"]["value"], 0.0)

        # Projection anchors to 14.5 and modelled estimates never absorb 2,165,013.8
        self.assertEqual(proj["anchor_value"], 14.5)
        self.assertFalse(proj["validated_for_flood_decisions"])
        self.assertTrue(proj["stale_baseline_warning"])
        self.assertTrue(all(e["estimated_value"] <= 50000.0 for e in hybrid["modelled_estimates"]))

    def test_regional_donors_exclude_canal_regulators_unverified_and_extreme_values(self):
        donors = [
            {
                "station_id": "GLBC Main Canal (GLBC)",
                "latitude": 12.97,
                "longitude": 77.60,
                "station_category": "canal",
                "is_canal_or_regulator": True,
                "natural_river_eligible": False,
            },
            {
                "station_id": "Main canal Regulator (GLBC)(U/S)",
                "latitude": 12.97,
                "longitude": 77.61,
                "station_category": "regulator",
                "is_canal_or_regulator": True,
                "natural_river_eligible": False,
            },
            {
                "station_id": "UNVERIFIED_STATION",
                "latitude": 12.97,
                "longitude": 77.62,
                "station_category": "unverified_water_station",
                "is_canal_or_regulator": False,
                "natural_river_eligible": False,
            },
            {
                "station_id": "DONOR_VERIFIED_NATURAL",
                "latitude": 12.97,
                "longitude": 77.69,
                "station_category": "natural_river_gauge",
                "is_canal_or_regulator": False,
                "natural_river_eligible": True,
            },
        ]
        obs_by_station = {
            "UNVERIFIED_STATION": [
                {"timestamp": "2024-09-30 13:00:00", "discharge": 777.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
                {"timestamp": "2024-09-30 12:00:00", "discharge": 776.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
                {"timestamp": "2024-09-30 11:00:00", "discharge": 775.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
            ],
            "DONOR_VERIFIED_NATURAL": [
                {"timestamp": "2024-09-30 14:00:00", "discharge": 964173.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": False},
                {"timestamp": "2024-09-30 13:00:00", "discharge": 25.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
                {"timestamp": "2024-09-30 12:00:00", "discharge": 22.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
                {"timestamp": "2024-09-30 11:00:00", "discharge": 20.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
            ],
        }
        seen_exclude = []

        def fake_stations(state=None, station_type=None, exclude_canal_regulator=False):
            seen_exclude.append(exclude_canal_regulator)
            return [d for d in donors if not (exclude_canal_regulator and d["is_canal_or_regulator"])]

        with (
            patch.object(hybrid_station_service, "get_discharge_stations", side_effect=fake_stations),
            patch.object(
                hybrid_station_service,
                "get_discharge_station_status",
                return_value={"observation_availability": "available"},
            ),
            patch.object(
                hybrid_station_service,
                "get_discharge_observations",
                side_effect=lambda sid, **kw: {"observations": obs_by_station[sid]},
            ),
        ):
            estimates, method = hybrid_station_service._regional_donor_estimates(
                normalized_source="KWD",
                target_station={"station_id": "TARGET", "latitude": 12.97, "longitude": 77.59, "basin": "Krishna"},
                unit="m3/sec",
                generated_at="2026-01-01T00:00:00Z",
                start_date=date(2024, 9, 30),
                end_date=date(2024, 9, 30),
            )

        self.assertEqual(seen_exclude, [True])
        self.assertEqual([e["estimated_value"] for e in estimates], [20.0, 22.0, 25.0])
        self.assertIn("DONOR_VERIFIED_NATURAL", method)
        self.assertNotIn("GLBC", method)
        self.assertNotIn("Regulator", method)
        self.assertNotIn("UNVERIFIED_STATION", method)
        self.assertTrue(all(e["estimated_value"] <= 50000.0 for e in estimates))

    def test_real_kwd_unverified_stations_cannot_enter_donor_estimates(self):
        estimates, method = hybrid_station_service._regional_donor_estimates(
            normalized_source="KWD",
            target_station={"station_id": "TARGET_CHECK", "latitude": 12.97, "longitude": 77.59, "basin": "Cauvery"},
            unit="m3/sec",
            generated_at="2026-01-01T00:00:00Z",
        )
        self.assertEqual(estimates, [])
        self.assertIsNone(method)


if __name__ == "__main__":
    unittest.main()
