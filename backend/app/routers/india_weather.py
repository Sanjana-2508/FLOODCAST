from fastapi import APIRouter, Query

from ..services.india_weather_service import get_india_weather


router = APIRouter(
    prefix="/api/india/weather",
    tags=["India Weather"],
)


@router.get("")
def india_weather(
    latitude: float = Query(..., ge=6.0, le=38.0),
    longitude: float = Query(..., ge=67.0, le=99.0),
):
    return get_india_weather(latitude, longitude)
