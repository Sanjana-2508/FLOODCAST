import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from app.experiments.pachegaon_forecast import (
    PACHEGAON_INPUT,
    PACHEGAON_STATION,
    core_eligibility,
    load_pachegaon_observations,
)
from app.services.pachegaon_rainfall_service import (
    get_pachegaon_historical_rainfall_status,
)


STALE_AFTER_DAYS = 30
EXPERIMENTAL_STATION_ID = (
    "GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR"
)


def _freshness(
    observation_timestamp: pd.Timestamp,
    generation_timestamp: datetime,
) -> str:
    generation = pd.Timestamp(generation_timestamp)
    if observation_timestamp.tzinfo is not None:
        observation_timestamp = observation_timestamp.tz_localize(None)
    if generation.tzinfo is not None:
        generation = generation.tz_localize(None)
    age = generation - observation_timestamp
    if pd.isna(age):
        return "unavailable"
    if age < timedelta(0):
        return "future_timestamp"
    if age <= timedelta(days=STALE_AFTER_DAYS):
        return "fresh"
    return "stale"


def build_pachegaon_experimental_forecast(
    frame: pd.DataFrame | None = None,
    generation_timestamp: datetime | None = None,
) -> dict:
    generation = generation_timestamp or datetime.now(timezone.utc)
    if frame is None:
        frame = load_pachegaon_observations(PACHEGAON_INPUT)

    frame = frame.loc[
        frame["station"].astype(str).str.strip() == PACHEGAON_STATION
    ].copy()
    eligibility = core_eligibility(frame)
    eligible = frame.loc[eligibility].copy()
    eligible = eligible.sort_values(
        ["timestamp", "source_row"],
    )

    base = {
        "station_id": EXPERIMENTAL_STATION_ID,
        "station": PACHEGAON_STATION,
        "basin": "Godavari",
        "forecast_generation_timestamp": (
            generation.isoformat()
        ),
        "forecast_method": "last_observation_persistence",
        "experimental_status": "experimental_not_for_flood_warnings",
        "measurement_convention": "unknown",
        "measurement_convention_status": "unverified",
        "validated_for_flood_decisions": False,
        "rainfall_inputs": get_pachegaon_historical_rainfall_status(
            observation_timestamp=generation
        ),
        "limitations": [
            "Persistence is a reference baseline, not a validated flood prediction model",
            "The CWC water-level measurement convention is unverified",
            "No authoritative flood thresholds or warning levels are used",
            "No rainfall observations are aligned with Pachegaon in the local dataset",
            "No flood probabilities or flood-risk categories are estimated",
        ],
    }

    if eligible.empty:
        base.update({
            "status": "unavailable",
            "latest_observed_water_level": None,
            "latest_observation_timestamp": None,
            "observation_source_row": None,
            "observation_quality_flag": None,
            "data_freshness": "unavailable",
            "forecasts": [],
            "reason": "No eligible finite, nonnegative, nonduplicate Pachegaon observation is available",
        })
        return base

    latest = eligible.iloc[-1]
    observation_timestamp = pd.Timestamp(latest["timestamp"])
    numeric = latest["numeric_reading"]
    if (
        pd.isna(numeric)
        or not isinstance(numeric, (int, float))
        or not math.isfinite(float(numeric))
        or float(numeric) < 0
    ):
        base.update({
            "status": "unavailable",
            "latest_observed_water_level": None,
            "latest_observation_timestamp": (
                observation_timestamp.isoformat()
                if not pd.isna(observation_timestamp)
                else None
            ),
            "observation_source_row": (
                int(latest["source_row"])
                if not pd.isna(latest["source_row"])
                else None
            ),
            "observation_quality_flag": str(
                latest["quality_flag"]
            ),
            "data_freshness": "unavailable",
            "forecasts": [],
            "reason": "Latest observation is invalid or non-finite",
        })
        return base

    freshness = _freshness(
        observation_timestamp,
        generation,
    )
    if freshness != "fresh":
        base.update({
            "status": "unavailable",
            "latest_observed_water_level": float(numeric),
            "latest_observation_timestamp": (
                observation_timestamp.isoformat()
            ),
            "observation_source_row": (
                int(latest["source_row"])
                if not pd.isna(latest["source_row"])
                else None
            ),
            "observation_quality_flag": str(
                latest["quality_flag"]
            ),
            "data_freshness": freshness,
            "forecasts": [],
            "reason": (
                f"Latest observation is {freshness}; experimental "
                f"forecasts require observations no older than "
                f"{STALE_AFTER_DAYS} days"
            ),
        })
        return base

    forecasts = []
    latest_level = float(numeric)
    for horizon_minutes in (60, 360, 1440):
        target_timestamp = observation_timestamp + pd.Timedelta(
            minutes=horizon_minutes
        )
        forecasts.append({
            "horizon": (
                "1h"
                if horizon_minutes == 60
                else "6h"
                if horizon_minutes == 360
                else "24h"
            ),
            "horizon_minutes": horizon_minutes,
            "forecast_timestamp": target_timestamp.isoformat(),
            "forecast_water_level": latest_level,
            "predicted_change": 0.0,
            "uncertainty": "No uncertainty estimate is available",
        })

    base.update({
        "status": "available",
        "latest_observed_water_level": latest_level,
        "latest_observation_timestamp": (
            observation_timestamp.isoformat()
        ),
        "observation_source_row": (
            int(latest["source_row"])
            if not pd.isna(latest["source_row"])
            else None
        ),
        "observation_quality_flag": str(latest["quality_flag"]),
        "data_freshness": freshness,
        "forecasts": forecasts,
    })
    return base
