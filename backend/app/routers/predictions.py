
from datetime import date

from fastapi import APIRouter, HTTPException

from ..services.prediction_service import generate_predictions


router = APIRouter(
    prefix="/api/predictions",
    tags=["Discharge Predictions"],
)


@router.get("/")
def get_predictions(
    station_id: str = None,
    start_date: date = None,
    end_date: date = None,
):
    """Get predicted daily peak river discharge."""

    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="Start date cannot be after end date.",
        )

    try:
        predictions = generate_predictions(
            station_id=station_id,
            start_date=str(start_date) if start_date else None,
            end_date=str(end_date) if end_date else None,
        )

        # Give predicted discharge an explicit field name.
        for prediction in predictions:
            prediction["predicted_discharge_cfs"] = prediction.pop(
                "discharge_cfs"
            )

        return {
            "total_predictions": len(predictions),
            "station_id": station_id,
            "unit": "cfs",
            "data_source": "synthetic",
            "predictions": predictions,
        }

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        )
