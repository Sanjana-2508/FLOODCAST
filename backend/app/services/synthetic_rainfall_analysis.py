import csv
import json
from pathlib import Path
from typing import Iterable

import pandas as pd

from app.services.hybrid_data_provenance import (
    validate_synthetic_dataset,
    validate_timestamp,
)


SCENARIO_IDS = (
    "normal_monsoon",
    "heavy_rainfall",
    "extreme_rainfall",
)

ILLUSTRATIVE_INTENSITY_BANDS = {
    "over_1_mm": 1.0,
    "over_5_mm": 5.0,
    "over_15_mm": 15.0,
    "over_30_mm": 30.0,
}


def load_synthetic_rainfall_scenario(
    root: Path,
    scenario_id: str,
) -> dict:
    if scenario_id not in SCENARIO_IDS:
        return {
            "status": "unavailable",
            "scenario_id": scenario_id,
            "metrics": None,
            "issues": ["Unknown scenario ID"],
        }

    input_path = (
        root
        / "data"
        / "synthetic"
        / f"{scenario_id}_hourly_rainfall.csv"
    )
    if not input_path.exists():
        return {
            "status": "unavailable",
            "scenario_id": scenario_id,
            "metrics": None,
            "issues": [f"Missing input: {input_path}"],
        }

    records = []
    issues = []
    with input_path.open(
        "r",
        encoding="utf-8",
        newline="",
    ) as input_file:
        reader = csv.DictReader(input_file)
        for row_number, row in enumerate(reader, start=2):
            numeric_text = row.get("numeric_value")
            try:
                numeric_value = float(numeric_text)
            except (TypeError, ValueError):
                issues.append(
                    f"Row {row_number}: missing or nonnumeric rainfall"
                )
                numeric_value = None

            timestamp = row.get("timestamp")
            if not validate_timestamp(timestamp):
                issues.append(
                    f"Row {row_number}: missing or invalid timestamp"
                )

            record = dict(row)
            record["numeric_value"] = numeric_value
            record["random_seed"] = (
                int(row["random_seed"])
                if row.get("random_seed")
                else None
            )
            records.append(record)

    if not records:
        return {
            "status": "unavailable",
            "scenario_id": scenario_id,
            "metrics": None,
            "issues": ["Input contains no records"],
        }

    validation = validate_synthetic_dataset(records)
    if not validation["valid"]:
        issues.extend(validation["errors"])

    for index, record in enumerate(records):
        if record["data_origin"] != "synthetic":
            continue
        if record["scenario_id"] != scenario_id:
            issues.append(
                f"Row {index + 2}: scenario_id does not match "
                f"{scenario_id}"
            )
        if record["unit"] != "mm":
            issues.append(
                f"Row {index + 2}: unit must be mm"
            )
        if record["variable"] != "hourly_rainfall":
            issues.append(
                f"Row {index + 2}: variable must be hourly_rainfall"
            )
        if record["quality_status"] != "scenario_only":
            issues.append(
                f"Row {index + 2}: rainfall must remain scenario_only"
            )
        if record["validation_status"] != "scenario_only":
            issues.append(
                f"Row {index + 2}: rainfall must remain "
                "validation_status scenario_only"
            )

    if issues:
        return {
            "status": "unavailable",
            "scenario_id": scenario_id,
            "metrics": None,
            "issues": sorted(set(issues)),
        }

    return {
        "status": "available",
        "scenario_id": scenario_id,
        "records": records,
        "issues": [],
    }


