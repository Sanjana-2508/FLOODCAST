from datetime import date, datetime, timezone
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

from app.services.india_hydrology_service import (
    get_all_indian_stations,
    get_historical_data_status,
    get_latest_observations_by_station_ids,
)
from app.services.india_rainfall_grid_service import (
    _load_imd_year_cube,
    _valid_rainfall_mask,
)
from app.services.karnataka_discharge_service import (
    get_discharge_station_status,
    get_discharge_stations,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
BASINS_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "basin_boundaries_wgs84.geojson"
)


@lru_cache(maxsize=1)
def _load_basins_geojson() -> list[dict]:
    if not BASINS_FILE.exists():
        return []
    with BASINS_FILE.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data.get("features", [])


def _point_in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        intersects = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def _point_in_geometry(lon: float, lat: float, geometry: dict) -> bool:
    geom_type = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if geom_type == "Polygon":
        if not coords or not _point_in_ring(lon, lat, coords[0]):
            return False
        for hole in coords[1:]:
            if _point_in_ring(lon, lat, hole):
                return False
        return True
    if geom_type == "MultiPolygon":
        for polygon in coords:
            if not polygon or not _point_in_ring(lon, lat, polygon[0]):
                continue
            in_hole = any(_point_in_ring(lon, lat, hole) for hole in polygon[1:])
            if not in_hole:
                return True
        return False
    return False


def _geometry_bounds(geometry: dict) -> tuple[float, float, float, float]:
    lons: list[float] = []
    lats: list[float] = []
    geom_type = geometry.get("type")
    coords = geometry.get("coordinates") or []

    def collect_ring(ring):
        for pt in ring:
            if len(pt) >= 2:
                lons.append(float(pt[0]))
                lats.append(float(pt[1]))

    if geom_type == "Polygon":
        for ring in coords:
            collect_ring(ring)
    elif geom_type == "MultiPolygon":
        for poly in coords:
            for ring in poly:
                collect_ring(ring)

    if not lons or not lats:
        return (68.0, 8.0, 97.0, 37.0)
    return (min(lons), min(lats), max(lons), max(lats))


@lru_cache(maxsize=1)
def list_basin_summaries() -> list[dict]:
    features = _load_basins_geojson()
    items = []
    for feature in features:
        props = feature.get("properties") or {}
        name = props.get("ba_name") or props.get("ba_code") or "Unknown"
        min_lon, min_lat, max_lon, max_lat = _geometry_bounds(
            feature.get("geometry") or {}
        )
        items.append({
            "name": name,
            "code": props.get("bacode"),
            "state": props.get("state"),
            "area_sqkm": props.get("area_sqkm"),
            "centroid": {
                "latitude": round((min_lat + max_lat) / 2.0, 4),
                "longitude": round((min_lon + max_lon) / 2.0, 4),
            },
            "bounds": {
                "min_lon": round(min_lon, 4),
                "min_lat": round(min_lat, 4),
                "max_lon": round(max_lon, 4),
                "max_lat": round(max_lat, 4),
            },
        })
    items.sort(key=lambda item: str(item["name"]))
    return items


@lru_cache(maxsize=64)
def _basin_imd_cell_indices(resolved_name: str) -> tuple[tuple[int, int], ...]:
    cube = _load_imd_year_cube(2024)
    if cube is None:
        return ()

    matched = None
    target = resolved_name.strip().lower()
    for feature in _load_basins_geojson():
        props = feature.get("properties") or {}
        if str(props.get("ba_name") or props.get("ba_code") or "").strip().lower() == target:
            matched = feature
            break
    if matched is None:
        return ()

    geometry = matched.get("geometry") or {}
    min_lon, min_lat, max_lon, max_lat = _geometry_bounds(geometry)
    latitudes = cube["latitudes"]
    longitudes = cube["longitudes"]

    try:
        from shapely.geometry import Point as _ShapelyPoint, shape as _shapely_shape
        from shapely.prepared import prep as _shapely_prep

        prepared_geom = _shapely_prep(_shapely_shape(geometry))
        contains_fn = lambda lon_v, lat_v: prepared_geom.contains(_ShapelyPoint(lon_v, lat_v))
    except Exception:
        contains_fn = lambda lon_v, lat_v: _point_in_geometry(lon_v, lat_v, geometry)

    inside_coords: list[tuple[int, int]] = []
    for lat_i, lat_v in enumerate(latitudes):
        lat_f = float(lat_v)
        if not (min_lat <= lat_f <= max_lat):
            continue
        for lon_i, lon_v in enumerate(longitudes):
            lon_f = float(lon_v)
            if not (min_lon <= lon_f <= max_lon):
                continue
            if contains_fn(lon_f, lat_f):
                inside_coords.append((lat_i, lon_i))
    return tuple(inside_coords)


