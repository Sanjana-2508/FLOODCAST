import csv
from collections import Counter
from datetime import datetime
from pathlib import Path
import math

FILE = Path("../data/raw/india/karnataka_discharge_1970_2025.csv")

rows = 0
dates = []
stations = Counter()
districts = Counter()
rivers = Counter()
basins = Counter()
missing = Counter()
zeros = 0
negatives = 0
high_values = 0
valid_values = 0
minimum = math.inf
maximum = -math.inf

with FILE.open("r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)

    print("COLUMNS:")
    print(reader.fieldnames)

    for row in reader:
        rows += 1

        station = row["Station"].strip()
        district = row["District"].strip()
        river = row["River"].strip()
        basin = row["Basin"].strip()

        stations[station] += 1
        districts[district] += 1

        if river and river != "-":
            rivers[river] += 1
        else:
            missing["River"] += 1

        if basin and basin != "-":
            basins[basin] += 1
        else:
            missing["Basin"] += 1

        for field in ["Tehsil", "Block", "Village"]:
            if not row[field].strip() or row[field].strip() == "-":
                missing[field] += 1

        try:
            dt = datetime.strptime(
                row["Data Acquisition Time"].strip(),
                "%d-%m-%Y %H:%M"
            )
            dates.append(dt)
        except (ValueError, TypeError):
            missing["Timestamp"] += 1

        try:
            value = float(
                row["Telemetry Hourly River Water Discharge (m3/sec)"]
            )

            if not math.isfinite(value):
                missing["Discharge"] += 1
                continue

            valid_values += 1
            minimum = min(minimum, value)
            maximum = max(maximum, value)

            if value == 0:
                zeros += 1
            elif value < 0:
                negatives += 1

            if value > 1000:
                high_values += 1

        except (ValueError, TypeError):
            missing["Discharge"] += 1

print("\n========== DATASET PROFILE ==========")
print("Total records:", rows)
print("Unique stations:", len(stations))
print("Unique districts:", len(districts))
print("Valid discharge readings:", valid_values)

print("\n========== DATE COVERAGE ==========")
if dates:
    print("First timestamp:", min(dates))
    print("Last timestamp:", max(dates))
else:
    print("No valid timestamps found")

print("\n========== DISCHARGE QUALITY ==========")
print("Minimum:", minimum)
print("Maximum:", maximum)
print("Zero readings:", zeros)
print("Negative readings:", negatives)
print("Readings above 1000 m3/s:", high_values)

print("\n========== TOP STATIONS ==========")
for name, count in stations.most_common(20):
    print(name, "|", count)

print("\n========== DISTRICTS ==========")
for name, count in districts.most_common():
    print(name, "|", count)

print("\n========== RIVERS ==========")
print(rivers.most_common(30))

print("\n========== BASINS ==========")
print(basins.most_common(30))

print("\n========== MISSING METADATA ==========")
for name, count in missing.most_common():
    print(name, "|", count)

print("\n========== PROFILE COMPLETE ==========")
