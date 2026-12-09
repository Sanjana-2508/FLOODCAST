
from pathlib import Path

import joblib
import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]

MODEL_FILE = (
    PROJECT_ROOT
    / "backend"
    / "models"
    / "floodcast_model.joblib"
)

TEST_FILE = (
    PROJECT_ROOT
    / "data"
    / "sample"
    / "test.csv"
)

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


def load_prediction_data():
    """Load test data and trained model."""

    if not MODEL_FILE.exists():
        raise FileNotFoundError("Trained model not found.")

    if not TEST_FILE.exists():
        raise FileNotFoundError("Test dataset not found.")

    model = joblib.load(MODEL_FILE)
    test = pd.read_csv(TEST_FILE)

    return model, test


def generate_predictions(
    station_id=None,
    start_date=None,
    end_date=None,
):
    """Generate discharge predictions."""

    model, test = load_prediction_data()

    if station_id:
        test = test[
            test["station_id"].astype(str) == station_id
        ]

    test["date"] = pd.to_datetime(test["date"])

    if start_date:
        test = test[
            test["date"] >= pd.to_datetime(start_date)
        ]

    if end_date:
        test = test[
            test["date"] <= pd.to_datetime(end_date)
        ]

    if test.empty:
        return []

    predictions = model.predict(test[FEATURES])

    result = test[
        ["station_id", "date"]
    ].copy()

    result["discharge_cfs"] = predictions.clip(min=0)

    result["date"] = result["date"].dt.strftime("%Y-%m-%d")

    return result.to_dict(orient="records")
