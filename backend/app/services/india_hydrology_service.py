
import sqlite3
from datetime import timedelta
from pathlib import Path

from fastapi import params

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "cwc_india.sqlite3"
)


def get_connection():
    if not DATABASE.exists():
        raise FileNotFoundError(
            f"Indian hydrology database not found: {DATABASE}"
        )

    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def get_all_indian_stations(state=None, river=None):
    with get_connection() as connection:
        query = "SELECT * FROM stations WHERE 1=1"
        params = []

        if state:
            query += " AND LOWER(state) = LOWER(?)"
            params.append(state)

        if river:
            query += " AND LOWER(river) = LOWER(?)"
            params.append(river)

        query += " ORDER BY state, district, station"

        rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def get_indian_station(station_id):
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM stations WHERE station_id = ?",
            (station_id,)
        ).fetchone()

        return dict(row) if row else None


def get_station_observations(
    station_id,
    start_date=None,
    end_date=None,
    limit=500,
    offset=0,
):
    with get_connection() as connection:
        station = connection.execute(
            "SELECT station_id FROM stations WHERE station_id = ?",
            (station_id,)
        ).fetchone()

        if not station:
            return None

        query = """
            SELECT source_row, station_id, timestamp,
                   raw_reading, numeric_reading, quality_flag
            FROM observations
            WHERE station_id = ?
        """
        params = [station_id]

        if start_date:
            query += " AND timestamp >= ?"
            params.append(start_date.isoformat())

        if end_date:
            query += " AND timestamp < ?"
            params.append((end_date + timedelta(days=1)).isoformat())

        count_query = "SELECT COUNT(*) FROM (" + query + ")"
        total = connection.execute(
            count_query, params
        ).fetchone()[0]

        query += " ORDER BY timestamp LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = connection.execute(
            query, params
        ).fetchall()

        return {
            "total_records": total,
            "limit": limit,
            "offset": offset,
            "observations": [dict(row) for row in rows],
        }


def get_india_data_summary():
    with get_connection() as connection:
        stations = connection.execute(
            "SELECT COUNT(*) FROM stations"
        ).fetchone()[0]

        observations = connection.execute(
            "SELECT COUNT(*) FROM observations"
        ).fetchone()[0]

        quality = connection.execute("""
            SELECT quality_flag, COUNT(*) AS records
            FROM observations
            GROUP BY quality_flag
            ORDER BY quality_flag
        """).fetchall()

        states = connection.execute("""
            SELECT state, COUNT(*) AS stations
            FROM stations
            GROUP BY state
            ORDER BY state
        """).fetchall()

        return {
            "dataset": "CWC Cauvery River Water Level Telemetry",
            "agency": "Central Water Commission",
            "period": "2021-2025",
            "data_type": "Historical hourly water-level telemetry",
            "stations": stations,
            "observations": observations,
            "state_coverage": [dict(row) for row in states],
            "quality_summary": [dict(row) for row in quality],
            "live_data": False,
            "prediction_supported": False,
        }

def get_latest_station_observation(station_id):
    with get_connection() as connection:
        row = connection.execute(
            """
            SELECT source_row, station_id, timestamp,
                   raw_reading, numeric_reading, quality_flag
            FROM observations
            WHERE station_id = ?
              AND numeric_reading IS NOT NULL
              AND numeric_reading >= 0
              AND quality_flag NOT IN (
                  'MISSING_NONFINITE',
                  'NEGATIVE_REVIEW'
              )
            ORDER BY timestamp DESC
            LIMIT 1
            """,
            (station_id,),
        ).fetchone()

        return dict(row) if row else None