
from datetime import date

from fastapi import APIRouter, HTTPException

router = APIRouter(
    prefix="/api/predictions",
    tags=["Discharge Predictions"],
)


@router.get("/status")
def get_prediction_status():
    """Return machine-readable status of operational flood warnings without failing."""

    return {
        "endpoint": "/api/predictions/",
        "http_gate_status": 503,
        "operational_warnings_available": False,
        "experimental_simulator_available": True,
        "status": "gated_unvalidated",
        "data_type": "synthetic_development",
        "freshness": "unavailable",
        "live_data": False,
        "message": (
            "Operational flood warnings are gated until CWC measurement "
            "conventions and validated Indian flood-warning thresholds are available. "
            "Experimental scenario simulations remain active independently."
        ),
    }


@router.get("/")
def get_predictions(
    station_id: str = None,
    start_date: date = None,
    end_date: date = None,
):
    """Synthetic development predictions are not an India flood prediction service."""

    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="Start date cannot be after end date.",
        )

    raise HTTPException(
        status_code=503,
        detail={
            "status": "unavailable",
            "data_type": "synthetic_development",
            "freshness": "unavailable",
            "live_data": False,
            "message": (
                "This endpoint is unavailable. Its former data and model "
                "were synthetic and are not an India flood prediction."
            ),
        },
    )
