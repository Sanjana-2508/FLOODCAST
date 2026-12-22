from datetime import date, datetime, timedelta
import calendar
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import netcdf_file

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.services import (  # noqa: E402
    basin_intelligence_service,
    imd_real_rainfall_service,
    india_rainfall_grid_service,
)
from scripts import download_imd_multiyear_rainfall as downloader  # noqa: E402


def _write_synthetic_imd_nc(
    path: Path,
    year: int,
    base_value: float = 5.0,
    time_units: str = "days since 1900-12-31 00:00:00",
    lat_count: int = 129,
    lon_count: int = 135,
    missing_marker: float = -999.0,
    include_negative: bool = False,
    day_count: int | None = None,
) -> None:
    days = day_count if day_count is not None else (366 if calendar.isleap(year) else 365)
    origin = downloader.parse_netcdf_time_units(time_units)
    first_offset = (datetime(year, 1, 1) - origin).days

    lats = np.linspace(6.5, 38.5, lat_count, dtype=np.float64)
    lons = np.linspace(66.5, 100.0, lon_count, dtype=np.float64)
    times = np.arange(first_offset, first_offset + days, dtype=np.float64)

    rain = np.full((days, lat_count, lon_count), np.float32(missing_marker), dtype=np.float32)
    # Populate a valid land band across central India including Pachegaon (19.5, 74.75) & Cauvery
    rain[:, 16:65, 25:55] = np.float32(base_value)
    if include_negative:
        rain[0, 20, 30] = np.float32(-1.5)

    nc = netcdf_file(str(path), "w")
    try:
        nc.Conventions = "CF-1.0"
        nc.history = f"UNIT_TEST_FIXTURE {year}"
        nc.createDimension("LATITUDE", lat_count)
        nc.createDimension("LONGITUDE", lon_count)
        nc.createDimension("TIME", days)

        v_lat = nc.createVariable("LATITUDE", "d", ("LATITUDE",))
        v_lat.units = "degrees_north"
        v_lat[:] = lats

        v_lon = nc.createVariable("LONGITUDE", "d", ("LONGITUDE",))
        v_lon.units = "degrees_east"
        v_lon[:] = lons

        v_time = nc.createVariable("TIME", "d", ("TIME",))
        v_time.units = time_units
        v_time.calendar = "GREGORIAN"
        v_time[:] = times

        v_rain = nc.createVariable("RAINFALL", "f", ("TIME", "LATITUDE", "LONGITUDE"))
        v_rain.units = "mm"
        v_rain.missing_value = np.float32(missing_marker)
        v_rain._FillValue = np.float32(missing_marker)
        v_rain[:] = rain
    finally:
        nc.close()


