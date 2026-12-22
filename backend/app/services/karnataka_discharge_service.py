from datetime import timedelta
import math
from pathlib import Path
import re
import sqlite3

from app.services.india_hydrology_service import (
    INVALID_QUALITY_FLAGS,
    STALE_AFTER_DAYS,
    TIMESTAMP_TIMEZONE_NOTE,
    TIMESTAMP_TIMEZONE_STATUS,
    get_historical_data_status,
    parse_observation_timestamp,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "karnataka_discharge.sqlite3"
)

# Configurable initial screening bound (NOT a universal physical limit for every
# river reach or canal). Values above this threshold are flagged as suspicious
# for investigation rather than deleted or declared confirmed invalid.
DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S = 50000.0

_REGULATOR_PATTERN = re.compile(
    r"(?:\bregulator\b|\bhead\s*regulator\b|\bhr\b)",
    re.IGNORECASE,
)
_CANAL_PATTERN = re.compile(
    r"(?:\bcanal\b|\bchann?al\b|\bdisty\b|\bdistributary\b|\bbranch\b|\bglbc\b|\bgrbc\b)",
    re.IGNORECASE,
)


def classify_kwd_station_category(
    station_id: str | None,
    station_type: str | None = None,
    river: str | None = None,
) -> dict:
    """Classify a KWD station without discarding original station_type metadata.

    Categories:
      - 'regulator': head regulators / branch regulators
      - 'canal': main/link canals and distributaries
      - 'natural_river_gauge': explicitly verified natural river gauge
      - 'unverified_water_station': station type not yet authoritatively verified
    """
    raw_type = str(station_type or "").strip().upper()
    name = str(station_id or "").strip()

    if _REGULATOR_PATTERN.search(name):
        return {
            "station_category": "regulator",
            "is_canal_or_regulator": True,
            "natural_river_eligible": False,
        }
    if _CANAL_PATTERN.search(name) or raw_type == "CANAL_OR_REGULATOR":
        return {
            "station_category": "canal",
            "is_canal_or_regulator": True,
            "natural_river_eligible": False,
        }
    if raw_type in {"RIVER_GAUGE", "NATURAL_RIVER_GAUGE"} and river and str(river).strip() not in {"", "-", "Unknown"}:
        return {
            "station_category": "natural_river_gauge",
            "is_canal_or_regulator": False,
            "natural_river_eligible": True,
        }
    return {
        "station_category": "unverified_water_station",
        "is_canal_or_regulator": False,
        "natural_river_eligible": False,
    }


def _enrich_kwd_station_row(row_dict: dict) -> dict:
    enriched = dict(row_dict)
    enriched.update(
        classify_kwd_station_category(
            station_id=enriched.get("station_id"),
            station_type=enriched.get("station_type"),
            river=enriched.get("river"),
        )
    )
    return enriched


def classify_kwd_discharge_plausibility(
    discharge,
    quality_flag: str | None = None,
    max_plausible_discharge_m3s: float = DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S,
    station_category: str | None = None,
) -> dict:
    """Non-destructive physical-plausibility screening for KWD discharge readings.

    Preserves raw values and existing quality flags. Suspicious high values are
    distinguished from confirmed invalid measurements and excluded from automated
    numerical calculations pending hydrological investigation.
    """
    flag = str(quality_flag or "").strip().upper()
    threshold = float(max_plausible_discharge_m3s)
    scope_note = (
        f"Initial screening threshold ({threshold:,.1f} m3/sec); not a universal "
        "physical limit for every river or canal."
    )
    if station_category in {"canal", "regulator"}:
        scope_note += f" Station category is '{station_category}' (not a natural river gauge)."

    if discharge is None or isinstance(discharge, bool):
        return {
            "plausibility_status": "missing_nonfinite",
            "plausibility_eligible_for_calculations": False,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": f"Discharge value is missing or non-numeric. {scope_note}",
        }
    try:
        val = float(discharge)
    except (TypeError, ValueError):
        return {
            "plausibility_status": "missing_nonfinite",
            "plausibility_eligible_for_calculations": False,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": f"Discharge value could not be parsed as float. {scope_note}",
        }
    if not math.isfinite(val):
        return {
            "plausibility_status": "missing_nonfinite",
            "plausibility_eligible_for_calculations": False,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": f"Discharge value is non-finite. {scope_note}",
        }
    if val < 0.0 or flag in {"NEGATIVE_REVIEW", "EXTREME_NEGATIVE_REVIEW"}:
        return {
            "plausibility_status": "invalid_negative",
            "plausibility_eligible_for_calculations": False,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": f"Negative discharge reading flagged for review. {scope_note}",
        }
    if flag in {"MISSING_NONFINITE", "NON_NUMERIC_REVIEW"}:
        return {
            "plausibility_status": "missing_nonfinite",
            "plausibility_eligible_for_calculations": False,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": f"Existing quality flag '{flag}' marks value unavailable. {scope_note}",
        }
    if val > threshold:
        return {
            "plausibility_status": "suspicious_extreme_high",
            "plausibility_eligible_for_calculations": False,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": (
                f"Suspicious extreme positive discharge ({val:,.2f} m3/sec > "
                f"{threshold:,.1f} m3/sec); retained for investigation and excluded "
                f"from automated calculations. {scope_note}"
            ),
        }
    if val == 0.0:
        return {
            "plausibility_status": "zero_review",
            "plausibility_eligible_for_calculations": True,
            "plausibility_threshold_m3s": threshold,
            "plausibility_reason": (
                f"Zero discharge reading retained as non-negative and flagged for review. {scope_note}"
            ),
        }
    return {
        "plausibility_status": "plausible_unverified",
        "plausibility_eligible_for_calculations": True,
        "plausibility_threshold_m3s": threshold,
        "plausibility_reason": (
            f"Within initial screening bound (<= {threshold:,.1f} m3/sec); source reading remains unverified. {scope_note}"
        ),
    }


