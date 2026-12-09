
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/sample")

train = pd.read_csv(DATA_DIR / "train.csv")
test = pd.read_csv(DATA_DIR / "test.csv")
metadata = pd.read_csv(DATA_DIR / "station_metadata.csv")

print("\n========== NUMERICAL RANGE CHECK ==========")

print("\nTRAIN DATA SUMMARY:")
print(train.describe().round(2).to_string())

print("\nTEST DATA SUMMARY:")
print(test.describe().round(2).to_string())

print("\n========== VALIDATION CHECKS ==========")

checks = {
    "Negative discharge": (train["discharge_cfs"] < 0).sum(),
    "Negative rainfall in train": (train["precipitation_mm"] < 0).sum(),
    "Negative rainfall in test": (test["precipitation_mm"] < 0).sum(),
    "Max temperature below min in train": (
        train["temp_max_c"] < train["temp_min_c"]
    ).sum(),
    "Max temperature below min in test": (
        test["temp_max_c"] < test["temp_min_c"]
    ).sum(),
    "Invalid latitude": (
        (metadata["latitude"] < -90) |
        (metadata["latitude"] > 90)
    ).sum(),
    "Invalid longitude": (
        (metadata["longitude"] < -180) |
        (metadata["longitude"] > 180)
    ).sum(),
}

for name, count in checks.items():
    print(f"{name}: {count}")

print("\n========== STATION ATTRIBUTE CONSISTENCY ==========")

static_columns = [
    "drainage_area_sqmi",
    "mean_elevation_ft",
    "slope_pct",
    "forest_cover_pct"
]

for column in static_columns:
    counts = train.groupby("station_id")[column].nunique()
    print(f"{column}:")
    print("Stations with inconsistent values:", (counts > 1).sum())

print("\nValidation complete!")
