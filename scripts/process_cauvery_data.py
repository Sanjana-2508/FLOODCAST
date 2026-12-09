
import csv
import json
import math
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/raw/india/cwc_cauvery_2021_2025.csv"
OUTPUT = ROOT / "data/processed/india"

TIME_COL = "Data Acquisition Time"
LEVEL_COL = "River Water Level Telemetry Hourly (meter)"


def station_slug(name):
    slug = re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_")
    return slug or "UNKNOWN"


def parse_timestamp(value):
    try:
        return datetime.strptime(value.strip(), "%d-%m-%Y %H:%M").isoformat()
    except (ValueError, AttributeError):
        return ""


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f"Source dataset not found: {SOURCE}")

    OUTPUT.mkdir(parents=True, exist_ok=True)

    observations_path = OUTPUT / "cwc_cauvery_observations.csv"
    catalogue_path = OUTPUT / "cwc_cauvery_station_catalogue.csv"
    summary_path = OUTPUT / "cwc_cauvery_quality_summary.json"

    stations = {}
    counts = defaultdict(int)
    quality_counts = defaultdict(int)
    invalid_timestamps = 0
    total = 0

    with SOURCE.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)

        required = {
            "Station", "State", "District", "River", "Basin",
            "Latitude", "Longitude", "RL_of_zeroGauge",
            "MeanSeaLevel", "Is_DischargeDataAvailable",
            TIME_COL, LEVEL_COL
        }

        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing source columns: {sorted(missing)}")

        with observations_path.open(
            "w", encoding="utf-8", newline=""
        ) as output_file:

            fields = [
                "source_row", "station_id", "station", "state",
                "district", "river", "basin", "latitude", "longitude",
                "timestamp", "raw_reading", "numeric_reading",
                "quality_flag", "rl_of_zero_gauge", "mean_sea_level",
                "discharge_data_available"
            ]

            writer = csv.DictWriter(output_file, fieldnames=fields)
            writer.writeheader()

            for row_number, row in enumerate(reader, start=2):
                total += 1

                name = (row["Station"] or "").strip()
                station_id = station_slug(name)

                # Avoid accidental ID collisions.
                key = station_id
                suffix = 2
                while key in stations and stations[key]["station"] != name:
                    key = f"{station_id}_{suffix}"
                    suffix += 1
                station_id = key

                timestamp = parse_timestamp(row[TIME_COL])
                if not timestamp:
                    invalid_timestamps += 1

                raw = (row[LEVEL_COL] or "").strip()
                numeric = ""
                quality = "FINITE_UNVERIFIED"

                try:
                    value = float(raw)
                    if not math.isfinite(value):
                        quality = "MISSING_NONFINITE"
                    else:
                        numeric = format(value, ".15g")
                        if value < -900:
                            quality = "EXTREME_NEGATIVE_REVIEW"
                        elif value < 0:
                            quality = "NEGATIVE_REVIEW"
                except (ValueError, TypeError):
                    quality = "NON_NUMERIC_REVIEW"

                quality_counts[quality] += 1
                counts[station_id] += 1

                if station_id not in stations:
                    stations[station_id] = {
                        "station_id": station_id,
                        "station": name,
                        "agency": row["Agency"],
                        "state": row["State"],
                        "district": row["District"],
                        "river": row["River"],
                        "basin": row["Basin"],
                        "latitude": row["Latitude"],
                        "longitude": row["Longitude"],
                        "rl_of_zero_gauge": row["RL_of_zeroGauge"],
                        "mean_sea_level": row["MeanSeaLevel"],
                        "discharge_data_available":
                            row["Is_DischargeDataAvailable"],
                        "first_timestamp": timestamp,
                        "last_timestamp": timestamp,
                    }

                else:
                    if timestamp:
                        current = stations[station_id]
                        if not current["first_timestamp"] or timestamp < current["first_timestamp"]:
                            current["first_timestamp"] = timestamp
                        if not current["last_timestamp"] or timestamp > current["last_timestamp"]:
                            current["last_timestamp"] = timestamp

                writer.writerow({
                    "source_row": row_number,
                    "station_id": station_id,
                    "station": name,
                    "state": row["State"],
                    "district": row["District"],
                    "river": row["River"],
                    "basin": row["Basin"],
                    "latitude": row["Latitude"],
                    "longitude": row["Longitude"],
                    "timestamp": timestamp,
                    "raw_reading": raw,
                    "numeric_reading": numeric,
                    "quality_flag": quality,
                    "rl_of_zero_gauge": row["RL_of_zeroGauge"],
                    "mean_sea_level": row["MeanSeaLevel"],
                    "discharge_data_available":
                        row["Is_DischargeDataAvailable"],
                })

    with catalogue_path.open("w", encoding="utf-8", newline="") as file:
        fields = list(next(iter(stations.values())).keys()) + ["record_count"]
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()

        for station_id, station in sorted(stations.items()):
            writer.writerow({
                **station,
                "record_count": counts[station_id]
            })

    summary = {
        "source_file": str(SOURCE.relative_to(ROOT)),
        "period": "2021-2025",
        "total_records": total,
        "unique_stations": len(stations),
        "quality_flags": dict(quality_counts),
        "invalid_timestamps": invalid_timestamps,
        "original_file_modified": False,
        "interpretation_warning": (
            "Finite readings are not automatically verified water levels. "
            "Reference conventions require confirmation from the data provider."
        )
    }

    summary_path.write_text(
        json.dumps(summary, indent=2),
        encoding="utf-8"
    )

    print("\nCAUVERY DATA PROCESSING COMPLETE")
    print(f"Records processed: {total:,}")
    print(f"Unique stations: {len(stations)}")
    print(f"Quality flags: {dict(quality_counts)}")
    print(f"Invalid timestamps: {invalid_timestamps}")
    print(f"\nCreated: {observations_path}")
    print(f"Created: {catalogue_path}")
    print(f"Created: {summary_path}")


if __name__ == "__main__":
    main()
