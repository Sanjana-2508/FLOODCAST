import requests
import csv
from collections import Counter

BASE = "https://api.waterdata.usgs.gov/ogcapi/v1/collections"

STATIONS = [
    "USGS-08175000",
    "USGS-08083240",
    "USGS-08164390",
    "USGS-07342500",
    "USGS-08194500",
    "USGS-08211000",
    "USGS-08181500",
    "USGS-08083480",
    "USGS-07346070",
    "USGS-08158927",
]

session = requests.Session()
reports = []

for station_id in STATIONS:

    print(f"\nChecking {station_id}...")

    # 1. Get station metadata
    meta_url = f"{BASE}/monitoring-locations/items"

    meta_response = session.get(
        meta_url,
        params={"f": "json", "id": station_id},
        timeout=60
    )
    meta_response.raise_for_status()

    features = meta_response.json().get("features", [])

    if not features:
        print("Metadata unavailable.")
        continue

    meta = features[0]["properties"]

    coords = features[0].get("geometry", {}).get(
        "coordinates", [None, None]
    )

    # 2. Download daily maximum discharge
    url = f"{BASE}/daily/items"

    params = {
        "f": "json",
        "limit": 1000,
        "monitoring_location_id": station_id,
        "parameter_code": "00060",
        "statistic_id": "00001",
        "datetime": "2015-01-01/2024-12-31"
    }

    dates = set()
    values = []
    pages = 0

    while url:
        response = session.get(
            url,
            params=params if pages == 0 else None,
            timeout=60
        )
        response.raise_for_status()

        data = response.json()
        pages += 1

        for feature in data.get("features", []):
            p = feature["properties"]

            date = p.get("time")
            value = p.get("value")

            if date and value is not None:
                dates.add(date[:10])
                values.append(float(value))

        url = next(
            (
                link["href"]
                for link in data.get("links", [])
                if link.get("rel") == "next"
            ),
            None
        )

    yearly = Counter(date[:4] for date in dates)

    report = {
        "station_id": station_id,
        "station_name": meta.get("monitoring_location_name"),
        "state": meta.get("state_name"),
        "county": meta.get("county_name"),
        "latitude": coords[1],
        "longitude": coords[0],
        "drainage_area_raw": meta.get("drainage_area"),
        "altitude_raw": meta.get("altitude"),
        "total_records": len(dates),
        "first_date": min(dates) if dates else None,
        "last_date": max(dates) if dates else None,
        "max_discharge_cfs": max(values) if values else None,
    }

    for year in range(2015, 2025):
        report[str(year)] = yearly.get(str(year), 0)

    reports.append(report)

    print(
        report["station_name"],
        "| Records:", len(dates),
        "| State:", report["state"]
    )

# 3. Save report
output_file = "data/station_candidate_report.csv"

with open(output_file, "w", newline="", encoding="utf-8") as file:
    writer = csv.DictWriter(
        file,
        fieldnames=reports[0].keys()
    )
    writer.writeheader()
    writer.writerows(reports)

print("\n========== FINAL REPORT ==========")

for report in reports:
    print(
        report["station_id"],
        "|",
        report["station_name"],
        "|",
        report["total_records"],
        "records"
    )

print("\nSaved:", output_file)