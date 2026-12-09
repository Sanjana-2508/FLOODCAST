
import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/india"

CATALOGUE = DATA / "cwc_cauvery_station_catalogue.csv"
OBSERVATIONS = DATA / "cwc_cauvery_observations.csv"
DATABASE = DATA / "cwc_cauvery.sqlite3"

if not CATALOGUE.exists() or not OBSERVATIONS.exists():
    raise FileNotFoundError("Processed Cauvery files are missing.")

if DATABASE.exists():
    DATABASE.unlink()

connection = sqlite3.connect(DATABASE)
cursor = connection.cursor()

cursor.execute("""
CREATE TABLE stations (
    station_id TEXT PRIMARY KEY,
    station TEXT,
    agency TEXT,
    state TEXT,
    district TEXT,
    river TEXT,
    basin TEXT,
    latitude REAL,
    longitude REAL,
    rl_of_zero_gauge REAL,
    mean_sea_level REAL,
    discharge_data_available TEXT,
    first_timestamp TEXT,
    last_timestamp TEXT,
    record_count INTEGER
)
""")

cursor.execute("""
CREATE TABLE observations (
    source_row INTEGER PRIMARY KEY,
    station_id TEXT NOT NULL,
    timestamp TEXT,
    raw_reading TEXT,
    numeric_reading REAL,
    quality_flag TEXT,
    FOREIGN KEY (station_id) REFERENCES stations(station_id)
)
""")

with CATALOGUE.open(encoding="utf-8", newline="") as file:
    reader = csv.DictReader(file)
    for row in reader:
        cursor.execute("""
        INSERT INTO stations VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        """, (
            row["station_id"],
            row["station"],
            row["agency"],
            row["state"],
            row["district"],
            row["river"],
            row["basin"],
            float(row["latitude"]),
            float(row["longitude"]),
            float(row["rl_of_zero_gauge"])
                if row["rl_of_zero_gauge"] else None,
            float(row["mean_sea_level"])
                if row["mean_sea_level"] else None,
            row["discharge_data_available"],
            row["first_timestamp"],
            row["last_timestamp"],
            int(row["record_count"]),
        ))

connection.commit()

batch = []
inserted = 0

with OBSERVATIONS.open(encoding="utf-8", newline="") as file:
    reader = csv.DictReader(file)

    for row in reader:
        batch.append((
            int(row["source_row"]),
            row["station_id"],
            row["timestamp"] or None,
            row["raw_reading"],
            float(row["numeric_reading"])
                if row["numeric_reading"] else None,
            row["quality_flag"],
        ))

        if len(batch) >= 10000:
            cursor.executemany("""
            INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)
            """, batch)
            inserted += len(batch)
            batch.clear()

    if batch:
        cursor.executemany("""
        INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)
        """, batch)
        inserted += len(batch)

connection.commit()

cursor.execute("""
CREATE INDEX idx_observations_station_time
ON observations(station_id, timestamp)
""")

cursor.execute("""
CREATE INDEX idx_observations_quality
ON observations(quality_flag)
""")

connection.commit()

station_count = cursor.execute(
    "SELECT COUNT(*) FROM stations"
).fetchone()[0]

observation_count = cursor.execute(
    "SELECT COUNT(*) FROM observations"
).fetchone()[0]

connection.close()

print("\nCAUVERY SQLITE DATABASE CREATED")
print("Stations:", station_count)
print("Observations:", observation_count)
print("Database:", DATABASE)
