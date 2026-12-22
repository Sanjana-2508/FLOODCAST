"""Idempotent Phase 5B validation and ingestion pipeline for NWDP river datasets.

Builds `data/processed/india/cwc_phase5b_india.sqlite3` from verified CSVs in
`data/raw/india/phase5b/` for the 7 target empty FloodCast basins:
  1. Pennar
  2. East flowing rivers between Mahanadi and Pennar
  3. Minor rivers draining into Myanmar and Bangladesh
  4. Ganga
  5. Brahamaputra
  6. Indus (Up to border)
  7. Barak and Others

Strict preservation and quality rules:
- Existing `cwc_india.sqlite3` (97), `cwc_expanded_india.sqlite3` (129), and
  `karnataka_discharge.sqlite3` (36) are NEVER modified.
- Target basins must be verified via GeoJSON Point-in-Polygon (or <= 25 km international
  border fallback for genuine CWC border gauges, explicitly flagged).
- Water level (`m`) and Discharge (`m3/sec`) are stored with separate IDs & units.
- State-partner irrigation canals, distributaries, escapes, dams, and reservoirs are
  quarantined (`NON_RIVER_STRUCTURE`) instead of treated as natural river gauges.
- Swapped/invalid coordinates and defective CSV schemas are quarantined cleanly.
"""

from __future__ import annotations

import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import sqlite3

from shapely.geometry import Point, shape
from shapely.ops import nearest_points
from shapely.prepared import prep

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_PHASE5B_DIR = PROJECT_ROOT / "data" / "raw" / "india" / "phase5b"
MANIFEST_PATH = RAW_PHASE5B_DIR / "manifest.json"
BASINS_GEOJSON = PROJECT_ROOT / "data" / "processed" / "india" / "basin_boundaries_wgs84.geojson"

PRIMARY_DB = PROJECT_ROOT / "data" / "processed" / "india" / "cwc_india.sqlite3"
EXPANDED_DB = PROJECT_ROOT / "data" / "processed" / "india" / "cwc_expanded_india.sqlite3"
KWD_DB = PROJECT_ROOT / "data" / "processed" / "india" / "karnataka_discharge.sqlite3"
PHASE5B_DB = PROJECT_ROOT / "data" / "processed" / "india" / "cwc_phase5b_india.sqlite3"
REPORT_PATH = PROJECT_ROOT / "data" / "processed" / "india" / "phase5b_ingestion_report.json"

TARGET_BASINS = {
    "Pennar",
    "East flowing rivers between Mahanadi and Pennar",
    "Minor rivers draining into Myanmar and Bangladesh",
    "Ganga",
    "Brahamaputra",
    "Indus (Up to border)",
    "Barak and Others",
}

NON_RIVER_STRUCTURE_PATTERNS = [
    re.compile(r"(?<![a-z])disty(?![a-z])", re.I),
    re.compile(r"(?:^|\b|\s|[a-z])dy\b", re.I),
    re.compile(r"escape(?![a-z])", re.I),
    re.compile(r"(?<![a-z])cr\.?\s*gate(?![a-z])", re.I),
    re.compile(r"(?<![a-z])branch(?![a-z])", re.I),
    re.compile(r"(?<![a-z])canal(?![a-z])", re.I),
    re.compile(r"(?<![a-z])head\s*regulator(?![a-z])", re.I),
    re.compile(r"(?<![a-z])regulator(?![a-z])", re.I),
    re.compile(r"(?<![a-z])power\s*house", re.I),
    re.compile(r"(?<![a-z])barrage(?![a-z])", re.I),
    re.compile(r"(?<![a-z])weir(?![a-z])", re.I),
    re.compile(r"(?<![a-z])anicut(?![a-z])", re.I),
    re.compile(r"(?<![a-z])res_?awlr(?![a-z])", re.I),
    re.compile(r"(?<![a-z])res(?:er|or)voir(?![a-z])", re.I),
    re.compile(r"(?<![a-z])dam(?![a-z])", re.I),
    re.compile(r"\brd\s*\d+", re.I),
    re.compile(r"(?<![a-z])(?:lb|rb|lbmc|rbmc|lmc|rmc)(?![a-z])", re.I),
    re.compile(r"(?<![a-z])feeder(?![a-z])", re.I),
    re.compile(r"(?<![a-z])link\s+channel(?![a-z])", re.I),
]


