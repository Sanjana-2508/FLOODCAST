import csv
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path

FILE = Path("../data/raw/india/karnataka_discharge_1970_2025.csv")

stations = defaultdict(lambda: {
    "districts": Counter(),
    "coordinates": Counter(),
    "first": None,
    "last": None,
    "records": 0
})

seen = set()
duplicates = 0
invalid_coordinates = 0

with FILE.open("r", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        name = row["Station"].strip()
        info = stations[name]

        info["records"] += 1
        info["districts"][row["District"].strip()] += 1

        try:
            lat = float(row["Latitude"])
            lon = float(row["Longitude"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError()
            info["coordinates"][(lat, lon)] += 1
        except (ValueError, TypeError):
            invalid_coordinates += 1

        try:
            dt = datetime.strptime(
                row["Data Acquisition Time"].strip(),
                "%d-%m-%Y %H:%M"
            )
            info["first"] = min(info["first"], dt) if info["first"] else dt
            info["last"] = max(info["last"], dt) if info["last"] else dt

            key = (name, dt)
            if key in seen:
                duplicates += 1
            else:
                seen.add(key)
        except ValueError:
            pass

print("TOTAL STATIONS:", len(stations))
print("DUPLICATE STATION-TIMESTAMP ROWS:", duplicates)
print("INVALID COORDINATE ROWS:", invalid_coordinates)

print("\nSTATION DETAILS")
for name, info in sorted(stations.items()):
    coords = info["coordinates"]
    districts = ", ".join(info["districts"].keys())
    coordinate_text = ", ".join(
        f"{lat},{lon} ({count})"
        for (lat, lon), count in coords.most_common(3)
    )

    print(
        f"{name} | Records: {info['records']} | "
        f"District: {districts} | "
        f"Coordinates: {coordinate_text} | "
        f"Period: {info['first']} to {info['last']} | "
        f"Coordinate variants: {len(coords)}"
    )
