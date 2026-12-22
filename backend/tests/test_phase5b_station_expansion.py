import json
from pathlib import Path
import sqlite3
import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.services.basin_intelligence_service import get_basin_overview
from app.services.hybrid_station_service import get_hybrid_station_series
from app.services.india_hydrology_service import (
    DATABASE,
    EXPANDED_DATABASE,
    PHASE5B_DATABASE,
    get_all_indian_stations,
    get_india_data_summary,
)
from app.services.india_monitoring_service import get_station_monitoring
from app.services.karnataka_discharge_service import get_discharge_stations

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKUP_MANIFEST = PROJECT_ROOT / "data" / "processed" / "india" / "_backup_pre_phase5b" / "backup_manifest.json"
QUARANTINED_EMPTY_BASINS = {
    "Area of North Ladakh not draining into Indus Basin",
    "Drainage area of Andaman & Nicobar Islands",
    "Drainage area of Lakshadweep Islands",
    "Area of Inland drainage in Rajasthan",
}
TARGET_SEVEN_BASINS = {
    "Pennar",
    "East flowing rivers between Mahanadi and Pennar",
    "Minor rivers draining into Myanmar and Bangladesh",
    "Ganga",
    "Brahamaputra",
    "Indus (Up to border)",
    "Barak and Others",
}


class Phase5BStationExpansionTests(unittest.TestCase):
    def test_existing_databases_and_backups_preserved(self):
        self.assertTrue(BACKUP_MANIFEST.exists(), "Pre-Phase-5B backup manifest must exist.")
        manifest = json.loads(BACKUP_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["total_existing_stations"], 262)

        for db_path, expected_count in (
            (DATABASE, 97),
            (EXPANDED_DATABASE, 129),
        ):
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                cnt = con.execute("SELECT COUNT(*) FROM stations").fetchone()[0]
                self.assertEqual(cnt, expected_count)
            finally:
                con.close()

        kwd = get_discharge_stations()
        self.assertEqual(len(kwd), 36)

    def test_phase5b_stations_integrated_and_deduplicated(self):
        self.assertTrue(PHASE5B_DATABASE.exists(), "cwc_phase5b_india.sqlite3 must exist.")
        all_india = get_all_indian_stations()
        kwd = get_discharge_stations()

        cwc_ids = [s["station_id"] for s in all_india]
        self.assertEqual(len(cwc_ids), len(set(cwc_ids)), "Duplicate station_id detected in India CWC/Partner stations.")
        self.assertGreater(len(all_india), 226, "Phase 5B must expand station count beyond original 226.")

        for st in all_india:
            lat = float(st["latitude"])
            lon = float(st["longitude"])
            self.assertGreaterEqual(lat, 6.0)
            self.assertLessEqual(lat, 38.5)
            self.assertGreaterEqual(lon, 68.0)
            self.assertLessEqual(lon, 98.0)
            self.assertIn(st["source_type"], {"CWC", "STATE_PARTNER"})
            self.assertIn(st["measurement_type"], {"WATER_LEVEL", "DISCHARGE"})

        covered_basins = {s.get("basin") for s in all_india if s.get("basin")}
        for target in TARGET_SEVEN_BASINS:
            self.assertIn(target, covered_basins, f"Target basin {target!r} missing stations.")
        for unavailable in QUARANTINED_EMPTY_BASINS:
            self.assertNotIn(unavailable, covered_basins, f"Unverified/empty basin {unavailable!r} must not have fabricated stations.")

        # Total combined inventory exceeds original 262
        self.assertGreater(len(all_india) + len(kwd), 262)

    def test_quarantine_audit_and_measurement_separation(self):
        con = sqlite3.connect(f"file:{PHASE5B_DATABASE}?mode=ro", uri=True)
        try:
            reasons = {
                r[0]
                for r in con.execute("SELECT DISTINCT reason FROM quarantined_records").fetchall()
            }
            self.assertTrue(
                len(reasons) > 0,
                "Quarantined records table should document excluded structures/defects.",
            )
            # Check both WATER_LEVEL and DISCHARGE units are kept separate on every station
            mixed_units = con.execute(
                "SELECT station_id, COUNT(DISTINCT unit) FROM observations GROUP BY station_id HAVING COUNT(DISTINCT unit) > 1"
            ).fetchall()
            self.assertEqual(mixed_units, [], "No station may mix water level (m) and discharge (m3/sec) in observations.")

            # Check state-partner irrigation canals/escapes/branches/dams/reservoirs/anicuts were quarantined
            leaked_state_structures = con.execute(
                """
                SELECT station_id, station
                FROM stations
                WHERE source_type = 'STATE_PARTNER'
                  AND (
                    LOWER(station) LIKE '%escape%'
                    OR LOWER(station) LIKE '%branch%'
                    OR LOWER(station) LIKE '%canal%'
                    OR LOWER(station) LIKE '%dam%'
                    OR LOWER(station) LIKE '%resorvoir%'
                    OR LOWER(station) LIKE '%reservoir%'
                    OR LOWER(station) LIKE '%anicut%'
                  )
                """
            ).fetchall()
            self.assertEqual(leaked_state_structures, [])

            # Check CWC dams/barrages retain explicit non-river_gauge station_category
            non_river_cats = {
                row[0]: row[1]
                for row in con.execute(
                    "SELECT station, station_category FROM stations WHERE station IN ('Somasila Dam', 'Gotta Barrage', 'Juddo Dam')"
                ).fetchall()
            }
            self.assertEqual(non_river_cats.get("Somasila Dam"), "reservoir_or_dam")
            self.assertEqual(non_river_cats.get("Gotta Barrage"), "barrage_or_weir")
            self.assertEqual(non_river_cats.get("Juddo Dam"), "reservoir_or_dam")
        finally:
            con.close()

    def test_api_endpoints_serve_expanded_basins_and_preserve_503_gate(self):
        client = TestClient(app)

        pred = client.get("/api/predictions/")
        self.assertEqual(pred.status_code, 503)

        stations_res = client.get("/api/india/stations")
        self.assertEqual(stations_res.status_code, 200)
        payload = stations_res.json()
        self.assertGreater(payload["total"], 226)

        q_stations = client.get("/api/india/stations?measurement_type=DISCHARGE").json()["stations"]
        self.assertGreater(len(q_stations), 0)
        sample_q = q_stations[0]

        obs = client.get(f"/api/india/stations/{sample_q['station_id']}/observations?limit=5").json()
        self.assertEqual(obs["measurement_type"], "DISCHARGE")
        self.assertEqual(obs["unit"], "m3/sec")
        self.assertFalse(obs["validated_for_flood_decisions"])

        hybrid = get_hybrid_station_series(source="CWC", station_id=sample_q["station_id"], limit=20)
        self.assertIsNotNone(hybrid)
        self.assertEqual(hybrid["unit"], "m3/sec")

        ganga_overview = get_basin_overview("Ganga", period="monsoon_jjas")
        self.assertIsNotNone(ganga_overview)
        self.assertGreater(ganga_overview["stations"]["total"], 0)
        self.assertEqual(ganga_overview["operational_risk_classification"], "gated")

        summary = get_india_data_summary()
        self.assertGreater(summary["basin_count"], 13)
        self.assertIn("DISCHARGE", summary["measurement_breakdown"])

        # Monitoring service preserves actual agency & unit
        mon = get_station_monitoring(sample_q["station_id"])
        self.assertIsNotNone(mon)
        self.assertEqual(mon["river_observation"]["unit"], "m3/sec")


if __name__ == "__main__":
    unittest.main()
