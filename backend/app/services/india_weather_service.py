from datetime import datetime, timezone

import httpx
from fastapi import HTTPException


OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"


def get_india_weather(latitude: float, longitude: float):
    """Fetch current modelled weather and hourly forecasts for an Indian location."""

    if not (6.0 <= latitude <= 38.0):
        raise HTTPException(
            status_code=400,
            detail="Latitude is outside the supported India coverage area.",
        )

    if not (67.0 <= longitude <= 99.0):
        raise HTTPException(
            status_code=400,
            detail="Longitude is outside the supported India coverage area.",
        )

    parameters = {
        "latitude": latitude,
        "longitude": longitude,
        "current": (
            "temperature_2m,"
            "relative_humidity_2m,"
            "precipitation,"
            "wind_speed_10m"
        ),
        "hourly": (
            "precipitation,"
            "temperature_2m,"
            "relative_humidity_2m,"
            "wind_speed_10m,"
            "soil_moisture_0_to_7cm"
        ),
        "past_days": 2,
        "forecast_days": 7,
        "timezone": "Asia/Kolkata",
    }

    try:
        response = httpx.get(
            OPEN_METEO_URL,
            params=parameters,
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()

    except httpx.TimeoutException:
        raise HTTPException(
            status_code=504,
            detail="Weather provider request timed out.",
        )

    except httpx.HTTPStatusError:
        raise HTTPException(
            status_code=502,
            detail="Weather provider returned an unsuccessful response.",
        )

    except (httpx.RequestError, ValueError):
        raise HTTPException(
            status_code=502,
            detail="Unable to retrieve weather data.",
        )

    hourly = data.get("hourly") or {}
    hourly_times = hourly.get("time") or []
    rainfall_values = hourly.get("precipitation") or []
    current_time = (data.get("current") or {}).get("time")

    cutoff_index = -1

    if current_time:
        for index, hour in enumerate(hourly_times):
            if hour <= current_time:
                cutoff_index = index
            else:
                break

    def rainfall_total(hours):
        values = [
            float(v)
            for v in rainfall_values[max(0, cutoff_index - hours + 1):cutoff_index + 1]
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        ]
        if not values:
            return None
        return round(sum(values), 2)

    rainfall_accumulation = {
        "last_6_hours_mm": (
            rainfall_total(6) if cutoff_index >= 0 else None
        ),
        "last_24_hours_mm": (
            rainfall_total(24) if cutoff_index >= 0 else None
        ),
        "last_6h_mm": (
            rainfall_total(6) if cutoff_index >= 0 else None
        ),
        "last_24h_mm": (
            rainfall_total(24) if cutoff_index >= 0 else None
        ),
    }

    hourly_available = bool(hourly_times and rainfall_values)
    accumulation_aliases = {
        "last_6h_mm": rainfall_accumulation["last_6_hours_mm"],
        "last_24h_mm": rainfall_accumulation["last_24_hours_mm"],
    }

    return {
        "location": {
            "latitude": data.get("latitude"),
            "longitude": data.get("longitude"),
            "timezone": data.get("timezone"),
        },
        "source": "Open-Meteo",
        "source_url": OPEN_METEO_URL,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "data_type": "provider_modelled_weather",
        "freshness": "available_forecast" if hourly_available else "unavailable",
        "availability": "available" if hourly_available else "unavailable",
        "data_classification": {
            "current": "Provider modelled current conditions; not a local station observation",
            "hourly": "Historical and forecast weather estimates",
        },
        "current": data.get("current"),
        "rainfall_accumulation": rainfall_accumulation,
        "rainfall_accumulation_aliases": accumulation_aliases,
        # Compatibility fields for existing frontend API type names.
        **accumulation_aliases,
        "hourly": data.get("hourly"),
        "hourly_units": data.get("hourly_units"),
    }
