from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import math
import re

import numpy as np
from scipy.io import netcdf_file

from app.services.imd_real_rainfall_service import (
    ACCUMULATION_CONVENTION,
    DOWNLOAD_URL_TEMPLATE,
    GRID_LATITUDE,
    GRID_LONGITUDE,
    IMD_CITATION,
    IMD_DISCLAIMER,
    NETCDF_PATH,
    PACHEGAON_GRID_STATION_ID,
    RAINFALL_DATA_DIR,
    SOURCE_DOWNLOAD_REFERENCE,
    SOURCE_NAME,
    SOURCE_PRODUCT,
    SOURCE_REFERENCE,
    get_imd_netcdf_path,
    list_available_imd_years,
)


def _decode_nc_attr(value) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace").strip()
    return str(value).strip()


def parse_netcdf_time_origin(units_str: str) -> datetime:
    """Parse CF-style `days since YYYY-MM-DD[ HH:MM:SS]` dynamically."""
    text = (units_str or "").strip()
    match = re.match(
        r"^days\s+since\s+(\d{4})-(\d{1,2})-(\d{1,2})(?:[T\s]+(\d{1,2}):(\d{2}):(\d{2}))?",
        text,
        re.IGNORECASE,
    )
    if not match:
        raise ValueError(f"Unsupported NetCDF TIME units: {units_str!r}")
    yr, mo, dy, hh, mm, ss = match.groups()
    return datetime(
        int(yr),
        int(mo),
        int(dy),
        int(hh or 0),
        int(mm or 0),
        int(ss or 0),
    )


def _extract_missing_markers(rain_var) -> set[float]:
    markers = {-999.0}
    for key in ("missing_value", "_FillValue"):
        raw = rain_var._attributes.get(key)
        if raw is not None:
            try:
                val = float(raw)
                if math.isfinite(val):
                    markers.add(val)
            except (TypeError, ValueError):
                pass
    return markers


def _valid_rainfall_mask(arr: np.ndarray, missing_markers: set[float] | None = None) -> np.ndarray:
    markers = missing_markers or {-999.0}
    valid = np.isfinite(arr) & (arr >= 0.0)
    for marker in markers:
        valid &= arr != np.float32(marker)
    return valid


@lru_cache(maxsize=8)
def _load_imd_year_cube(year: int):
    """Lazily load and cache a single year's IMD 0.25° NetCDF cube."""
    target_path = get_imd_netcdf_path(int(year))
    if not target_path.exists():
        return None

    netcdf = netcdf_file(str(target_path), "r", mmap=False)
    try:
        latitudes = np.array(netcdf.variables["LATITUDE"].data, dtype=float)
        longitudes = np.array(netcdf.variables["LONGITUDE"].data, dtype=float)
        time_var = netcdf.variables["TIME"]
        rain_var = netcdf.variables["RAINFALL"]
        time_raw = np.array(time_var.data, dtype=float)
        rainfall = np.array(rain_var.data, dtype=np.float32)

        time_units = _decode_nc_attr(time_var._attributes.get("units", "days since 1900-12-31 00:00:00"))
        origin = parse_netcdf_time_origin(time_units)
        missing_markers = _extract_missing_markers(rain_var)
        global_history = _decode_nc_attr(netcdf._attributes.get("history", ""))
    finally:
        netcdf.close()

    dates = [
        (origin + timedelta(days=int(round(float(offset))))).date()
        for offset in time_raw
    ]
    return {
        "year": int(year),
        "path": str(target_path),
        "latitudes": latitudes,
        "longitudes": longitudes,
        "dates": dates,
        "rainfall": rainfall,
        "missing_markers": missing_markers,
        "time_units": time_units,
        "netcdf_history": global_history,
    }


