from datetime import date

from fastapi import APIRouter, HTTPException, Query

from ..services.karnataka_discharge_service import (
    get_discharge_summary,
    get_discharge_stations,
    get_discharge_station,
    get_discharge_station_status,
    get_discharge_observations,
    get_discharge_conflicts,
)

from ..services.india_weather_service import get_india_weather

router = APIRouter(
    prefix="/api/india/discharge",
    tags=["Karnataka Discharge"],
)


@router.get("/summary")
def discharge_summary():
    return get_discharge_summary()


@router.get("/stations")
def list_discharge_stations(
    state: str | None = None,
    station_type: str | None = None,
):
    stations = get_discharge_stations(state, station_type)

    return {
        "total": len(stations),
        "data_source": "Karnataka Water Department",
        "measurement_unit": "m3/sec",
        "stations": stations,
    }


@router.get("/stations/{station_id:path}/weather")
def discharge_station_weather(station_id: str):
    normalized_id = station_id.removeprefix("KWD:").strip()
    station = get_discharge_station(normalized_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Discharge station not found.",
        )

    weather = get_india_weather(
        float(station["latitude"]),
        float(station["longitude"]),
    )

    return {
        "station_id": normalized_id,
        "data_source": "Open-Meteo",
        "data_classification": (
            "Provider-modelled weather estimates; "
            "not local station observations."
        ),
        "weather": weather,
    }


@router.get("/stations/{station_id:path}/observations")
def station_discharge_observations(
    station_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="Start date cannot be after end date.",
        )

    normalized_id = station_id.removeprefix("KWD:").strip()
    result = get_discharge_observations(
        normalized_id,
        start_date,
        end_date,
        limit,
        offset,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Discharge station not found.",
        )

    return {
        "station_id": normalized_id,
        "measurement": "River water discharge",
        "unit": "m3/sec",
        "data_source": "Karnataka Water Department",
        **result,
    }


@router.get("/stations/{station_id:path}")
def discharge_station_details(station_id: str):
    normalized_id = station_id.removeprefix("KWD:").strip()
    station = get_discharge_station(normalized_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Discharge station not found.",
        )
    status = get_discharge_station_status(normalized_id)
    return {
        **station,
        "data_type": status["data_type"],
        "freshness": status["freshness"],
        "live_data": status["live_data"],
        "latest_observation": status["latest_observation"],
        "latest_value": status["latest_value"],
        "latest_quality_flag": status["latest_quality_flag"],
        "unit": status["unit"],
        "availability": "station_metadata_available",
        "station_metadata": status["station_metadata"],
        "observation_availability": status["observation_availability"],
        "stale_after_days": status["stale_after_days"],
        "stale_rule": status["stale_rule"],
    }


@router.get("/conflicts")
def discharge_conflicts(
    station_id: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    return get_discharge_conflicts(
        station_id,
        limit,
        offset,
    )
