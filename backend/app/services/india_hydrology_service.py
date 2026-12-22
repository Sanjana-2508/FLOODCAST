
import sqlite3
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import params

PROJECT_ROOT = Path(__file__).resolve().parents[3]
STALE_AFTER_DAYS = 30
TIMESTAMP_TIMEZONE_STATUS = "assumed_utc_source_naive"
TIMESTAMP_TIMEZONE_NOTE = (
    "Source observation timestamps do not include explicit timezone offsets; "
    "stored values are preserved verbatim and assumed UTC for freshness checks "
    "(original source timezone convention unverified)."
)
INVALID_QUALITY_FLAGS = (
    "MISSING_NONFINITE",
    "NEGATIVE_REVIEW",
    "EXTREME_NEGATIVE_REVIEW",
    "NON_NUMERIC_REVIEW",
)

DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "cwc_india.sqlite3"
)

EXPANDED_DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "cwc_expanded_india.sqlite3"
)

PHASE5B_DATABASE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "india"
    / "cwc_phase5b_india.sqlite3"
)

_SUMMARY_CACHE: dict[tuple, dict] = {}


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


def _get_expanded_connection():
    if not EXPANDED_DATABASE.exists():
        return None
    connection = sqlite3.connect(EXPANDED_DATABASE)
    connection.row_factory = sqlite3.Row
    return connection


def _iter_connections():
    yield get_connection()
    expanded = _get_expanded_connection()
    if expanded is not None:
        yield expanded
    if PHASE5B_DATABASE.exists():
        p5b = sqlite3.connect(PHASE5B_DATABASE)
        p5b.row_factory = sqlite3.Row
        yield p5b


def _all_connections():
    return list(_iter_connections())


def _normalize_station_row(row_dict: dict) -> dict:
    mtype = str(row_dict.get("measurement_type") or "WATER_LEVEL").strip().upper()
    if mtype not in {"WATER_LEVEL", "DISCHARGE"}:
        mtype = "WATER_LEVEL"
    unit = row_dict.get("unit") or ("m3/sec" if mtype == "DISCHARGE" else "m")
    agency = row_dict.get("agency") or "CWC"
    source_type = row_dict.get("source_type") or "CWC"
    row_dict["agency"] = agency
    row_dict["source_type"] = source_type
    row_dict["measurement_type"] = mtype
    row_dict["unit"] = unit
    row_dict["station_category"] = row_dict.get("station_category") or "river_gauge"
    row_dict["measurement_convention_status"] = row_dict.get("measurement_convention_status") or "unverified"
    return row_dict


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


def get_historical_data_status(latest_timestamp, reference_time: datetime | None = None):
    """Historical records are stale after 30 calendar days; future timestamps are flagged."""
    parsed = parse_observation_timestamp(latest_timestamp)

    if parsed is None:
        return {
            "data_type": "historical_observation",
            "freshness": "unavailable",
            "live_data": False,
            "latest_observation": None,
            "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
        }

    now_utc = reference_time.astimezone(timezone.utc) if reference_time else datetime.now(timezone.utc)
    if parsed > now_utc:
        freshness = "future_timestamp"
    elif parsed < now_utc - timedelta(days=STALE_AFTER_DAYS):
        freshness = "stale"
    else:
        freshness = "fresh"

    return {
        "data_type": "historical_observation",
        "freshness": freshness,
        "live_data": False,
        "latest_observation": parsed.isoformat(),
        "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
    }


def _query_station_rows(connection, state=None, river=None, basin=None, source_type=None, measurement_type=None):
    query = "SELECT * FROM stations WHERE 1=1"
    params = []

    if state:
        query += " AND LOWER(state) = LOWER(?)"
        params.append(state)

    if river:
        query += " AND LOWER(river) = LOWER(?)"
        params.append(river)

    if basin:
        query += " AND LOWER(basin) = LOWER(?)"
        params.append(basin)

    query += " ORDER BY state, district, station"
    rows = [_normalize_station_row(dict(row)) for row in connection.execute(query, params).fetchall()]
    if source_type:
        target_st = source_type.strip().upper()
        rows = [r for r in rows if str(r.get("source_type") or "").upper() == target_st]
    if measurement_type:
        target_mt = measurement_type.strip().upper()
        rows = [r for r in rows if str(r.get("measurement_type") or "").upper() == target_mt]
    return rows


def get_all_indian_stations(state=None, river=None, basin=None, source_type=None, measurement_type=None):
    combined = []
    seen_ids = set()
    for conn in _iter_connections():
        try:
            for item in _query_station_rows(
                conn,
                state=state,
                river=river,
                basin=basin,
                source_type=source_type,
                measurement_type=measurement_type,
            ):
                sid = item.get("station_id")
                if sid and sid not in seen_ids:
                    seen_ids.add(sid)
                    combined.append(item)
        finally:
            conn.close()
    combined.sort(key=lambda r: (str(r.get("state") or ""), str(r.get("district") or ""), str(r.get("station") or "")))
    return combined


