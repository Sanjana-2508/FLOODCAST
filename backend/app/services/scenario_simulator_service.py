import csv
from datetime import datetime, timedelta, timezone
import math
from pathlib import Path
import random

from app.services.basin_intelligence_service import get_basin_overview
from app.services.synthetic_rainfall_analysis import (
    SCENARIO_IDS,
    analyze_all_synthetic_scenarios,
)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SYNTHETIC_DIR = PROJECT_ROOT / "data" / "synthetic"


def get_phase4c_scenarios_payload() -> dict:
    analysis = analyze_all_synthetic_scenarios(PROJECT_ROOT)
    series: dict[str, list[dict]] = {}

    for scenario_id in SCENARIO_IDS:
        csv_path = SYNTHETIC_DIR / f"{scenario_id}_hourly_rainfall.csv"
        rows = []
        if csv_path.exists():
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    try:
                        val = float(row["numeric_value"])
                    except (TypeError, ValueError):
                        continue
                    rows.append({
                        "timestamp": row["timestamp"],
                        "rainfall_mm": val,
                        "data_origin": row["data_origin"],
                        "scenario_id": row["scenario_id"],
                        "random_seed": int(row["random_seed"]),
                        "assumptions": row["assumptions"],
                    })
        series[scenario_id] = rows

    return {
        **analysis,
        "data_origin": "synthetic",
        "validation_status": "scenario_only",
        "series": series,
    }


def _profile_multiplier(
    hour: int,
    duration: int,
    profile: str,
) -> float:
    if duration <= 1:
        return 1.0
    progress = hour / max(1, duration - 1)
    if profile == "uniform":
        return 1.0
    if profile == "monsoon_peak":
        return 0.35 + 1.3 * math.sin(math.pi * progress)
    if profile == "cloudburst_pulse":
        center = 0.35
        return 0.25 + 2.1 * math.exp(-((progress - center) ** 2) / 0.018)
    if profile == "receding":
        return max(0.15, 1.55 * (1.0 - 0.78 * progress))
    return 1.0


def run_hydrological_scenario_simulation(
    basin_name: str,
    rainfall_mm_per_hour: float,
    baseline_discharge_m3s: float,
    duration_hours: int,
    intensity_profile: str = "monsoon_peak",
    soil_saturation_factor: float = 0.55,
    random_seed: int = 42001,
    station_id: str | None = None,
) -> dict:
    rng = random.Random(random_seed)
    basin_info = get_basin_overview(basin_name)
    area_sqkm = (
        float(basin_info["basin"]["area_sqkm"])
        if basin_info and basin_info["basin"].get("area_sqkm")
        else 50000.0
    )

    # Effective contributing sub-catchment scaling so simulated responses stay physically plausible
    effective_catchment_km2 = min(max(area_sqkm * 0.04, 250.0), 4500.0)
    runoff_coeff = min(0.88, max(0.18, 0.22 + 0.58 * soil_saturation_factor))
    recession = 0.86

    start_ts = datetime(2026, 7, 1, 0, 0, tzinfo=timezone.utc)
    cumulative_rainfall = 0.0
    storage_discharge = max(0.0, baseline_discharge_m3s)
    baseflow = max(0.0, baseline_discharge_m3s)

    timeline = []
    peak_discharge = storage_discharge
    peak_rainfall = 0.0
    time_to_peak_hour = 0

    for hour in range(duration_hours):
        mult = _profile_multiplier(hour, duration_hours, intensity_profile)
        jitter = rng.uniform(0.92, 1.08)
        rain = round(max(0.0, rainfall_mm_per_hour * mult * jitter), 2)
        cumulative_rainfall = round(cumulative_rainfall + rain, 2)
        peak_rainfall = max(peak_rainfall, rain)

        # Convert mm/hr over effective sub-catchment km2 -> m3/s direct runoff impulse
        # 1 mm over 1 km2 in 1 hour = 1000 m3 / 3600 s = 0.2778 m3/s
        runoff_impulse_m3s = rain * effective_catchment_km2 * 0.2778 * runoff_coeff
        excess_flow = max(0.0, storage_discharge - baseflow)
        excess_flow = recession * excess_flow + (1.0 - recession) * runoff_impulse_m3s
        simulated_discharge = round(baseflow + excess_flow, 2)
        storage_discharge = simulated_discharge

        # Illustrative relative stage rise index (meters above scenario baseline, not an official gauge datum)
        stage_index_m = round(0.18 * math.sqrt(max(0.0, simulated_discharge - baseflow)), 3)

        if simulated_discharge >= peak_discharge:
            peak_discharge = simulated_discharge
            time_to_peak_hour = hour + 1

        timeline.append({
            "hour": hour + 1,
            "timestamp": (start_ts + timedelta(hours=hour)).isoformat(),
            "rainfall_mm": rain,
            "cumulative_rainfall_mm": cumulative_rainfall,
            "simulated_discharge_m3s": simulated_discharge,
            "simulated_stage_rise_m": stage_index_m,
            "data_origin": "scenario",
        })

    increase_pct = (
        round(((peak_discharge - baseflow) / baseflow) * 100.0, 2)
        if baseflow > 0
        else None
    )

    historical_context = None
    if basin_info:
        historical_context = {
            "basin_name": basin_info["basin"]["name"],
            "basin_area_sqkm": basin_info["basin"]["area_sqkm"],
            "cwc_station_count": basin_info["stations"]["cwc_count"],
            "kwd_station_count": basin_info["stations"]["kwd_count"],
            "imd_2024_monsoon_mean_mm": basin_info["imd_rainfall_2024"].get("mean_rainfall_mm"),
            "imd_2024_monsoon_max_mm": basin_info["imd_rainfall_2024"].get("max_rainfall_mm"),
            "selected_station_id": station_id,
            "data_origin": "real",
        }

    return {
        "status": "available",
        "data_origin": "scenario",
        "experimental_status": "scenario_simulation_not_operational_prediction",
        "operational_warning": False,
        "validated_for_flood_decisions": False,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "parameters": {
            "basin_name": basin_name,
            "station_id": station_id,
            "rainfall_mm_per_hour": rainfall_mm_per_hour,
            "baseline_discharge_m3s": baseline_discharge_m3s,
            "duration_hours": duration_hours,
            "intensity_profile": intensity_profile,
            "soil_saturation_factor": soil_saturation_factor,
            "random_seed": random_seed,
        },
        "summary": {
            "total_rainfall_mm": cumulative_rainfall,
            "peak_rainfall_mm_hr": round(peak_rainfall, 2),
            "baseline_discharge_m3s": round(baseflow, 2),
            "peak_simulated_discharge_m3s": round(peak_discharge, 2),
            "discharge_increase_pct": increase_pct,
            "time_to_peak_hour": time_to_peak_hour,
            "effective_runoff_coefficient": round(runoff_coeff, 3),
        },
        "historical_context": historical_context,
        "timeline": timeline,
        "assumptions": [
            f"Deterministic linear-reservoir routing (recession={recession}) with runoff coefficient={round(runoff_coeff, 3)}.",
            f"Effective contributing sub-catchment area scaled to {round(effective_catchment_km2, 1)} km².",
            "Reproducible seeded perturbation (±8%) around the selected temporal hyetograph profile.",
        ],
        "limitations": [
            "Synthetic scenario simulation only; NOT a validated flood forecast or operational warning.",
            "Does not use official CWC warning/danger/HFL thresholds or verified river-gauge datums.",
            "Production /api/predictions/ remains disabled (HTTP 503).",
        ],
    }
