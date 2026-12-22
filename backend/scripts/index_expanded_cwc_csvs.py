"""Index verified multi-basin CWC telemetry CSVs into a companion read-only SQLite store.

Preserves `data/processed/india/cwc_india.sqlite3` and all original CSVs unmodified.
Only stations not already present in `cwc_india.sqlite3` are indexed into
`data/processed/india/cwc_expanded_india.sqlite3`.
"""

from __future__ import annotations

import csv
from datetime import datetime
import glob
import math
from pathlib import Path
import re
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_INDIA_DIR = PROJECT_ROOT / "data" / "raw" / "india"
PRIMARY_DB = PROJECT_ROOT / "data" / "processed" / "india" / "cwc_india.sqlite3"
EXPANDED_DB = PROJECT_ROOT / "data" / "processed" / "india" / "cwc_expanded_india.sqlite3"


def _slug_id(basin: str, station: str, state: str, district: str) -> str:
    raw = f"{basin}_{station}_{state}_{district}".upper()
    slug = re.sub(r"[^A-Z0-9]+", "_", raw).strip("_")
    return slug[:96] or "CWC_STATION"


def _parse_cwc_timestamp(raw_ts: str) -> str | None:
    text = (raw_ts or "").strip()
    if not text:
        return None
    for fmt in ("%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).isoformat()
        except ValueError:
            continue
    return None


def _parse_cwc_reading(raw_val: str) -> tuple[str | None, float | None, str]:
    text = (raw_val or "").strip()
    if not text:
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


def build_expanded_cwc_sqlite() -> dict:
    existing_keys: set[tuple[str, str]] = set()
    existing_ids: set[str] = set()
    if PRIMARY_DB.exists():
        conn = sqlite3.connect(PRIMARY_DB)
        try:
            for st_id, st_name, basin in conn.execute(
                "SELECT station_id, station, basin FROM stations"
            ).fetchall():
                existing_ids.add(str(st_id))
                existing_keys.add((str(st_name or "").strip().lower(), str(basin or "").strip().lower()))
        finally:
            conn.close()

    stations_meta: dict[str, dict] = {}
    observations_rows: list[tuple] = []
    seen_obs: set[tuple[str, str]] = set()

    for csv_path_str in sorted(glob.glob(str(RAW_INDIA_DIR / "cwc_*_2026_2030.csv"))):
        csv_path = Path(csv_path_str)
        if "cauvery_2021_2025" in csv_path.name:
            continue

        with csv_path.open("r", encoding="utf-8", errors="ignore", newline="") as handle:
            reader = csv.DictReader(handle)
            for row_idx, row in enumerate(reader, start=1):
                st_name = (row.get("Station") or "").strip()
                basin = (row.get("Basin") or "").strip()
                state = (row.get("State") or "").strip()
                district = (row.get("District") or "").strip()
                river = (row.get("River") or "").strip()

                if not st_name or not basin:
                    continue
                if (st_name.lower(), basin.lower()) in existing_keys:
                    continue

                try:
                    lat = float(row.get("Latitude") or "")
                    lon = float(row.get("Longitude") or "")
                except ValueError:
                    continue
                if not (math.isfinite(lat) and math.isfinite(lon)):
                    continue

                station_id = _slug_id(basin, st_name, state, district)
                if station_id in existing_ids:
                    station_id = f"{station_id}_2026"

                if station_id not in stations_meta:
                    stations_meta[station_id] = {
                        "station_id": station_id,
                        "station": st_name,
                        "state": state or "Unknown",
                        "district": district or "Unknown",
                        "river": river or "Unknown",
                        "basin": basin,
                        "latitude": lat,
                        "longitude": lon,
                    }

                iso_ts = _parse_cwc_timestamp(row.get("Data Acquisition Time") or "")
                if not iso_ts:
                    continue
                obs_key = (station_id, iso_ts)
                if obs_key in seen_obs:
                    continue
                seen_obs.add(obs_key)

                raw_reading, numeric_reading, quality_flag = _parse_cwc_reading(
                    row.get("River Water Level Telemetry Hourly (meter)") or ""
                )
                observations_rows.append(
                    (row_idx, station_id, iso_ts, raw_reading, numeric_reading, quality_flag)
                )

    temp_db = EXPANDED_DB.with_suffix(".sqlite3.tmp")
    if temp_db.exists():
        temp_db.unlink()

    out_conn = sqlite3.connect(temp_db)
    try:
        out_conn.execute(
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
        out_conn.execute(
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
        out_conn.executemany(
            """
            INSERT INTO stations (station_id, station, state, district, river, basin, latitude, longitude)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    s["station_id"],
                    s["station"],
                    s["state"],
                    s["district"],
                    s["river"],
                    s["basin"],
                    s["latitude"],
                    s["longitude"],
                )
                for s in stations_meta.values()
            ],
        )
        out_conn.executemany(
            """
            INSERT INTO observations (source_row, station_id, timestamp, raw_reading, numeric_reading, quality_flag)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            observations_rows,
        )
        out_conn.execute(
            "CREATE INDEX idx_exp_obs_station_ts ON observations (station_id, timestamp)"
        )
        out_conn.commit()
    finally:
        out_conn.close()

    if EXPANDED_DB.exists():
        EXPANDED_DB.unlink()
    temp_db.rename(EXPANDED_DB)

    return {
        "expanded_db": str(EXPANDED_DB),
        "new_stations": len(stations_meta),
        "new_observations": len(observations_rows),
        "basins": sorted({s["basin"] for s in stations_meta.values()}),
    }


if __name__ == "__main__":
    summary = build_expanded_cwc_sqlite()
    print(summary)
