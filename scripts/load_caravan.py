from pathlib import Path
import json
import sys
from datetime import datetime, timezone

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]

CARAVAN = (
    ROOT / "data" / "raw" / "caravan"
    / "extracted" / "Caravan"
)

TIMESERIES_DIR = CARAVAN / "timeseries" / "csv" / "camels"
ATTR_DIR = CARAVAN / "attributes" / "camels"

OUTPUT = ROOT / "data" / "processed" / "caravan_us_v1_2"

TS_OUTPUT = OUTPUT / "timeseries"
ATTR_OUTPUT = OUTPUT / "attributes.parquet"
QUALITY_OUTPUT = OUTPUT / "quality_summary.csv"
MANIFEST_OUTPUT = OUTPUT / "load_manifest.json"

EXPECTED_BASINS = 482

ATTRIBUTE_FILES = {
    "caravan": "attributes_caravan_camels.csv",
    "hydroatlas": "attributes_hydroatlas_camels.csv",
    "other": "attributes_other_camels.csv",
}


def load_attributes():
    print("\nLoading attribute tables...")

    tables = {}

    for name, filename in ATTRIBUTE_FILES.items():
        path = ATTR_DIR / filename

        if not path.exists():
            raise FileNotFoundError(path)

        df = pd.read_csv(path)

        if "gauge_id" not in df.columns:
            raise ValueError(f"{filename}: gauge_id missing")

        if df["gauge_id"].duplicated().any():
            raise ValueError(f"{filename}: duplicate gauge_id")

        df = df.set_index("gauge_id")

        print(f"{name}: {df.shape}")

        tables[name] = df

    ids = [set(df.index) for df in tables.values()]

    if not all(x == ids[0] for x in ids):
        raise ValueError("Attribute tables have different basin IDs")

    attributes = pd.concat(
        [tables["other"], tables["caravan"], tables["hydroatlas"]],
        axis=1,
    )

    if attributes.columns.duplicated().any():
        duplicates = attributes.columns[
            attributes.columns.duplicated()
        ].tolist()
        raise ValueError(f"Duplicate attribute columns: {duplicates}")

    # HydroATLAS documents -9999 as its NoData sentinel.
    # Do not convert other negative values such as CMI=-99.
    hydro_cols = list(tables["hydroatlas"].columns)

    attributes[hydro_cols] = attributes[hydro_cols].replace(
        -9999, np.nan
    )

    return attributes