def get_indian_station(station_id):
    normalized_id = str(station_id).removeprefix("CWC:").strip()
    for conn in _iter_connections():
        try:
            row = conn.execute(
                "SELECT * FROM stations WHERE station_id = ?",
                (normalized_id,),
            ).fetchone()
            if row:
                return _normalize_station_row(dict(row))
        finally:
            conn.close()
    return None


def _get_station_connection(station_id: str):
    normalized_id = str(station_id).removeprefix("CWC:").strip()
    for conn in _iter_connections():
        station = conn.execute(
            "SELECT station_id FROM stations WHERE station_id = ?",
            (normalized_id,),
        ).fetchone()
        if station:
            return conn, normalized_id
        conn.close()
    return None, normalized_id


def get_station_observations(
    station_id,
    start_date=None,
    end_date=None,
    limit=500,
    offset=0,
    latest_first=False,
):
    connection, normalized_id = _get_station_connection(station_id)
    if connection is None:
        return None

    try:
        obs_cols = [r[1] for r in connection.execute("PRAGMA table_info(observations)").fetchall()]
        extra_cols = ", ".join(c for c in ("unit", "measurement_type", "source_dataset", "observation_frequency") if c in obs_cols)
        select_cols = (
            "source_row, station_id, timestamp, raw_reading, numeric_reading, quality_flag"
            + (f", {extra_cols}" if extra_cols else "")
        )
        query = f"""
            SELECT {select_cols}
            FROM observations
            WHERE station_id = ?
        """
        params = [normalized_id]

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

        order_direction = "DESC" if latest_first else "ASC"
        query += f" ORDER BY timestamp {order_direction} LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        rows = connection.execute(
            query, params
        ).fetchall()
        observations = [
            enrich_cwc_observation(dict(row))
            for row in rows
        ]

        bounds_row = connection.execute("""
            SELECT MIN(timestamp), MAX(timestamp)
            FROM observations
            WHERE station_id = ?
        """, (normalized_id,)).fetchone()
        latest_valid_row = connection.execute("""
            SELECT timestamp
            FROM observations
            WHERE station_id = ?
              AND numeric_reading IS NOT NULL
              AND numeric_reading >= 0
              AND quality_flag NOT IN (
                  'MISSING_NONFINITE',
                  'NEGATIVE_REVIEW',
                  'EXTREME_NEGATIVE_REVIEW',
                  'NON_NUMERIC_REVIEW'
              )
            ORDER BY timestamp DESC
            LIMIT 1
        """, (normalized_id,)).fetchone()
        latest_valid_ts = latest_valid_row[0] if latest_valid_row else None
        data_status = get_historical_data_status(latest_valid_ts)
        obs_availability = "available" if latest_valid_ts is not None else "unavailable"

        return {
            "total_records": total,
            "limit": limit,
            "offset": offset,
            "observations": observations,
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
            "stale_rule": "stale when latest valid observation timestamp is older than 30 calendar days; future timestamps flagged separately",
        }
    finally:
        connection.close()


