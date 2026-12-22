import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Mapping

import pandas as pd

from app.services.hybrid_data_provenance import (
    reproducible_seed,
    synthetic_storage_path,
    validate_synthetic_dataset,
)


GENERATOR_VERSION = "floodcast-synthetic-rainfall-1.0"
DEFAULT_GENERATED_AT = "2026-01-01T00:00:00Z"
DEFAULT_START_TIMESTAMP = "2026-06-01T00:00:00"
DEFAULT_HOURS = 48

SCENARIO_PROFILES = {
    "normal_monsoon": {
        "seed": 41001,
        "minimum_mm": 0.0,
        "mode_mm": 2.0,
        "maximum_mm": 8.0,
        "assumptions": (
            "Illustrative normal-monsoon hourly rainfall; "
            "not calibrated to a basin or observed rainfall."
        ),
    },
    "heavy_rainfall": {
        "seed": 41002,
        "minimum_mm": 3.0,
        "mode_mm": 12.0,
        "maximum_mm": 30.0,
        "assumptions": (
            "Illustrative heavy-rainfall hourly rainfall; "
            "not calibrated to observed Indian basin rainfall."
        ),
    },
    "extreme_rainfall": {
        "seed": 41003,
        "minimum_mm": 15.0,
        "mode_mm": 38.0,
        "maximum_mm": 70.0,
        "assumptions": (
            "Illustrative extreme-rainfall hourly rainfall; "
            "not an official flood or warning scenario."
        ),
    },
}

OUTPUT_FIELDS = (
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
    "random_seed",
    "generator_version",
    "scenario_id",
    "assumptions",
    "storage_path",
)


def generate_synthetic_rainfall_scenario(
    scenario_id: str,
    seed: int | None = None,
    start_timestamp: str = DEFAULT_START_TIMESTAMP,
    hours: int = DEFAULT_HOURS,
    generated_at: str = DEFAULT_GENERATED_AT,
) -> list[dict]:
    if scenario_id not in SCENARIO_PROFILES:
        raise ValueError(
            "Unknown scenario_id: "
            f"{scenario_id}"
        )
    if isinstance(hours, bool) or not isinstance(hours, int):
        raise ValueError("hours must be an integer")
    if hours <= 0:
        raise ValueError("hours must be positive")

    profile = SCENARIO_PROFILES[scenario_id]
    effective_seed = (
        seed
        if seed is not None
        else profile["seed"]
    )
    if isinstance(effective_seed, bool) or not isinstance(
        effective_seed,
        int,
    ):
        raise ValueError("seed must be an integer")

    reproducible_seed(effective_seed)
    rng = random.Random(effective_seed)
    start = pd.Timestamp(start_timestamp)
    if pd.isna(start):
        raise ValueError("start_timestamp is invalid")

    source_reference = (
        f"data/synthetic/{scenario_id}_hourly_rainfall.csv"
    )
    records = []
    for hour in range(hours):
        timestamp = start + timedelta(hours=hour)
        rainfall = rng.triangular(
            profile["minimum_mm"],
            profile["maximum_mm"],
            profile["mode_mm"],
        )
        rainfall = round(max(0.0, rainfall), 2)
        records.append({
            "data_origin": "synthetic",
            "source_name": "FloodCast Synthetic Scenario Generator",
            "source_reference": source_reference,
            "variable": "hourly_rainfall",
            "unit": "mm",
            "station_id": "SYNTHETIC_INDIA_CATCHMENT",
            "timestamp": timestamp.isoformat(),
            "numeric_value": rainfall,
            "quality_status": "scenario_only",
            "validation_status": "scenario_only",
            "generated_at": generated_at,
            "random_seed": effective_seed,
            "generator_version": GENERATOR_VERSION,
            "scenario_id": scenario_id,
            "assumptions": profile["assumptions"],
            "storage_path": source_reference,
        })

    validation = validate_synthetic_dataset(records)
    if not validation["valid"]:
        raise ValueError(
            "Invalid synthetic rainfall records: "
            + "; ".join(validation["errors"])
        )
    return records


def write_synthetic_rainfall_scenario(
    scenario_id: str,
    root: Path | None = None,
    **generation_kwargs,
) -> dict:
    records = generate_synthetic_rainfall_scenario(
        scenario_id=scenario_id,
        **generation_kwargs,
    )
    filename = f"{scenario_id}_hourly_rainfall.csv"
    output_path = synthetic_storage_path(
        filename,
        root=root,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open(
        "w",
        encoding="utf-8",
        newline="",
    ) as output_file:
        writer = csv.DictWriter(
            output_file,
            fieldnames=OUTPUT_FIELDS,
        )
        writer.writeheader()
        writer.writerows(records)

    return {
        "scenario_id": scenario_id,
        "filename": output_path.name,
        "path": str(output_path),
        "record_count": len(records),
        "records": records,
    }
