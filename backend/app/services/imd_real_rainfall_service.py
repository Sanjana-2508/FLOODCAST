import csv
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping

import pandas as pd

from app.services.hybrid_data_provenance import (
    validate_provenance,
    validate_timestamp,
)


SOURCE_NAME = "India Meteorological Department"
SOURCE_REFERENCE = (
    "https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html"
)
SOURCE_DOWNLOAD_REFERENCE = (
    "https://www.imdpune.gov.in/cmpg/Griddata/"
    "RF25.php?RF25=2024"
)
SOURCE_PRODUCT = (
    "IMD 0.25 degree daily gridded rainfall data"
)
IMD_CITATION = (
    "Pai, D.S., Sridhar, L., Rajeevan, M., Sreejith, O.P., Satbhai, N.S., and "
    "Mukhopadhyay, B. (2014). Development of a new high spatial resolution "
    "(0.25° x 0.25°) long period (1901-2010) daily gridded rainfall data set over "
    "India and its comparison with existing data sets over the region. MAUSAM, 65(1), 1-18."
)
IMD_DISCLAIMER = (
    "Published by India Meteorological Department (IMD) with a usage disclaimer; "
    "no unrestricted commercial redistribution license is granted. "
    "Gridded values are gauge-derived spatial observations, not direct station measurements."
)
ACCUMULATION_CONVENTION = (
    "Daily rainfall values represent 24-hour accumulations ending at 08:30 IST "
    "(03:00 UTC) on the given calendar date. Source NetCDF dates are preserved verbatim "
    "and not shifted."
)
DOWNLOAD_URL_TEMPLATE = (
    "https://www.imdpune.gov.in/cmpg/Griddata/RF25.php?RF25={year}"
)
GRID_LATITUDE = 19.5
GRID_LONGITUDE = 74.75
PACHEGAON_LATITUDE = 19.53527778
PACHEGAON_LONGITUDE = 74.83361111
PACHEGAON_GRID_STATION_ID = (
    "IMD_GRID_19P5N_74P75E_PACHEGAON_NEAREST_GRID"
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
RAINFALL_DATA_DIR = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "india"
    / "imd_rainfall"
)
NETCDF_PATH = RAINFALL_DATA_DIR / "ind2024_rfp25.nc"
MANIFEST_PATH = RAINFALL_DATA_DIR / "manifest.json"
EXTRACTED_CSV_PATH = (
    RAINFALL_DATA_DIR
    / "pachegaon_nearest_grid_imd_2024_daily.csv"
)


def get_imd_netcdf_path(year: int) -> Path:
    return RAINFALL_DATA_DIR / f"ind{int(year)}_rfp25.nc"


def list_available_imd_years(rainfall_dir: Path | None = None) -> list[int]:
    """Discover all locally present yearly `ind{YYYY}_rfp25.nc` files."""
    target_dir = rainfall_dir or RAINFALL_DATA_DIR
    if not target_dir.exists():
        return []
    years: list[int] = []
    for path in target_dir.glob("ind*_rfp25.nc"):
        if not path.is_file() or path.stat().st_size == 0:
            continue
        stem = path.stem  # e.g. ind2024_rfp25
        parts = stem.split("_")
        if len(parts) >= 2 and parts[0].startswith("ind"):
            year_text = parts[0][3:]
            if year_text.isdigit() and len(year_text) == 4:
                years.append(int(year_text))
    return sorted(set(years))


def validate_real_rainfall_record(
    record: Mapping,
) -> dict:
    errors = []
    if record.get("data_origin") != "real":
        errors.append("data_origin must be real")

    numeric = record.get("numeric_value")
    if numeric is not None:
        if isinstance(numeric, bool):
            errors.append("numeric_value cannot be boolean")
        else:
            try:
                parsed = float(numeric)
            except (TypeError, ValueError):
                errors.append("numeric_value is invalid")
            else:
                if not math.isfinite(parsed):
                    errors.append("numeric_value must be finite")
                elif parsed < 0:
                    errors.append("negative rainfall is invalid")

    if record.get("unit") != "mm":
        errors.append("unit must be mm")
    if record.get("variable") != "daily_grid_rainfall":
        errors.append(
            "variable must be daily_grid_rainfall"
        )
    if record.get("quality_status") not in {
        "verified",
        "missing",
        "nonnumeric",
        "negative_review",
    }:
        errors.append("quality_status is invalid")
    if record.get("validation_status") not in {
        "source_verified",
        "missing",
        "invalid",
    }:
        errors.append("validation_status is invalid")

    for coordinate_field in (
        "latitude",
        "longitude",
    ):
        coordinate = record.get(coordinate_field)
        try:
            coordinate_value = float(coordinate)
        except (TypeError, ValueError):
            errors.append(
                f"{coordinate_field} is invalid"
            )
        else:
            if not math.isfinite(coordinate_value):
                errors.append(
                    f"{coordinate_field} must be finite"
                )

    timestamp = record.get("timestamp")
    if not validate_timestamp(timestamp):
        errors.append("timestamp is missing or invalid")

    provenance = validate_provenance(record)
    errors.extend(provenance["errors"])
    return {
        "valid": not errors,
        "errors": sorted(set(errors)),
    }