def enrich_kwd_observation(
    observation: dict | None,
    max_plausible_discharge_m3s: float = DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S,
    station_category: str | None = None,
) -> dict | None:
    if not observation:
        return None
    enriched = dict(observation)
    enriched.update(
        classify_kwd_discharge_plausibility(
            discharge=enriched.get("discharge"),
            quality_flag=enriched.get("quality_flag"),
            max_plausible_discharge_m3s=max_plausible_discharge_m3s,
            station_category=station_category,
        )
    )
    return enriched


def get_connection():
    if not DATABASE.exists():
        raise FileNotFoundError(
            f"Karnataka discharge database not found: {DATABASE}"
        )

    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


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
        latest_valid_row = connection.execute("""
            SELECT MAX(timestamp)
            FROM observations
            WHERE discharge IS NOT NULL
              AND discharge >= 0
              AND (quality_flag IS NULL OR quality_flag NOT IN (
                  'NEGATIVE_REVIEW',
                  'EXTREME_NEGATIVE_REVIEW',
                  'MISSING_NONFINITE',
                  'NON_NUMERIC_REVIEW'
              ))
        """).fetchone()
        latest_valid_timestamp = latest_valid_row[0] if latest_valid_row else None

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

        data_status = get_historical_data_status(latest_valid_timestamp)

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
            "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
            "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest valid observation timestamp is older than 30 calendar days; future timestamps flagged separately",
            "prediction_supported": False,
            "sampling": "Mixed and irregular intervals; original timestamps preserved",
        }


def get_discharge_stations(state=None, station_type=None, exclude_canal_regulator=False):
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

        rows = [_enrich_kwd_station_row(dict(row)) for row in connection.execute(query, params).fetchall()]
        if exclude_canal_regulator:
            rows = [r for r in rows if not r.get("is_canal_or_regulator")]
        return rows


def _normalize_kwd_id(station_id: str) -> str:
    return str(station_id).removeprefix("KWD:").strip()


def get_discharge_station(station_id):
    normalized = _normalize_kwd_id(station_id)
    with get_connection() as connection:
        row = connection.execute("""
            SELECT * FROM stations
            WHERE station_id = ?
        """, (normalized,)).fetchone()

        return _enrich_kwd_station_row(dict(row)) if row else None


