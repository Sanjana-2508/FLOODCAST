
from fastapi import APIRouter, HTTPException, Query

from ..services.station_service import (
    get_all_stations,
    get_station_by_id,
)

from datetime import date

from ..services.station_service import get_nearby_stations
from ..services.station_service import search_stations
from ..services.observation_service import get_station_observations

router = APIRouter(
    prefix="/api/stations",
    tags=["Stations"],
)


@router.get("/")
def list_stations():
    """Get all registered river stations."""

    stations = get_all_stations()

    return {
        "total": len(stations),
        "stations": stations,
    }

@router.get("/nearby")
def nearby_stations(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(100, gt=0, le=20000),
):
    """Find nearby river stations."""

    stations = get_nearby_stations(
        latitude,
        longitude,
        radius_km,
    )

    return {
        "total": len(stations),
        "search_location": {
            "latitude": latitude,
            "longitude": longitude,
        },
        "radius_km": radius_km,
        "stations": stations,
    }


@router.get("/search")
def search_station_records(
    q: str = Query(..., min_length=1),
):
    """Search stations by ID, name, state or river."""

    stations = search_stations(q)

    return {
        "query": q,
        "total": len(stations),
        "stations": stations,
    }


@router.get("/{station_id}/observations")
def station_observations(
    station_id: str,
    start_date: date = None,
    end_date: date = None,
    dataset: str = Query("train", pattern="^(train|test|both)$"),
):
    """Get historical observations for a river station."""

    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="Start date cannot be after end date.",
        )

    try:
        observations = get_station_observations(
            station_id=station_id,
            start_date=str(start_date) if start_date else None,
            end_date=str(end_date) if end_date else None,
            dataset=dataset,
        )

    except FileNotFoundError as error:
        raise HTTPException(status_code=500, detail=str(error))

    return {
        "station_id": station_id,
        "dataset": dataset,
        "total_records": len(observations),
        "observations": observations,
    }

@router.get("/{station_id}")
def station_details(station_id: str):
    """Get details of a specific station."""

    station = get_station_by_id(station_id)

    if station is None:
        raise HTTPException(
            status_code=404,
            detail="Station not found",
        )

    return station
