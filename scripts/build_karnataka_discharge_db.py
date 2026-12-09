import csv
import json
import math
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/raw/india/karnataka_discharge_1970_2025.csv"
DATABASE = ROOT / "data/processed/india/karnataka_discharge.sqlite3"

CANAL_STATIONS = {
    "GLBC Main Canal (GLBC)",
    "Link channal of GRBC (GRBC) U/S",
    "Main Canal Regulator Saidapur Branch (GLBC) (U/S)",
    "Main canal Regulator (GLBC)(U/S)",
    "R-2 (HR of DBC) U/S (ADVM)",
}

if not SOURCE.exists():
    raise FileNotFoundError(f"Source CSV not found: {SOURCE}")

if DATABASE.exists():
    raise FileExistsError(
        f"Database already exists: {DATABASE}\n"
        "Move or rename it before rebuilding."
    )

DATABASE.parent.mkdir(parents=True, exist_ok=True)
connection = sqlite3.connect(DATABASE)
cursor = connection.cursor()

cursor.executescript("""
CREATE TABLE stations (
    station_id TEXT PRIMARY KEY,
    agency TEXT,
    state TEXT,
    district TEXT,
    district_lgd_code TEXT,
    latitude REAL,
    longitude REAL,
    station_type TEXT,
    river TEXT,
    basin TEXT
);

CREATE TABLE raw_observations (
    id INTEGER PRIMARY KEY,
    source_slno INTEGER,
    station_id TEXT,
    timestamp TEXT,
    raw_discharge TEXT,
    discharge REAL,
    quality_flag TEXT
);

CREATE TABLE observations (
    id INTEGER PRIMARY KEY,
    station_id TEXT,
    timestamp TEXT,
    discharge REAL,
    source_count INTEGER,
    quality_flag TEXT,
    UNIQUE(station_id, timestamp)
);

CREATE TABLE conflicts (
    id INTEGER PRIMARY KEY,
    station_id TEXT,
    timestamp TEXT,
    candidate_readings TEXT,
    source_rows TEXT,
    row_count INTEGER
);

CREATE TABLE quality_summary (
    quality_flag TEXT PRIMARY KEY,
    record_count INTEGER
);

CREATE TABLE metadata (
    key TEXT PRIMARY KEY,
    value TEXT
);
""")

station_data = {}
quality_counts = Counter()
batch = []
total = 0