def get_basin_overview(
    basin_name: str,
    period: str = "monsoon_jjas",
    observation_date: date | None = None,
    year: int | None = None,
) -> dict | None:
    features = _load_basins_geojson()
    target = basin_name.strip().lower()
    matched = None
    for feature in features:
        props = feature.get("properties") or {}
        ba_name = str(props.get("ba_name") or "").strip().lower()
        ba_code = str(props.get("ba_code") or "").strip().lower()
        bacode = str(props.get("bacode") or "").strip().lower()
        if target in {ba_name, ba_code, bacode}:
            matched = feature
            break

    if matched is None:
        return None

    props = matched.get("properties") or {}
    geometry = matched.get("geometry") or {}
    resolved_name = props.get("ba_name") or props.get("ba_code") or basin_name
    min_lon, min_lat, max_lon, max_lat = _geometry_bounds(geometry)

    cwc_all = get_all_indian_stations()
    kwd_all = get_discharge_stations()

    matched_cwc = []
    for station in cwc_all:
        lat = float(station["latitude"])
        lon = float(station["longitude"])
        st_basin = str(station.get("basin") or "").strip().lower()
        if st_basin == str(resolved_name).strip().lower() or (
            min_lon <= lon <= max_lon
            and min_lat <= lat <= max_lat
            and _point_in_geometry(lon, lat, geometry)
        ):
            matched_cwc.append(station)

    latest_by_id = get_latest_observations_by_station_ids(
        [s["station_id"] for s in matched_cwc]
    )

    cwc_stations = []
    cwc_readings = []
    cwc_discharge_readings = []
    cwc_review_count = 0
    state_partner_count = 0
    cwc_wl_count = 0
    cwc_q_count = 0
    for station in matched_cwc:
        lat = float(station["latitude"])
        lon = float(station["longitude"])
        latest = latest_by_id.get(station["station_id"])
        status = get_historical_data_status(
            latest["timestamp"] if latest else None
        )
        num_val = latest.get("numeric_reading") if latest else None
        mtype = str(station.get("measurement_type") or "WATER_LEVEL").strip().upper()
        stype = str(station.get("source_type") or "CWC").strip().upper()
        unit = station.get("unit") or ("m3/sec" if mtype == "DISCHARGE" else "m")
        if stype == "STATE_PARTNER":
            state_partner_count += 1
        if mtype == "DISCHARGE":
            cwc_q_count += 1
            if isinstance(num_val, (int, float)):
                cwc_discharge_readings.append(float(num_val))
        else:
            cwc_wl_count += 1
            if isinstance(num_val, (int, float)):
                cwc_readings.append(float(num_val))
        q_flag = str(latest.get("quality_flag") or "") if latest else ""
        if "REVIEW" in q_flag:
            cwc_review_count += 1
        cwc_stations.append({
            "station_id": f"CWC:{station['station_id']}",
            "original_station_id": station["station_id"],
            "name": station.get("station") or station["station_id"],
            "agency": station.get("agency") or "CWC",
            "source_type": stype,
            "measurement_type": mtype,
            "unit": unit,
            "river": station.get("river"),
            "state": station.get("state"),
            "latitude": lat,
            "longitude": lon,
            "latest_reading": num_val,
            "latest_timestamp": latest.get("timestamp") if latest else None,
            "quality_flag": latest.get("quality_flag") if latest else None,
            "freshness": status["freshness"],
            "measurement_convention_status": "unverified",
        })

    kwd_stations = []
    for station in kwd_all:
        lat = float(station["latitude"])
        lon = float(station["longitude"])
        st_basin = str(station.get("basin") or "").strip().lower()
        if st_basin == str(resolved_name).strip().lower() or (
            min_lon <= lon <= max_lon
            and min_lat <= lat <= max_lat
            and _point_in_geometry(lon, lat, geometry)
        ):
            st_status = get_discharge_station_status(station["station_id"])
            kwd_stations.append({
                "station_id": f"KWD:{station['station_id']}",
                "original_station_id": station["station_id"],
                "name": station["station_id"],
                "river": station.get("river"),
                "state": station.get("state"),
                "latitude": lat,
                "longitude": lon,
                "latest_reading": st_status.get("latest_value"),
                "unit": st_status.get("unit"),
                "observation_availability": st_status["observation_availability"],
                "freshness": st_status["freshness"],
                "latest_timestamp": st_status["latest_observation"],
            })

    # Compute single-year IMD gridded rainfall summary + monsoon vs non-monsoon pattern within this basin
    target_year = (
        observation_date.year
        if period == "daily" and observation_date is not None
        else (int(year) if year is not None else 2024)
    )
    cube = _load_imd_year_cube(target_year)
    ref_cube = cube if cube is not None else _load_imd_year_cube(2024)
    rainfall_summary = {
        "status": "unavailable",
        "data_origin": "real",
        "classification": "Unavailable",
        "spatial_resolution": "0.25 degrees",
        "year": target_year,
        "period": period,
        "cell_count": 0,
        "mean_rainfall_mm": None,
        "max_rainfall_mm": None,
        "jjas_mean_mm": None,
        "non_monsoon_mean_mm": None,
        "monsoon_share_pct": None,
    }
    if ref_cube is not None:
        dates = ref_cube["dates"]
        if period == "daily":
            target_date = observation_date or date(target_year, 7, 15)
            indices = [i for i, d in enumerate(dates) if d == target_date] if cube is not None else []
            period_label = target_date.isoformat()
        elif period == "annual":
            indices = [i for i, d in enumerate(dates) if d.year == target_year] if cube is not None else []
            period_label = f"{target_year} Full Year"
        else:
            indices = (
                [i for i, d in enumerate(dates) if d.year == target_year and d.month in (6, 7, 8, 9)]
                if cube is not None
                else []
            )
            period_label = f"{target_year} Monsoon (Jun–Sep)"

        season_year = target_year if cube is not None else 2024
        jjas_indices = [i for i, d in enumerate(dates) if d.year == season_year and d.month in (6, 7, 8, 9)]
        non_jjas_indices = [i for i, d in enumerate(dates) if d.year == season_year and d.month not in (6, 7, 8, 9)]

        inside_coords = _basin_imd_cell_indices(str(resolved_name))
        missing_markers = ref_cube.get("missing_markers")

        def _basin_slice_stats(idx_list: list[int]) -> list[float]:
            if not idx_list or not inside_coords:
                return []
            slice_3d = ref_cube["rainfall"][idx_list, :, :]
            vals = []
            for lat_i, lon_i in inside_coords:
                col = slice_3d[:, lat_i, lon_i]
                valid = col[_valid_rainfall_mask(col, missing_markers)]
                if valid.size > 0:
                    vals.append(float(valid.sum()))
            return vals

        jjas_vals = _basin_slice_stats(jjas_indices)
        non_jjas_vals = _basin_slice_stats(non_jjas_indices)
        jjas_mean = round(sum(jjas_vals) / len(jjas_vals), 2) if jjas_vals else None
        non_jjas_mean = (
            round(sum(non_jjas_vals) / len(non_jjas_vals), 2)
            if non_jjas_vals
            else None
        )
        monsoon_share = (
            round((jjas_mean / (jjas_mean + non_jjas_mean)) * 100.0, 1)
            if jjas_mean is not None and non_jjas_mean is not None and (jjas_mean + non_jjas_mean) > 0
            else None
        )

        if indices:
            cell_vals = _basin_slice_stats(indices)
            if cell_vals:
                rainfall_summary = {
                    "status": "available",
                    "data_origin": "real",
                    "classification": "Observed",
                    "source": "India Meteorological Department (0.25° gridded)",
                    "spatial_resolution": "0.25 degrees",
                    "period": period,
                    "period_label": period_label,
                    "units": "mm",
                    "cell_count": len(cell_vals),
                    "mean_rainfall_mm": round(sum(cell_vals) / len(cell_vals), 2),
                    "max_rainfall_mm": round(max(cell_vals), 2),
                    "jjas_mean_mm": jjas_mean,
                    "non_monsoon_mean_mm": non_jjas_mean,
                    "monsoon_share_pct": monsoon_share,
                }
        elif jjas_mean is not None:
            # Temporal fallback estimate for non-2024 daily selection at basin scale
            rainfall_summary = {
                "status": "estimated",
                "data_origin": "modelled",
                "classification": "Estimated",
                "source": "IMD 2024 seasonal reference (Estimated)",
                "spatial_resolution": "0.25 degrees",
                "period": period,
                "period_label": f"{observation_date.isoformat() if observation_date else period} (Estimated)",
                "units": "mm",
                "cell_count": len(jjas_vals),
                "mean_rainfall_mm": round(jjas_mean / 122.0, 2),
                "max_rainfall_mm": None,
                "jjas_mean_mm": jjas_mean,
                "non_monsoon_mean_mm": non_jjas_mean,
                "monsoon_share_pct": monsoon_share,
            }

    # Basin-level runoff-based estimated discharge when no KWD discharge stations exist in basin
    area_sqkm = float(props.get("area_sqkm") or 0.0)
    annual_runoff_bcm = float(props.get("ba_a_ro") or 0.0)
    estimated_mean_discharge_m3s = (
        round((annual_runoff_bcm * 1e9) / (365.0 * 86400.0), 1)
        if annual_runoff_bcm > 0
        else (round(area_sqkm * 0.0085, 1) if area_sqkm > 0 else None)
    )

    is_godavari = str(resolved_name).strip().lower() == "godavari"
    experimental_research = (
        {
            "supported": True,
            "station": "Pachegaon",
            "station_id": "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
            "summary": (
                "Includes Pachegaon time-series persistence baselines, experimental forecast "
                "endpoint, operational readiness safeguards (non-operational for flood warnings), "
                "and IMD 0.25° nearest-grid 2024 daily rainfall alignment."
            ),
        }
        if is_godavari
        else {
            "supported": False,
            "station": None,
            "station_id": None,
            "summary": (
                "No basin-specific forecast model has been trained for this basin. "
                "Use the Flood Prediction scenario simulator for illustrative what-if runs."
            ),
        }
    )

    hydrological_patterns = {
        "cwc_latest_median_level": (
            round(float(np.median(cwc_readings)), 3) if cwc_readings else None
        ),
        "cwc_latest_min_level": round(min(cwc_readings), 3) if cwc_readings else None,
        "cwc_latest_max_level": round(max(cwc_readings), 3) if cwc_readings else None,
        "cwc_latest_median_discharge_m3s": (
            round(float(np.median(cwc_discharge_readings)), 3)
            if cwc_discharge_readings
            else None
        ),
        "estimated_long_term_mean_discharge_m3s": estimated_mean_discharge_m3s,
        "estimated_discharge_method": (
            "Derived from CWC basin average annual runoff (BCM/yr)"
            if annual_runoff_bcm > 0
            else "Area-scaled regional runoff coefficient fallback"
        ),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    flood_indicators = {
        "monsoon_rainfall_concentration_pct": rainfall_summary.get("monsoon_share_pct"),
        "observed_station_coverage_total": len(cwc_stations) + len(kwd_stations),
        "cwc_stations_requiring_review": cwc_review_count,
        "cwc_convention_status": "unverified",
        "operational_warning_status": "gated_http_503",
    }

    return {
        "basin": {
            "name": resolved_name,
            "code": props.get("bacode"),
            "state": props.get("state"),
            "area_sqkm": props.get("area_sqkm"),
            "source_agency": props.get("src_agency") or "CWC",
            "hydrological_observation_sites": props.get("ba_hos"),
            "utilizable_surface_water_bcm": props.get("ba_u_swr"),
            "average_annual_runoff_bcm": props.get("ba_a_ro"),
            "centroid": {
                "latitude": round((min_lat + max_lat) / 2.0, 4),
                "longitude": round((min_lon + max_lon) / 2.0, 4),
            },
            "bounds": {
                "min_lon": round(min_lon, 4),
                "min_lat": round(min_lat, 4),
                "max_lon": round(max_lon, 4),
                "max_lat": round(max_lat, 4),
            },
        },
        "stations": {
            "total": len(cwc_stations) + len(kwd_stations),
            "cwc_count": len(cwc_stations) - state_partner_count,
            "state_partner_count": state_partner_count,
            "cwc_water_level_count": cwc_wl_count,
            "cwc_discharge_count": cwc_q_count,
            "kwd_count": len(kwd_stations),
            "cwc": cwc_stations,
            "kwd": kwd_stations,
        },
        "historical_availability": {
            "cwc_water_level_stations": len(cwc_stations),
            "kwd_discharge_stations": len(kwd_stations),
            "kwd_with_observations": sum(
                1 for s in kwd_stations if s["observation_availability"] == "available"
            ),
            "cwc_convention_status": "unverified",
            "live_telemetry": False,
        },
        "imd_rainfall_2024": rainfall_summary,
        "hydrological_patterns": hydrological_patterns,
        "flood_indicators": flood_indicators,
        "experimental_research": experimental_research,
        "operational_risk_classification": "gated",
        "limitations": [
            "Historical monitoring data and basin-level estimates only; no operational flood warning is issued.",
            "CWC water-level measurement conventions remain unverified.",
        ],
    }