def get_discharge_station_status(
    station_id,
    max_plausible_discharge_m3s: float = DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S,
):
    """Metadata availability, latest plausible observation value, and freshness."""
    normalized = _normalize_kwd_id(station_id)
    station = get_discharge_station(normalized)

    if station is None:
        return {
            "station_metadata": "unavailable",
            "observation_availability": "unavailable",
            "data_type": "historical_observation",
            "freshness": "unavailable",
            "live_data": False,
            "latest_observation": None,
            "latest_value": None,
            "latest_quality_flag": None,
            "latest_plausibility_status": None,
            "unit": "m3/sec",
            "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
            "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest plausible observation timestamp is older than 30 calendar days; future timestamps flagged separately",
        }

    with get_connection() as connection:
        latest_row = connection.execute("""
            SELECT timestamp, discharge, quality_flag
            FROM observations
            WHERE station_id = ?
              AND discharge IS NOT NULL
              AND discharge >= 0
              AND discharge <= ?
              AND (quality_flag IS NULL OR quality_flag NOT IN (
                  'NEGATIVE_REVIEW',
                  'EXTREME_NEGATIVE_REVIEW',
                  'MISSING_NONFINITE',
                  'NON_NUMERIC_REVIEW'
              ))
            ORDER BY timestamp DESC
            LIMIT 1
        """, (normalized, float(max_plausible_discharge_m3s))).fetchone()
        if latest_row is None:
            latest_ts = None
            latest_val = None
            latest_flag = None
            latest_plausibility = None
        else:
            latest_ts = latest_row["timestamp"]
            latest_val = (
                round(float(latest_row["discharge"]), 4)
                if latest_row["discharge"] is not None
                else None
            )
            latest_flag = latest_row["quality_flag"]
            latest_plausibility = classify_kwd_discharge_plausibility(
                latest_row["discharge"],
                quality_flag=latest_flag,
                max_plausible_discharge_m3s=max_plausible_discharge_m3s,
                station_category=station.get("station_category"),
            )["plausibility_status"]

    data_status = get_historical_data_status(latest_ts)

    return {
        "station_metadata": "available",
        "station_category": station.get("station_category"),
        "is_canal_or_regulator": station.get("is_canal_or_regulator", False),
        "natural_river_eligible": station.get("natural_river_eligible", False),
        "observation_availability": (
            "available" if latest_ts else "unavailable"
        ),
        **data_status,
        "latest_value": latest_val,
        "latest_quality_flag": latest_flag,
        "latest_plausibility_status": latest_plausibility,
        "unit": "m3/sec",
        "max_plausible_discharge_m3s": float(max_plausible_discharge_m3s),
        "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
        "stale_after_days": STALE_AFTER_DAYS,
        "stale_rule": "stale when latest plausible observation timestamp is older than 30 calendar days; future timestamps flagged separately",
    }


def get_discharge_observations(
    station_id,
    start_date=None,
    end_date=None,
    limit=500,
    offset=0,
    latest_first=False,
    max_plausible_discharge_m3s: float = DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S,
):
    normalized = _normalize_kwd_id(station_id)
    with get_connection() as connection:
        station_row = connection.execute("""
            SELECT * FROM stations
            WHERE station_id = ?
        """, (normalized,)).fetchone()

        if not station_row:
            return None
        station_info = _enrich_kwd_station_row(dict(station_row))
        st_category = station_info.get("station_category")

        query = """
            SELECT timestamp, discharge, source_count, quality_flag
            FROM observations
            WHERE station_id = ?
        """
        params = [normalized]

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

        order_direction = "DESC" if latest_first else "ASC"
        query += f" ORDER BY timestamp {order_direction} LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = connection.execute(query, params).fetchall()
        enriched_observations = [
            enrich_kwd_observation(
                dict(row),
                max_plausible_discharge_m3s=max_plausible_discharge_m3s,
                station_category=st_category,
            )
            for row in rows
        ]

        bounds_row = connection.execute("""
            SELECT MIN(timestamp), MAX(timestamp)
            FROM observations
            WHERE station_id = ?
        """, (normalized,)).fetchone()
        latest_valid_row = connection.execute("""
            SELECT timestamp
            FROM observations
            WHERE station_id = ?
              AND discharge IS NOT NULL
              AND discharge >= 0
              AND discharge <= ?
              AND (quality_flag IS NULL OR quality_flag NOT IN (
                  'NEGATIVE_REVIEW',
                  'EXTREME_NEGATIVE_REVIEW',
                  'MISSING_NONFINITE',
                  'NON_NUMERIC_REVIEW'
              ))
            ORDER BY timestamp DESC
            LIMIT 1
        """, (normalized, float(max_plausible_discharge_m3s))).fetchone()
        latest_valid_ts = latest_valid_row[0] if latest_valid_row else None
        data_status = get_historical_data_status(latest_valid_ts)
        obs_availability = "available" if latest_valid_ts is not None else "unavailable"

        return {
            "total_records": total,
            "limit": limit,
            "offset": offset,
            "station_category": st_category,
            "is_canal_or_regulator": station_info.get("is_canal_or_regulator", False),
            "natural_river_eligible": station_info.get("natural_river_eligible", False),
            "max_plausible_discharge_m3s": float(max_plausible_discharge_m3s),
            "observations": enriched_observations,
            "data_type": data_status["data_type"],
            "freshness": data_status["freshness"],
            "live_data": data_status["live_data"],
            "latest_observation": data_status["latest_observation"],
            "latest_valid_observation": latest_valid_ts,
            "observation_availability": obs_availability,
            "station_actual_period": {
                "start": bounds_row[0] if bounds_row else None,
                "end": bounds_row[1] if bounds_row else None,
            },
            "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
            "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
            "stale_after_days": STALE_AFTER_DAYS,
            "stale_rule": "stale when latest plausible observation timestamp is older than 30 calendar days; future timestamps flagged separately",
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

