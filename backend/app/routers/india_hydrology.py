
from datetime import date

from fastapi import APIRouter, HTTPException, Query

from ..services.india_hydrology_service import (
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
):
    stations = get_all_indian_stations(state, river)

    return {
        "total": len(stations),
        "data_source": "CWC",
        "dataset_period": "2021-2025",
        "stations": stations,
    }


@router.get("/stations/{station_id}/observations")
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

    result = get_station_observations(
        station_id=station_id,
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
        "station_id": station_id,
        "dataset_period": "2021-2025",
        "data_source": "CWC",
        "measurement_convention": "unknown",
        "measurement_convention_status": "unverified",
        "validated_for_flood_decisions": False,
        **result,
    }

@router.get("/stations/{station_id}/latest")
def latest_station_observation(station_id: str):
    station = get_indian_station(station_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    observation = get_latest_station_observation(station_id)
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
        "station_id": station_id,
        "data_source": "CWC",
        "dataset_period": "2021-2025",
        "data_type": data_type,
        "freshness": freshness,
        "live_data": live_data,
        "latest_observation": latest_observation,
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

@router.get("/stations/{station_id}/monitoring")
def station_monitoring(station_id: str):
    result = get_station_monitoring(station_id)

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    return result

@router.get("/stations/{station_id}")
def station_details(station_id: str):
    station = get_indian_station(station_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Indian hydrology station not found.",
        )

    return station