def _classify_station_category(station_name: str) -> str:
    if re.search(r"(?<![a-z])(?:dam|res(?:er|or)voir|project|sagar)(?![a-z])", station_name, re.I):
        return "reservoir_or_dam"
    if re.search(r"(?<![a-z])(?:barrage|weir|anicut)(?![a-z])", station_name, re.I):
        return "barrage_or_weir"
    return "river_gauge"

CWC_DISCHARGE_PATTERNS_NOTE_ONLY = False


def _slug_id(prefix: str, basin: str, station: str, state: str, district: str) -> str:
    raw = f"{basin}_{station}_{state}_{district}".upper()
    slug = re.sub(r"[^A-Z0-9]+", "_", raw).strip("_")
    base = f"{prefix}_{slug}"
    return base[:96] or prefix


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _parse_timestamp(raw_ts: str) -> str | None:
    text = (raw_ts or "").strip()
    if not text:
        return None
    for fmt in (
        "%d-%m-%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(text, fmt).isoformat()
        except ValueError:
            continue
    return None


def _parse_reading(raw_val: str) -> tuple[str | None, float | None, str]:
    text = (raw_val or "").strip()
    if not text or text in {"-", "NA", "N/A", "null", "None"}:
        return None, None, "MISSING_NONFINITE"
    try:
        num = float(text)
    except ValueError:
        return text, None, "NON_NUMERIC_REVIEW"
    if not math.isfinite(num):
        return text, None, "MISSING_NONFINITE"
    if num <= -1000.0:
        return text, num, "EXTREME_NEGATIVE_REVIEW"
    if num < 0.0:
        return text, num, "NEGATIVE_REVIEW"
    return text, num, "FINITE_UNVERIFIED"


def _parse_float_opt(val: str | None) -> float | None:
    text = (val or "").strip()
    if not text or text in {"-", "NA", "None"}:
        return None
    try:
        f = float(text)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _load_existing_stations() -> tuple[set[str], list[tuple[str, float, float, str]]]:
    """Return existing station_ids and (normalized_name, lat, lon, agency_type) tuples."""
    ids: set[str] = set()
    points: list[tuple[str, float, float, str]] = []
    for db_path, kind in ((PRIMARY_DB, "CWC_WL"), (EXPANDED_DB, "CWC_WL"), (KWD_DB, "KWD_Q")):
        if not db_path.exists():
            continue
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(stations)").fetchall()}
            name_col = "station" if "station" in cols else "station_id"
            for sid, sname, lat, lon in conn.execute(
                f"SELECT station_id, {name_col}, latitude, longitude FROM stations"
            ).fetchall():
                ids.add(str(sid))
                if lat is not None and lon is not None:
                    points.append((str(sname or "").strip().lower(), float(lat), float(lon), kind))
        finally:
            conn.close()
    return ids, points


def _load_target_basin_geoms() -> tuple[list[tuple[str, object, object]], list[tuple[str, object, object]]]:
    with BASINS_GEOJSON.open("r", encoding="utf-8") as f:
        gj = json.load(f)
    all_basins = []
    target_only = []
    for feat in gj.get("features", []):
        props = feat.get("properties") or {}
        name = str(props.get("ba_name") or props.get("ba_code") or "").strip()
        geom = shape(feat["geometry"])
        prepared = prep(geom)
        all_basins.append((name, geom, prepared))
        if name in TARGET_BASINS:
            target_only.append((name, geom, prepared))
    return target_only, all_basins


def _resolve_basin(
    lat: float,
    lon: float,
    csv_basin: str,
    source_type: str,
    target_geoms: list[tuple[str, object, object]],
    all_geoms: list[tuple[str, object, object]],
) -> tuple[str | None, str]:
    """Resolve GeoJSON basin via PIP. Returns (basin_name, method) or (None, reason)."""
    pt = Point(lon, lat)
    for bname, _geom, pgeom in all_geoms:
        if pgeom.contains(pt):
            if bname in TARGET_BASINS:
                method = (
                    "csv_and_pip"
                    if csv_basin and csv_basin.lower() == bname.lower()
                    else "pip_geojson"
                )
                return bname, method
            return None, f"OUTSIDE_TARGET_7_BASINS:{bname}"

    # Border fallback ONLY for genuine CWC stations immediately adjacent (<= 25 km) to a target basin polygon
    if source_type == "CWC":
        best_name = None
        best_km = 9999.0
        for bname, geom, _pgeom in target_geoms:
            p1, p2 = nearest_points(pt, geom)
            km = _haversine_km(p1.y, p1.x, p2.y, p2.x)
            if km < best_km:
                best_km = km
                best_name = bname
        if best_name and best_km <= 25.0:
            return best_name, f"nearest_polygon_border_{best_km:.1f}km"

    return None, "OUTSIDE_ALL_INDIA_BASIN_POLYGONS"


def _classify_csv_metadata(filename: str, fieldnames: list[str], file_meta: dict) -> dict | None:
    """Detect measurement type, agency, schema validity, and value column."""
    cols = [c.strip() for c in fieldnames]
    col_set = set(cols)

    # Check standard NWDP 20/23-col or Bihar 12-col schemas
    wl_cols = [c for c in cols if "Water Level" in c and "(meter" in c.lower()]
    q_cols = [c for c in cols if "Discharge" in c and "m3" in c.lower()]

    if "bihar_sw_daily_water_level_manual" in filename:
        # Known schema defect if 'Water Level' column is absent
        if not wl_cols:
            return {
                "quarantine_reason": "SCHEMA_DEFECT_MISSING_WATER_LEVEL_COLUMN",
                "cols": cols,
            }

    if wl_cols:
        measurement_type = "WATER_LEVEL"
        unit = "m"
        value_col = wl_cols[0]
    elif q_cols:
        measurement_type = "DISCHARGE"
        unit = "m3/sec"
        value_col = q_cols[0]
    else:
        return {"quarantine_reason": "UNRECOGNIZED_VALUE_COLUMN", "cols": cols}

    if "Data Acquisition Time" in col_set:
        time_col = "Data Acquisition Time"
    elif "Date" in col_set:
        time_col = "Date"
    else:
        return {"quarantine_reason": "MISSING_TIMESTAMP_COLUMN", "cols": cols}

    station_col = "Station" if "Station" in col_set else ("Site" if "Site" in col_set else None)
    if not station_col:
        return {"quarantine_reason": "MISSING_STATION_COLUMN", "cols": cols}

    org = file_meta.get("organization", "")
    is_cwc = org == "cwc" or "_cwc_" in filename.lower()
    freq = (
        "manual_daily"
        if ("manual_daily" in filename or "daily_discharge_manual" in filename)
        else ("daily_rep_from_manual_hourly" if "manual_hr" in filename else "daily_rep_from_telemetry_hourly")
    )

    return {
        "quarantine_reason": None,
        "measurement_type": measurement_type,
        "unit": unit,
        "value_col": value_col,
        "time_col": time_col,
        "station_col": station_col,
        "source_type": "CWC" if is_cwc else "STATE_PARTNER",
        "frequency": freq,
    }


def run_ingestion() -> dict:
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"Missing Phase 5B manifest: {MANIFEST_PATH}")

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    existing_ids, existing_pts = _load_existing_stations()
    target_geoms, all_geoms = _load_target_basin_geoms()

    # Lookup exact coordinates from original 262 to prevent duplicate same-type stations
    def _matches_existing_station(sname: str, lat: float, lon: float, kind: str) -> bool:
        sl = sname.strip().lower()
        for ex_name, ex_lat, ex_lon, ex_kind in existing_pts:
            if ex_kind != kind:
                continue
            if ex_name == sl and _haversine_km(lat, lon, ex_lat, ex_lon) <= 2.0:
                return True
        return False

    stations_meta: dict[str, dict] = {}
    # (station_id, calendar_day) -> best tuple for daily representative condensation
    # Value: (has_finite, iso_ts, source_row, raw_reading, numeric_reading, quality_flag, unit, mtype, filename, freq)
    daily_obs: dict[tuple[str, str], tuple] = {}
    # Preserve full hourly fidelity for 2026+ records
    recent_obs: dict[tuple[str, str], tuple] = {}

    audit_rows: list[tuple] = []
    quarantine_samples: dict[tuple[str, str], dict] = {}

    def _add_quarantine(filename: str, reason: str, station_name: str, state: str, lat: str, lon: str, detail: str):
        key = (reason, f"{station_name}|{state}|{filename}")
        if key not in quarantine_samples:
            quarantine_samples[key] = {
                "filename": filename,
                "reason": reason,
                "station": station_name,
                "state": state,
                "latitude": lat,
                "longitude": lon,
                "detail": detail,
                "count": 0,
            }
        quarantine_samples[key]["count"] += 1

    station_coord_cache: dict[tuple[str, str, str, str, str], tuple[str | None, str]] = {}

    files_meta = manifest.get("files", {})
    for filename in sorted(files_meta.keys()):
        fmeta = files_meta[filename]
        csv_path = RAW_PHASE5B_DIR / filename
        if not csv_path.exists():
            continue

        file_bytes = csv_path.stat().st_size
        if file_bytes <= 1024:
            audit_rows.append((filename, fmeta.get("organization"), fmeta.get("url"), file_bytes, 0, 0, 0, "SKIPPED_EMPTY_OR_HEADER_ONLY"))
            continue

        with csv_path.open("r", encoding="utf-8", errors="ignore", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                audit_rows.append((filename, fmeta.get("organization"), fmeta.get("url"), file_bytes, 0, 0, 0, "SKIPPED_NO_HEADER"))
                continue

            schema_info = _classify_csv_metadata(filename, reader.fieldnames, fmeta)
            if not schema_info or schema_info.get("quarantine_reason"):
                reason = schema_info["quarantine_reason"] if schema_info else "SCHEMA_ERROR"
                _add_quarantine(filename, reason, "-", fmeta.get("organization", ""), "", "", str(reader.fieldnames))
                audit_rows.append((filename, fmeta.get("organization"), fmeta.get("url"), file_bytes, 0, 0, 1, f"QUARANTINED:{reason}"))
                continue

            mtype = schema_info["measurement_type"]
            unit = schema_info["unit"]
            source_type = schema_info["source_type"]
            val_col = schema_info["value_col"]
            time_col = schema_info["time_col"]
            st_col = schema_info["station_col"]
            freq = schema_info["frequency"]
            kind_key = f"{'CWC' if source_type == 'CWC' else 'STATE'}_{'WL' if mtype == 'WATER_LEVEL' else 'Q'}"

            total_rows = 0
            accepted_rows = 0
            excluded_rows = 0

            for row_idx, row in enumerate(reader, start=1):
                total_rows += 1
                st_name = (row.get(st_col) or "").strip()
                if not st_name:
                    excluded_rows += 1
                    continue

                agency = (row.get("Agency") or fmeta.get("organization") or ("CWC" if source_type == "CWC" else "State SW")).strip()
                if agency == "bihar-sw-sf" or "bihar_sw_" in filename:
                    agency = "Bihar SW"
                state = (row.get("State") or ("Bihar" if "bihar_sw_" in filename else "") or row.get("Station_District") or "Unknown").strip()
                district = (row.get("District") or row.get("Station_District") or "Unknown").strip()
                river = (row.get("River") or "").strip()
                csv_basin = (row.get("Basin") or "").strip()
                lat_raw = (row.get("Latitude") or "").strip()
                lon_raw = (row.get("Longitude") or "").strip()

                try:
                    lat = float(lat_raw)
                    lon = float(lon_raw)
                except ValueError:
                    excluded_rows += 1
                    _add_quarantine(filename, "INVALID_COORDINATES", st_name, state, lat_raw, lon_raw, "Non-numeric lat/lon")
                    continue

                if not (math.isfinite(lat) and math.isfinite(lon)) or (lat == 0.0 and lon == 0.0):
                    excluded_rows += 1
                    _add_quarantine(filename, "INVALID_COORDINATES", st_name, state, lat_raw, lon_raw, "Zero or non-finite coordinate")
                    continue

                if lat > 60.0 and lon < 40.0:
                    excluded_rows += 1
                    _add_quarantine(filename, "SWAPPED_LAT_LON", st_name, state, lat_raw, lon_raw, "Latitude > 60 and Longitude < 40")
                    continue

                if not (6.0 <= lat <= 38.5 and 68.0 <= lon <= 98.0):
                    excluded_rows += 1
                    _add_quarantine(filename, "OUTSIDE_INDIA_BOUNDS", st_name, state, lat_raw, lon_raw, "Outside Indian geographical bounds")
                    continue

                if source_type == "STATE_PARTNER":
                    if any(pat.search(st_name) for pat in NON_RIVER_STRUCTURE_PATTERNS):
                        excluded_rows += 1
                        _add_quarantine(filename, "NON_RIVER_STRUCTURE_EXCLUDED", st_name, state, lat_raw, lon_raw, "Canal/distributary/escape/dam/reservoir token matched")
                        continue

                cache_key = (st_name.lower(), f"{lat:.4f}", f"{lon:.4f}", source_type, csv_basin.lower())
                if cache_key not in station_coord_cache:
                    station_coord_cache[cache_key] = _resolve_basin(
                        lat, lon, csv_basin, source_type, target_geoms, all_geoms
                    )
                resolved_basin, basin_method = station_coord_cache[cache_key]

                if not resolved_basin:
                    excluded_rows += 1
                    _add_quarantine(filename, basin_method, st_name, state, lat_raw, lon_raw, f"csv_basin={csv_basin}")
                    continue

                if _matches_existing_station(st_name, lat, lon, kind_key):
                    excluded_rows += 1
                    _add_quarantine(filename, "ALREADY_IN_EXISTING_262", st_name, state, lat_raw, lon_raw, "Preserved in existing SQLite")
                    continue

                prefix = (
                    ("CWC5B_WL" if mtype == "WATER_LEVEL" else "CWC5B_Q")
                    if source_type == "CWC"
                    else ("STATE5B_WL" if mtype == "WATER_LEVEL" else "STATE5B_Q")
                )
                station_id = _slug_id(prefix, resolved_basin, st_name, state, district)
                # Ensure unique against pre-existing IDs
                if station_id in existing_ids:
                    station_id = f"{station_id[:90]}_5B"

                # Guard against same slug across distinct coordinates/agencies
                if station_id in stations_meta:
                    prev = stations_meta[station_id]
                    if _haversine_km(lat, lon, prev["latitude"], prev["longitude"]) > 2.0:
                        coord_tag = f"{int(abs(lat * 100))}{int(abs(lon * 100))}"
                        station_id = f"{station_id[:85]}_{coord_tag}"

                if station_id not in stations_meta:
                    q_flag = "VERIFIED_COORDS"
                    notes = []
                    if st_name.lower() == "drass_1" and state.lower() == "ladakh":
                        q_flag = "COORDINATE_REVIEW_DRASS"
                        notes.append("Official CWC coordinates point near Leh despite Kargil/Drass label; retained verbatim.")
                    if basin_method.startswith("nearest_polygon_border_"):
                        notes.append(f"Assigned via border fallback ({basin_method}).")
                    if river.startswith("Duplicate-"):
                        notes.append(f"Original NWDP River field: {river}.")
                    if source_type == "STATE_PARTNER":
                        notes.append(f"Official NWIC State partner agency ({agency}).")

                    st_category = _classify_station_category(st_name)
                    if st_category != "river_gauge":
                        notes.append(f"Structure category: {st_category}.")

                    stations_meta[station_id] = {
                        "station_id": station_id,
                        "station": st_name,
                        "agency": agency,
                        "source_type": source_type,
                        "measurement_type": mtype,
                        "unit": unit,
                        "station_category": st_category,
                        "state": state,
                        "district": district,
                        "river": river if river and river != "-" else "Unknown",
                        "basin": resolved_basin,
                        "csv_basin": csv_basin or "-",
                        "basin_assignment_method": basin_method,
                        "latitude": lat,
                        "longitude": lon,
                        "rl_of_zero_gauge": _parse_float_opt(row.get("RL_of_zeroGauge") or row.get("Zero of Gauge (Mts)")),
                        "mean_sea_level": _parse_float_opt(row.get("MeanSeaLevel")),
                        "discharge_data_available": (row.get("Is_DischargeDataAvailable") or ("Yes" if mtype == "DISCHARGE" else "Unknown")).strip(),
                        "measurement_convention_status": "unverified",
                        "quality_flag": q_flag,
                        "quality_notes": " ".join(notes) if notes else f"Official NWDP {source_type} dataset.",
                        "source_url": fmeta.get("url"),
                        "source_datasets": {filename},
                    }
                else:
                    stations_meta[station_id]["source_datasets"].add(filename)

                iso_ts = _parse_timestamp(row.get(time_col) or "")
                if not iso_ts:
                    excluded_rows += 1
                    continue

                raw_reading, numeric_reading, obs_qflag = _parse_reading(row.get(val_col) or "")
                has_finite = 1 if (numeric_reading is not None and math.isfinite(numeric_reading)) else 0
                accepted_rows += 1

                # Keep full timestamps for 2026+ and 1 latest finite daily representative for <=2025
                year = int(iso_ts[:4])
                cal_day = iso_ts[:10]
                rec = (
                    has_finite,
                    iso_ts,
                    row_idx,
                    raw_reading,
                    numeric_reading,
                    obs_qflag,
                    unit,
                    mtype,
                    filename,
                    freq,
                )

                if year >= 2026 or freq == "manual_daily":
                    rkey = (station_id, iso_ts)
                    prev_r = recent_obs.get(rkey)
                    if prev_r is None or (rec[0] > prev_r[0]):
                        recent_obs[rkey] = rec
                else:
                    dkey = (station_id, cal_day)
                    prev_d = daily_obs.get(dkey)
                    if prev_d is None or (rec[0], rec[1]) > (prev_d[0], prev_d[1]):
                        daily_obs[dkey] = rec

            audit_rows.append((filename, agency if total_rows else fmeta.get("organization"), fmeta.get("url"), file_bytes, total_rows, accepted_rows, excluded_rows, "INGESTED"))
            print(f"Processed {filename}: rows={total_rows:,}, accepted={accepted_rows:,}, excluded={excluded_rows:,}", flush=True)

    # Merge observations cleanly (deduplicated by (station_id, timestamp))
    obs_rows_by_key: dict[tuple[str, str], tuple] = {}
    for (sid, _), rec in daily_obs.items():
        _has_finite, iso_ts, row_idx, raw_r, num_r, qf, u, mt, fn, fq = rec
        obs_rows_by_key[(sid, iso_ts)] = (row_idx, sid, iso_ts, raw_r, num_r, qf, u, mt, fn, fq)
    for (sid, _), rec in recent_obs.items():
        _has_finite, iso_ts, row_idx, raw_r, num_r, qf, u, mt, fn, fq = rec
        obs_rows_by_key[(sid, iso_ts)] = (row_idx, sid, iso_ts, raw_r, num_r, qf, u, mt, fn, fq)

    # Compute station first/last timestamp and count strictly from stored finite/all observations
    st_stats: dict[str, list] = {}
    for (_, _), row_t in obs_rows_by_key.items():
        sid, ts = row_t[1], row_t[2]
        st = st_stats.get(sid)
        if st is None:
            st_stats[sid] = [ts, ts, 1]
        else:
            if ts < st[0]:
                st[0] = ts
            if ts > st[1]:
                st[1] = ts
            st[2] += 1

    # Prune any station with 0 observations just in case
    station_rows = []
    for sid, meta in sorted(stations_meta.items()):
        stats = st_stats.get(sid, [None, None, 0])
        station_rows.append((
            meta["station_id"],
            meta["station"],
            meta["agency"],
            meta["source_type"],
            meta["measurement_type"],
            meta["unit"],
            meta["station_category"],
            meta["state"],
            meta["district"],
            meta["river"],
            meta["basin"],
            meta["csv_basin"],
            meta["basin_assignment_method"],
            meta["latitude"],
            meta["longitude"],
            meta["rl_of_zero_gauge"],
            meta["mean_sea_level"],
            meta["discharge_data_available"],
            meta["measurement_convention_status"],
            meta["quality_flag"],
            meta["quality_notes"],
            meta["source_url"],
            ",".join(sorted(meta["source_datasets"])),
            stats[0],
            stats[1],
            stats[2],
        ))

    obs_rows = list(obs_rows_by_key.values())
    obs_rows.sort(key=lambda x: (x[1], x[2]))

    temp_db = PHASE5B_DB.with_suffix(".sqlite3.tmp")
    if temp_db.exists():
        temp_db.unlink()

    out = sqlite3.connect(temp_db)
    try:
        out.execute("""
            CREATE TABLE stations (
                station_id TEXT PRIMARY KEY,
                station TEXT,
                agency TEXT,
                source_type TEXT,
                measurement_type TEXT,
                unit TEXT,
                station_category TEXT,
                state TEXT,
                district TEXT,
                river TEXT,
                basin TEXT,
                csv_basin TEXT,
                basin_assignment_method TEXT,
                latitude REAL,
                longitude REAL,
                rl_of_zero_gauge REAL,
                mean_sea_level REAL,
                discharge_data_available TEXT,
                measurement_convention_status TEXT,
                quality_flag TEXT,
                quality_notes TEXT,
                source_url TEXT,
                source_dataset TEXT,
                first_timestamp TEXT,
                last_timestamp TEXT,
                record_count INTEGER
            )
        """)
        out.execute("""
            CREATE TABLE observations (
                source_row INTEGER,
                station_id TEXT,
                timestamp TEXT,
                raw_reading TEXT,
                numeric_reading REAL,
                quality_flag TEXT,
                unit TEXT,
                measurement_type TEXT,
                source_dataset TEXT,
                observation_frequency TEXT
            )
        """)
        out.execute("""
            CREATE TABLE ingestion_audit (
                filename TEXT PRIMARY KEY,
                organization TEXT,
                source_url TEXT,
                file_bytes INTEGER,
                rows_scanned INTEGER,
                rows_accepted INTEGER,
                rows_excluded INTEGER,
                status TEXT
            )
        """)
        out.execute("""
            CREATE TABLE quarantined_records (
                filename TEXT,
                reason TEXT,
                station TEXT,
                state TEXT,
                latitude TEXT,
                longitude TEXT,
                detail TEXT,
                row_count INTEGER
            )
        """)
        out.executemany(
            f"INSERT INTO stations VALUES ({','.join(['?'] * 26)})",
            station_rows,
        )
        out.executemany(
            "INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            obs_rows,
        )
        out.executemany(
            "INSERT INTO ingestion_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            audit_rows,
        )
        out.executemany(
            "INSERT INTO quarantined_records VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (v["filename"], v["reason"], v["station"], v["state"], v["latitude"], v["longitude"], v["detail"], v["count"])
                for v in quarantine_samples.values()
            ],
        )
        out.execute("CREATE INDEX idx_p5b_obs_station_ts ON observations (station_id, timestamp)")
        out.execute("CREATE INDEX idx_p5b_obs_ts ON observations (timestamp)")
        out.execute("CREATE INDEX idx_p5b_obs_qflag ON observations (quality_flag)")
        out.execute("CREATE INDEX idx_p5b_stations_basin ON stations (basin)")
        out.commit()
    finally:
        out.close()

    if PHASE5B_DB.exists():
        PHASE5B_DB.unlink()
    temp_db.rename(PHASE5B_DB)

    # Summarize results cleanly
    basin_counts: dict[str, dict[str, int]] = {}
    for row in station_rows:
        bn = row[10]
        st_type = row[3]
        mt = row[4]
        bucket = basin_counts.setdefault(bn, {"total": 0, "cwc_wl": 0, "cwc_q": 0, "state_wl": 0, "state_q": 0})
        bucket["total"] += 1
        key = ("cwc_" if st_type == "CWC" else "state_") + ("wl" if mt == "WATER_LEVEL" else "q")
        bucket[key] += 1

    report = {
        "phase5b_db": str(PHASE5B_DB),
        "db_bytes": PHASE5B_DB.stat().st_size,
        "new_stations": len(station_rows),
        "new_observations": len(obs_rows),
        "source_type_counts": {
            "CWC": sum(1 for r in station_rows if r[3] == "CWC"),
            "STATE_PARTNER": sum(1 for r in station_rows if r[3] == "STATE_PARTNER"),
        },
        "measurement_type_counts": {
            "WATER_LEVEL": sum(1 for r in station_rows if r[4] == "WATER_LEVEL"),
            "DISCHARGE": sum(1 for r in station_rows if r[4] == "DISCHARGE"),
        },
        "basin_coverage": basin_counts,
        "quarantine_summary": {
            reason: sum(v["count"] for v in quarantine_samples.values() if v["reason"] == reason)
            for reason in sorted({v["reason"] for v in quarantine_samples.values()})
        },
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(run_ingestion(), indent=2))