with SOURCE.open("r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)

    for row in reader:
        name = row["Station"].strip()

        if name not in station_data:
            station_data[name] = (
                name,
                row["Agency"],
                row["State"],
                row["District"],
                row["District LGD Code"],
                float(row["Latitude"]),
                float(row["Longitude"]),
                "CANAL_OR_REGULATOR" if name in CANAL_STATIONS
                else "UNVERIFIED_WATER_STATION",
                row["River"],
                row["Basin"],
            )

        raw_value = row[
            "Telemetry Hourly River Water Discharge (m3/sec)"
        ].strip()

        try:
            value = float(raw_value)
            if not math.isfinite(value):
                value = None
        except (ValueError, TypeError):
            value = None

        if value is None:
            flag = "MISSING_NONFINITE"
        elif value < 0:
            flag = "NEGATIVE_REVIEW"
        elif value == 0:
            flag = "ZERO_REVIEW"
        else:
            flag = "POSITIVE_UNVERIFIED"

        timestamp = datetime.strptime(
            row["Data Acquisition Time"].strip(),
            "%d-%m-%Y %H:%M"
        ).isoformat(sep=" ")

        batch.append((
            int(row["SlNo"]),
            name,
            timestamp,
            raw_value,
            value,
            flag,
        ))

        quality_counts[flag] += 1
        total += 1

        if len(batch) >= 5000:
            cursor.executemany("""
                INSERT INTO raw_observations
                (source_slno, station_id, timestamp,
                 raw_discharge, discharge, quality_flag)
                VALUES (?, ?, ?, ?, ?, ?)
            """, batch)
            batch.clear()

if batch:
    cursor.executemany("""
        INSERT INTO raw_observations
        (source_slno, station_id, timestamp,
         raw_discharge, discharge, quality_flag)
        VALUES (?, ?, ?, ?, ?, ?)
    """, batch)

cursor.executemany("""
    INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
""", station_data.values())

cursor.executescript("""
CREATE INDEX idx_raw_station_time
ON raw_observations(station_id, timestamp);

CREATE INDEX idx_observations_station_time
ON observations(station_id, timestamp);

CREATE INDEX idx_conflicts_station_time
ON conflicts(station_id, timestamp);
""")

# Canonical observations: one value per timestamp,
# only where all available numeric readings agree.
cursor.execute("""
INSERT INTO observations
(station_id, timestamp, discharge, source_count, quality_flag)
SELECT
    station_id,
    timestamp,
    MIN(discharge),
    COUNT(*),
    CASE
        WHEN MIN(discharge) < 0 THEN 'NEGATIVE_REVIEW'
        WHEN MIN(discharge) = 0 THEN 'ZERO_REVIEW'
        ELSE 'POSITIVE_UNVERIFIED'
    END
FROM raw_observations
WHERE discharge IS NOT NULL
GROUP BY station_id, timestamp
HAVING COUNT(DISTINCT discharge) = 1
""")

# Conflicting timestamps: retain every candidate value and source row.
groups = cursor.execute("""
SELECT station_id, timestamp
FROM raw_observations
GROUP BY station_id, timestamp
HAVING COUNT(DISTINCT discharge) > 1
""").fetchall()

for station, timestamp in groups:
    candidates = cursor.execute("""
        SELECT discharge, GROUP_CONCAT(source_slno)
        FROM raw_observations
        WHERE station_id = ? AND timestamp = ?
        AND discharge IS NOT NULL
        GROUP BY discharge
    """, (station, timestamp)).fetchall()

    readings = [item[0] for item in candidates]
    source_rows = {
        str(item[0]): item[1] for item in candidates
    }

    row_count = cursor.execute("""
        SELECT COUNT(*) FROM raw_observations
        WHERE station_id = ? AND timestamp = ?
    """, (station, timestamp)).fetchone()[0]

    cursor.execute("""
        INSERT INTO conflicts
        (station_id, timestamp, candidate_readings,
         source_rows, row_count)
        VALUES (?, ?, ?, ?, ?)
    """, (
        station,
        timestamp,
        json.dumps(readings),
        json.dumps(source_rows),
        row_count,
    ))

cursor.executemany("""
    INSERT INTO quality_summary VALUES (?, ?)
""", quality_counts.items())

unique_groups = cursor.execute("""
SELECT COUNT(*) FROM (
    SELECT station_id, timestamp
    FROM raw_observations
    GROUP BY station_id, timestamp
)
""").fetchone()[0]

conflict_count = len(groups)
canonical_count = cursor.execute(
    "SELECT COUNT(*) FROM observations"
).fetchone()[0]

metadata = {
    "source": SOURCE.name,
    "agency": "Karnataka Water Department",
    "measurement": "River water discharge",
    "unit": "m3/sec",
    "source_filename_period": "1970-2025",
    "actual_first_timestamp": cursor.execute(
        "SELECT MIN(timestamp) FROM raw_observations"
    ).fetchone()[0],
    "actual_last_timestamp": cursor.execute(
        "SELECT MAX(timestamp) FROM raw_observations"
    ).fetchone()[0],
    "raw_records": total,
    "stations": len(station_data),
    "unique_station_timestamps": unique_groups,
    "conflicting_timestamps": conflict_count,
    "canonical_observations": canonical_count,
    "resampling_performed": False,
}

cursor.executemany(
    "INSERT INTO metadata VALUES (?, ?)",
    [(key, str(value)) for key, value in metadata.items()]
)

connection.commit()

print("\nKARNATAKA DISCHARGE DATABASE BUILT")
print("Database:", DATABASE)
print("Stations:", len(station_data))
print("Raw records:", total)
print("Unique station-timestamps:", unique_groups)
print("Conflicting timestamps:", conflict_count)
print("Canonical observations:", canonical_count)
print("Quality flags:", dict(quality_counts))

connection.close()
