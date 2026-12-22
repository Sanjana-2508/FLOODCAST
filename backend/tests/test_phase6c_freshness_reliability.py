from datetime import date, datetime, timedelta, timezone
import gc
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services import (
    hybrid_station_service,
    india_hydrology_service,
    karnataka_discharge_service,
)


def _create_cwc_db(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE stations (
                station_id TEXT PRIMARY KEY,
                station TEXT,
                agency TEXT,
                source_type TEXT,
                measurement_type TEXT,
                unit TEXT,
                state TEXT,
                district TEXT,
                river TEXT,
                basin TEXT,
                latitude REAL,
                longitude REAL
            )
            """
        )
        con.execute(
            """
            CREATE TABLE observations (
                source_row INTEGER,
                station_id TEXT,
                timestamp TEXT,
                raw_reading TEXT,
                numeric_reading REAL,
                quality_flag TEXT
            )
            """
        )
        con.executemany(
            "INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("ALL_MISSING", "All Missing Gauge", "Bihar SW", "STATE_PARTNER", "DISCHARGE", "m3/sec", "Bihar", "Katihar", "Mahananda", "Ganga", 25.5, 87.6),
                ("INVALID_TAIL", "Invalid Tail Gauge", "CWC", "CWC", "WATER_LEVEL", "m", "Telangana", "Kamareddy", "Manjira", "Godavari", 18.2, 77.9),
                ("VALID_RECENT", "Valid Recent Gauge", "CWC", "CWC", "WATER_LEVEL", "m", "Maharashtra", "Pune", "Mula", "Krishna", 18.5, 73.8),
            ],
        )
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
        recent_valid_ts = (now_utc - timedelta(days=5)).isoformat()
        stale_valid_ts = (now_utc - timedelta(days=90)).isoformat()
        recent_invalid_ts = (now_utc - timedelta(days=2)).isoformat()
        future_ts = (now_utc + timedelta(days=10)).isoformat()

        rows = [
            # 100% missing station
            (1, "ALL_MISSING", "2024-10-30T00:00:00", None, None, "MISSING_NONFINITE"),
            (2, "ALL_MISSING", "2024-10-31T00:00:00", None, None, "MISSING_NONFINITE"),
            # Station whose newest raw row is invalid, older valid row is stale (90d)
            (1, "INVALID_TAIL", stale_valid_ts, "10.25", 10.25, "FINITE_UNVERIFIED"),
            (2, "INVALID_TAIL", recent_invalid_ts, None, None, "MISSING_NONFINITE"),
            # Valid recent station (5d old) with a negative row in the middle
            (1, "VALID_RECENT", (now_utc - timedelta(days=6)).isoformat(), "100.0", 100.0, "FINITE_UNVERIFIED"),
            (2, "VALID_RECENT", (now_utc - timedelta(days=5, hours=12)).isoformat(), "-2.5", -2.5, "NEGATIVE_REVIEW"),
            (3, "VALID_RECENT", recent_valid_ts, "101.5", 101.5, "FINITE_UNVERIFIED"),
            # Extra row for future check handled in dedicated test
            (4, "VALID_RECENT", (now_utc - timedelta(days=40)).isoformat(), "99.0", 99.0, "FINITE_UNVERIFIED"),
        ]
        con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)", rows)
        con.execute("INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (
            "FUTURE_ST", "Future Gauge", "CWC", "CWC", "WATER_LEVEL", "m", "Assam", "Kamrup", "Brahmaputra", "Brahamaputra", 26.1, 91.7
        ))
        con.execute("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)", (
            1, "FUTURE_ST", future_ts, "55.0", 55.0, "FINITE_UNVERIFIED"
        ))
        con.commit()
    finally:
        con.close()


def _create_kwd_db(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE stations (
                station_id TEXT PRIMARY KEY,
                state TEXT,
                district TEXT,
                station_type TEXT,
                basin TEXT,
                river TEXT,
                latitude REAL,
                longitude REAL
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
            "INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                ("KWD_NEG_TAIL", "Karnataka", "Belagavi", "DISCHARGE", "Krishna", "Krishna", 16.0, 74.5),
                ("KWD_ZERO_OK", "Karnataka", "Mysuru", "DISCHARGE", "Cauvery", "Cauvery", 12.3, 76.6),
            ],
        )
        rows = [
            # Valid older positive rows, followed by newer negative review rows
            ("KWD_NEG_TAIL", "2025-10-01 10:00:00", 20.0, 1, "POSITIVE_UNVERIFIED"),
            ("KWD_NEG_TAIL", "2025-10-01 11:00:00", 22.0, 1, "POSITIVE_UNVERIFIED"),
            ("KWD_NEG_TAIL", "2025-10-01 12:00:00", 24.0, 1, "POSITIVE_UNVERIFIED"),
            ("KWD_NEG_TAIL", "2025-10-02 10:00:00", -40.5, 1, "NEGATIVE_REVIEW"),
            ("KWD_NEG_TAIL", "2025-10-02 11:00:00", -15.2, 1, "NEGATIVE_REVIEW"),
            # ZERO_REVIEW row must remain valid and not be silently discarded
            ("KWD_ZERO_OK", "2025-10-01 10:00:00", 0.0, 1, "ZERO_REVIEW"),
        ]
        con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?)", rows)
        con.commit()
    finally:
        con.close()


class Phase6CFreshnessReliabilityTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self._tmpdir.name)
        self.cwc_db = tmp / "cwc_p6c.sqlite3"
        self.kwd_db = tmp / "kwd_p6c.sqlite3"
        _create_cwc_db(self.cwc_db)
        _create_kwd_db(self.kwd_db)

    def tearDown(self):
        gc.collect()
        self._tmpdir.cleanup()

    def _patch_cwc(self):
        return patch.multiple(
            india_hydrology_service,
            DATABASE=self.cwc_db,
            EXPANDED_DATABASE=self.cwc_db.parent / "missing_expanded.sqlite3",
            PHASE5B_DATABASE=self.cwc_db.parent / "missing_phase5b.sqlite3",
        )

    def _patch_kwd(self):
        return patch.object(karnataka_discharge_service, "DATABASE", self.kwd_db)

    def test_all_missing_station_consistent_unavailable_across_endpoints(self):
        with self._patch_cwc():
            obs = india_hydrology_service.get_station_observations("ALL_MISSING", limit=10)
            latest = india_hydrology_service.get_latest_station_observation("ALL_MISSING")
            hybrid = hybrid_station_service.get_hybrid_station_series(
                "CWC", "ALL_MISSING", limit=10, include_modelled=False
            )

        self.assertEqual(obs["total_records"], 2)
        self.assertEqual(len(obs["observations"]), 2)  # Raw records preserved
        self.assertEqual(obs["observations"][0]["quality_flag"], "MISSING_NONFINITE")
        self.assertEqual(obs["observation_availability"], "unavailable")
        self.assertEqual(obs["freshness"], "unavailable")
        self.assertIsNone(obs["latest_observation"])
        self.assertEqual(obs["station_actual_period"]["end"], "2024-10-31T00:00:00")

        self.assertIsNone(latest)

        self.assertEqual(hybrid["observation_availability"], "unavailable")
        self.assertEqual(hybrid["freshness"], "unavailable")
        self.assertIsNone(hybrid["latest_observation"])
        self.assertEqual(hybrid["timestamp_timezone_status"], "assumed_utc_source_naive")

    def test_invalid_newest_row_falls_back_to_latest_valid_for_freshness(self):
        with self._patch_cwc():
            obs = india_hydrology_service.get_station_observations("INVALID_TAIL", limit=10)
            latest = india_hydrology_service.get_latest_station_observation("INVALID_TAIL")
            hybrid = hybrid_station_service.get_hybrid_station_series(
                "CWC", "INVALID_TAIL", limit=10, include_modelled=True
            )

        # Raw table max is 2 days ago (MISSING_NONFINITE), valid reading is 90 days ago (stale)
        self.assertEqual(obs["freshness"], "stale")
        self.assertEqual(obs["observation_availability"], "available")
        self.assertEqual(obs["latest_valid_observation"], latest["timestamp"])
        self.assertNotEqual(obs["station_actual_period"]["end"], obs["latest_valid_observation"])
        self.assertEqual(hybrid["freshness"], "stale")
        self.assertEqual(hybrid["observation_availability"], "available")
        self.assertEqual(hybrid["latest_observation"], obs["latest_observation"])
        # Raw invalid row preserved in hybrid response
        self.assertTrue(any(r["quality_flag"] == "MISSING_NONFINITE" for r in hybrid["real_observations"]))

    def test_negative_kwd_readings_excluded_from_status_and_projections_but_flagged(self):
        with self._patch_kwd():
            status = karnataka_discharge_service.get_discharge_station_status("KWD_NEG_TAIL")
            obs = karnataka_discharge_service.get_discharge_observations("KWD_NEG_TAIL", limit=10)
            hybrid = hybrid_station_service.get_hybrid_station_series("KWD", "KWD_NEG_TAIL", limit=10)
            proj = hybrid_station_service.get_station_short_term_projections("KWD", "KWD_NEG_TAIL")

            zero_status = karnataka_discharge_service.get_discharge_station_status("KWD_ZERO_OK")

        # Status must skip negative rows (2025-10-02) and select last valid positive row (2025-10-01 12:00:00, 24.0)
        self.assertEqual(status["observation_availability"], "available")
        self.assertEqual(status["latest_value"], 24.0)
        self.assertTrue(status["latest_observation"].startswith("2025-10-01T12:00:00"))
        self.assertEqual(status["freshness"], "stale")

        # Raw negative rows preserved in /observations with NEGATIVE_REVIEW
        neg_obs = [r for r in obs["observations"] if r["quality_flag"] == "NEGATIVE_REVIEW"]
        self.assertEqual(len(neg_obs), 2)
        self.assertEqual(neg_obs[0]["discharge"], -40.5)

        # Hybrid nulls negative numeric value while preserving raw_reading and NEGATIVE_REVIEW
        neg_hyb = [r for r in hybrid["real_observations"] if r["quality_flag"] == "NEGATIVE_REVIEW"]
        self.assertEqual(len(neg_hyb), 2)
        self.assertTrue(all(r["value"] is None for r in neg_hyb))
        self.assertEqual(neg_hyb[0]["raw_reading"], "-40.5")

        # Projection anchors to valid 24.0, not -15.2, and warns that baseline is stale
        self.assertEqual(proj["status"], "available")
        self.assertEqual(proj["anchor_value"], 24.0)
        self.assertTrue(proj["anchor_timestamp"].startswith("2025-10-01T12:00:00"))
        self.assertTrue(proj["stale_baseline_warning"])
        self.assertGreater(proj["anchor_age_days"], 30)
        self.assertFalse(proj["validated_for_flood_decisions"])
        self.assertTrue(any("stale" in note.lower() for note in proj["limitations"]))

        # ZERO_REVIEW remains valid
        self.assertEqual(zero_status["observation_availability"], "available")
        self.assertEqual(zero_status["latest_value"], 0.0)
        self.assertEqual(zero_status["latest_quality_flag"], "ZERO_REVIEW")

    def test_future_timestamp_flagged_and_warns_projection(self):
        now = datetime.now(timezone.utc)
        future_iso = (now + timedelta(days=5)).isoformat()
        res = india_hydrology_service.get_historical_data_status(future_iso, reference_time=now)
        self.assertEqual(res["freshness"], "future_timestamp")
        self.assertFalse(res["live_data"])
        self.assertEqual(res["timestamp_timezone_status"], "assumed_utc_source_naive")

        with self._patch_cwc():
            proj = hybrid_station_service.get_station_short_term_projections("CWC", "FUTURE_ST")

        self.assertEqual(proj["freshness"], "future_timestamp")
        self.assertTrue(proj["stale_baseline_warning"])
        self.assertLess(proj["anchor_age_days"], 0)
        self.assertTrue(any("future" in note.lower() for note in proj["limitations"]))
        self.assertFalse(proj["validated_for_flood_decisions"])

    def test_estimated_donor_projection_sets_warning_and_query_window_independence(self):
        with self._patch_cwc():
            # Request an old window on VALID_RECENT: freshness must still reflect 5d-old valid record!
            old_win = india_hydrology_service.get_station_observations(
                "VALID_RECENT",
                start_date=date(2020, 1, 1),
                end_date=date(2020, 1, 2),
                limit=5,
            )
            self.assertEqual(old_win["total_records"], 0)
            self.assertEqual(old_win["freshness"], "fresh")
            self.assertEqual(old_win["observation_availability"], "available")
            self.assertEqual(old_win["timestamp_timezone_status"], "assumed_utc_source_naive")

            # Estimated regional-donor projection for ALL_MISSING triggers warning
            donor_est = [{
                "timestamp": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
                "estimated_value": 12.3,
                "unit": "m3/sec",
                "data_origin": "modelled",
                "classification": "Estimated",
                "generation_method": "regional_donor_mock",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source_inputs": "Mock donor",
                "replaced_quality_flag": "MISSING_STATION_SERIES",
                "uncertainty": "±2.0 (m3/sec)",
                "validated_for_flood_decisions": False,
            }]
            with patch.object(
                hybrid_station_service,
                "_regional_donor_estimates",
                return_value=(donor_est, "Mock donor method"),
            ):
                est_proj = hybrid_station_service.get_station_short_term_projections("CWC", "ALL_MISSING")

        self.assertEqual(est_proj["basis"], "Estimated")
        self.assertTrue(est_proj["stale_baseline_warning"])
        self.assertTrue(any("donor" in note.lower() for note in est_proj["limitations"]))
        self.assertFalse(est_proj["validated_for_flood_decisions"])

    def test_timestamp_values_preserved_verbatim_with_timezone_metadata(self):
        with self._patch_cwc():
            obs = india_hydrology_service.get_station_observations("ALL_MISSING", limit=10)
        self.assertEqual(obs["observations"][0]["timestamp"], "2024-10-30T00:00:00")
        self.assertEqual(obs["timestamp_timezone_status"], "assumed_utc_source_naive")
        self.assertIn("unverified", obs["timestamp_timezone_note"].lower())


if __name__ == "__main__":
    unittest.main()
