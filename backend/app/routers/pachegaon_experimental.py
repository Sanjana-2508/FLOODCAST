from fastapi import APIRouter

from ..services.pachegaon_experimental_service import (
    build_pachegaon_experimental_forecast,
)


router = APIRouter(
    prefix="/api/experimental/pachegaon",
    tags=["Experimental Pachegaon Forecast"],
)


@router.get("/forecast")
def pachegaon_experimental_forecast():
    return build_pachegaon_experimental_forecast()
