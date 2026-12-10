
import sqlite3
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import params

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STALE_AFTER_DAYS = 30

DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "cwc_india.sqlite3"
)


def classify_cwc_reading(
    raw_reading=None,
    numeric_reading=None,
    quality_flag=None,
):
    """Classify CWC provider text without inferring a measurement convention."""
    flag = (
        str(quality_flag).strip().upper()
        if quality_flag is not None
        else ""
    )

    numeric = None
    if isinstance(numeric_reading, (int, float)):
        numeric = float(numeric_reading)
        if not math.isfinite(numeric):
            numeric = None
    else:
        if numeric_reading is not None:
            try:
                parsed = float(numeric_reading)
                if math.isfinite(parsed):
                    numeric = parsed
            except (TypeError, ValueError):
                pass

    raw_numeric = None
    if raw_reading is not None:
        try:
            parsed_raw = float(raw_reading)
            if math.isfinite(parsed_raw):
                raw_numeric = parsed_raw
        except (TypeError, ValueError):
            pass

    raw_matches_numeric = (
        raw_numeric is None
        or numeric is None
        or raw_numeric == numeric
    )

    if flag == "FINITE_UNVERIFIED":
        reading_status = (
            "finite_unverified"
            if (
                numeric is not None
                and numeric >= 0
                and raw_numeric is not None
                and raw_numeric == numeric
            )
            else "unknown"
        )
    elif flag == "NEGATIVE_REVIEW":
        reading_status = (
            "negative_review"
            if (
                numeric is not None
                and numeric < 0
                and raw_numeric is not None
                and raw_numeric == numeric
            )
            else "unknown"
        )
    elif flag == "EXTREME_NEGATIVE_REVIEW":
        reading_status = (
            "extreme_negative_review"
            if (
                numeric is not None
                and numeric < 0
                and raw_numeric is not None
                and raw_numeric == numeric
            )
            else "unknown"
        )
    elif flag == "MISSING_NONFINITE":
        reading_status = (
            "missing_nonfinite"
            if numeric is None and raw_numeric is None
            else "unknown"
        )
    elif flag == "NON_NUMERIC_REVIEW":
        reading_status = (
            "non_numeric_review"
            if numeric is None and raw_numeric is None
            else "unknown"
        )
    else:
        reading_status = "unknown"

    return {
        "reading_status": reading_status,
        "measurement_convention": "unknown",
        "measurement_convention_status": "unverified",
        "validated_for_flood_decisions": False,
    }


def enrich_cwc_observation(observation):
    if not observation:
        return None

    enriched = dict(observation)
    enriched.update(classify_cwc_reading(
        raw_reading=enriched.get("raw_reading"),
        numeric_reading=enriched.get("numeric_reading"),
        quality_flag=enriched.get("quality_flag"),
    ))
    return enriched


def get_connection():
    if not DATABASE.exists():
        raise FileNotFoundError(
            f"Indian hydrology database not found: {DATABASE}"
        )

    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def parse_observation_timestamp(timestamp):
    if not timestamp:
        return None

    try:
        parsed = datetime.fromisoformat(
            str(timestamp).replace("Z", "+00:00")
        )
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
    freshness = "stale" if parsed < cutoff else "fresh"

    return {
        "data_type": "historical_observation",
        "freshness": freshness,
        "live_data": False,
        "latest_observation": parsed.isoformat(),
    }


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
        observations = [
            enrich_cwc_observation(dict(row))
            for row in rows
        ]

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
            "observations": observations,
            "data_type": data_status["data_type"],
            "freshness": data_status["freshness"],
            "live_data": data_status["live_data"],
            "latest_observation": data_status["latest_observation"],
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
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

        first_timestamp, last_timestamp = connection.execute("""
            SELECT MIN(timestamp), MAX(timestamp)
            FROM observations
        """).fetchone()
        data_status = get_historical_data_status(last_timestamp)

        return {
            "dataset": "CWC Cauvery River Water Level Telemetry",
            "agency": "Central Water Commission",
            "period": "2021-2025",
            "actual_period": {
                "start": first_timestamp,
                "end": last_timestamp,
            },
            # Preserved compatibility label; actual range is in actual_period.start/end.
            "dataset_period": "2021-2025",
            "dataset_period_note": (
                "Legacy compatibility label; the actual observed range is in "
                "actual_period.start and actual_period.end."
            ),
            "data_type": "Historical hourly water-level telemetry",
            "observation_type": "historical_observation",
            "freshness": data_status["freshness"],
            "live_data": data_status["live_data"],
            "latest_observation": data_status["latest_observation"],
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest observation timestamp is older than 30 calendar days",
            "stations": stations,
            "observations": observations,
            "state_coverage": [dict(row) for row in states],
            "quality_summary": [dict(row) for row in quality],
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

        return enrich_cwc_observation(dict(row) if row else None)