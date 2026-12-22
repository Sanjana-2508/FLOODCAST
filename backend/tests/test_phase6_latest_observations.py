from datetime import date, datetime, timedelta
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


def _create_cwc_fixture(db_path: Path) -> None:
    con = sqlite3.connect(db_path)
    try:
        con.execute(
            """
            CREATE TABLE stations (
                station_id TEXT PRIMARY KEY,
                station TEXT,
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
        con.execute(
            "INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("CWC_FIX_1", "Fixture Gauge", "Maharashtra", "Pune", "Mula", "Krishna", 18.52, 73.85),
        )
        base = datetime(2025, 1, 1, 0, 0)
        rows = []
        for idx in range(100):
            ts = (base + timedelta(hours=idx)).isoformat()
            val = round(100.0 + idx * 0.5, 3)
            rows.append((idx + 1, "CWC_FIX_1", ts, str(val), val, "FINITE_UNVERIFIED"))
        con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)", rows)
        con.commit()
    finally:
        con.close()


def _create_kwd_fixture(db_path: Path) -> None:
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
        con.execute(
            "INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            ("KWD_FIX_1", "Karnataka", "Mandya", "DISCHARGE", "Cauvery", "Cauvery", 12.5, 76.9),
        )
        base = datetime(2025, 6, 1, 0, 0)
        rows = []
        for idx in range(100):
            ts = (base + timedelta(hours=idx)).strftime("%Y-%m-%d %H:%M:%S")
            val = round(10.0 + idx * 1.0, 3)
            rows.append(("KWD_FIX_1", ts, val, 1, "VERIFIED"))
        con.executemany("INSERT INTO observations VALUES (?, ?, ?, ?, ?)", rows)
        con.commit()
    finally:
        con.close()


class Phase6LatestObservationSelectionTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        tmp = Path(self._tmpdir.name)
        self.cwc_db = tmp / "cwc_fixture.sqlite3"
        self.kwd_db = tmp / "kwd_fixture.sqlite3"
        _create_cwc_fixture(self.cwc_db)
        _create_kwd_fixture(self.kwd_db)

    def tearDown(self):
        # karnataka_discharge_service uses `with sqlite3.connect(...)`, which
        # commits without closing the handle until garbage collection on Windows.
        gc.collect()
        self._tmpdir.cleanup()

    def _patch_cwc_db(self):
        return patch.multiple(
            india_hydrology_service,
            DATABASE=self.cwc_db,
            EXPANDED_DATABASE=self.cwc_db.parent / "missing_expanded.sqlite3",
            PHASE5B_DATABASE=self.cwc_db.parent / "missing_phase5b.sqlite3",
        )

    def _patch_kwd_db(self):
        return patch.object(karnataka_discharge_service, "DATABASE", self.kwd_db)

    def test_cwc_default_oldest_first_and_latest_first_descending(self):
        with self._patch_cwc_db():
            default_res = india_hydrology_service.get_station_observations("CWC_FIX_1", limit=5, offset=0)
            latest_res = india_hydrology_service.get_station_observations(
                "CWC_FIX_1", limit=5, offset=0, latest_first=True
            )

        self.assertEqual(default_res["total_records"], 100)
        default_ts = [r["timestamp"] for r in default_res["observations"]]
        latest_ts = [r["timestamp"] for r in latest_res["observations"]]

        self.assertEqual(default_ts[0], "2025-01-01T00:00:00")
        self.assertEqual(default_ts[-1], "2025-01-01T04:00:00")
        self.assertEqual(default_ts, sorted(default_ts))

        self.assertEqual(latest_ts[0], "2025-01-05T03:00:00")
        self.assertEqual(latest_ts[-1], "2025-01-04T23:00:00")
        self.assertEqual(latest_ts, sorted(latest_ts, reverse=True))

    def test_kwd_default_oldest_first_and_latest_first_descending(self):
        with self._patch_kwd_db():
            default_res = karnataka_discharge_service.get_discharge_observations("KWD_FIX_1", limit=5, offset=0)
            latest_res = karnataka_discharge_service.get_discharge_observations(
                "KWD_FIX_1", limit=5, offset=0, latest_first=True
            )

        self.assertEqual(default_res["total_records"], 100)
        default_ts = [r["timestamp"] for r in default_res["observations"]]
        latest_ts = [r["timestamp"] for r in latest_res["observations"]]

        self.assertEqual(default_ts[0], "2025-06-01 00:00:00")
        self.assertEqual(default_ts[-1], "2025-06-01 04:00:00")
        self.assertEqual(default_ts, sorted(default_ts))

        self.assertEqual(latest_ts[0], "2025-06-05 03:00:00")
        self.assertEqual(latest_ts[-1], "2025-06-04 23:00:00")
        self.assertEqual(latest_ts, sorted(latest_ts, reverse=True))

    def test_hybrid_series_returns_newest_window_in_chronological_order(self):
        with self._patch_cwc_db(), self._patch_kwd_db():
            cwc_hybrid = hybrid_station_service.get_hybrid_station_series(
                source="CWC", station_id="CWC_FIX_1", limit=10, include_modelled=True
            )
            kwd_hybrid = hybrid_station_service.get_hybrid_station_series(
                source="KWD", station_id="KWD_FIX_1", limit=10, include_modelled=True
            )

        cwc_ts = [r["timestamp"] for r in cwc_hybrid["real_observations"]]
        self.assertEqual(len(cwc_ts), 10)
        self.assertEqual(cwc_ts[0], "2025-01-04T18:00:00")
        self.assertEqual(cwc_ts[-1], "2025-01-05T03:00:00")
        self.assertEqual(cwc_ts, sorted(cwc_ts))
        self.assertFalse(cwc_hybrid["validated_for_flood_decisions"])

        kwd_ts = [r["timestamp"] for r in kwd_hybrid["real_observations"]]
        self.assertEqual(len(kwd_ts), 10)
        self.assertEqual(kwd_ts[0], "2025-06-04 18:00:00")
        self.assertEqual(kwd_ts[-1], "2025-06-05 03:00:00")
        self.assertEqual(kwd_ts, sorted(kwd_ts))
        self.assertFalse(kwd_hybrid["validated_for_flood_decisions"])

    def test_short_term_projections_anchor_to_latest_observation_of_newest_72(self):
        with self._patch_cwc_db(), self._patch_kwd_db():
            cwc_proj = hybrid_station_service.get_station_short_term_projections("CWC", "CWC_FIX_1")
            kwd_proj = hybrid_station_service.get_station_short_term_projections("KWD", "KWD_FIX_1")

        # CWC record index 99 -> 2025-01-05T03:00:00, value 149.5
        self.assertEqual(cwc_proj["status"], "available")
        self.assertEqual(cwc_proj["anchor_timestamp"], "2025-01-05T03:00:00")
        self.assertEqual(cwc_proj["anchor_value"], 149.5)
        self.assertEqual(cwc_proj["supported_horizons"], ["1h", "6h", "24h"])
        self.assertFalse(cwc_proj["validated_for_flood_decisions"])
        self.assertEqual(cwc_proj["projections"][0]["target_timestamp"], "2025-01-05T04:00:00")

        # KWD record index 99 -> 2025-06-05 03:00:00, value 109.0
        self.assertEqual(kwd_proj["status"], "available")
        self.assertEqual(kwd_proj["anchor_timestamp"], "2025-06-05T03:00:00")
        self.assertEqual(kwd_proj["anchor_value"], 109.0)
        self.assertEqual(kwd_proj["supported_horizons"], ["1h", "6h", "24h"])
        self.assertFalse(kwd_proj["validated_for_flood_decisions"])
        self.assertEqual(kwd_proj["projections"][0]["target_timestamp"], "2025-06-05T04:00:00")

    def test_date_filters_preserve_latest_window_chronology_and_empty_fallback(self):
        with self._patch_kwd_db():
            filtered = hybrid_station_service.get_hybrid_station_series(
                source="KWD",
                station_id="KWD_FIX_1",
                start_date=date(2025, 6, 2),
                end_date=date(2025, 6, 3),
                limit=5,
                include_modelled=True,
            )
            empty = hybrid_station_service.get_hybrid_station_series(
                source="KWD",
                station_id="KWD_FIX_1",
                start_date=date(2030, 1, 1),
                end_date=date(2030, 1, 2),
                limit=5,
                include_modelled=True,
            )

        filtered_ts = [r["timestamp"] for r in filtered["real_observations"]]
        self.assertEqual(filtered_ts[0], "2025-06-03 19:00:00")
        self.assertEqual(filtered_ts[-1], "2025-06-03 23:00:00")
        self.assertEqual(filtered_ts, sorted(filtered_ts))
        self.assertEqual(empty["real_observations"], [])
        self.assertEqual(empty["modelled_estimates"], [])

    def test_kwd_regional_donor_uses_latest_24_and_exact_timestamp_alignment(self):
        donors = [
            {"station_id": "DONOR_A", "latitude": 12.97, "longitude": 77.69, "natural_river_eligible": True},
            {"station_id": "DONOR_B", "latitude": 12.97, "longitude": 77.69, "natural_river_eligible": True},
            {"station_id": "DONOR_C", "latitude": 12.97, "longitude": 77.79, "natural_river_eligible": True},
        ]
        # Descending payloads as returned when latest_first=True (note intentional non-aligned index positions)
        obs_by_station = {
            "DONOR_A": [
                {"timestamp": "2025-12-29 03:00:00", "discharge": 40.0},
                {"timestamp": "2025-12-29 02:00:00", "discharge": 30.0},
                {"timestamp": "2025-12-29 01:00:00", "discharge": 20.0},
                {"timestamp": "2025-12-29 00:00:00", "discharge": 10.0},
            ],
            "DONOR_B": [
                {"timestamp": "2025-12-29 04:00:00", "discharge": 500.0},
                {"timestamp": "2025-12-29 03:00:00", "discharge": 50.0},
                {"timestamp": "2025-12-29 02:00:00", "discharge": 30.0},
                {"timestamp": "2025-12-29 01:00:00", "discharge": 20.0},
            ],
            "DONOR_C": [
                {"timestamp": "2025-12-29 05:00:00", "discharge": 999.0},
                {"timestamp": "2025-12-29 03:00:00", "discharge": 90.0},
                {"timestamp": "2025-12-29 02:00:00", "discharge": 30.0},
                {"timestamp": "2025-12-28 23:00:00", "discharge": 5.0},
            ],
        }
        calls = []

        def fake_get_obs(sid, start_date=None, end_date=None, limit=500, offset=0, latest_first=False):
            calls.append((sid, limit, latest_first))
            rows = obs_by_station[sid]
            return {"observations": rows if latest_first else list(reversed(rows))}

        with (
            patch.object(hybrid_station_service, "get_discharge_stations", return_value=donors),
            patch.object(
                hybrid_station_service,
                "get_discharge_station_status",
                return_value={"observation_availability": "available"},
            ),
            patch.object(hybrid_station_service, "get_discharge_observations", side_effect=fake_get_obs),
        ):
            estimates, method = hybrid_station_service._regional_donor_estimates(
                normalized_source="KWD",
                target_station={"station_id": "TARGET", "latitude": 12.97, "longitude": 77.59, "basin": "Cauvery"},
                unit="m3/sec",
                generated_at="2026-01-01T00:00:00Z",
            )

        self.assertEqual(calls, [("DONOR_A", 24, True), ("DONOR_B", 24, True), ("DONOR_C", 24, True)])
        self.assertEqual([e["timestamp"] for e in estimates], [
            "2025-12-29 01:00:00",
            "2025-12-29 02:00:00",
            "2025-12-29 03:00:00",
        ])
        # At 01:00:00 only DONOR_A (20.0) & DONOR_B (20.0) match at equal distance -> 20.0 (not 500 or 999!)
        self.assertEqual(estimates[0]["estimated_value"], 20.0)
        self.assertIn("2 nearby KWD stations", estimates[0]["source_inputs"])
        self.assertNotIn("DONOR_C", estimates[0]["source_inputs"])
        # At 02:00:00 all 3 match (30.0)
        self.assertEqual(estimates[1]["estimated_value"], 30.0)
        self.assertIn("3 nearby KWD stations", estimates[1]["source_inputs"])
        # At 03:00:00 DONOR_A=40, DONOR_B=50 (equal dist), DONOR_C=90 (2x dist -> 1/4 weight)
        expected_03 = round((40.0 + 50.0 + 0.25 * 90.0) / 2.25, 3)
        self.assertEqual(estimates[2]["estimated_value"], expected_03)
        self.assertEqual(estimates[2]["generation_method"], "regional_basin_donor_idw_exact_timestamp")
        self.assertIn("uncertainty", estimates[2])
        self.assertFalse(estimates[2]["validated_for_flood_decisions"])
        self.assertIn("exact matching timestamps", method)

    def test_kwd_regional_donor_no_overlap_does_not_mix_timestamps(self):
        donors = [
            {"station_id": "NEAREST", "latitude": 12.97, "longitude": 77.69, "natural_river_eligible": True},
            {"station_id": "FARTHER", "latitude": 12.97, "longitude": 77.79, "natural_river_eligible": True},
        ]
        obs_by_station = {
            "NEAREST": [
                {"timestamp": "2025-12-29 03:00:00", "discharge": 12.0},
                {"timestamp": "2025-12-29 02:00:00", "discharge": 11.0},
                {"timestamp": "2025-12-29 01:00:00", "discharge": 10.0},
            ],
            "FARTHER": [
                {"timestamp": "2024-05-10 03:00:00", "discharge": 900.0},
                {"timestamp": "2024-05-10 02:00:00", "discharge": 800.0},
                {"timestamp": "2024-05-10 01:00:00", "discharge": 700.0},
            ],
        }

        def fake_get_obs(sid, start_date=None, end_date=None, limit=500, offset=0, latest_first=False):
            return {"observations": obs_by_station[sid]}

        with (
            patch.object(hybrid_station_service, "get_discharge_stations", return_value=donors),
            patch.object(
                hybrid_station_service,
                "get_discharge_station_status",
                return_value={"observation_availability": "available"},
            ),
            patch.object(hybrid_station_service, "get_discharge_observations", side_effect=fake_get_obs),
        ):
            estimates, method = hybrid_station_service._regional_donor_estimates(
                normalized_source="KWD",
                target_station={"station_id": "TARGET", "latitude": 12.97, "longitude": 77.59, "basin": "Cauvery"},
                unit="m3/sec",
                generated_at="2026-01-01T00:00:00Z",
            )

        self.assertEqual([e["estimated_value"] for e in estimates], [10.0, 11.0, 12.0])
        self.assertEqual([e["timestamp"] for e in estimates], [
            "2025-12-29 01:00:00",
            "2025-12-29 02:00:00",
            "2025-12-29 03:00:00",
        ])
        self.assertEqual(estimates[0]["generation_method"], "nearest_donor_recent_series_no_timestamp_overlap")
        self.assertIn("no exact overlapping timestamps", method)
        self.assertFalse(estimates[0]["validated_for_flood_decisions"])


if __name__ == "__main__":
    unittest.main()
