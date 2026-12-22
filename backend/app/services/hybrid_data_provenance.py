import math
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping

import numpy as np
import pandas as pd


VALID_DATA_ORIGINS = {"real", "synthetic"}
VALID_QUALITY_STATUSES = {
    "verified",
    "unverified",
    "finite",
    "missing",
    "nonnumeric",
    "negative_review",
    "unknown",
}
VALID_UNITS = {
    "m",
    "m/s",
    "m3/s",
    "mm",
    "mm/day",
    "cfs",
    "C",
    "c",
    "percent",
    "unitless",
}


REQUIRED_PROVENANCE_FIELDS = (
    "data_origin",
    "source_name",
    "source_reference",
    "variable",
    "unit",
    "station_id",
    "timestamp",
    "quality_status",
    "validation_status",
    "generated_at",
)

OPTIONAL_SYNTHETIC_FIELDS = (
    "random_seed",
    "generator_version",
    "scenario_id",
    "assumptions",
)


def validate_timestamp(value) -> bool:
    if value is None or isinstance(value, bool):
        return False
    try:
        timestamp = pd.Timestamp(value)
    except (TypeError, ValueError, OverflowError):
        return False
    return not pd.isna(timestamp)


def validate_numeric(value) -> bool:
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, (int, float, np.integer, np.floating)):
        return math.isfinite(float(value))
    if isinstance(value, str):
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return False
        return math.isfinite(parsed)
    return False


def validate_unit(value) -> bool:
    if not isinstance(value, str):
        return False
    normalized = value.strip().lower()
    return normalized in VALID_UNITS


def validate_provenance(record: Mapping) -> dict:
    errors = []

    missing = [
        field
        for field in REQUIRED_PROVENANCE_FIELDS
        if field not in record or record[field] is None
    ]
    if missing:
        errors.append(
            "Missing required provenance fields: "
            + ", ".join(missing)
        )

    data_origin = record.get("data_origin")
    if data_origin not in VALID_DATA_ORIGINS:
        errors.append(
            "data_origin must be 'real' or 'synthetic'"
        )

    if not validate_timestamp(record.get("timestamp")):
        errors.append("timestamp is missing or invalid")

    if (
        "numeric_value" not in record
        or record.get("numeric_value") is None
        or not validate_numeric(record.get("numeric_value"))
    ):
        errors.append("numeric_value is missing or invalid")

    if not validate_unit(record.get("unit")):
        errors.append("unit is missing or unsupported")

    quality_status = record.get("quality_status")
    if quality_status not in VALID_QUALITY_STATUSES:
        if not (
            data_origin == "synthetic"
            and quality_status == "scenario_only"
        ):
            errors.append("quality_status is invalid")

    if data_origin == "real" and quality_status == "scenario_only":
        errors.append("Real records cannot use scenario_only quality_status")

    validation_status = record.get("validation_status")
    if not isinstance(validation_status, str) or not validation_status.strip():
        errors.append("validation_status is required")

    if data_origin == "synthetic":
        missing_synthetic = [
            field
            for field in OPTIONAL_SYNTHETIC_FIELDS
            if field not in record or record[field] is None
        ]
        if missing_synthetic:
            errors.append(
                "Synthetic provenance fields missing: "
                + ", ".join(missing_synthetic)
            )

        seed = record.get("random_seed")
        if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)):
            errors.append("random_seed must be an integer")

        if record.get("validation_status") not in {
            "synthetic_unvalidated",
            "scenario_only",
        }:
            errors.append(
                "Synthetic records must use synthetic_unvalidated "
                "or scenario_only validation_status"
            )

    if data_origin == "real":
        if record.get("validation_status") == "synthetic_unvalidated":
            errors.append("Real records cannot use synthetic_unvalidated")
        if record.get("validation_status") == "scenario_only":
            errors.append("Real records cannot use scenario_only")

    return {
        "valid": not errors,
        "errors": errors,
        "data_origin": data_origin,
    }


def validate_synthetic_storage_path(
    storage_path,
    root: Path | None = None,
) -> dict:
    if not isinstance(storage_path, (str, Path)):
        return {
            "valid": False,
            "reason": "storage_path must be a string or Path",
            "resolved_path": None,
        }

    project_root = (
        root
        or Path(__file__).resolve().parents[3]
    )
    synthetic_root = (
        project_root / "data" / "synthetic"
    ).resolve()

    candidate = Path(storage_path)
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        resolved = (project_root / candidate).resolve()

    try:
        resolved.relative_to(synthetic_root)
    except ValueError:
        return {
            "valid": False,
            "reason": "resolved path is outside data/synthetic/",
            "resolved_path": str(resolved),
        }

    return {
        "valid": True,
        "reason": "inside data/synthetic/",
        "resolved_path": str(resolved),
    }


def validate_synthetic_dataset(
    records: Iterable[Mapping],
) -> dict:
    record_list = list(records)
    if not record_list:
        return {
            "valid": False,
            "errors": ["Synthetic dataset has no records"],
            "record_count": 0,
        }

    errors = []
    valid_count = 0
    origins = set()
    for index, record in enumerate(record_list):
        result = validate_provenance(record)
        origins.add(record.get("data_origin"))
        if result["valid"]:
            valid_count += 1
        else:
            errors.extend(
                f"record {index}: {error}"
                for error in result["errors"]
            )

    if origins != {"synthetic"}:
        errors.append(
            "Synthetic dataset must contain synthetic records only"
        )

    for index, record in enumerate(record_list):
        storage_path = record.get("storage_path")
        if storage_path is None:
            errors.append(
                f"record {index}: storage_path is required "
                "for synthetic records"
            )
            continue
        try:
            storage = validate_synthetic_storage_path(
                storage_path,
            )
        except (TypeError, ValueError) as error:
            errors.append(
                f"record {index}: synthetic record storage_path "
                f"must be under data/synthetic/: {error}"
            )
            continue
        if not storage["valid"]:
            errors.append(
                f"record {index}: synthetic record storage_path "
                f"must be under data/synthetic/: "
                f"{storage['reason']}"
            )

    return {
        "valid": not errors,
        "errors": errors,
        "record_count": len(record_list),
        "valid_record_count": valid_count,
    }


def validate_real_synthetic_mixing(
    records: Iterable[Mapping],
    allow_explicit_mixing: bool = False,
) -> dict:
    record_list = list(records)
    origins = {
        record.get("data_origin")
        for record in record_list
    }
    if len(origins) <= 1:
        return {
            "valid": True,
            "mixed": False,
            "errors": [],
        }
    if allow_explicit_mixing:
        return {
            "valid": True,
            "mixed": True,
            "errors": [],
        }
    return {
        "valid": False,
        "mixed": True,
        "errors": [
            "Real and synthetic records cannot be mixed "
            "without explicit allow_explicit_mixing=True"
        ],
    }


def reproducible_seed(seed: int) -> dict:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer")

    numpy_random = np.random.default_rng(seed)
    python_random = random.Random(seed)
    return {
        "seed": seed,
        "numpy_sample": numpy_random.random(),
        "python_sample": python_random.random(),
    }


def synthetic_storage_path(
    filename: str,
    root: Path | None = None,
) -> Path:
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("filename is required")
    if "/" in filename or "\\" in filename:
        raise ValueError("filename must not contain directories")
    if not filename.lower().endswith((".csv", ".json")):
        raise ValueError("synthetic storage supports CSV or JSON only")

    project_root = root or Path(__file__).resolve().parents[3]
    return project_root / "data" / "synthetic" / filename
