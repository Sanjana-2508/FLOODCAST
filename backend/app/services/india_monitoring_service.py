
from fastapi import HTTPException

from .india_hydrology_service import (
    TIMESTAMP_TIMEZONE_NOTE,
    TIMESTAMP_TIMEZONE_STATUS,
    get_indian_station,
    get_latest_station_observation,
    get_historical_data_status,
    classify_cwc_reading,
)
from .india_weather_service import get_india_weather


def get_station_monitoring(station_id: str):
    station = get_indian_station(station_id)

    if station is None:
        return None

    observation = get_latest_station_observation(station_id)

    try:
        weather = get_india_weather(
            station["latitude"],
            station["longitude"],
        )
    except HTTPException:
        weather = {
            "status": "unavailable",
            "source": "Open-Meteo",
            "fetched_at": None,
            "current": {
                "time": None,
                "temperature_2m": None,
                "relative_humidity_2m": None,
                "precipitation": None,
                "wind_speed_10m": None,
            },
            "rainfall_accumulation": {
                "last_6_hours_mm": None,
                "last_24_hours_mm": None,
                "last_6h_mm": None,
                "last_24h_mm": None,
            },
        }

    status = get_historical_data_status(
        observation["timestamp"] if observation else None
    )
    reading_quality = classify_cwc_reading(
        raw_reading=observation.get("raw_reading") if observation else None,
        numeric_reading=observation.get("numeric_reading") if observation else None,
        quality_flag=observation.get("quality_flag") if observation else None,
    )

    agency_name = station.get("agency") or "Central Water Commission (CWC)"
    source_type = station.get("source_type") or "CWC"
    measurement_type = station.get("measurement_type") or "WATER_LEVEL"
    unit = station.get("unit") or ("m3/sec" if measurement_type == "DISCHARGE" else "m")

    return {
        "station": station,
        "river_observation": {
            "source": agency_name,
            "source_type": source_type,
            "measurement_type": measurement_type,
            "unit": unit,
            "classification": (
                "Historical latest available record; not live telemetry"
                if observation is not None
                else "Unavailable historical observation"
            ),
            "observation": observation,
            "data_type": status["data_type"],
            "freshness": status["freshness"],
            "live_data": status["live_data"],
            "latest_observation": status["latest_observation"],
            "observation_availability": "available" if observation is not None else "unavailable",
            "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
            "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
            "stale_after_days": 30,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
            **reading_quality,
        },
        "weather": weather,
        "monitoring_note": (
            "Weather conditions are provider-modelled estimates. "
            f"River readings are historical {agency_name} records and must not "
            "be interpreted as live flood measurements."
        ),
    }
