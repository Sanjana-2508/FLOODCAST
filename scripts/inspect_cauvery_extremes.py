
import csv
import math
from collections import Counter, defaultdict

path = "data/raw/india/cwc_cauvery_2021_2025.csv"

low_values = Counter()
station_extremes = defaultdict(
    lambda: {
        "min": (float("inf"), None),
        "max": (float("-inf"), None)
    }
)

with open(path, encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        try:
            value = float(
                row["River Water Level Telemetry Hourly (meter)"]
            )
        except ValueError:
            continue

        if not math.isfinite(value):
            continue

        station = row["Station"]

        if value < -900:
            low_values[value] += 1

        if value < station_extremes[station]["min"][0]:
            station_extremes[station]["min"] = (value, row)

        if value > station_extremes[station]["max"][0]:
            station_extremes[station]["max"] = (value, row)

print("\n--- ALL READINGS BELOW -900 ---")
for value, count in sorted(low_values.items()):
    print(value, "=>", count)

print("\n--- EXTREME RECORDS BY STATION ---")

for station, data in sorted(station_extremes.items()):
    print("\n", station)

    for label in ("min", "max"):
        value, row = data[label]
        print(label.upper(), value)
        print("Date:", row["Data Acquisition Time"])
        print("Zero gauge:", row["RL_of_zeroGauge"])
        print("Mean sea level:", row["MeanSeaLevel"])
        print("State:", row["State"])
