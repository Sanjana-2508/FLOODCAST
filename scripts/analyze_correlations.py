
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/sample")

df = pd.read_csv(DATA_DIR / "train.csv")

features = [
    "discharge_cfs",
    "precipitation_mm",
    "temp_max_c",
    "temp_min_c",
    "soil_moisture",
    "drainage_area_sqmi",
    "mean_elevation_ft",
    "slope_pct",
    "forest_cover_pct"
]

print("========== CORRELATION ANALYSIS ==========")

correlation = df[features].corr()

print("\nCorrelation with discharge_cfs:")

print(
    correlation["discharge_cfs"]
    .sort_values(ascending=False)
    .round(3)
    .to_string()
)

print("\n========== RAINFALL ANALYSIS ==========")

rain_groups = pd.cut(
    df["precipitation_mm"],
    bins=[-0.01, 0, 5, 20, 50, 100, float("inf")],
    labels=["0 mm", "0-5 mm", "5-20 mm", "20-50 mm", "50-100 mm", "100+ mm"]
)

rainfall_analysis = df.groupby(
    rain_groups, observed=False
)["discharge_cfs"].agg(["count", "mean", "median"])

print(rainfall_analysis.round(2).to_string())

print("\nAnalysis complete!")