def get_india_data_summary():
    cache_key = tuple(
        (str(p), p.stat().st_mtime_ns if p.exists() else 0, p.stat().st_size if p.exists() else 0)
        for p in (DATABASE, EXPANDED_DATABASE, PHASE5B_DATABASE)
    )
    if cache_key in _SUMMARY_CACHE:
        return _SUMMARY_CACHE[cache_key]

    stations_total = 0
    observations_total = 0
    quality_counts: dict[str | None, int] = {}
    state_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    measurement_counts: dict[str, int] = {}
    basins_set: set[str] = set()
    min_ts = None
    max_ts = None
    max_valid_ts = None

    for conn in _iter_connections():
        try:
            st_cols = {r[1] for r in conn.execute("PRAGMA table_info(stations)").fetchall()}
            stations_total += conn.execute("SELECT COUNT(*) FROM stations").fetchone()[0]

            for qflag, cnt, first_ts, last_ts in conn.execute(
                """
                SELECT quality_flag, COUNT(*) AS records, MIN(timestamp), MAX(timestamp)
                FROM observations
                GROUP BY quality_flag
                """
            ).fetchall():
                cnt_int = int(cnt)
                observations_total += cnt_int
                quality_counts[qflag] = quality_counts.get(qflag, 0) + cnt_int
                if first_ts and (min_ts is None or first_ts < min_ts):
                    min_ts = first_ts
                if last_ts and (max_ts is None or last_ts > max_ts):
                    max_ts = last_ts
                if last_ts and qflag not in INVALID_QUALITY_FLAGS and (
                    max_valid_ts is None or last_ts > max_valid_ts
                ):
                    max_valid_ts = last_ts

            extra_select = (
                "COALESCE(source_type, 'CWC'), COALESCE(measurement_type, 'WATER_LEVEL')"
                if {"source_type", "measurement_type"}.issubset(st_cols)
                else "'CWC', 'WATER_LEVEL'"
            )
            for st_name, bn_name, s_type, m_type in conn.execute(
                f"SELECT state, basin, {extra_select} FROM stations"
            ).fetchall():
                key = str(st_name or "Unknown")
                state_counts[key] = state_counts.get(key, 0) + 1
                if bn_name:
                    basins_set.add(str(bn_name))
                skey = str(s_type or "CWC")
                mkey = str(m_type or "WATER_LEVEL")
                source_counts[skey] = source_counts.get(skey, 0) + 1
                measurement_counts[mkey] = measurement_counts.get(mkey, 0) + 1
        finally:
            conn.close()

    data_status = get_historical_data_status(max_valid_ts)

    summary = {
        "dataset": "CWC & NWIC Partner India River Monitoring Network",
        "agency": "Central Water Commission & State Water Resources Partners",
        "period": "2021-2025",
        "actual_period": {
            "start": min_ts,
            "end": max_ts,
        },
        # Preserved compatibility label; actual range is in actual_period.start/end.
        "dataset_period": "2021-2025",
        "dataset_period_note": (
            "Legacy compatibility label; the actual observed range is in "
            "actual_period.start and actual_period.end."
        ),
        "data_type": "Historical multi-agency water-level and discharge observations",
        "observation_type": "historical_observation",
        "freshness": data_status["freshness"],
        "live_data": data_status["live_data"],
        "latest_observation": data_status["latest_observation"],
        "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
        "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
        "stale_after_days": STALE_AFTER_DAYS,
        "stale_rule": "stale when latest valid observation timestamp is older than 30 calendar days; future timestamps flagged separately",
        "stations": stations_total,
        "observations": observations_total,
        "basin_count": len(basins_set),
        "basins_covered": sorted(basins_set),
        "source_breakdown": source_counts,
        "measurement_breakdown": measurement_counts,
        "state_coverage": [
            {"state": k, "stations": state_counts[k]}
            for k in sorted(state_counts.keys())
        ],
        "quality_summary": [
            {"quality_flag": k, "records": quality_counts[k]}
            for k in sorted(quality_counts.keys(), key=lambda v: str(v or ""))
        ],
        "prediction_supported": False,
    }
    _SUMMARY_CACHE[cache_key] = summary
    return summary


def get_latest_observations_by_station_ids(station_ids: list[str]) -> dict[str, dict]:
    """Batch-fetch latest valid observation for multiple stations with minimal SQLite opens."""
    remaining = {str(sid).removeprefix("CWC:").strip() for sid in station_ids if sid}
    results: dict[str, dict] = {}
    if not remaining:
        return results

    for conn in _iter_connections():
        if not remaining:
            conn.close()
            break
        try:
            present_ids = {
                row[0]
                for row in conn.execute("SELECT station_id FROM stations").fetchall()
                if row[0] in remaining
            }
            for sid in present_ids:
                row = conn.execute(
                    """
                    SELECT source_row, station_id, timestamp,
                           raw_reading, numeric_reading, quality_flag
                    FROM observations
                    WHERE station_id = ?
                      AND numeric_reading IS NOT NULL
                      AND numeric_reading >= 0
                      AND quality_flag NOT IN (
                          'MISSING_NONFINITE',
                          'NEGATIVE_REVIEW',
                          'EXTREME_NEGATIVE_REVIEW',
                          'NON_NUMERIC_REVIEW'
                      )
                    ORDER BY timestamp DESC
                    LIMIT 1
                    """,
                    (sid,),
                ).fetchone()
                enriched = enrich_cwc_observation(dict(row) if row else None)
                if enriched is not None:
                    results[sid] = enriched
                remaining.discard(sid)
        finally:
            conn.close()
    return results


def get_latest_station_observation(station_id):
    connection, normalized_id = _get_station_connection(station_id)
    if connection is None:
        return None
    try:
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
                  'NEGATIVE_REVIEW',
                  'EXTREME_NEGATIVE_REVIEW',
                  'NON_NUMERIC_REVIEW'
              )
            ORDER BY timestamp DESC
            LIMIT 1
            """,
            (normalized_id,),
        ).fetchone()

        return enrich_cwc_observation(dict(row) if row else None)
    finally:
        connection.close()