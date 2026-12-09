
import csv
import math
from collections import Counter

path = "data/raw/india/cwc_cauvery_2021_2025.csv"

total = 0
valid = 0
non_finite = 0
minimum = float("inf")
maximum = float("-inf")
total_level = 0.0
special_values = Counter()
samples = []

with open(path, "r", encoding="utf-8-sig", newline="") as file:
    reader = csv.DictReader(file)

    for row in reader:
        total += 1
        raw = row["River Water Level Telemetry Hourly (meter)"].strip()

        try:
            value = float(raw)
        except ValueError:
            continue

        if not math.isfinite(value):
            non_finite += 1
            special_values[raw] += 1
            continue

        valid += 1
        minimum = min(minimum, value)
        maximum = max(maximum, value)
        total_level += value

        if value < -100 or value > 100:
            special_values[raw] += 1

            if len(samples) < 15:
                samples.append({
                    "station": row["Station"],
                    "state": row["State"],
                    "date": row["Data Acquisition Time"],
                    "value": raw
                })

print("\n--- DATA QUALITY REPORT ---")
print("Total records:", total)
print("Finite numeric readings:", valid)
print("Non-finite readings:", non_finite)

if valid:
    print("Minimum:", minimum)
    print("Maximum:", maximum)
    print("Average:", round(total_level / valid, 3))

print("\n--- FREQUENT SUSPICIOUS VALUES ---")
for value, count in special_values.most_common(15):
    print(value, "=>", count, "records")

print("\n--- SAMPLE EXTREME READINGS ---")
for item in samples:
    print(item)