def main():
    print("\n========== FLOODCAST CARAVAN LOADER ==========\n")

    if not TIMESERIES_DIR.exists():
        raise FileNotFoundError(TIMESERIES_DIR)

    if OUTPUT.exists():
        raise FileExistsError(
            f"\nOutput already exists: {OUTPUT}\n"
            "Loader stopped to protect existing processed data."
        )

    csv_files = sorted(TIMESERIES_DIR.glob("*.csv"))

    print("Time-series CSV files:", len(csv_files))

    if len(csv_files) != EXPECTED_BASINS:
        raise ValueError(
            f"Expected {EXPECTED_BASINS} basins, found {len(csv_files)}"
        )

    attributes = load_attributes()

    file_ids = {path.stem for path in csv_files}
    attribute_ids = set(attributes.index)

    if file_ids != attribute_ids:
        missing_attributes = sorted(file_ids - attribute_ids)
        missing_timeseries = sorted(attribute_ids - file_ids)

        raise ValueError(
            "Basin ID mismatch.\n"
            f"Missing attributes: {missing_attributes[:10]}\n"
            f"Missing time series: {missing_timeseries[:10]}"
        )

    # Create output only after initial validation succeeds.
    TS_OUTPUT.mkdir(parents=True, exist_ok=True)

    # Save static attributes separately.
    attributes.reset_index().to_parquet(
        ATTR_OUTPUT,
        engine="pyarrow",
        compression="snappy",
        index=False,
    )

    quality_rows = []

    total_rows = 0
    total_missing_streamflow = 0
    total_negative_pet = 0
    total_negative_solar = 0
    total_negative_streamflow = 0

    expected_columns = None

    for number, path in enumerate(csv_files, start=1):
        basin_id = path.stem

        df = pd.read_csv(path)

        if "date" not in df.columns:
            raise ValueError(f"{basin_id}: date column missing")

        if "streamflow" not in df.columns:
            raise ValueError(f"{basin_id}: streamflow column missing")

        df["date"] = pd.to_datetime(
            df["date"],
            errors="raise",
        )

        if df["date"].duplicated().any():
            raise ValueError(f"{basin_id}: duplicate dates")

        df = df.sort_values("date").reset_index(drop=True)

        if not df["date"].is_monotonic_increasing:
            raise ValueError(f"{basin_id}: dates not chronological")

        if expected_columns is None:
            expected_columns = set(df.columns)
        elif set(df.columns) != expected_columns:
            raise ValueError(
                f"{basin_id}: inconsistent time-series columns"
            )

        numeric_cols = [
            col for col in df.columns if col != "date"
        ]

        for col in numeric_cols:
            df[col] = pd.to_numeric(
                df[col],
                errors="raise",
            )

        # Explicitly preserve the basin identifier.
        df.insert(0, "basin_id", basin_id)

        # Quality flags. Original measurements remain unchanged.
        df["streamflow_missing"] = df["streamflow"].isna()
        df["streamflow_negative_flag"] = df["streamflow"] < 0

        df["pet_negative_flag"] = (
            df["potential_evaporation_sum"] < 0
        )

        df["solar_min_negative_flag"] = (
            df["surface_net_solar_radiation_min"] < 0
        )

        missing_flow = int(df["streamflow_missing"].sum())
        negative_flow = int(
            df["streamflow_negative_flag"].sum()
        )
        negative_pet = int(df["pet_negative_flag"].sum())
        negative_solar = int(
            df["solar_min_negative_flag"].sum()
        )

        total_rows += len(df)
        total_missing_streamflow += missing_flow
        total_negative_streamflow += negative_flow
        total_negative_pet += negative_pet
        total_negative_solar += negative_solar

        quality_rows.append({
            "basin_id": basin_id,
            "rows": len(df),
            "start_date": df["date"].min().date().isoformat(),
            "end_date": df["date"].max().date().isoformat(),
            "missing_streamflow": missing_flow,
            "valid_streamflow": int(df["streamflow"].notna().sum()),
            "negative_streamflow": negative_flow,
            "negative_pet": negative_pet,
            "negative_solar_min": negative_solar,
        })

        # One Parquet file per basin.
        basin_output = TS_OUTPUT / f"{basin_id}.parquet"

        df.to_parquet(
            basin_output,
            engine="pyarrow",
            compression="snappy",
            index=False,
        )

        if number % 25 == 0 or number == len(csv_files):
            print(
                f"Processed {number}/{len(csv_files)} basins | "
                f"Rows: {total_rows:,}"
            )

    quality = pd.DataFrame(quality_rows)
    quality.to_csv(QUALITY_OUTPUT, index=False)

    manifest = {
        "project": "FLOODCAST",
        "dataset": "Caravan US CAMELS",
        "dataset_release": "Caravan v1.2 pre-release",
        "loaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_timeseries": str(TIMESERIES_DIR),
        "source_attributes": str(ATTR_DIR),
        "basins": len(csv_files),
        "total_daily_rows": total_rows,
        "missing_streamflow": total_missing_streamflow,
        "valid_streamflow": (
            total_rows - total_missing_streamflow
        ),
        "negative_streamflow": total_negative_streamflow,
        "negative_pet": total_negative_pet,
        "negative_solar_min": total_negative_solar,
        "time_convention": (
            "Local catchment time; DST ignored, as documented by Caravan"
        ),
        "streamflow_unit": "mm/day",
        "potential_evaporation_unit": "mm/day",
        "attributes_file": str(ATTR_OUTPUT),
        "timeseries_directory": str(TS_OUTPUT),
        "quality_report": str(QUALITY_OUTPUT),
        "notes": [
            "Raw data was not modified.",
            "Missing streamflow was preserved; never filled with zero.",
            "PET values were not sign-flipped, clipped, or replaced.",
            "Negative solar minimum values were preserved and flagged.",
            "HydroATLAS -9999 NoData values were converted to NaN.",
            "All attributes retained; feature leakage screening remains pending.",
            "Daily CSV data was not reaggregated.",
        ],
    }

    with open(MANIFEST_OUTPUT, "w", encoding="utf-8") as file:
        json.dump(manifest, file, indent=4)

    print("\n========== CARAVAN LOAD COMPLETE ==========")
    print("Basins:", len(csv_files))
    print("Daily rows:", f"{total_rows:,}")
    print("Missing streamflow:", f"{total_missing_streamflow:,}")
    print("Valid streamflow:", f"{total_rows - total_missing_streamflow:,}")
    print("Negative PET flags:", f"{total_negative_pet:,}")
    print("Negative solar minimum flags:", f"{total_negative_solar:,}")
    print("Negative streamflow flags:", f"{total_negative_streamflow:,}")

    print("\nOutput directory:", OUTPUT)
    print("Attributes:", ATTR_OUTPUT)
    print("Quality report:", QUALITY_OUTPUT)
    print("Manifest:", MANIFEST_OUTPUT)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("\nERROR:", exc)
        sys.exit(1)
