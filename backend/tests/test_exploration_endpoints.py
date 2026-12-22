from datetime import date
import unittest

from fastapi import HTTPException

from app.routers.india_hydrology import list_indian_stations, station_details
from app.routers.karnataka_discharge import (
    discharge_station_details,
    station_discharge_observations,
)
from app.routers.exploration import (
    ScenarioSimulationRequest,
    hybrid_station_series,
    india_basin_overview,
    india_basin_summaries,
    india_imd_rainfall_grid,
    phase4c_synthetic_scenarios,
    simulate_hydrological_scenario,
    station_short_term_projections,
)
from app.routers.predictions import get_predictions
from app.services.hybrid_station_service import _regional_donor_estimates


class ExplorationEndpointsTests(unittest.TestCase):
    def test_india_imd_rainfall_grid_daily_and_monsoon(self):
        daily = india_imd_rainfall_grid(
            observation_date=date(2024, 7, 15),
            period="daily",
            step=2,
            include_estimated=True,
            include_scenario_overlay=False,
        )
        self.assertEqual(daily["status"], "available")
        self.assertEqual(daily["classification"], "Observed")
        self.assertGreater(daily["observed_cell_count"], 500)
        # Preserve genuine zero rainfall values
        self.assertTrue(any(cell["rainfall_mm"] == 0.0 for cell in daily["cells"]))
        self.assertIsNotNone(daily["pachegaon_nearest_grid"])
        self.assertFalse(daily["pachegaon_nearest_grid"]["is_rain_gauge"])
        self.assertIsNone(daily["scenario_overlay"])

        monsoon = india_imd_rainfall_grid(
            period="monsoon_jjas",
            step=3,
            include_estimated=True,
            include_scenario_overlay=True,
        )
        self.assertEqual(monsoon["status"], "available")
        self.assertEqual(monsoon["period"], "monsoon_jjas")
        self.assertIsNotNone(monsoon["scenario_overlay"])
        self.assertEqual(monsoon["scenario_overlay"]["data_origin"], "synthetic")

    def test_india_imd_rainfall_grid_outside_2024_temporal_estimate_vs_unavailable(self):
        unestimated = india_imd_rainfall_grid(
            observation_date=date(2026, 3, 1),
            period="daily",
            step=2,
            include_estimated=False,
        )
        self.assertEqual(unestimated["status"], "unavailable")
        self.assertEqual(unestimated["cells"], [])

        estimated = india_imd_rainfall_grid(
            observation_date=date(2026, 7, 15),
            period="daily",
            step=2,
            include_estimated=True,
        )
        self.assertEqual(estimated["status"], "estimated")
        self.assertEqual(estimated["classification"], "Estimated")
        self.assertEqual(estimated["observed_cell_count"], 0)
        self.assertGreater(estimated["estimated_cell_count"], 500)
        self.assertEqual(estimated["pachegaon_nearest_grid"]["classification"], "Estimated")
        self.assertIn("uncertainty", estimated["estimated_cells"][0])

    def test_basin_summaries_and_godavari_overview(self):
        summaries = india_basin_summaries()
        self.assertEqual(summaries["total"], 25)
        godavari = india_basin_overview("Godavari", period="monsoon_jjas")
        self.assertEqual(godavari["basin"]["name"], "Godavari")
        self.assertGreater(godavari["stations"]["cwc_count"], 0)
        self.assertEqual(godavari["imd_rainfall_2024"]["status"], "available")
        self.assertIsNotNone(godavari["imd_rainfall_2024"]["monsoon_share_pct"])
        self.assertIsNotNone(godavari["hydrological_patterns"]["estimated_long_term_mean_discharge_m3s"])
        self.assertIn("monsoon_rainfall_concentration_pct", godavari["flood_indicators"])
        self.assertTrue(godavari["experimental_research"]["supported"])
        self.assertEqual(godavari["operational_risk_classification"], "gated")

    def test_unknown_basin_raises_404(self):
        with self.assertRaises(HTTPException) as ctx:
            india_basin_overview("NonExistentBasinXYZ")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_hybrid_station_series_separates_real_and_modelled(self):
        result = hybrid_station_series(
            source="CWC",
            station_id="GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
            limit=30,
            include_modelled=True,
        )
        self.assertEqual(result["source"], "CWC")
        self.assertEqual(result["measurement_convention_status"], "unverified")
        self.assertFalse(result["validated_for_flood_decisions"])
        self.assertEqual(
            result["provenance_summary"]["storage_category"],
            "separate_modelled_estimates",
        )
        self.assertFalse(result["provenance_summary"]["original_dataset_modified"])
        self.assertTrue(all(item["data_origin"] == "real" for item in result["real_observations"]))
        self.assertTrue(all(item["data_origin"] == "modelled" for item in result["modelled_estimates"]))

    def test_hybrid_station_invalid_date_and_unknown_station(self):
        with self.assertRaises(HTTPException) as ctx_date:
            hybrid_station_series(
                source="CWC",
                station_id="GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
                start_date=date(2025, 5, 1),
                end_date=date(2025, 1, 1),
            )
        self.assertEqual(ctx_date.exception.status_code, 400)

        with self.assertRaises(HTTPException) as ctx_missing:
            hybrid_station_series(source="KWD", station_id="UNKNOWN_STATION_999")
        self.assertEqual(ctx_missing.exception.status_code, 404)

    def test_regional_donor_estimation_preserves_provenance_and_uncertainty(self):
        from unittest.mock import patch
        from app.services import hybrid_station_service

        verified_donors = [
            {
                "station_id": "VERIFIED_DONOR_A",
                "latitude": 12.97,
                "longitude": 77.69,
                "station_category": "natural_river_gauge",
                "is_canal_or_regulator": False,
                "natural_river_eligible": True,
            },
            {
                "station_id": "VERIFIED_DONOR_B",
                "latitude": 12.97,
                "longitude": 77.79,
                "station_category": "natural_river_gauge",
                "is_canal_or_regulator": False,
                "natural_river_eligible": True,
            },
        ]
        obs_rows = [
            {"timestamp": "2025-12-28 12:00:00", "discharge": 30.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
            {"timestamp": "2025-12-28 11:00:00", "discharge": 28.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
            {"timestamp": "2025-12-28 10:00:00", "discharge": 26.0, "quality_flag": "POSITIVE_UNVERIFIED", "plausibility_eligible_for_calculations": True},
        ]
        with (
            patch.object(hybrid_station_service, "get_discharge_stations", return_value=verified_donors),
            patch.object(hybrid_station_service, "get_discharge_station_status", return_value={"observation_availability": "available"}),
            patch.object(hybrid_station_service, "get_discharge_observations", return_value={"observations": obs_rows}),
        ):
            estimates, method = _regional_donor_estimates(
                normalized_source="KWD",
                target_station={
                    "station_id": "SYNTHETIC_CHECK_NODE",
                    "latitude": 12.97,
                    "longitude": 77.59,
                    "basin": "Cauvery",
                },
                unit="m3/sec",
                generated_at="2026-01-01T00:00:00Z",
            )
        self.assertGreater(len(estimates), 0)
        self.assertIsNotNone(method)
        self.assertEqual(estimates[0]["data_origin"], "modelled")
        self.assertEqual(estimates[0]["classification"], "Estimated")
        self.assertIn("uncertainty", estimates[0])
        self.assertFalse(estimates[0]["validated_for_flood_decisions"])

    def test_station_short_term_projections_horizons_and_404(self):
        proj = station_short_term_projections(
            source="CWC",
            station_id="GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
        )
        self.assertEqual(proj["status"], "available")
        self.assertEqual(proj["supported_horizons"], ["1h", "6h", "24h"])
        self.assertEqual([p["horizon"] for p in proj["projections"]], ["1h", "6h", "24h"])
        self.assertEqual(proj["unsupported_horizons"][0]["horizon"], "12h")
        self.assertFalse(proj["validated_for_flood_decisions"])

        with self.assertRaises(HTTPException) as ctx:
            station_short_term_projections(source="CWC", station_id="MISSING_ID")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_phase4c_scenarios_endpoint_payload(self):
        payload = phase4c_synthetic_scenarios()
        self.assertEqual(payload["analysis_status"], "available")
        self.assertEqual(payload["data_origin"], "synthetic")
        self.assertEqual(payload["validation_status"], "scenario_only")
        self.assertIn("normal_monsoon", payload["scenarios"])
        self.assertIn("heavy_rainfall", payload["scenarios"])
        self.assertIn("extreme_rainfall", payload["scenarios"])
        self.assertEqual(len(payload["series"]["normal_monsoon"]), 48)

    def test_scenario_simulator_is_deterministic_and_non_operational(self):
        req = ScenarioSimulationRequest(
            basin_name="Cauvery",
            rainfall_mm_per_hour=25.0,
            baseline_discharge_m3s=120.0,
            duration_hours=24,
            intensity_profile="monsoon_peak",
            soil_saturation_factor=0.65,
            random_seed=42001,
        )
        first = simulate_hydrological_scenario(req)
        second = simulate_hydrological_scenario(req)
        self.assertEqual(first["timeline"], second["timeline"])
        self.assertEqual(first["data_origin"], "scenario")
        self.assertFalse(first["operational_warning"])
        self.assertFalse(first["validated_for_flood_decisions"])
        self.assertEqual(len(first["timeline"]), 24)
        self.assertGreaterEqual(first["summary"]["peak_simulated_discharge_m3s"], 120.0)

    def test_production_predictions_remains_503(self):
        with self.assertRaises(HTTPException) as ctx:
            get_predictions()
        self.assertEqual(ctx.exception.status_code, 503)

    def test_all_25_basin_summaries_and_overviews_work(self):
        summaries = india_basin_summaries()
        self.assertEqual(summaries["total"], 25)
        for item in summaries["basins"]:
            overview = india_basin_overview(item["name"], period="monsoon_jjas")
            self.assertIsNotNone(overview)
            self.assertEqual(overview["basin"]["name"], item["name"])

    def test_expanded_cwc_multi_basin_coverage_and_lookup(self):
        payload = list_indian_stations()
        self.assertGreaterEqual(payload["total"], 200)
        basins = {s.get("basin") for s in payload["stations"] if s.get("basin")}
        self.assertGreaterEqual(len(basins), 12)
        self.assertIn("Mahanadi", basins)
        self.assertIn("Krishna", basins)
        mahanadi_station = next(
            s for s in payload["stations"] if s.get("basin") == "Mahanadi"
        )
        details = station_details(mahanadi_station["station_id"])
        self.assertEqual(details["basin"], "Mahanadi")

    def test_kwd_slash_station_details_observations_and_404(self):
        for slash_id in ("Mahalli/Mekedatu", "Link channal of GRBC (GRBC) U/S"):
            details = discharge_station_details(slash_id)
            self.assertEqual(details["station_id"], slash_id)
            self.assertEqual(details["unit"], "m3/sec")
            self.assertEqual(details["observation_availability"], "available")
            self.assertIsNotNone(details["latest_value"])
            obs = station_discharge_observations(slash_id, limit=5, offset=0)
            self.assertGreater(obs["total_records"], 0)

        with self.assertRaises(HTTPException) as ctx:
            discharge_station_details("UNKNOWN_KWD_ID_999")
        self.assertEqual(ctx.exception.status_code, 404)

    def test_hybrid_series_date_filter_enforced_on_estimates(self):
        empty_range = hybrid_station_series(
            source="KWD",
            station_id="Mahalli/Mekedatu",
            start_date=date(2099, 1, 1),
            end_date=date(2099, 1, 2),
            limit=100,
            include_modelled=True,
        )
        self.assertEqual(empty_range["real_observations"], [])
        self.assertEqual(empty_range["modelled_estimates"], [])
        self.assertEqual(empty_range["provenance_summary"]["modelled_estimate_count"], 0)


if __name__ == "__main__":
    unittest.main()
