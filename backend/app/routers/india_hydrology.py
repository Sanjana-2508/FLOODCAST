
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from ..services.india_hydrology_service import (
    TIMESTAMP_TIMEZONE_NOTE,
    TIMESTAMP_TIMEZONE_STATUS,
    get_all_indian_stations,
    get_indian_station,
    get_station_observations,
    get_india_data_summary,
    get_latest_station_observation,
)

from ..services.india_monitoring_service import get_station_monitoring

router = APIRouter(
    prefix="/api/india",
    tags=["Indian Hydrology"],
)


@router.get("/summary")
def india_data_summary():
    return get_india_data_summary()


@router.get("/stations")
def list_indian_stations(
    state: str | None = None,
    river: str | None = None,
    basin: str | None = None,
    source_type: str | None = None,
    measurement_type: str | None = None,
):
    stations = get_all_indian_stations(
        state=state,
        river=river,
        basin=basin,
        source_type=source_type,
        measurement_type=measurement_type,
    )

    return {
        "total": len(stations),
        "data_source": "CWC & NWIC Official State Partners",
        "dataset_period": "2021-2025",
        "stations": stations,
    }


@router.get("/stations/{station_id:path}/observations")
def station_observations(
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

    normalized_id = station_id.removeprefix("CWC:").strip()
    station = get_indian_station(normalized_id)
    result = get_station_observations(
        station_id=normalized_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    return {
        "station_id": normalized_id,
        "dataset_period": "2021-2025",
        "data_source": station.get("agency", "CWC") if station else "CWC",
        "source_type": station.get("source_type", "CWC") if station else "CWC",
        "measurement_type": station.get("measurement_type", "WATER_LEVEL") if station else "WATER_LEVEL",
        "unit": station.get("unit", "m") if station else "m",
        "measurement_convention": "unknown",
        "measurement_convention_status": "unverified",
        "validated_for_flood_decisions": False,
        **result,
    }


@router.get("/stations/{station_id:path}/latest")
def latest_station_observation(station_id: str):
    normalized_id = station_id.removeprefix("CWC:").strip()
    station = get_indian_station(normalized_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    observation = get_latest_station_observation(normalized_id)
    if observation is None:
        data_type = "historical_observation"
        freshness = "unavailable"
        live_data = False
        latest_observation = None
    else:
        from ..services.india_hydrology_service import (
            get_historical_data_status,
        )
        status = get_historical_data_status(
            observation["timestamp"]
        )
        data_type = status["data_type"]
        freshness = status["freshness"]
        live_data = status["live_data"]
        latest_observation = status["latest_observation"]

    return {
        "station_id": normalized_id,
        "data_source": station.get("agency", "CWC"),
        "source_type": station.get("source_type", "CWC"),
        "measurement_type": station.get("measurement_type", "WATER_LEVEL"),
        "unit": station.get("unit", "m"),
        "dataset_period": "2021-2025",
        "data_type": data_type,
        "freshness": freshness,
        "live_data": live_data,
        "latest_observation": latest_observation,
        "observation_availability": "available" if observation is not None else "unavailable",
        "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
        "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
        "measurement_convention": "unknown",
        "measurement_convention_status": "unverified",
        "validated_for_flood_decisions": False,
        "stale_after_days": 30,
        "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
        "data_classification": (
            "Historical latest available record; not live telemetry"
            if observation is not None
            else "Unavailable historical observation"
        ),
        "observation": observation,
    }


@router.get("/stations/{station_id:path}/monitoring")
def station_monitoring(station_id: str):
    normalized_id = station_id.removeprefix("CWC:").strip()
    result = get_station_monitoring(normalized_id)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    return result


@router.get("/stations/{station_id:path}")
def station_details(station_id: str):
    normalized_id = station_id.removeprefix("CWC:").strip()
    station = get_indian_station(normalized_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    return station
