from datetime import datetime

from fastapi import APIRouter, Query

from ..services.pachegaon_rainfall_service import (
    align_pachegaon_historical_rainfall,
)


router = APIRouter(
    prefix="/api/experimental/pachegaon",
    tags=["Experimental Pachegaon Rainfall"],
)


@router.get("/rainfall")
def pachegaon_historical_rainfall(
    observation_timestamp: datetime | None = Query(
        default=None,
    ),
):
    return align_pachegaon_historical_rainfall(
        observation_timestamp
    )
