import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/india"

SOURCES = [
    {
        "name": "CAUVERY",
        "catalogue": DATA / "cwc_cauvery_station_catalogue.csv",
        "observations": DATA / "cwc_cauvery_observations.csv",
    },
    {
        "name": "GODAVARI",
        "catalogue": DATA / "cwc_godavari_station_catalogue.csv",
        "observations": DATA / "cwc_godavari_observations.csv",
    },
]

DATABASE = DATA / "cwc_india.sqlite3"


def main():
    for source in SOURCES:
        for key in ("catalogue", "observations"):
            if not source[key].exists():
                raise FileNotFoundError(source[key])

    # Build in a temporary database first; replace target only on success.
    temporary = DATA / "cwc_india_building.sqlite3"

    if temporary.exists():
        temporary.unlink()

    connection = sqlite3.connect(temporary)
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

    total_stations = 0
    total_observations = 0
    next_source_row = 1

    for source in SOURCES:
        print(f"\nImporting {source['name']} stations...")

        with source["catalogue"].open(
            encoding="utf-8-sig", newline=""
        ) as file:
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
                    float(row["latitude"]) if row["latitude"] else None,
                    float(row["longitude"]) if row["longitude"] else None,
                    float(row["rl_of_zero_gauge"])
                        if row["rl_of_zero_gauge"] else None,
                    float(row["mean_sea_level"])
                        if row["mean_sea_level"] else None,
                    row["discharge_data_available"],
                    row["first_timestamp"] or None,
                    row["last_timestamp"] or None,
                    int(row["record_count"]),
                ))
                total_stations += 1

        print(f"Importing {source['name']} observations...")

        batch = []

        with source["observations"].open(
            encoding="utf-8-sig", newline=""
        ) as file:
            reader = csv.DictReader(file)

            for row in reader:
                batch.append((
                    next_source_row,
                    row["station_id"],
                    row["timestamp"] or None,
                    row["raw_reading"],
                    float(row["numeric_reading"])
                        if row["numeric_reading"] else None,
                    row["quality_flag"],
                ))

                next_source_row += 1

                if len(batch) >= 10000:
                    cursor.executemany("""
                    INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)
                    """, batch)

                    total_observations += len(batch)
                    batch.clear()

            if batch:
                cursor.executemany("""
                INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)
                """, batch)
                total_observations += len(batch)

        connection.commit()
        print(f"{source['name']} import complete.")

    cursor.execute("""
    CREATE INDEX idx_observations_station_time
    ON observations(station_id, timestamp)
    """)

    cursor.execute("""
    CREATE INDEX idx_observations_quality
    ON observations(quality_flag)
    """)

    cursor.execute("""
    CREATE INDEX idx_stations_river
    ON stations(river)
    """)

    cursor.execute("""
    CREATE INDEX idx_stations_state
    ON stations(state)
    """)

    connection.commit()

    actual_stations = cursor.execute(
        "SELECT COUNT(*) FROM stations"
    ).fetchone()[0]

    actual_observations = cursor.execute(
        "SELECT COUNT(*) FROM observations"
    ).fetchone()[0]

    river_counts = cursor.execute("""
        SELECT river, COUNT(*)
        FROM stations
        GROUP BY river
        ORDER BY river
    """).fetchall()

    connection.close()

    if actual_stations != total_stations:
        raise RuntimeError("Station count validation failed.")

    if actual_observations != total_observations:
        raise RuntimeError("Observation count validation failed.")

    if DATABASE.exists():
        DATABASE.unlink()

    temporary.replace(DATABASE)

    print("\nINDIA CWC DATABASE CREATED")
    print("Stations:", f"{actual_stations:,}")
    print("Observations:", f"{actual_observations:,}")
    print("River station counts:", river_counts)
    print("Database:", DATABASE)


if __name__ == "__main__":
    main()
