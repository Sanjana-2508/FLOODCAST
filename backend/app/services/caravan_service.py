from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[3]

DATA_DIR = ROOT / "data" / "processed" / "caravan_us_v1_2"
TIMESERIES_DIR = DATA_DIR / "timeseries"
ATTRIBUTES_FILE = DATA_DIR / "attributes.parquet"

MODEL_FILE = ROOT / "backend" / "models" / "caravan_nextday_model.joblib"

FEATURES = [
    "flow_current",
    "flow_mean_7",
    "flow_mean_30",
    "flow_max_7",
    "precip_current",
    "precip_sum_3",
    "precip_sum_7",
    "temperature_current",
    "temperature_mean_7",
    "soil_water_current",
    "soil_water_mean_7",
    "snow_current",
    "area_km2",
    "elevation_m",
    "slope_deg",
]


@lru_cache(maxsize=1)
def load_resources():
    if not MODEL_FILE.exists():
        raise FileNotFoundError(f"Caravan model not found: {MODEL_FILE}")

    if not ATTRIBUTES_FILE.exists():
        raise FileNotFoundError(
            f"Caravan attributes not found: {ATTRIBUTES_FILE}"
        )

    model = joblib.load(MODEL_FILE)

    attrs = pd.read_parquet(ATTRIBUTES_FILE)
    attrs["gauge_id"] = attrs["gauge_id"].astype(str)
    attrs = attrs.set_index("gauge_id")

    required = ["area", "ele_mt_sav", "slp_dg_sav"]
    attrs = attrs[required].replace(-9999, np.nan).dropna()

    return model, attrs


def _optional_float(value):
    if pd.isna(value):
        return None
    return float(value)


def get_basins():
    _, attrs = load_resources()

    metadata = pd.read_parquet(ATTRIBUTES_FILE)
    metadata["gauge_id"] = metadata["gauge_id"].astype(str)
    metadata = metadata.set_index("gauge_id")

    available = []

    for basin_id, attr in attrs.iterrows():
        if not (TIMESERIES_DIR / f"{basin_id}.parquet").exists():
            continue

        info = metadata.loc[basin_id]

        available.append({
            "basin_id": basin_id,
            "name": str(info["gauge_name"]),
            "country": str(info["country"]),
            "latitude": _optional_float(info["gauge_lat"]),
            "longitude": _optional_float(info["gauge_lon"]),
            "area_km2": float(attr["area"]),
            "elevation_m": float(attr["ele_mt_sav"]),
            "slope_deg": float(attr["slp_dg_sav"]),
        })

    return available


def _build_features(df, attr):
    df = df.sort_values("date").reset_index(drop=True).copy()

    flow = df["streamflow"]
    precip = df["total_precipitation_sum"]
    temperature = df["temperature_2m_mean"]
    soil = df["volumetric_soil_water_layer_1_mean"]

    # These calculations exactly match the training script.
    df["flow_current"] = flow
    df["flow_mean_7"] = flow.rolling(7).mean()
    df["flow_mean_30"] = flow.rolling(30).mean()
    df["flow_max_7"] = flow.rolling(7).max()

    df["precip_current"] = precip
    df["precip_sum_3"] = precip.rolling(3).sum()
    df["precip_sum_7"] = precip.rolling(7).sum()

    df["temperature_current"] = temperature
    df["temperature_mean_7"] = temperature.rolling(7).mean()

    df["soil_water_current"] = soil
    df["soil_water_mean_7"] = soil.rolling(7).mean()

    df["snow_current"] = df["snow_depth_water_equivalent_mean"]

    df["area_km2"] = attr["area"]
    df["elevation_m"] = attr["ele_mt_sav"]
    df["slope_deg"] = attr["slp_dg_sav"]

    df[FEATURES] = df[FEATURES].replace([np.inf, -np.inf], np.nan)

    return df


def get_basin_forecast(basin_id: str):
    model, attrs = load_resources()

    basin_id = str(basin_id)

    if basin_id not in attrs.index:
        raise ValueError(f"Unknown or unsupported catchment: {basin_id}")

    file = TIMESERIES_DIR / f"{basin_id}.parquet"

    if not file.exists():
        raise FileNotFoundError(f"Time-series data not found for {basin_id}")

    attr = attrs.loc[basin_id]
    df = pd.read_parquet(file)

    if df.empty:
        raise ValueError("No historical observations found for this catchment.")

    df = _build_features(df, attr)

    valid_flow = (
        df["streamflow"].notna()
        & ~df["streamflow_missing"].fillna(True).astype(bool)
        & ~df["streamflow_negative_flag"].fillna(True).astype(bool)
    )

    valid_features = df[FEATURES].notna().all(axis=1)
    eligible = df.loc[valid_flow & valid_features]

    if eligible.empty:
        raise ValueError(
            "No valid historical date has all required model inputs."
        )

    # Latest date with complete, valid inputs.
    latest = eligible.iloc[-1]

    X = pd.DataFrame(
        [[float(latest[column]) for column in FEATURES]],
        columns=FEATURES,
        dtype="float32",
    )

    prediction = max(0.0, float(model.predict(X)[0]))

    area_km2 = float(attr["area"])

    # 1 mm/day over 1 km² = 1/86.4 m³/s.
    discharge_m3_s = prediction * area_km2 / 86.4

    origin_date = pd.Timestamp(latest["date"])
    forecast_date = origin_date + pd.Timedelta(days=1)

    return {
        "basin_id": basin_id,
        "forecast_origin_date": origin_date.date().isoformat(),
        "forecast_date": forecast_date.date().isoformat(),
        "data_through_date": origin_date.date().isoformat(),
        "forecast_horizon_days": 1,
        "predicted_streamflow_mm_day": prediction,
        "predicted_discharge_m3_s": discharge_m3_s,
        "catchment_area_km2": area_km2,
        "unit": {
            "streamflow": "mm/day",
            "discharge": "m3/s",
        },
        "data_source": "Caravan v1.2 CAMELS-US",
        "model": "HistGradientBoostingRegressor",
        "data_type": "historical_demonstration",
        "is_live_forecast": False,
        "note": (
            "Experimental one-day-ahead prediction using historical "
            "observations. This is not a live flood warning."
        ),
    }
