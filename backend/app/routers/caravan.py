from fastapi import APIRouter, HTTPException

from ..services.caravan_service import (
    get_basins,
    get_basin_forecast,
)


router = APIRouter(
    prefix="/api/caravan",
    tags=["Caravan Flood Intelligence"],
)


@router.get("/basins")
def list_basins():
    """List supported Caravan CAMELS-US catchments."""
    try:
        basins = get_basins()
        return {
            "total_basins": len(basins),
            "data_source": "Caravan v1.2 CAMELS-US",
            "basins": basins,
        }
    except FileNotFoundError as error:
        raise HTTPException(status_code=500, detail=str(error))


@router.get("/basins/{basin_id}/forecast")
def basin_forecast(basin_id: str):
    """Generate an experimental one-day-ahead historical prediction."""
    try:
        return get_basin_forecast(basin_id)

    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))

    except FileNotFoundError as error:
        raise HTTPException(status_code=500, detail=str(error))
