import csv
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scipy.io import netcdf_file


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.imd_real_rainfall_service import (  # noqa: E402
    GRID_LATITUDE,
    GRID_LONGITUDE,
    PACHEGAON_GRID_STATION_ID,
    SOURCE_NAME,
    SOURCE_REFERENCE,
)


NETCDF_PATH = (
    ROOT
    / "data"
    / "raw"
    / "india"
    / "imd_rainfall"
    / "ind2024_rfp25.nc"
)
OUTPUT_PATH = (
    ROOT
    / "data"
    / "raw"
    / "india"
    / "imd_rainfall"
    / "pachegaon_nearest_grid_imd_2024_daily.csv"
)

FIELDS = (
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
    "cadence",
    "spatial_resolution",
    "missing_value",
)


def parse_time_origin(values):
    origin = datetime(1900, 12, 31)
    timestamps = []
    for value in values:
        try:
            day_offset = int(float(value))
        except (TypeError, ValueError):
            timestamps.append(None)
            continue
        timestamps.append(
            (
                origin
                + timedelta(days=day_offset)
            ).isoformat()
        )
    return timestamps


def main() -> None:
    if not NETCDF_PATH.exists():
        raise FileNotFoundError(
            f"IMD NetCDF source is missing: {NETCDF_PATH}"
        )

    netcdf = netcdf_file(
        str(NETCDF_PATH),
        "r",
        mmap=False,
    )
    try:
        longitude = netcdf.variables["LONGITUDE"].data
        latitude = netcdf.variables["LATITUDE"].data
        time_values = netcdf.variables["TIME"].data
        rainfall = netcdf.variables["RAINFALL"].data
    finally:
        netcdf.close()

    longitude_index = int(
        abs(longitude - GRID_LONGITUDE).argmin()
    )
    latitude_index = int(
        abs(latitude - GRID_LATITUDE).argmin()
    )
    timestamps = parse_time_origin(time_values)
    generated_at = datetime.now(timezone.utc).isoformat()

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )
    valid_count = 0
    missing_count = 0
    invalid_count = 0
    negative_count = 0

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as output_file:
        writer = csv.DictWriter(
            output_file,
            fieldnames=FIELDS,
        )
        writer.writeheader()

        for index, timestamp in enumerate(timestamps):
            raw_value = float(
                rainfall[index, latitude_index, longitude_index]
            )
            numeric_value = ""
            quality_status = "missing"
            validation_status = "missing"

            if raw_value == -999.0:
                missing_count += 1
            elif not math.isfinite(raw_value):
                invalid_count += 1
                quality_status = "nonnumeric"
                validation_status = "invalid"
            elif raw_value < 0:
                negative_count += 1
                quality_status = "negative_review"
                validation_status = "invalid"
            else:
                numeric_value = f"{raw_value:.6f}".rstrip("0").rstrip(".")
                quality_status = "verified"
                validation_status = "source_verified"
                valid_count += 1

            writer.writerow({
                "data_origin": "real",
                "source_name": SOURCE_NAME,
                "source_reference": SOURCE_REFERENCE,
                "variable": "daily_grid_rainfall",
                "unit": "mm",
                "station_id": PACHEGAON_GRID_STATION_ID,
                "timestamp": timestamp or "",
                "numeric_value": numeric_value,
                "quality_status": quality_status,
                "validation_status": validation_status,
                "generated_at": generated_at,
                "latitude": f"{GRID_LATITUDE:.2f}",
                "longitude": f"{GRID_LONGITUDE:.2f}",
                "cadence": "daily",
                "spatial_resolution": "0.25_degree",
                "missing_value": "-999.0",
            })

    print(
        f"Created {OUTPUT_PATH} "
        f"(valid={valid_count}, missing={missing_count}, "
        f"invalid={invalid_count}, negative={negative_count})"
    )


if __name__ == "__main__":
    main()