def calculate_synthetic_rainfall_metrics(
    records: Iterable[dict],
    bands: dict[str, float] | None = None,
) -> dict:
    records = list(records)
    if not records:
        raise ValueError("No rainfall records supplied")

    scenario_ids = {
        record.get("scenario_id")
        for record in records
    }
    if None in scenario_ids or "" in scenario_ids:
        raise ValueError(
            "Every record must include a scenario_id"
        )
    if len(scenario_ids) != 1:
        raise ValueError(
            "Mixed scenario IDs cannot be analyzed together"
        )

    for index, record in enumerate(records, start=1):
        if record.get("data_origin") != "synthetic":
            raise ValueError(
                f"Record {index}: real or mixed rainfall "
                "cannot be analyzed"
            )
        if record.get("unit") != "mm":
            raise ValueError(
                f"Record {index}: rainfall unit must be mm"
            )
        if not validate_timestamp(record.get("timestamp")):
            raise ValueError(
                f"Record {index}: missing or invalid timestamp"
            )
        value = record.get("numeric_value")
        if value is None:
            raise ValueError(
                f"Record {index}: missing rainfall was not fabricated"
            )
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"Record {index}: missing or invalid rainfall"
            )
        if numeric_value < 0:
            raise ValueError(
                f"Record {index}: negative rainfall is invalid"
            )

    validation = validate_synthetic_dataset(records)
    if not validation["valid"]:
        raise ValueError(
            "Invalid synthetic rainfall dataset: "
            + "; ".join(validation["errors"])
        )

    timestamps = []
    rainfall = []
    issues = []
    for index, record in enumerate(records, start=1):
        timestamp = pd.Timestamp(record["timestamp"])
        if pd.isna(timestamp):
            issues.append(
                f"Record {index}: missing or invalid timestamp"
            )
        timestamps.append(timestamp)

        value = record["numeric_value"]
        if isinstance(value, str):
            try:
                value = float(value)
            except (TypeError, ValueError):
                issues.append(
                    f"Record {index}: missing or invalid rainfall"
                )
                value = None
        if value is None:
            issues.append(
                f"Record {index}: missing rainfall was not fabricated"
            )
            continue
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            issues.append(
                f"Record {index}: missing or invalid rainfall"
            )
            continue
        if numeric_value < 0:
            issues.append(
                f"Record {index}: negative rainfall is invalid"
            )
            continue
        rainfall.append(numeric_value)

    if issues:
        raise ValueError("; ".join(sorted(set(issues))))
    if len(rainfall) != len(records):
        raise ValueError(
            "Missing rainfall observations cannot be omitted silently"
        )

    if len(set(timestamps)) != len(timestamps):
        raise ValueError(
            "Duplicate timestamps prevent deterministic alignment"
        )
    if len(timestamps) > 1:
        for index in range(1, len(timestamps)):
            difference = (
                timestamps[index] - timestamps[index - 1]
            )
            if difference != pd.Timedelta(hours=1):
                if difference < pd.Timedelta(hours=0):
                    raise ValueError(
                        "Timestamps must be strictly increasing"
                    )
                if difference == pd.Timedelta(minutes=30):
                    raise ValueError(
                        "Sub-hour timestamp interval is not hourly"
                    )
                if difference == pd.Timedelta(minutes=90):
                    raise ValueError(
                        "Non-hourly timestamp interval is not hourly"
                    )
                raise ValueError(
                    "Timestamps must differ by exactly one hour"
                )

    rainfall = [
        float(record["numeric_value"])
        for record in records
    ]
    rain_series = pd.Series(rainfall, dtype=float)

    intensity_bands = (
        ILLUSTRATIVE_INTENSITY_BANDS
        if bands is None
        else bands
    )
    for name, threshold in intensity_bands.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError(
                "Illustrative band names must be non-empty"
            )
        if threshold < 0:
            raise ValueError(
                "Illustrative rainfall thresholds must be nonnegative"
            )

    band_counts = {
        name: int((rain_series > threshold).sum())
        for name, threshold in intensity_bands.items()
    }

    return {
        "record_count": int(len(records)),
        "total_cumulative_rainfall_mm": float(rain_series.sum()),
        "mean_hourly_rainfall_mm": float(rain_series.mean()),
        "maximum_hourly_rainfall_mm": float(rain_series.max()),
        "maximum_rolling_3_hour_mm": float(
            rain_series.rolling(3, min_periods=3).sum().max()
        )
        if len(rain_series) >= 3
        else None,
        "maximum_rolling_6_hour_mm": float(
            rain_series.rolling(6, min_periods=6).sum().max()
        )
        if len(rain_series) >= 6
        else None,
        "zero_rainfall_hours": int((rain_series == 0).sum()),
        "illustrative_intensity_band_counts": band_counts,
        "illustrative_intensity_bands_mm": {
            name: threshold
            for name, threshold in intensity_bands.items()
        },
    }


def analyze_all_synthetic_scenarios(
    root: Path,
    bands: dict[str, float] | None = None,
) -> dict:
    scenarios = {}
    all_valid = True
    for scenario_id in SCENARIO_IDS:
        loaded = load_synthetic_rainfall_scenario(
            root,
            scenario_id,
        )
        if loaded["status"] != "available":
            all_valid = False
            scenarios[scenario_id] = loaded
            continue
        try:
            metrics = calculate_synthetic_rainfall_metrics(
                loaded["records"],
                bands=bands,
            )
        except ValueError as error:
            all_valid = False
            scenarios[scenario_id] = {
                "status": "unavailable",
                "scenario_id": scenario_id,
                "metrics": None,
                "issues": [str(error)],
            }
            continue

        scenarios[scenario_id] = {
            "status": "available",
            "scenario_id": scenario_id,
            "metrics": metrics,
            "issues": [],
        }

    return {
        "analysis_status": (
            "available" if all_valid else "partial_or_unavailable"
        ),
        "analysis_type": "experimental_synthetic_rainfall_analysis",
        "scenarios": scenarios,
        "limitations": [
            "Illustrative scenario-only rainfall bands",
            "Not calibrated to actual Indian basin behavior",
            "No flood probability or warning threshold",
            "No Pachegaon water-level or discharge calibration",
        ],
    }
