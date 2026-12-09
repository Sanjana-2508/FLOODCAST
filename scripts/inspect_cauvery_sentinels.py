
import csv
from collections import defaultdict

path = "data/raw/india/cwc_cauvery_2021_2025.csv"

stats = defaultdict(lambda: {
    "records": 0,
    "nan": 0,
    "sentinel": 0,
    "minimum": float("inf"),
    "maximum": float("-inf"),
    "zero_gauge": None,
    "mean_sea_level": None,
    "sentinel_examples": []
})

with open(path, encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        station = row["Station"]
        s = stats[station]
        s["records"] += 1

        s["zero_gauge"] = row["RL_of_zeroGauge"]
        s["mean_sea_level"] = row["MeanSeaLevel"]

        raw = row["River Water Level Telemetry Hourly (meter)"].strip()

        try:
            value = float(raw)
        except ValueError:
            continue

        if raw.lower() == "nan" or value != value:
            s["nan"] += 1
            continue

        if value == -998.998:
            s["sentinel"] += 1
            if len(s["sentinel_examples"]) < 2:
                s["sentinel_examples"].append(row["Data Acquisition Time"])
            continue

        s["minimum"] = min(s["minimum"], value)
        s["maximum"] = max(s["maximum"], value)

print("\n--- STATION-WISE DATA QUALITY ---")

for station, s in sorted(stats.items()):
    print(f"\n{station}")
    print("Records:", s["records"])
    print("NaN:", s["nan"])
    print("-998.998 count:", s["sentinel"])
    print("Minimum excluding sentinel:", s["minimum"])
    print("Maximum excluding sentinel:", s["maximum"])
    print("Zero gauge:", s["zero_gauge"])
    print("Mean sea level:", s["mean_sea_level"])
    print("Sentinel timestamps:", s["sentinel_examples"])