def load_pachegaon_imd_rainfall(
    csv_path: Path | None = None,
) -> dict:
    path = csv_path or EXTRACTED_CSV_PATH
    if not path.exists():
        return {
            "status": "unavailable",
            "data_type": "historical_observed_gridded_rainfall",
            "source": SOURCE_NAME,
            "source_reference": SOURCE_REFERENCE,
            "observations": [],
            "issues": [
                f"Missing real rainfall dataset: {path}"
            ],
        }

    records = []
    issues = []
    with path.open(
        "r",
        encoding="utf-8",
        newline="",
    ) as input_file:
        reader = csv.DictReader(input_file)
        required_fields = {
            "data_origin",
            "source_name",
            "source_reference",
            "variable",
            "unit",
            "station_id",
            "timestamp",
            "numeric_value",
            "quality_status",
            "validation_status",
            "generated_at",
            "latitude",
            "longitude",
        }
        missing_fields = required_fields - set(
            reader.fieldnames or []
        )
        if missing_fields:
            return {
                "status": "unavailable",
                "data_type":
                    "historical_observed_gridded_rainfall",
                "source": SOURCE_NAME,
                "source_reference": SOURCE_REFERENCE,
                "observations": [],
                "issues": [
                    "Missing required CSV fields: "
                    + ", ".join(sorted(missing_fields))
                ],
            }

        for row_number, row in enumerate(reader, start=2):
            numeric_text = (
                str(row["numeric_value"]).strip()
                if row.get("numeric_value") is not None
                else ""
            )
            numeric_value = None
            if numeric_text:
                try:
                    numeric_value = float(numeric_text)
                except (TypeError, ValueError):
                    issues.append(
                        f"Row {row_number}: invalid rainfall value"
                    )

            record = dict(row)
            record["numeric_value"] = numeric_value
            record["random_seed"] = None
            record["generator_version"] = None
            record["scenario_id"] = None
            record["assumptions"] = None
            record["station_id"] = PACHEGAON_GRID_STATION_ID
            record["latitude"] = (
                float(row["latitude"])
                if row.get("latitude")
                else None
            )
            record["longitude"] = (
                float(row["longitude"])
                if row.get("longitude")
                else None
            )

            validation = validate_real_rainfall_record(record)
            if not validation["valid"]:
                issues.extend(
                    f"Row {row_number}: {error}"
                    for error in validation["errors"]
                )
            elif numeric_value is not None:
                records.append({
                    "timestamp": record["timestamp"],
                    "rainfall_mm": numeric_value,
                    "unit": "mm",
                    "quality_status": record["quality_status"],
                    "validation_status":
                        record["validation_status"],
                    "source": SOURCE_NAME,
                    "source_reference": SOURCE_REFERENCE,
                    "grid_station_id":
                        PACHEGAON_GRID_STATION_ID,
                    "latitude": record["latitude"],
                    "longitude": record["longitude"],
                })

    timestamps = [
        pd.Timestamp(record["timestamp"])
        for record in records
    ]
    if len(timestamps) != len(set(timestamps)):
        issues.append("Duplicate rainfall timestamps")

    if issues:
        return {
            "status": "unavailable",
            "data_type":
                "historical_observed_gridded_rainfall",
            "source": SOURCE_NAME,
            "source_reference": SOURCE_REFERENCE,
            "observations": [],
            "issues": sorted(set(issues)),
        }

    if not records:
        return {
            "status": "unavailable",
            "data_type":
                "historical_observed_gridded_rainfall",
            "source": SOURCE_NAME,
            "source_reference": SOURCE_REFERENCE,
            "observations": [],
            "issues": [
                "No valid real rainfall observations"
            ],
        }

    return {
        "status": "available",
        "data_type":
            "historical_observed_gridded_rainfall",
        "source": SOURCE_NAME,
        "source_reference": SOURCE_REFERENCE,
        "download_reference": SOURCE_DOWNLOAD_REFERENCE,
        "product": SOURCE_PRODUCT,
        "spatial_resolution": "0.25 degrees",
        "grid_station_id": PACHEGAON_GRID_STATION_ID,
        "pachegaon_station_id":
            "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR",
        "pachegaon_coordinates": {
            "latitude": PACHEGAON_LATITUDE,
            "longitude": PACHEGAON_LONGITUDE,
        },
        "nearest_grid_coordinates": {
            "latitude": GRID_LATITUDE,
            "longitude": GRID_LONGITUDE,
        },
        "alignment": "nearest grid point; not a Pachegaon rain gauge",
        "cadence": "daily",
        "units": "mm",
        "observations": sorted(
            records,
            key=lambda record: record["timestamp"],
        ),
        "issues": [],
    }
