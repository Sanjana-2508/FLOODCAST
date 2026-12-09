
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/sample")

df = pd.read_csv(DATA_DIR / "train.csv")

print("========== EXTREME DISCHARGE ANALYSIS ==========")

# Overall statistics
print("\nOverall discharge percentiles:")
print(
    df["discharge_cfs"]
    .quantile([0.50, 0.90, 0.95, 0.99, 0.999, 1.00])
)

# Top 20 discharge observations
print("\nTop 20 discharge observations:")
print(
    df.nlargest(20, "discharge_cfs")[
        [
            "station_id",
            "date",
            "discharge_cfs",
            "precipitation_mm",
            "soil_moisture",
            "drainage_area_sqmi"
        ]
    ].to_string(index=False)
)

# Per-station statistics
print("\nPer-station discharge statistics:")

station_stats = df.groupby("station_id")["discharge_cfs"].agg(
    ["min", "mean", "median", "max"]
)

print(station_stats.round(2).to_string())

# Extreme-event threshold per station
df["station_p90"] = df.groupby("station_id")[
    "discharge_cfs"
].transform(lambda x: x.quantile(0.90))

extreme_events = df[df["discharge_cfs"] >= df["station_p90"]]

print("\nExtreme observations (top 10% per station):")
print("Rows:", len(extreme_events))

print("\nExtreme-event average discharge:")
print(round(extreme_events["discharge_cfs"].mean(), 2))

print("\nAnalysis complete!")
