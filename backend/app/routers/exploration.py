from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ..services.basin_intelligence_service import (
    get_basin_overview,
    list_basin_summaries,
)
from ..services.hybrid_station_service import (
    get_hybrid_station_series,
    get_station_short_term_projections,
)
from ..services.india_rainfall_grid_service import get_india_imd_rainfall_grid
from ..services.scenario_simulator_service import (
    get_phase4c_scenarios_payload,
    run_hydrological_scenario_simulation,
)


router = APIRouter(tags=["Hydrological Exploration & Scenarios"])


class ScenarioSimulationRequest(BaseModel):
    basin_name: str = Field(..., min_length=1)
    station_id: str | None = None
    rainfall_mm_per_hour: float = Field(..., ge=0.0, le=200.0)
    baseline_discharge_m3s: float = Field(..., ge=0.0, le=100000.0)
    duration_hours: int = Field(48, ge=6, le=168)
    intensity_profile: Literal[
        "uniform",
        "monsoon_peak",
        "cloudburst_pulse",
        "receding",
    ] = "monsoon_peak"
    soil_saturation_factor: float = Field(0.55, ge=0.1, le=1.0)
    random_seed: int = Field(42001, ge=1, le=9999999)


@router.get("/api/experimental/rainfall/grid")
def india_imd_rainfall_grid(
    observation_date: date | None = None,
    period: Literal["daily", "monthly", "monsoon_jjas", "annual"] = "daily",
    month: int | None = Query(default=None, ge=1, le=12),
    step: int = Query(default=2, ge=1, le=4),
    include_estimated: bool = True,
    include_scenario_overlay: bool = False,
    year: int | None = None,
):
    if year is not None and not (1901 <= year <= 2100):
        raise HTTPException(
            status_code=400,
            detail="Year must be between 1901 and 2100.",
        )
    return get_india_imd_rainfall_grid(
        observation_date=observation_date,
        period=period,
        month=month,
        step=step,
        include_estimated=include_estimated,
        include_scenario_overlay=include_scenario_overlay,
        year=year,
    )


@router.get("/api/india/basins/summaries")
def india_basin_summaries():
    basins = list_basin_summaries()
    return {
        "total": len(basins),
        "basins": basins,
    }


@router.get("/api/india/basins/{basin_name}/overview")
def india_basin_overview(
    basin_name: str,
    period: Literal["daily", "monsoon_jjas", "annual"] = "monsoon_jjas",
    observation_date: date | None = None,
    year: int | None = None,
):
    if year is not None and not (1901 <= year <= 2100):
        raise HTTPException(
            status_code=400,
            detail="Year must be between 1901 and 2100.",
        )
    overview = get_basin_overview(
        basin_name=basin_name,
        period=period,
        observation_date=observation_date,
        year=year,
    )
    if overview is None:
        raise HTTPException(
            status_code=404,
            detail=f"Basin '{basin_name}' not found.",
        )
    return overview


@router.get("/api/experimental/hybrid/series")
def hybrid_station_series(
    source: Literal["CWC", "KWD"],
    station_id: str = Query(..., min_length=1),
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=120, ge=1, le=500),
    include_modelled: bool = True,
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(
            status_code=400,
            detail="Start date cannot be after end date.",
        )
    result = get_hybrid_station_series(
        source=source,
        station_id=station_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        include_modelled=include_modelled,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Station '{station_id}' not found for source '{source}'.",
        )
    return result


@router.get("/api/experimental/projections/station")
def station_short_term_projections(
    source: Literal["CWC", "KWD"],
    station_id: str = Query(..., min_length=1),
):
    result = get_station_short_term_projections(
        source=source,
        station_id=station_id,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"Station '{station_id}' not found for source '{source}'.",
        )
    return result


@router.get("/api/experimental/scenarios/phase4c")
def phase4c_synthetic_scenarios():
    return get_phase4c_scenarios_payload()


@router.post("/api/experimental/scenarios/simulate")
def simulate_hydrological_scenario(request: ScenarioSimulationRequest):
    return run_hydrological_scenario_simulation(
        basin_name=request.basin_name,
        rainfall_mm_per_hour=request.rainfall_mm_per_hour,
        baseline_discharge_m3s=request.baseline_discharge_m3s,
        duration_hours=request.duration_hours,
        intensity_profile=request.intensity_profile,
        soil_saturation_factor=request.soil_saturation_factor,
        random_seed=request.random_seed,
        station_id=request.station_id,
    )