def _load_imd_netcdf_cube():
    """Backward-compatible helper returning the 2024 cube (or NETCDF_PATH if patched)."""
    if NETCDF_PATH != (RAINFALL_DATA_DIR / "ind2024_rfp25.nc"):
        if not NETCDF_PATH.exists():
            return None
        netcdf = netcdf_file(str(NETCDF_PATH), "r", mmap=False)
        try:
            latitudes = np.array(netcdf.variables["LATITUDE"].data, dtype=float)
            longitudes = np.array(netcdf.variables["LONGITUDE"].data, dtype=float)
            time_var = netcdf.variables["TIME"]
            rain_var = netcdf.variables["RAINFALL"]
            time_raw = np.array(time_var.data, dtype=float)
            rainfall = np.array(rain_var.data, dtype=np.float32)
            time_units = _decode_nc_attr(time_var._attributes.get("units", "days since 1900-12-31 00:00:00"))
            origin = parse_netcdf_time_origin(time_units)
            missing_markers = _extract_missing_markers(rain_var)
        finally:
            netcdf.close()
        dates = [(origin + timedelta(days=int(round(float(offset))))).date() for offset in time_raw]
        return {
            "year": dates[0].year if dates else 2024,
            "latitudes": latitudes,
            "longitudes": longitudes,
            "dates": dates,
            "rainfall": rainfall,
            "missing_markers": missing_markers,
            "time_units": time_units,
        }
    return _load_imd_year_cube(2024)


def _classify_rainfall_band(rainfall_mm: float) -> str:
    if rainfall_mm <= 0.0:
        return "no_rain"
    if rainfall_mm < 7.5:
        return "light"
    if rainfall_mm < 35.5:
        return "moderate"
    if rainfall_mm < 64.5:
        return "heavy"
    return "very_heavy"


def _extract_pachegaon_grid_value(cube: dict, indices: list[int], aggregate: str = "sum") -> float | None:
    lat_idx = int(np.abs(cube["latitudes"] - GRID_LATITUDE).argmin())
    lon_idx = int(np.abs(cube["longitudes"] - GRID_LONGITUDE).argmin())
    values = cube["rainfall"][indices, lat_idx, lon_idx]
    valid = values[_valid_rainfall_mask(values, cube.get("missing_markers"))]
    if valid.size == 0:
        return None
    if aggregate == "mean":
        return round(float(valid.mean()), 2)
    return round(float(valid.sum()), 2)


def _spatial_idw_estimates(
    latitudes: np.ndarray,
    longitudes: np.ndarray,
    totals: np.ndarray,
    valid_counts: np.ndarray,
    step: int,
    period: str,
    day_count: int,
    generated_at: str,
    max_cells: int = 220,
) -> list[dict]:
    """Generate IDW spatial estimates for missing Indian land cells bounded by >=2 observed neighbors."""
    obs_lat_idx, obs_lon_idx = np.where(valid_counts > 0)
    if obs_lat_idx.size == 0:
        return []

    obs_lats = latitudes[obs_lat_idx]
    obs_lons = longitudes[obs_lon_idx]
    obs_vals = totals[obs_lat_idx, obs_lon_idx]

    estimated_cells: list[dict] = []
    for lat_i in range(0, len(latitudes), step):
        lat_val = round(float(latitudes[lat_i]), 2)
        if not (7.0 <= lat_val <= 36.5):
            continue
        for lon_i in range(0, len(longitudes), step):
            if int(valid_counts[lat_i, lon_i]) > 0:
                continue
            lon_val = round(float(longitudes[lon_i]), 2)
            if not (68.5 <= lon_val <= 97.0):
                continue

            dlat = obs_lats - lat_val
            dlon = obs_lons - lon_val
            dist2 = dlat * dlat + dlon * dlon
            # Require at least 2 observed IMD neighbors within ~1.0 degree so ocean/outside borders are excluded
            within = np.where((dist2 > 0.0) & (dist2 <= 1.0))[0]
            if within.size < 2:
                continue

            weights = 1.0 / np.maximum(dist2[within], 1e-4)
            est_val = round(float(np.sum(weights * obs_vals[within]) / np.sum(weights)), 2)
            spread = float(np.std(obs_vals[within])) if within.size > 1 else 0.0
            uncertainty = round(max(0.5, spread * 0.4), 2)

            estimated_cells.append({
                "latitude": lat_val,
                "longitude": lon_val,
                "rainfall_mm": max(0.0, est_val),
                "valid_days": 0,
                "intensity_band": _classify_rainfall_band(
                    est_val if period == "daily" else est_val / max(1, day_count)
                ),
                "data_origin": "modelled",
                "classification": "Estimated",
                "generation_method": "spatial_inverse_distance_weighting_from_imd",
                "generated_at": generated_at,
                "source_inputs": f"{int(within.size)} observed IMD grid neighbors within 1.0°",
                "uncertainty": f"±{uncertainty} mm",
            })
            if len(estimated_cells) >= max_cells:
                return estimated_cells

    return estimated_cells


