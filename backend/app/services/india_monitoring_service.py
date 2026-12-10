
from .india_hydrology_service import (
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

    weather = get_india_weather(
        station["latitude"],
        station["longitude"],
    )

    status = get_historical_data_status(
        observation["timestamp"] if observation else None
    )
    reading_quality = classify_cwc_reading(
        raw_reading=observation.get("raw_reading") if observation else None,
        numeric_reading=observation.get("numeric_reading") if observation else None,
        quality_flag=observation.get("quality_flag") if observation else None,
    )

    return {
        "station": station,
        "river_observation": {
            "source": "Central Water Commission (CWC)",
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
            "stale_after_days": 30,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
            **reading_quality,
        },
        "weather": weather,
        "monitoring_note": (
            "Weather conditions are provider-modelled estimates. "
            "River readings are historical CWC records and must not "
            "be interpreted as live flood measurements."
        ),
    }
