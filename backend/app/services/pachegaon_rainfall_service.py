import math
from datetime import datetime

import pandas as pd
from app.services.imd_real_rainfall_service import (
    load_pachegaon_imd_rainfall,
)


PACHEGAON_STATION_ID = (
    "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR"
)


def validate_historical_rainfall_value(value) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(float(value)) and float(value) >= 0
    if isinstance(value, str):
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return False
        return math.isfinite(parsed) and parsed >= 0
    return False


def get_pachegaon_historical_rainfall_status(
    observation_timestamp: datetime | None = None,
) -> dict:
    loaded = load_pachegaon_imd_rainfall()
    requested_timestamp = (
        observation_timestamp.isoformat()
        if observation_timestamp is not None
        else None
    )
    if loaded["status"] != "available":
        return {
            "status": "unavailable",
            "station_id": PACHEGAON_STATION_ID,
            "station": "Pachegaon",
            "basin": "Godavari",
            "spatial_coverage": "unavailable",
            "data_type": "historical_observed_gridded_rainfall",
            "units": None,
            "observation_timestamp": requested_timestamp,
            "observations": [],
            "source": loaded.get("source"),
            "source_reference": loaded.get("source_reference"),
            "used_in_forecast": False,
            "reason": (
                "No valid Pachegaon-nearest-grid rainfall "
                "observation is available."
            ),
            "missing": [
                "Valid Pachegaon-nearest-grid rainfall source rows",
                "Longer timestamp coverage",
            ],
            "limitations": [
                "Open-Meteo precipitation is provider-modelled weather",
                "CAMELS US precipitation is unrelated to Pachegaon",
                "No rainfall values are interpolated or fabricated",
            ],
            "issues": loaded.get("issues", []),
        }

    observations = loaded["observations"]
    if observation_timestamp is None:
        return {
            "status": "available",
            "station_id": PACHEGAON_STATION_ID,
            "station": "Pachegaon",
            "basin": "Godavari",
            "spatial_coverage": "nearest 0.25 degree IMD grid point",
            "data_type": "historical_observed_gridded_rainfall",
            "units": "mm",
            "observation_timestamp": None,
            "observations": observations,
            "source": loaded["source"],
            "source_reference": loaded["source_reference"],
            "download_reference": loaded["download_reference"],
            "grid_station_id": loaded["grid_station_id"],
            "nearest_grid_coordinates":
                loaded["nearest_grid_coordinates"],
            "alignment": loaded["alignment"],
            "cadence": loaded["cadence"],
            "used_in_forecast": False,
            "limitations": [
                "This is a gridded observation, not a Pachegaon rain-gauge observation",
                "No rainfall values are interpolated or filled",
                "Open-Meteo values are not used",
            ],
            "issues": [],
        }

    timestamp = pd.Timestamp(observation_timestamp)
    if pd.isna(timestamp):
        return {
            "status": "unavailable",
            "station_id": PACHEGAON_STATION_ID,
            "station": "Pachegaon",
            "basin": "Godavari",
            "spatial_coverage": "nearest 0.25 degree IMD grid point",
            "data_type": "historical_observed_gridded_rainfall",
            "units": "mm",
            "observation_timestamp": None,
            "observations": [],
            "source": loaded["source"],
            "source_reference": loaded["source_reference"],
            "used_in_forecast": False,
            "reason": "Rainfall alignment timestamp is missing or invalid",
            "issues": [],
        }

    requested_date = timestamp.normalize()
    matched = [
        observation
        for observation in observations
        if pd.Timestamp(
            observation["timestamp"]
        ).normalize() == requested_date
    ]
    if not matched:
        return {
            "status": "unavailable",
            "station_id": PACHEGAON_STATION_ID,
            "station": "Pachegaon",
            "basin": "Godavari",
            "spatial_coverage": "nearest 0.25 degree IMD grid point",
            "data_type": "historical_observed_gridded_rainfall",
            "units": "mm",
            "observation_timestamp": requested_timestamp,
            "observations": [],
            "source": loaded["source"],
            "source_reference": loaded["source_reference"],
            "download_reference": loaded["download_reference"],
            "grid_station_id": loaded["grid_station_id"],
            "alignment": loaded["alignment"],
            "cadence": loaded["cadence"],
            "used_in_forecast": False,
            "reason": (
                "No exact daily IMD rainfall observation "
                "exists for the requested calendar date"
            ),
            "coverage": "2024-01-01 through 2024-12-31",
            "issues": [],
        }

    return {
        "status": "available",
        "station_id": PACHEGAON_STATION_ID,
        "station": "Pachegaon",
        "basin": "Godavari",
        "spatial_coverage": "nearest 0.25 degree IMD grid point",
        "data_type": "historical_observed_gridded_rainfall",
        "units": "mm",
        "observation_timestamp": requested_timestamp,
        "observations": matched,
        "source": loaded["source"],
        "source_reference": loaded["source_reference"],
        "download_reference": loaded["download_reference"],
        "grid_station_id": loaded["grid_station_id"],
        "alignment": loaded["alignment"],
        "cadence": loaded["cadence"],
        "used_in_forecast": False,
        "limitations": [
            "This is a gridded observation, not a Pachegaon rain-gauge observation",
            "No rainfall values are interpolated or filled",
        ],
        "issues": [],
    }


def align_pachegaon_historical_rainfall(
    observation_timestamp: datetime | None,
) -> dict:
    if observation_timestamp is None:
        return {
            "status": "unavailable",
            "station_id": PACHEGAON_STATION_ID,
            "station": "Pachegaon",
            "basin": "Godavari",
            "spatial_coverage":
                "nearest 0.25 degree IMD grid point",
            "data_type":
                "historical_observed_gridded_rainfall",
            "units": "mm",
            "observation_timestamp": None,
            "observations": [],
            "used_in_forecast": False,
            "reason":
                "A timestamp is required for exact daily rainfall alignment",
            "issues": [],
        }

    timestamp = pd.Timestamp(observation_timestamp)
    if pd.isna(timestamp):
        status = get_pachegaon_historical_rainfall_status()
        status["reason"] = "Rainfall alignment timestamp is missing or invalid"
        status["observation_timestamp"] = None
        return status

    return get_pachegaon_historical_rainfall_status(
        observation_timestamp=observation_timestamp,
    )
