import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STALE_AFTER_DAYS = 30
DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "karnataka_discharge.sqlite3"
)


def get_connection():
    if not DATABASE.exists():
        raise FileNotFoundError(
            f"Karnataka discharge database not found: {DATABASE}"
        )

    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def parse_observation_timestamp(timestamp):
    if not timestamp:
        return None

    try:
        parsed = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def get_historical_data_status(latest_timestamp):
    """Historical records are stale after 30 calendar days since latest observation."""
    parsed = parse_observation_timestamp(latest_timestamp)

    if parsed is None:
        return {
            "data_type": "historical_observation",
            "freshness": "unavailable",
            "live_data": False,
            "latest_observation": None,
        }

    cutoff = datetime.now(timezone.utc) - timedelta(days=STALE_AFTER_DAYS)

    return {
        "data_type": "historical_observation",
        "freshness": "stale" if parsed < cutoff else "fresh",
        "live_data": False,
        "latest_observation": parsed.isoformat(),
    }


def get_discharge_summary():
    with get_connection() as connection:
        def count(query):
            return connection.execute(query).fetchone()[0]

        stations = count("SELECT COUNT(*) FROM stations")
        raw_records = count("SELECT COUNT(*) FROM raw_observations")
        canonical = count("SELECT COUNT(*) FROM observations")
        conflicts = count("SELECT COUNT(*) FROM conflicts")

        first_timestamp, last_timestamp = connection.execute("""
            SELECT MIN(timestamp), MAX(timestamp)
            FROM raw_observations
        """).fetchone()

        state_coverage = connection.execute("""
            SELECT state, COUNT(*) AS stations
            FROM stations
            GROUP BY state
            ORDER BY state
        """).fetchall()

        station_types = connection.execute("""
            SELECT station_type, COUNT(*) AS stations
            FROM stations
            GROUP BY station_type
            ORDER BY station_type
        """).fetchall()

        quality = connection.execute("""
            SELECT quality_flag, record_count
            FROM quality_summary
            ORDER BY quality_flag
        """).fetchall()

        data_status = get_historical_data_status(last_timestamp)

        return {
            "dataset": "Karnataka Water Department River Discharge Telemetry",
            "agency": "Karnataka Water Department",
            "measurement": "River water discharge",
            "unit": "m3/sec",
            "actual_period": {
                "start": first_timestamp,
                "end": last_timestamp,
            },
            "stations": stations,
            "raw_records": raw_records,
            "canonical_observations": canonical,
            "conflicting_timestamps": conflicts,
            "state_coverage": [
                dict(row) for row in state_coverage
            ],
            "station_types": [
                dict(row) for row in station_types
            ],
            "quality_summary": [
                dict(row) for row in quality
            ],
            "data_type": data_status["data_type"],
            "freshness": data_status["freshness"],
            "live_data": data_status["live_data"],
            "latest_observation": data_status["latest_observation"],
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
            "prediction_supported": False,
            "sampling": "Mixed and irregular intervals; original timestamps preserved",
        }


def get_discharge_stations(state=None, station_type=None):
    with get_connection() as connection:
        query = "SELECT * FROM stations WHERE 1=1"
        params = []

        if state:
            query += " AND LOWER(state) = LOWER(?)"
            params.append(state)

        if station_type:
            query += " AND station_type = ?"
            params.append(station_type.upper())

        query += " ORDER BY district, station_id"

        rows = connection.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def get_discharge_station(station_id):
    with get_connection() as connection:
        row = connection.execute("""
            SELECT * FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        return dict(row) if row else None


def get_discharge_station_status(station_id):
    """Metadata availability and observation freshness are reported separately."""
    station = get_discharge_station(station_id)

    if station is None:
        return {
            "station_metadata": "unavailable",
            "observation_availability": "unavailable",
            "data_type": "historical_observation",
            "freshness": "unavailable",
            "live_data": False,
            "latest_observation": None,
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
        }

    with get_connection() as connection:
        latest_row = connection.execute("""
            SELECT MAX(timestamp)
            FROM observations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

    data_status = get_historical_data_status(latest_row[0])

    return {
        "station_metadata": "available",
        "observation_availability": (
            "available" if latest_row[0] else "unavailable"
        ),
        **data_status,
        "stale_after_days": STALE_AFTER_DAYS,
        "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
    }


def get_discharge_observations(
    station_id,
    start_date=None,
    end_date=None,
    limit=500,
    offset=0,
):
    with get_connection() as connection:
        station = connection.execute("""
            SELECT station_id FROM stations
            WHERE station_id = ?
        """, (station_id,)).fetchone()

        if not station:
            return None

        query = """
            SELECT timestamp, discharge, source_count, quality_flag
            FROM observations
            WHERE station_id = ?
        """
        params = [station_id]

        if start_date:
            query += " AND timestamp >= ?"
            params.append(start_date.isoformat())

        if end_date:
            query += " AND timestamp < ?"
            params.append(
                (end_date + timedelta(days=1)).isoformat()
            )

        total = connection.execute(
            "SELECT COUNT(*) FROM (" + query + ")",
            params,
        ).fetchone()[0]

        query += " ORDER BY timestamp LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = connection.execute(query, params).fetchall()

        latest_row = connection.execute("""
            SELECT MAX(timestamp)
            FROM observations
            WHERE station_id = ?
        """, (station_id,)).fetchone()
        data_status = get_historical_data_status(latest_row[0])

        return {
            "total_records": total,
            "limit": limit,
            "offset": offset,
            "observations": [dict(row) for row in rows],
            "data_type": data_status["data_type"],
            "freshness": data_status["freshness"],
            "live_data": data_status["live_data"],
            "latest_observation": data_status["latest_observation"],
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
        }


def get_discharge_conflicts(
    station_id=None,
    limit=100,
    offset=0,
):
    with get_connection() as connection:
        query = """
            SELECT station_id, timestamp, candidate_readings,
                   source_rows, row_count
            FROM conflicts
            WHERE 1=1
        """
        params = []

        if station_id:
            query += " AND station_id = ?"
            params.append(station_id)

        total = connection.execute(
            "SELECT COUNT(*) FROM (" + query + ")",
            params,
        ).fetchone()[0]

        query += " ORDER BY timestamp DESC, station_id LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = connection.execute(query, params).fetchall()

        return {
            "total_conflicts": total,
            "limit": limit,
            "offset": offset,
            "conflicts": [dict(row) for row in rows],
        }

