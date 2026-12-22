"""Resumable downloader and strict validator for IMD 0.25-degree daily rainfall NetCDFs.

Targets official IMD Pune endpoints:
  https://www.imdpune.gov.in/cmpg/Griddata/RF25.php?RF25={year}

Preserves immutable yearly files (`ind{year}_rfp25.nc`), never overwrites existing
valid files (including 2024) unless `--force` is explicitly provided, uses atomic
`.part` transfers, validates full NetCDF schema/coordinates/dates/values before
accepting any year, and records provenance + SHA-256 in `manifest.json`.
"""

from __future__ import annotations

import argparse
import calendar
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import httpx
import numpy as np
from scipy.io import netcdf_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAINFALL_DIR = PROJECT_ROOT / "data" / "raw" / "india" / "imd_rainfall"
MANIFEST_PATH = RAINFALL_DIR / "manifest.json"
SOURCE_PAGE = "https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html"
DOWNLOAD_URL_TEMPLATE = "https://www.imdpune.gov.in/cmpg/Griddata/RF25.php?RF25={year}"
IMD_CITATION = (
    "Pai, D.S., Sridhar, L., Rajeevan, M., Sreejith, O.P., Satbhai, N.S., and "
    "Mukhopadhyay, B. (2014). Development of a new high spatial resolution "
    "(0.25° x 0.25°) long period (1901-2010) daily gridded rainfall data set over "
    "India and its comparison with existing data sets over the region. MAUSAM, 65(1), 1-18."
)
ACCUMULATION_NOTE = (
    "Daily rainfall values represent 24-hour accumulations ending at 08:30 IST "
    "(03:00 UTC) on the given calendar date. NetCDF date placeholders (00:00:00) "
    "are preserved verbatim and not shifted."
)
DEFAULT_TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024, 2025]
EXPECTED_LAT_COUNT = 129
EXPECTED_LON_COUNT = 135
EXPECTED_LAT_MIN = 6.5
EXPECTED_LAT_MAX = 38.5
EXPECTED_LON_MIN = 66.5
EXPECTED_LON_MAX = 100.0
EXPECTED_STEP = 0.25


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest().upper()


def _decode_attr(val: Any) -> Any:
    if isinstance(val, bytes):
        return val.decode("utf-8", errors="replace").strip()
    if isinstance(val, np.generic):
        return val.item()
    return val


def parse_netcdf_time_units(units_str: str) -> datetime:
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


