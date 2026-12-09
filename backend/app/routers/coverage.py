
from fastapi import APIRouter, HTTPException

from ..services.coverage_service import (
    get_dataset_coverage,
)

router = APIRouter(
    prefix="/api/coverage",
    tags=["Data Coverage"],
)


@router.get("/")
def dataset_coverage():
    """Get overall dataset and station coverage."""

    try:
        return get_dataset_coverage()

    except FileNotFoundError as error:
        raise HTTPException(
            status_code=500,
            detail=str(error),
        )
