import csv
from collections import defaultdict, Counter
from pathlib import Path

FILE = Path("../data/raw/india/karnataka_discharge_1970_2025.csv")

seen = {}
duplicate_count = 0
identical = 0
conflicting = 0
examples = []

with FILE.open("r", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        key = (
            row["Station"].strip(),
            row["Data Acquisition Time"].strip()
        )
        value = row["Telemetry Hourly River Water Discharge (m3/sec)"].strip()

        if key in seen:
            duplicate_count += 1

            if seen[key] == value:
                identical += 1
            else:
                conflicting += 1
                if len(examples) < 20:
                    examples.append((key, seen[key], value))
        else:
            seen[key] = value

print("TOTAL DUPLICATE ROWS:", duplicate_count)
print("IDENTICAL DISCHARGE VALUES:", identical)
print("CONFLICTING DISCHARGE VALUES:", conflicting)

print("\nCONFLICTING EXAMPLES:")
for key, first, second in examples:
    print(key, "| First:", first, "| Duplicate:", second)

print("\nCANAL / REGULATOR STATIONS:")
for station in sorted({
    name for name in (
        key[0] for key in seen
    )
    if any(word in name.lower() for word in ["canal", "regulator", "glbc", "grbc", "dbc"])
}):
    print(station)