def _seasonal_window_indices(dates: list[date], target_date: date, half_window_days: int = 7) -> list[int]:
    """Select 2024 IMD dates matching the target calendar month/day within +-7 days."""
    anchor_year = dates[0].year
    safe_day = min(target_date.day, 28 if target_date.month == 2 else 30 if target_date.month in (4, 6, 9, 11) else 31)
    anchor = date(anchor_year, target_date.month, safe_day)
    matched = []
    for i, d in enumerate(dates):
        diff = abs((d - anchor).days)
        if diff <= half_window_days:
            matched.append(i)
    return matched


def get_india_imd_rainfall_grid(
    observation_date: date | None = None,
    period: str = "daily",
    month: int | None = None,
    step: int = 2,
    include_estimated: bool = True,
    include_scenario_overlay: bool = False,
    year: int | None = None,
) -> dict:
    available_years = list_available_imd_years()
    if period == "daily":
        target_date = observation_date or date(year or 2024, 7, 15)
        target_year = target_date.year
    else:
        target_date = None
        target_year = int(year) if year is not None else 2024

    cube = _load_imd_year_cube(target_year) if period == "daily" else _load_imd_year_cube(target_year)
    fallback_cube = _load_imd_year_cube(2024) if cube is None else cube
    download_ref = DOWNLOAD_URL_TEMPLATE.format(year=target_year)
    coverage_label = (
        f"{available_years[0]}-01-01 through {available_years[-1]}-12-31"
        if available_years
        else "unavailable"
    )

    if fallback_cube is None:
        return {
            "status": "unavailable",
            "data_origin": "real",
            "classification": "Unavailable",
            "data_type": "historical_observed_gridded_rainfall",
            "source": SOURCE_NAME,
            "source_reference": SOURCE_REFERENCE,
            "available_years": available_years,
            "year": target_year,
            "citation": IMD_CITATION,
            "disclaimer": IMD_DISCLAIMER,
            "accumulation_convention": ACCUMULATION_CONVENTION,
            "period": period,
            "cells": [],
            "estimated_cells": [],
            "pachegaon_nearest_grid": None,
            "scenario_overlay": None,
            "reason": f"IMD NetCDF dataset not found: {get_imd_netcdf_path(target_year)}",
        }

    # Keep period aggregations strictly single-year; use fallback 2024 only for daily temporal estimates.
    active_cube = cube if cube is not None else fallback_cube
    dates: list[date] = active_cube["dates"]
    latitudes = active_cube["latitudes"]
    longitudes = active_cube["longitudes"]
    missing_markers = active_cube.get("missing_markers")
    generated_at = datetime.now(timezone.utc).isoformat()

    indices: list[int] = []
    period_label = ""
    temporal_estimated = False

    if period == "daily":
        assert target_date is not None
        period_label = target_date.isoformat()
        if cube is not None:
            indices = [i for i, d in enumerate(dates) if d == target_date]
        if not indices:
            # Outside locally archived coverage: optionally generate temporal climatological estimate from 2024 seasonal window
            if not include_estimated:
                return {
                    "status": "unavailable",
                    "data_origin": "real",
                    "classification": "Unavailable",
                    "data_type": "historical_observed_gridded_rainfall",
                    "source": SOURCE_NAME,
                    "source_reference": SOURCE_REFERENCE,
                    "download_reference": download_ref,
                    "product": SOURCE_PRODUCT,
                    "spatial_resolution": "0.25 degrees",
                    "available_years": available_years,
                    "year": target_year,
                    "citation": IMD_CITATION,
                    "disclaimer": IMD_DISCLAIMER,
                    "accumulation_convention": ACCUMULATION_CONVENTION,
                    "period": period,
                    "period_label": period_label,
                    "coverage": coverage_label,
                    "units": "mm",
                    "cells": [],
                    "estimated_cells": [],
                    "pachegaon_nearest_grid": None,
                    "scenario_overlay": None,
                    "reason": f"No IMD gridded rainfall observation exists locally for {period_label}.",
                }
            temporal_estimated = True
            active_cube = fallback_cube
            dates = active_cube["dates"]
            latitudes = active_cube["latitudes"]
            longitudes = active_cube["longitudes"]
            missing_markers = active_cube.get("missing_markers")
            indices = _seasonal_window_indices(dates, target_date, half_window_days=7)
    elif period == "monthly":
        if cube is None:
            return {
                "status": "unavailable",
                "data_origin": "real",
                "classification": "Unavailable",
                "data_type": "historical_observed_gridded_rainfall",
                "source": SOURCE_NAME,
                "source_reference": SOURCE_REFERENCE,
                "available_years": available_years,
                "year": target_year,
                "period": period,
                "cells": [],
                "estimated_cells": [],
                "pachegaon_nearest_grid": None,
                "scenario_overlay": None,
                "reason": f"No IMD gridded rainfall archive exists locally for year {target_year}.",
            }
        target_month = month if month is not None else 7
        if target_month < 1 or target_month > 12:
            target_month = 7
        indices = [i for i, d in enumerate(dates) if d.month == target_month]
        period_label = f"{target_year}-{target_month:02d}"
    elif period == "monsoon_jjas":
        if cube is None:
            return {
                "status": "unavailable",
                "data_origin": "real",
                "classification": "Unavailable",
                "data_type": "historical_observed_gridded_rainfall",
                "source": SOURCE_NAME,
                "source_reference": SOURCE_REFERENCE,
                "available_years": available_years,
                "year": target_year,
                "period": period,
                "cells": [],
                "estimated_cells": [],
                "pachegaon_nearest_grid": None,
                "scenario_overlay": None,
                "reason": f"No IMD gridded rainfall archive exists locally for year {target_year}.",
            }
        indices = [i for i, d in enumerate(dates) if d.month in (6, 7, 8, 9)]
        period_label = f"{target_year} Monsoon (Jun–Sep)"
    elif period == "annual":
        if cube is None:
            return {
                "status": "unavailable",
                "data_origin": "real",
                "classification": "Unavailable",
                "data_type": "historical_observed_gridded_rainfall",
                "source": SOURCE_NAME,
                "source_reference": SOURCE_REFERENCE,
                "available_years": available_years,
                "year": target_year,
                "period": period,
                "cells": [],
                "estimated_cells": [],
                "pachegaon_nearest_grid": None,
                "scenario_overlay": None,
                "reason": f"No IMD gridded rainfall archive exists locally for year {target_year}.",
            }
        indices = list(range(len(dates)))
        period_label = f"{target_year} Full Year"
    else:
        return {
            "status": "unavailable",
            "data_origin": "real",
            "classification": "Unavailable",
            "data_type": "historical_observed_gridded_rainfall",
            "source": SOURCE_NAME,
            "available_years": available_years,
            "year": target_year,
            "period": period,
            "cells": [],
            "estimated_cells": [],
            "pachegaon_nearest_grid": None,
            "scenario_overlay": None,
            "reason": f"Unsupported rainfall period: {period}",
        }

    slice_3d = active_cube["rainfall"][indices, :, :]
    valid_mask = _valid_rainfall_mask(slice_3d, missing_markers)
    valid_counts = valid_mask.sum(axis=0)
    safe_vals = np.where(valid_mask, slice_3d, 0.0)

    if temporal_estimated:
        # Mean daily rainfall across the matching +-7 day 2024 seasonal window
        totals = np.where(valid_counts > 0, safe_vals.sum(axis=0) / np.maximum(1, valid_counts), 0.0)
        stds = np.sqrt(
            np.where(
                valid_counts > 1,
                np.sum(np.where(valid_mask, (safe_vals - totals[None, :, :]) ** 2, 0.0), axis=0)
                / np.maximum(1, valid_counts),
                0.0,
            )
        )
        estimated_cells = []
        max_mm = 0.0
        sum_mm = 0.0
        for lat_i in range(0, len(latitudes), step):
            for lon_i in range(0, len(longitudes), step):
                if int(valid_counts[lat_i, lon_i]) == 0:
                    continue
                val = round(float(totals[lat_i, lon_i]), 2)
                if not math.isfinite(val) or val < 0:
                    continue
                uncertainty = round(max(0.5, float(stds[lat_i, lon_i]) * 0.5), 2)
                max_mm = max(max_mm, val)
                sum_mm += val
                estimated_cells.append({
                    "latitude": round(float(latitudes[lat_i]), 2),
                    "longitude": round(float(longitudes[lon_i]), 2),
                    "rainfall_mm": val,
                    "valid_days": int(valid_counts[lat_i, lon_i]),
                    "intensity_band": _classify_rainfall_band(val),
                    "data_origin": "modelled",
                    "classification": "Estimated",
                    "generation_method": "imd_2024_seasonal_window_climatology",
                    "generated_at": generated_at,
                    "source_inputs": f"IMD 2024 seasonal window ({len(indices)} calendar days around {period_label})",
                    "uncertainty": f"±{uncertainty} mm",
                })

        pach_est = _extract_pachegaon_grid_value(active_cube, indices, aggregate="mean")
        pachegaon_grid = {
            "grid_station_id": PACHEGAON_GRID_STATION_ID,
            "latitude": GRID_LATITUDE,
            "longitude": GRID_LONGITUDE,
            "rainfall_mm": pach_est,
            "unit": "mm",
            "is_rain_gauge": False,
            "alignment": "Nearest 0.25-degree IMD grid point to Pachegaon (seasonal estimate; not a rain gauge)",
            "data_origin": "modelled",
            "classification": "Estimated",
        }
        return {
            "status": "estimated",
            "data_origin": "modelled",
            "classification": "Estimated",
            "data_type": "temporal_climatological_rainfall_estimate",
            "source": f"{SOURCE_NAME} (2024 seasonal reference)",
            "source_reference": SOURCE_REFERENCE,
            "product": SOURCE_PRODUCT,
            "spatial_resolution": "0.25 degrees",
            "sampling_step_degrees": round(0.25 * step, 2),
            "available_years": available_years,
            "year": target_year,
            "citation": IMD_CITATION,
            "disclaimer": IMD_DISCLAIMER,
            "accumulation_convention": ACCUMULATION_CONVENTION,
            "period": period,
            "period_label": f"{period_label} (Estimated from 2024 seasonal window)",
            "day_count": len(indices),
            "units": "mm",
            "coverage": coverage_label,
            "cell_count": len(estimated_cells),
            "observed_cell_count": 0,
            "estimated_cell_count": len(estimated_cells),
            "summary": {
                "mean_rainfall_mm": round(sum_mm / len(estimated_cells), 2) if estimated_cells else None,
                "max_rainfall_mm": round(max_mm, 2) if estimated_cells else None,
            },
            "pachegaon_nearest_grid": pachegaon_grid,
            "cells": [],
            "estimated_cells": estimated_cells,
            "scenario_overlay": None,
            "limitations": [
                f"No IMD observation exists for {period_label}; values are seasonal estimates from 2024 IMD data.",
                "Estimated grid values are not real sensor measurements.",
                "Pachegaon nearest grid point (19.5°N, 74.75°E) is distinct from a Pachegaon rain gauge.",
            ],
        }

    totals = safe_vals.sum(axis=0)
    cells = []
    max_mm = 0.0
    sum_mm = 0.0
    for lat_i in range(0, len(latitudes), step):
        for lon_i in range(0, len(longitudes), step):
            if int(valid_counts[lat_i, lon_i]) == 0:
                continue
            val = round(float(totals[lat_i, lon_i]), 2)
            if not math.isfinite(val) or val < 0:
                continue
            lat_val = round(float(latitudes[lat_i]), 2)
            lon_val = round(float(longitudes[lon_i]), 2)
            max_mm = max(max_mm, val)
            sum_mm += val
            cells.append({
                "latitude": lat_val,
                "longitude": lon_val,
                "rainfall_mm": val,
                "valid_days": int(valid_counts[lat_i, lon_i]),
                "intensity_band": _classify_rainfall_band(
                    val if period == "daily" else val / max(1, len(indices))
                ),
                "data_origin": "real",
                "classification": "Observed",
            })

    estimated_cells = (
        _spatial_idw_estimates(
            latitudes=latitudes,
            longitudes=longitudes,
            totals=totals,
            valid_counts=valid_counts,
            step=step,
            period=period,
            day_count=len(indices),
            generated_at=generated_at,
        )
        if include_estimated
        else []
    )

    pachegaon_val = _extract_pachegaon_grid_value(active_cube, indices, aggregate="sum")
    pachegaon_grid = {
        "grid_station_id": PACHEGAON_GRID_STATION_ID,
        "latitude": GRID_LATITUDE,
        "longitude": GRID_LONGITUDE,
        "rainfall_mm": pachegaon_val,
        "unit": "mm",
        "is_rain_gauge": False,
        "alignment": "Nearest 0.25-degree IMD grid point to Pachegaon; not a rain-gauge station",
        "data_origin": "real",
        "classification": "Observed",
    }

    scenario_overlay = None
    if include_scenario_overlay:
        scenario_cells = []
        for lat_i in range(0, len(latitudes), max(step, 3)):
            for lon_i in range(0, len(longitudes), max(step, 3)):
                if int(valid_counts[lat_i, lon_i]) > 0:
                    continue
                lat_val = round(float(latitudes[lat_i]), 2)
                lon_val = round(float(longitudes[lon_i]), 2)
                if not (6.5 <= lat_val <= 37.5 and 68.0 <= lon_val <= 97.5):
                    continue
                illustrative_mm = round(
                    max(
                        1.5,
                        18.0 * math.exp(-((lat_val - 20.0) ** 2 + (lon_val - 78.0) ** 2) / 140.0),
                    ),
                    2,
                )
                scenario_cells.append({
                    "latitude": lat_val,
                    "longitude": lon_val,
                    "rainfall_mm": illustrative_mm,
                    "data_origin": "synthetic",
                    "classification": "Scenario Forecast",
                })
        scenario_overlay = {
            "data_origin": "synthetic",
            "classification": "Scenario Forecast",
            "scenario_id": "illustrative_unobserved_grid_overlay",
            "generated_at": generated_at,
            "method": "Gaussian spatial monsoon envelope for grid cells without IMD land observations",
            "cells": scenario_cells[:250],
        }

    mean_mm = round(sum_mm / len(cells), 2) if cells else None

    return {
        "status": "available",
        "data_origin": "real",
        "classification": "Observed",
        "data_type": "historical_observed_gridded_rainfall",
        "source": SOURCE_NAME,
        "source_reference": SOURCE_REFERENCE,
        "download_reference": download_ref if target_year != 2024 else SOURCE_DOWNLOAD_REFERENCE,
        "product": SOURCE_PRODUCT,
        "available_years": available_years,
        "year": target_year,
        "citation": IMD_CITATION,
        "disclaimer": IMD_DISCLAIMER,
        "accumulation_convention": ACCUMULATION_CONVENTION,
        "spatial_resolution": "0.25 degrees",
        "sampling_step_degrees": round(0.25 * step, 2),
        "period": period,
        "period_label": period_label,
        "day_count": len(indices),
        "units": "mm",
        "coverage": coverage_label,
        "cell_count": len(cells),
        "observed_cell_count": len(cells),
        "estimated_cell_count": len(estimated_cells),
        "summary": {
            "mean_rainfall_mm": mean_mm,
            "max_rainfall_mm": round(max_mm, 2) if cells else None,
        },
        "pachegaon_nearest_grid": pachegaon_grid,
        "cells": cells,
        "estimated_cells": estimated_cells,
        "scenario_overlay": scenario_overlay,
        "limitations": [
            f"IMD 0.25-degree gauge-derived gridded rainfall observations ({target_year}); not point rain-gauge measurements.",
            "Missing grid cells (-999.0) are never converted to zero; spatial estimates use IDW from nearby observed IMD cells.",
            ACCUMULATION_CONVENTION,
            "Pachegaon nearest grid point (19.5°N, 74.75°E) is distinct from a Pachegaon rain gauge.",
        ],
    }