def validate_imd_netcdf(path: Path, expected_year: int) -> dict[str, Any]:
    """Strictly validate an IMD 0.25° yearly NetCDF file without modifying it."""
    if not path.exists() or path.stat().st_size == 0:
        raise ValueError(f"NetCDF file missing or empty: {path}")

    try:
        nc = netcdf_file(str(path), "r", mmap=False)
    except Exception as exc:
        raise ValueError(f"Unreadable NetCDF payload for {expected_year}: {exc}") from exc

    try:
        required_vars = {"LATITUDE", "LONGITUDE", "TIME", "RAINFALL"}
        missing_vars = required_vars - set(nc.variables.keys())
        if missing_vars:
            raise ValueError(f"Missing NetCDF variables: {sorted(missing_vars)}")

        lat_var = nc.variables["LATITUDE"]
        lon_var = nc.variables["LONGITUDE"]
        time_var = nc.variables["TIME"]
        rain_var = nc.variables["RAINFALL"]

        lat = np.array(lat_var.data, dtype=float)
        lon = np.array(lon_var.data, dtype=float)
        time_raw = np.array(time_var.data, dtype=float)
        rain = np.array(rain_var.data, dtype=np.float32)

        if lat.shape != (EXPECTED_LAT_COUNT,):
            raise ValueError(f"Unexpected LATITUDE shape: {lat.shape} (expected ({EXPECTED_LAT_COUNT},))")
        if lon.shape != (EXPECTED_LON_COUNT,):
            raise ValueError(f"Unexpected LONGITUDE shape: {lon.shape} (expected ({EXPECTED_LON_COUNT},))")

        if len(np.unique(lat)) != EXPECTED_LAT_COUNT:
            raise ValueError("Duplicate LATITUDE coordinates detected")
        if len(np.unique(lon)) != EXPECTED_LON_COUNT:
            raise ValueError("Duplicate LONGITUDE coordinates detected")

        if not (
            np.isclose(lat[0], EXPECTED_LAT_MIN)
            and np.isclose(lat[-1], EXPECTED_LAT_MAX)
            and np.allclose(np.diff(lat), EXPECTED_STEP)
        ):
            raise ValueError(f"Unexpected LATITUDE bounds/spacing: {lat[0]}..{lat[-1]}")
        if not (
            np.isclose(lon[0], EXPECTED_LON_MIN)
            and np.isclose(lon[-1], EXPECTED_LON_MAX)
            and np.allclose(np.diff(lon), EXPECTED_STEP)
        ):
            raise ValueError(f"Unexpected LONGITUDE bounds/spacing: {lon[0]}..{lon[-1]}")

        expected_days = 366 if calendar.isleap(expected_year) else 365
        if rain.shape != (expected_days, EXPECTED_LAT_COUNT, EXPECTED_LON_COUNT):
            raise ValueError(
                f"Unexpected RAINFALL shape {rain.shape}; expected "
                f"({expected_days}, {EXPECTED_LAT_COUNT}, {EXPECTED_LON_COUNT})"
            )
        if time_raw.shape != (expected_days,):
            raise ValueError(f"Unexpected TIME shape {time_raw.shape}; expected ({expected_days},)")

        time_units = str(_decode_attr(time_var._attributes.get("units", "")))
        time_calendar = str(_decode_attr(time_var._attributes.get("calendar", "GREGORIAN")))
        origin = parse_netcdf_time_units(time_units)
        dates = [(origin + timedelta(days=int(round(float(off))))).date() for off in time_raw]

        if len(set(dates)) != expected_days:
            raise ValueError("Duplicate calendar dates detected in TIME axis")
        if dates[0].year != expected_year or dates[-1].year != expected_year:
            raise ValueError(
                f"Date range {dates[0].isoformat()}..{dates[-1].isoformat()} does not match year {expected_year}"
            )
        if dates[0].isoformat() != f"{expected_year}-01-01" or dates[-1].isoformat() != f"{expected_year}-12-31":
            raise ValueError(
                f"Incomplete year coverage: {dates[0].isoformat()}..{dates[-1].isoformat()}"
            )

        rain_units = str(_decode_attr(rain_var._attributes.get("units", "")))
        if rain_units.lower() not in {"mm", "millimeters", "millimetres"}:
            raise ValueError(f"Unexpected RAINFALL units: {rain_units!r}")

        missing_val = _decode_attr(rain_var._attributes.get("missing_value", -999.0))
        fill_val = _decode_attr(rain_var._attributes.get("_FillValue", -999.0))
        missing_markers = {-999.0}
        for mv in (missing_val, fill_val):
            try:
                fv = float(mv)
                if np.isfinite(fv):
                    missing_markers.add(fv)
            except (TypeError, ValueError):
                pass

        is_missing = np.zeros(rain.shape, dtype=bool)
        for marker in missing_markers:
            is_missing |= rain == np.float32(marker)

        non_missing = rain[~is_missing]
        if non_missing.size == 0:
            raise ValueError("RAINFALL array contains zero non-missing cells")
        non_finite_count = int(np.sum(~np.isfinite(non_missing)))
        if non_finite_count > 0:
            raise ValueError(f"RAINFALL contains {non_finite_count} non-finite non-missing cells")
        negative_count = int(np.sum(non_missing < 0.0))
        if negative_count > 0:
            raise ValueError(f"RAINFALL contains {negative_count} negative valid values")

        global_history = str(_decode_attr(nc._attributes.get("history", "")))
        conventions = str(_decode_attr(nc._attributes.get("Conventions", "")))
        var_history = str(_decode_attr(rain_var._attributes.get("history", "")))

        return {
            "validation_status": "valid",
            "grid_dimensions": {
                "time": expected_days,
                "latitude": EXPECTED_LAT_COUNT,
                "longitude": EXPECTED_LON_COUNT,
                "resolution_degrees": EXPECTED_STEP,
                "latitude_range": [float(lat[0]), float(lat[-1])],
                "longitude_range": [float(lon[0]), float(lon[-1])],
            },
            "date_coverage": {
                "start": dates[0].isoformat(),
                "end": dates[-1].isoformat(),
                "day_count": expected_days,
                "leap_year": calendar.isleap(expected_year),
            },
            "time_metadata": {
                "units": time_units,
                "calendar": time_calendar,
            },
            "units": rain_units,
            "missing_value_convention": {
                "missing_value": float(missing_val) if isinstance(missing_val, (int, float)) else str(missing_val),
                "fill_value": float(fill_val) if isinstance(fill_val, (int, float)) else str(fill_val),
                "missing_cell_count": int(np.sum(is_missing)),
                "valid_cell_count": int(non_missing.size),
                "non_finite_count": non_finite_count,
                "negative_count": negative_count,
                "valid_min_mm": round(float(np.min(non_missing)), 4),
                "valid_max_mm": round(float(np.max(non_missing)), 4),
                "valid_mean_mm": round(float(np.mean(non_missing)), 4),
            },
            "netcdf_history": global_history,
            "variable_history": var_history,
            "conventions": conventions,
        }
    finally:
        nc.close()


