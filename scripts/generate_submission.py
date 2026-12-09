
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]

TEST_FILE = PROJECT_ROOT / "data" / "sample" / "test.csv"
MODEL_FILE = PROJECT_ROOT / "backend" / "models" / "floodcast_model.joblib"
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
OUTPUT_FILE = OUTPUT_DIR / "submission.csv"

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

def main():
    print("Loading test dataset...")
    test = pd.read_csv(TEST_FILE)

    print("Loading trained model...")
    model = joblib.load(MODEL_FILE)

    print("Generating predictions...")
    predictions = model.predict(test[FEATURES])
    predictions = np.maximum(predictions, 0)

    submission = pd.DataFrame({
        "station_id": test["station_id"].astype(str),
        "date": pd.to_datetime(test["date"]).dt.strftime("%Y-%m-%d"),
        "discharge_cfs": predictions
    })

    # Validate submission format
    assert list(submission.columns) == [
        "station_id", "date", "discharge_cfs"
    ]
    assert len(submission) == len(test)
    assert submission["station_id"].notna().all()
    assert submission["date"].notna().all()
    assert np.isfinite(submission["discharge_cfs"]).all()
    assert (submission["discharge_cfs"] >= 0).all()
    assert not submission.duplicated(
        subset=["station_id", "date"]
    ).any()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    submission.to_csv(OUTPUT_FILE, index=False)

    print("\nSubmission generated successfully!")
    print(f"Total rows: {len(submission)}")
    print(f"Output: {OUTPUT_FILE}")
    print("\nFirst five predictions:")
    print(submission.head())

if __name__ == "__main__":
    main()
