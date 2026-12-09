
from pathlib import Path
import joblib
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]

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

# Load saved model
model = joblib.load(MODEL_FILE)

# Load test dataset
test = pd.read_csv(TEST_FILE)

# Generate predictions
predictions = model.predict(test[FEATURES])

# Ensure predictions are non-negative
predictions = predictions.clip(min=0)

print("\n========== MODEL TEST ==========")
print("Test records:", len(test))
print("Predictions generated:", len(predictions))
print("All predictions finite:", pd.Series(predictions).map(lambda x: pd.notna(x) and abs(x) != float("inf")).all())
print("Minimum prediction:", round(float(predictions.min()), 2))
print("Maximum prediction:", round(float(predictions.max()), 2))

print("\nSample predictions:")

result = test[["station_id", "date"]].copy()
result["discharge_cfs"] = predictions

print(result.head(10).to_string(index=False))
