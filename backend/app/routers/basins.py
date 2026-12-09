
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/india/basins", tags=["India Basins"])

DATA_FILE = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "processed"
    / "india"
    / "basin_boundaries_wgs84.geojson"
)


@router.get("")
def get_indian_basins():
    if not DATA_FILE.exists():
        raise HTTPException(
            status_code=503,
            detail="India basin boundary dataset is unavailable.",
        )

    try:
        with DATA_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)

        features = data.get("features", [])

        return {
            "source": "Central Water Commission",
            "crs": "EPSG:4326",
            "total_basins": len(features),
            "basins": features,
        }
    except (OSError, json.JSONDecodeError):
        raise HTTPException(
            status_code=500,
            detail="Unable to read India basin boundary dataset.",
        )