class Phase7A2ImdMultiYearTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmpdir.name)
        _write_synthetic_imd_nc(self.tmp / "ind2020_rfp25.nc", 2020, base_value=2.0)
        _write_synthetic_imd_nc(
            self.tmp / "ind2021_rfp25.nc",
            2021,
            base_value=4.0,
            time_units="days since 1950-01-01 00:00:00",
        )
        _write_synthetic_imd_nc(self.tmp / "ind2024_rfp25.nc", 2024, base_value=10.0)
        india_rainfall_grid_service._load_imd_year_cube.cache_clear()

    def tearDown(self):
        india_rainfall_grid_service._load_imd_year_cube.cache_clear()
        self._tmpdir.cleanup()

    def _patch_dir(self):
        return patch.multiple(
            imd_real_rainfall_service,
            RAINFALL_DATA_DIR=self.tmp,
            NETCDF_PATH=self.tmp / "ind2024_rfp25.nc",
        )

    def test_multi_year_discovery_and_leap_year_handling(self):
        with self._patch_dir():
            years = imd_real_rainfall_service.list_available_imd_years()
            self.assertEqual(years, [2020, 2021, 2024])
            c2020 = india_rainfall_grid_service._load_imd_year_cube(2020)
            c2021 = india_rainfall_grid_service._load_imd_year_cube(2021)
            c2024 = india_rainfall_grid_service._load_imd_year_cube(2024)
            c2025 = india_rainfall_grid_service._load_imd_year_cube(2025)

        self.assertEqual(len(c2020["dates"]), 366)
        self.assertIn(date(2020, 2, 29), c2020["dates"])
        self.assertEqual(len(c2021["dates"]), 365)
        self.assertEqual(c2021["dates"][0], date(2021, 1, 1))
        self.assertEqual(c2021["dates"][-1], date(2021, 12, 31))
        self.assertEqual(len(c2024["dates"]), 366)
        self.assertIsNone(c2025)

    def test_dynamic_time_origin_and_validation_rejections(self):
        self.assertEqual(
            india_rainfall_grid_service.parse_netcdf_time_origin("days since 1950-01-01 00:00:00"),
            datetime(1950, 1, 1, 0, 0, 0),
        )
        with self.assertRaises(ValueError):
            downloader.parse_netcdf_time_units("hours since 2000-01-01")

        bad_dim = self.tmp / "bad_dim.nc"
        _write_synthetic_imd_nc(bad_dim, 2022, lat_count=10, lon_count=10)
        with self.assertRaises(ValueError):
            downloader.validate_imd_netcdf(bad_dim, 2022)

        bad_days = self.tmp / "bad_days.nc"
        _write_synthetic_imd_nc(bad_days, 2020, day_count=365)  # Leap year must have 366
        with self.assertRaises(ValueError):
            downloader.validate_imd_netcdf(bad_days, 2020)

        bad_neg = self.tmp / "bad_neg.nc"
        _write_synthetic_imd_nc(bad_neg, 2022, include_negative=True)
        with self.assertRaises(ValueError):
            downloader.validate_imd_netcdf(bad_neg, 2022)

    def test_exact_date_lookup_missing_preservation_and_defaults(self):
        with self._patch_dir():
            # Default summary remains 2024 for backward compatibility
            default_annual = india_rainfall_grid_service.get_india_imd_rainfall_grid(period="annual", step=4)
            y2021_annual = india_rainfall_grid_service.get_india_imd_rainfall_grid(period="annual", year=2021, step=4)
            y2020_leap_day = india_rainfall_grid_service.get_india_imd_rainfall_grid(
                observation_date=date(2020, 2, 29), period="daily", step=4, include_estimated=False
            )
            missing_2025 = india_rainfall_grid_service.get_india_imd_rainfall_grid(
                observation_date=date(2025, 7, 15), period="daily", step=4, include_estimated=False
            )
            missing_2025_est = india_rainfall_grid_service.get_india_imd_rainfall_grid(
                observation_date=date(2025, 7, 15), period="daily", step=4, include_estimated=True
            )

        self.assertEqual(default_annual["year"], 2024)
        self.assertEqual(default_annual["period_label"], "2024 Full Year")
        self.assertEqual(default_annual["day_count"], 366)
        self.assertEqual(default_annual["summary"]["mean_rainfall_mm"], 366 * 10.0)
        self.assertEqual(default_annual["data_origin"], "real")
        self.assertIn("Pai", default_annual["citation"])
        self.assertIn("08:30 IST", default_annual["accumulation_convention"])

        self.assertEqual(y2021_annual["year"], 2021)
        self.assertEqual(y2021_annual["day_count"], 365)
        self.assertEqual(y2021_annual["summary"]["mean_rainfall_mm"], 365 * 4.0)

        self.assertEqual(y2020_leap_day["status"], "available")
        self.assertEqual(y2020_leap_day["summary"]["mean_rainfall_mm"], 2.0)
        # Missing -999.0 ocean cells must never appear as observed zero cells
        self.assertTrue(all(c["latitude"] >= 10.0 for c in y2020_leap_day["cells"]))

        # Missing 2025 strictly reported unavailable without fabricating observed values
        self.assertEqual(missing_2025["status"], "unavailable")
        self.assertEqual(missing_2025["cells"], [])
        self.assertEqual(missing_2025_est["status"], "estimated")
        self.assertEqual(missing_2025_est["data_origin"], "modelled")
        self.assertEqual(missing_2025_est["observed_cell_count"], 0)
        self.assertGreater(missing_2025_est["estimated_cell_count"], 0)

    def test_basin_overview_never_sums_across_multiple_years(self):
        with self._patch_dir():
            ov_default = basin_intelligence_service.get_basin_overview("Cauvery", period="monsoon_jjas")
            ov_2021 = basin_intelligence_service.get_basin_overview("Cauvery", period="monsoon_jjas", year=2021)
            ov_2025 = basin_intelligence_service.get_basin_overview("Cauvery", period="monsoon_jjas", year=2025)

        # 122 JJAS days × 10 mm = 1220.0 mm for 2024; × 4 mm = 488.0 mm for 2021
        self.assertEqual(ov_default["imd_rainfall_2024"]["period_label"], "2024 Monsoon (Jun–Sep)")
        self.assertEqual(ov_default["imd_rainfall_2024"]["mean_rainfall_mm"], 1220.0)
        self.assertEqual(ov_2021["imd_rainfall_2024"]["period_label"], "2021 Monsoon (Jun–Sep)")
        self.assertEqual(ov_2021["imd_rainfall_2024"]["mean_rainfall_mm"], 488.0)
        self.assertEqual(ov_2025["imd_rainfall_2024"]["status"], "estimated")
        self.assertEqual(ov_2025["imd_rainfall_2024"]["data_origin"], "modelled")

    def test_manifest_protection_and_failed_2025_handling(self):
        manifest_path = self.tmp / "manifest.json"
        manifest = downloader._load_manifest(manifest_path)

        orig_hash = downloader.sha256_file(self.tmp / "ind2024_rfp25.nc")
        res_existing = downloader.sync_year(2024, self.tmp, manifest, force=False)
        self.assertEqual(res_existing["action"], "reused_existing")
        self.assertEqual(manifest["years"]["2024"]["sha256"], orig_hash)

        # Simulate invalid/unavailable 2025 payload without corrupting anything
        class _FakeResp:
            status_code = 404
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def iter_bytes(self, chunk_size=1024): return iter([b""])

        with patch.object(downloader.httpx, "stream", return_value=_FakeResp()):
            res_2025 = downloader.sync_year(2025, self.tmp, manifest, force=False)

        self.assertEqual(res_2025["action"], "failed")
        self.assertEqual(manifest["years"]["2025"]["validation_status"], "unavailable_or_invalid")
        self.assertFalse((self.tmp / "ind2025_rfp25.nc").exists())
        self.assertFalse((self.tmp / "ind2025_rfp25.nc.part").exists())

        downloader._save_manifest(manifest_path, manifest)
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["years"]["2024"]["sha256"], orig_hash)
        self.assertIn("2025", saved["years"])

    def test_real_estimated_synthetic_origin_separation(self):
        with self._patch_dir():
            res = india_rainfall_grid_service.get_india_imd_rainfall_grid(
                period="monsoon_jjas", year=2024, step=4, include_estimated=True, include_scenario_overlay=True
            )
        self.assertEqual(res["data_origin"], "real")
        self.assertTrue(all(c["data_origin"] == "real" for c in res["cells"]))
        self.assertTrue(all(c["data_origin"] == "modelled" for c in res["estimated_cells"]))
        self.assertEqual(res["scenario_overlay"]["data_origin"], "synthetic")
        self.assertTrue(all(c["data_origin"] == "synthetic" for c in res["scenario_overlay"]["cells"]))


if __name__ == "__main__":
    unittest.main()
