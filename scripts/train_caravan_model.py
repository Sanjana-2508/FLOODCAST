from pathlib import Path
import json
import warnings

import joblib
import numpy as np
import pandas as pd

from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import mean_absolute_error, r2_score

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "processed" / "caravan_us_v1_2"
TIMESERIES_DIR = DATA_DIR / "timeseries"
ATTRIBUTES_FILE = DATA_DIR / "attributes.parquet"

MODEL_DIR = ROOT / "backend" / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

EVALUATION_MODEL_FILE = MODEL_DIR / "caravan_nextday_evaluation_model.joblib"
MODEL_FILE = MODEL_DIR / "caravan_nextday_model.joblib"
REPORT_FILE = MODEL_DIR / "caravan_nextday_evaluation.json"
PREDICTIONS_FILE = ROOT / "data" / "processed" / "caravan_nextday_test_predictions.csv"

STRIDE = 7
RANDOM_STATE = 42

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

TARGET = "target_nextday"


def build_basin_samples(file, attributes):
    df = pd.read_parquet(file)
    df = df.sort_values("date").reset_index(drop=True)

    basin_id = str(df["basin_id"].iloc[0])

    if basin_id not in attributes.index:
        return None

    attr = attributes.loc[basin_id]

    df["target_nextday"] = df["streamflow"].shift(-1)

    next_date = df["date"].shift(-1)
    consecutive_day = (
        (next_date - df["date"]).dt.days == 1
    )

    # Historical discharge features
    flow = df["streamflow"]

    df["flow_current"] = flow
    df["flow_mean_7"] = flow.rolling(7).mean()
    df["flow_mean_30"] = flow.rolling(30).mean()
    df["flow_max_7"] = flow.rolling(7).max()

    # Historical precipitation
    precip = df["total_precipitation_sum"]

    df["precip_current"] = precip
    df["precip_sum_3"] = precip.rolling(3).sum()
    df["precip_sum_7"] = precip.rolling(7).sum()

    # Historical temperature
    temperature = df["temperature_2m_mean"]

    df["temperature_current"] = temperature
    df["temperature_mean_7"] = temperature.rolling(7).mean()

    # Historical soil moisture
    soil = df["volumetric_soil_water_layer_1_mean"]

    df["soil_water_current"] = soil
    df["soil_water_mean_7"] = soil.rolling(7).mean()

    # Snow
    df["snow_current"] = df[
        "snow_depth_water_equivalent_mean"
    ]

    # Static catchment characteristics
    df["area_km2"] = attr["area"]
    df["elevation_m"] = attr["ele_mt_sav"]
    df["slope_deg"] = attr["slp_dg_sav"]

    # The target must be observed, valid and nonnegative.
    target_valid = (
        df["target_nextday"].notna()
        & ~df["streamflow_missing"].shift(-1).fillna(True).astype(bool)
        & ~df["streamflow_negative_flag"].shift(-1).fillna(True).astype(bool)
        & consecutive_day
        & (df["target_nextday"] >= 0)
    )

    # Use regularly spaced forecast origins.
    sampled = (np.arange(len(df)) % STRIDE) == 0

    result = df.loc[
        target_valid & sampled,
        ["basin_id", "date"] + FEATURES + [TARGET],
    ].copy()

    result = result.replace([np.inf, -np.inf], np.nan)
    result = result.dropna(subset=FEATURES + [TARGET])

    return result