def _load_manifest(path: Path) -> dict[str, Any]:
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("years"), dict):
                return data
        except (ValueError, OSError):
            pass
    return {
        "dataset": "IMD 0.25-degree daily gridded rainfall (NetCDF)",
        "provider": "India Meteorological Department (IMD), Pune",
        "source_page": SOURCE_PAGE,
        "citation": IMD_CITATION,
        "disclaimer": (
            "Published by IMD with usage disclaimer; no unrestricted commercial "
            "redistribution license is declared. Grid values are gauge-derived "
            "gridded observations, not direct station point measurements."
        ),
        "accumulation_convention": ACCUMULATION_NOTE,
        "data_origin": "real_observed",
        "updated_at_utc": None,
        "years": {},
    }


def _save_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest["updated_at_utc"] = datetime.now(timezone.utc).isoformat()
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    tmp.replace(path)


def sync_year(
    year: int,
    output_dir: Path,
    manifest: dict[str, Any],
    force: bool = False,
    timeout: float = 120.0,
) -> dict[str, Any]:
    """Ensure a single year file exists, is valid, and is tracked in manifest."""
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = f"ind{year}_rfp25.nc"
    dest = output_dir / filename
    part = output_dir / f"{filename}.part"
    url = DOWNLOAD_URL_TEMPLATE.format(year=year)
    yr_key = str(year)
    prev_entry = manifest["years"].get(yr_key)

    if dest.exists() and not force:
        meta = validate_imd_netcdf(dest, year)
        digest = sha256_file(dest)
        size = dest.stat().st_size
        revision_history = list((prev_entry or {}).get("revision_history", []))
        retrieved_at = (
            prev_entry.get("downloaded_at_utc")
            if prev_entry and prev_entry.get("sha256") == digest
            else datetime.now(timezone.utc).isoformat()
        )
        entry = {
            "year": year,
            "source_url": url,
            "filename": filename,
            "file_bytes": size,
            "sha256": digest,
            "downloaded_at_utc": retrieved_at,
            "revision_history": revision_history,
            **meta,
        }
        manifest["years"][yr_key] = entry
        return {"year": year, "action": "reused_existing", "status": "valid", "bytes": size, "sha256": digest}

    # Stream download into atomic .part file
    if part.exists():
        part.unlink()

    try:
        with httpx.stream("GET", url, timeout=timeout, follow_redirects=True) as resp:
            if resp.status_code != 200:
                raise ValueError(f"HTTP {resp.status_code} from {url}")
            with part.open("wb") as out_f:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    if chunk:
                        out_f.write(chunk)

        meta = validate_imd_netcdf(part, year)
        digest = sha256_file(part)
        size = part.stat().st_size
    except Exception as exc:
        if part.exists():
            part.unlink()
        manifest["years"][yr_key] = {
            "year": year,
            "source_url": url,
            "filename": filename if dest.exists() else None,
            "file_bytes": dest.stat().st_size if dest.exists() else 0,
            "sha256": prev_entry.get("sha256") if (dest.exists() and prev_entry) else None,
            "downloaded_at_utc": prev_entry.get("downloaded_at_utc") if prev_entry else None,
            "validation_status": "unavailable_or_invalid",
            "error": str(exc),
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "revision_history": list((prev_entry or {}).get("revision_history", [])),
        }
        return {"year": year, "action": "failed", "status": "unavailable_or_invalid", "error": str(exc)}

    revision_history = list((prev_entry or {}).get("revision_history", []))
    if prev_entry and prev_entry.get("sha256") and prev_entry.get("sha256") != digest:
        revision_history.append({
            "replaced_at_utc": datetime.now(timezone.utc).isoformat(),
            "previous_sha256": prev_entry.get("sha256"),
            "previous_netcdf_history": prev_entry.get("netcdf_history"),
            "previous_file_bytes": prev_entry.get("file_bytes"),
        })

    part.replace(dest)
    entry = {
        "year": year,
        "source_url": url,
        "filename": filename,
        "file_bytes": size,
        "sha256": digest,
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "revision_history": revision_history,
        **meta,
    }
    manifest["years"][yr_key] = entry
    return {"year": year, "action": "downloaded", "status": "valid", "bytes": size, "sha256": digest}


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and validate IMD 0.25° daily rainfall NetCDFs.")
    parser.add_argument(
        "--years",
        nargs="+",
        type=int,
        default=DEFAULT_TARGET_YEARS,
        help="Target years (default: 2019 2020 2021 2022 2023 2024 2025)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Explicitly re-download and replace existing valid yearly files.",
    )
    args = parser.parse_args()

    manifest = _load_manifest(MANIFEST_PATH)
    results = []
    for yr in sorted(set(args.years)):
        print(f"[IMD {yr}] checking...", flush=True)
        res = sync_year(yr, RAINFALL_DIR, manifest, force=args.force)
        results.append(res)
        _save_manifest(MANIFEST_PATH, manifest)
        print(f"[IMD {yr}] {res}", flush=True)

    print(json.dumps({"manifest": str(MANIFEST_PATH), "results": results}, indent=2))


if __name__ == "__main__":
    main()
