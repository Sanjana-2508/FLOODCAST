
from .india_hydrology_service import (
    get_indian_station,
    get_latest_station_observation,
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

    return {
        "station": station,
        "river_observation": {
            "source": "Central Water Commission (CWC)",
            "classification": "Historical latest available record; not live telemetry",
            "observation": observation,
        },
        "weather": weather,
        "monitoring_note": (
            "Weather conditions are provider-modelled estimates. "
            "River readings are historical CWC records and must not "
            "be interpreted as live flood measurements."
        ),
    }