def main():
    print("\n========== FLOODCAST CARAVAN TRAINING ==========\n")

    print("Loading catchment attributes...")
    attrs = pd.read_parquet(ATTRIBUTES_FILE)

    attrs["gauge_id"] = attrs["gauge_id"].astype(str)
    attrs = attrs.set_index("gauge_id")

    required_attrs = ["area", "ele_mt_sav", "slp_dg_sav"]
    attrs = attrs[required_attrs].replace(-9999, np.nan)
    attrs = attrs.dropna()

    files = sorted(TIMESERIES_DIR.glob("*.parquet"))

    print("Catchment files:", len(files))

    samples = []

    for i, file in enumerate(files, start=1):
        basin_samples = build_basin_samples(file, attrs)

        if basin_samples is not None and not basin_samples.empty:
            samples.append(basin_samples)

        if i % 50 == 0 or i == len(files):
            print(f"Processed {i}/{len(files)} catchments")

    if not samples:
        raise RuntimeError("No valid training samples were generated.")

    print("\nCombining samples...")
    data = pd.concat(samples, ignore_index=True)

    print("Dataset shape:", data.shape)
    print("Unique catchments:", data["basin_id"].nunique())
    print("Features:", len(FEATURES))

    X = data[FEATURES].astype("float32")
    y = data[TARGET].astype("float32")
    groups = data["basin_id"]

    # Split entire catchments before model fitting.
    splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=0.20,
        random_state=RANDOM_STATE,
    )

    train_idx, test_idx = next(
        splitter.split(X, y, groups=groups)
    )

    X_train = X.iloc[train_idx]
    X_test = X.iloc[test_idx]

    y_train = y.iloc[train_idx]
    y_test = y.iloc[test_idx]

    train_basins = set(groups.iloc[train_idx])
    test_basins = set(groups.iloc[test_idx])

    overlap = train_basins.intersection(test_basins)

    print("\n========== CATCHMENT SPLIT ==========")
    print("Training catchments:", len(train_basins))
    print("Testing catchments:", len(test_basins))
    print("Catchment overlap:", len(overlap))
    print("Training samples:", len(train_idx))
    print("Testing samples:", len(test_idx))

    if overlap:
        raise RuntimeError("Catchment leakage detected!")

    print("\nTraining Caravan model...")

    model = HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.08,
        max_iter=100,
        max_leaf_nodes=15,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=RANDOM_STATE,
    )

    model.fit(X_train, y_train)

    print("Generating unseen-catchment predictions...")

    predictions = np.maximum(model.predict(X_test), 0)

    residuals = y_test.to_numpy() - predictions

    rmse = float(np.sqrt(np.mean(residuals ** 2)))
    mae = float(mean_absolute_error(y_test, predictions))
    r2 = float(r2_score(y_test, predictions))

    denominator = np.sum(
        (y_test.to_numpy() - y_test.mean()) ** 2
    )

    nse = (
        float(1 - np.sum(residuals ** 2) / denominator)
        if denominator > 0 else None
    )

    results = data.iloc[test_idx][
        ["basin_id", "date", TARGET]
    ].copy()

    results["predicted_streamflow_mm_day"] = predictions
    results["actual_streamflow_mm_day"] = y_test.to_numpy()

    extreme_mask = results.groupby("basin_id")[
        "actual_streamflow_mm_day"
    ].transform(
        lambda values: values >= values.quantile(0.90)
    )

    extreme = results[extreme_mask]

    extreme_rmse = (
        float(np.sqrt(np.mean(
            (
                extreme["actual_streamflow_mm_day"]
                - extreme["predicted_streamflow_mm_day"]
            ) ** 2
        )))
        if len(extreme) else None
    )

    # Preserve the model used for the held-out evaluation.
    joblib.dump(model, EVALUATION_MODEL_FILE)

    # Train a separate deployment model using all eligible catchments.
    print("\nTraining final deployment model on all catchments...")

    final_model = HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.08,
        max_iter=100,
        max_leaf_nodes=15,
        l2_regularization=1.0,
        early_stopping=False,
        random_state=RANDOM_STATE,
    )

    final_model.fit(X, y)
    joblib.dump(final_model, MODEL_FILE)

    print("Deployment model trained on:", data["basin_id"].nunique(), "catchments")
    print("Deployment samples:", len(data))

    # Save evaluation artefacts.

    results.drop(columns=[TARGET]).to_csv(
        PREDICTIONS_FILE,
        index=False,
    )

    report = {
        "model": "HistGradientBoostingRegressor",
        "dataset": "Caravan v1.2 CAMELS-US processed subset",
        "forecast_horizon": "next day",
        "target": "streamflow_mm_per_day",
        "validation_method": "GroupShuffleSplit by basin_id",
        "training_catchments": len(train_basins),
        "testing_catchments": len(test_basins),
        "catchment_overlap": len(overlap),
        "training_samples": len(train_idx),
        "testing_samples": len(test_idx),
        "deployment_training_catchments": int(data["basin_id"].nunique()),
        "deployment_training_samples": int(len(data)),
        "sampling_stride_days": STRIDE,
        "features": FEATURES,
        "rmse_mm_day": rmse,
        "mae_mm_day": mae,
        "r2_score": r2,
        "nash_sutcliffe_efficiency": nse,
        "extreme_event_rmse_mm_day": extreme_rmse,
        "extreme_event_rows": len(extreme),
        "data_provenance": "Caravan v1.2 CAMELS-US observations",
        "limitations": [
            "Historical reanalysis inputs, not future weather forecasts",
            "One-day-ahead experimental baseline",
            "Evaluation uses held-out catchments",
            "Not an official flood warning system",
            "US CAMELS subset only",
        ],
    }

    with open(REPORT_FILE, "w") as f:
        json.dump(report, f, indent=4)

    print("\n========== EVALUATION ==========")
    print(f"RMSE: {rmse:.4f} mm/day")
    print(f"MAE: {mae:.4f} mm/day")
    print(f"R2: {r2:.4f}")
    print(f"NSE: {nse}")
    print(f"Extreme-event RMSE: {extreme_rmse}")

    print("\n========== SAVED ==========")
    print("Evaluation model:", EVALUATION_MODEL_FILE)
    print("Deployment model:", MODEL_FILE)
    print("Report:", REPORT_FILE)
    print("Test predictions:", PREDICTIONS_FILE)

    print("\nCaravan baseline training completed.")


if __name__ == "__main__":
    main()


