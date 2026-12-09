
from pathlib import Path
import json
import joblib
import pandas as pd

from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import (
    root_mean_squared_error,
    mean_absolute_error,
    r2_score,
)


# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[1]

TRAIN_FILE = PROJECT_ROOT / "data" / "sample" / "train.csv"

MODEL_DIR = PROJECT_ROOT / "backend" / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)

MODEL_FILE = MODEL_DIR / "floodcast_model.joblib"
REPORT_FILE = MODEL_DIR / "evaluation_report.json"


# Official problem statement features
FEATURES = [
    "precipitation_mm",
    "temp_max_c",
    "temp_min_c",
    "soil_moisture",
    "drainage_area_sqmi",
    "mean_elevation_ft",
    "slope_pct",
    "forest_cover_pct",
]

TARGET = "discharge_cfs"


def main():

    print("\n========== FLOODCAST MODEL TRAINING ==========\n")

    # Load training data
    df = pd.read_csv(TRAIN_FILE)

    print("Dataset loaded:", df.shape)
    print("Unique stations:", df["station_id"].nunique())

    X = df[FEATURES]
    y = df[TARGET]
    groups = df["station_id"]

    # Hold out entire stations for validation
    splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=0.25,
        random_state=42,
    )

    train_indices, validation_indices = next(
        splitter.split(X, y, groups=groups)
    )

    X_train = X.iloc[train_indices]
    X_validation = X.iloc[validation_indices]

    y_train = y.iloc[train_indices]
    y_validation = y.iloc[validation_indices]

    train_stations = set(groups.iloc[train_indices])
    validation_stations = set(groups.iloc[validation_indices])

    print("\nTraining stations:", len(train_stations))
    print("Validation stations:", len(validation_stations))
    print(
        "Station overlap:",
        len(train_stations & validation_stations),
    )

    # Baseline regression model
    model = HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.08,
        max_iter=250,
        max_leaf_nodes=31,
        l2_regularization=1.0,
        random_state=42,
    )

    print("\nTraining baseline model...")

    model.fit(X_train, y_train)

    # Validation predictions
    predictions = model.predict(X_validation)

    # Overall evaluation
    rmse = root_mean_squared_error(
        y_validation, predictions
    )

    mae = mean_absolute_error(
        y_validation, predictions
    )

    r2 = r2_score(
        y_validation, predictions
    )

    # Extreme-event RMSE:
    # Top 10% actual discharge days within each station
    validation_results = pd.DataFrame({
        "station_id": groups.iloc[validation_indices].values,
        "actual": y_validation.values,
        "predicted": predictions,
    })

    extreme_mask = validation_results.groupby(
        "station_id"
    )["actual"].transform(
        lambda values: values >= values.quantile(0.90)
    )

    extreme_results = validation_results[extreme_mask]

    extreme_rmse = root_mean_squared_error(
        extreme_results["actual"],
        extreme_results["predicted"],
    )

    print("\n========== VALIDATION RESULTS ==========")
    print(f"Overall RMSE: {rmse:.2f} CFS")
    print(f"Extreme RMSE: {extreme_rmse:.2f} CFS")
    print(f"MAE: {mae:.2f} CFS")
    print(f"R2 Score: {r2:.4f}")

    # Train final model using all available training data
    print("\nTraining final model on all training stations...")

    final_model = HistGradientBoostingRegressor(
        loss="squared_error",
        learning_rate=0.08,
        max_iter=250,
        max_leaf_nodes=31,
        l2_regularization=1.0,
        random_state=42,
    )

    final_model.fit(X, y)

    joblib.dump(final_model, MODEL_FILE)

    # Save evaluation report
    report = {
        "model": "HistGradientBoostingRegressor",
        "validation_method": "GroupShuffleSplit by station_id",
        "training_stations": len(train_stations),
        "validation_stations": len(validation_stations),
        "station_overlap": len(
            train_stations & validation_stations
        ),
        "overall_rmse_cfs": float(rmse),
        "extreme_rmse_cfs": float(extreme_rmse),
        "mae_cfs": float(mae),
        "r2_score": float(r2),
        "extreme_event_rows": len(extreme_results),
        "training_rows": len(df),
        "features": FEATURES,
        "data_provenance": "Synthetic development dataset",
    }

    with open(REPORT_FILE, "w") as file:
        json.dump(report, file, indent=4)

    print("\n========== MODEL SAVED ==========")
    print("Model:", MODEL_FILE)
    print("Report:", REPORT_FILE)

    print("\nBaseline training completed successfully!")


if __name__ == "__main__":
    main()
