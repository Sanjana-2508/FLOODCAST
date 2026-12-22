from datetime import date, datetime, timedelta, timezone
import math

import pandas as pd

from app.services.india_hydrology_service import (
    INVALID_QUALITY_FLAGS,
    STALE_AFTER_DAYS,
    TIMESTAMP_TIMEZONE_NOTE,
    TIMESTAMP_TIMEZONE_STATUS,
    get_all_indian_stations,
    get_indian_station,
    get_latest_station_observation,
    get_station_observations,
    parse_observation_timestamp,
)
from app.services.karnataka_discharge_service import (
    DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S,
    classify_kwd_discharge_plausibility,
    get_discharge_observations,
    get_discharge_station,
    get_discharge_station_status,
    get_discharge_stations,
)


def _finite_number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def _in_date_range(timestamp_str: str | None, start_date: date | None, end_date: date | None) -> bool:
    if not timestamp_str:
        return False
    if start_date is None and end_date is None:
        return True
    try:
        parsed = pd.Timestamp(timestamp_str).date()
    except (TypeError, ValueError):
        return False
    if start_date and parsed < start_date:
        return False
    if end_date and parsed > end_date:
        return False
    return True


def _regional_donor_estimates(
    normalized_source: str,
    target_station: dict,
    unit: str,
    generated_at: str,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[list[dict], str | None]:
    """Estimate baseline readings from up to 3 nearest same-agency donor stations with real records."""
    t_lat = _finite_number(target_station.get("latitude"))
    t_lon = _finite_number(target_station.get("longitude"))
    if t_lat is None or t_lon is None:
        return [], None

    target_id = target_station.get("station_id")
    target_basin = str(target_station.get("basin") or "").strip().lower()

    if normalized_source == "KWD":
        candidates = get_discharge_stations(exclude_canal_regulator=True)
        ranked = []
        for cand in candidates:
            cid = cand.get("station_id")
            if (
                not cid
                or cid == target_id
                or cand.get("is_canal_or_regulator")
                or not cand.get("natural_river_eligible")
            ):
                continue
            c_lat = _finite_number(cand.get("latitude"))
            c_lon = _finite_number(cand.get("longitude"))
            if c_lat is None or c_lon is None:
                continue
            dist = _haversine_km(t_lat, t_lon, c_lat, c_lon)
            if dist <= 250.0:
                ranked.append((dist, cand))
        ranked.sort(key=lambda item: item[0])

        donor_series: list[tuple[float, str, list[dict]]] = []
        for dist, cand in ranked[:12]:
            status = get_discharge_station_status(cand["station_id"])
            if status["observation_availability"] != "available":
                continue
            obs = get_discharge_observations(
                cand["station_id"],
                start_date=start_date,
                end_date=end_date,
                limit=24,
                offset=0,
                latest_first=True,
            )
            valid_rows = [
                row for row in (obs["observations"] if obs else [])
                if _finite_number(row.get("discharge")) is not None
                and float(row["discharge"]) >= 0
                and float(row["discharge"]) <= DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S
                and str(row.get("quality_flag") or "").upper() not in INVALID_QUALITY_FLAGS
                and row.get("plausibility_eligible_for_calculations", True)
                and row.get("timestamp")
            ]
            if len(valid_rows) >= 3:
                # Restore chronological order within the newest 24-record window.
                valid_rows.reverse()
                donor_series.append((max(dist, 1.0), cand["station_id"], valid_rows))
            if len(donor_series) >= 3:
                break

        if not donor_series:
            return [], None

        # Align donor stations strictly by matching timestamps (never by row index).
        donor_maps: list[tuple[float, str, dict[pd.Timestamp, tuple[str, float]]]] = []
        ts_counts: dict[pd.Timestamp, int] = {}
        for dist, sid, rows in donor_series:
            ts_map: dict[pd.Timestamp, tuple[str, float]] = {}
            for row in rows:
                try:
                    parsed_ts = pd.Timestamp(row["timestamp"])
                except (TypeError, ValueError):
                    continue
                if pd.isna(parsed_ts):
                    continue
                ts_map[parsed_ts] = (str(row["timestamp"]), float(row["discharge"]))
            if ts_map:
                donor_maps.append((dist, sid, ts_map))
                for parsed_ts in ts_map:
                    ts_counts[parsed_ts] = ts_counts.get(parsed_ts, 0) + 1

        matched_timestamps = sorted(
            parsed_ts for parsed_ts, count in ts_counts.items() if count >= 2
        )[-12:]

        if matched_timestamps:
            estimates = []
            used_donors_overall: dict[str, float] = {}
            for parsed_ts in matched_timestamps:
                contributing = [
                    (dist, sid, ts_map[parsed_ts][0], ts_map[parsed_ts][1])
                    for dist, sid, ts_map in donor_maps
                    if parsed_ts in ts_map
                ]
                weights = [1.0 / (d * d) for d, _, _, _ in contributing]
                total_w = sum(weights)
                weighted_val = sum(
                    w * val for w, (_, _, _, val) in zip(weights, contributing)
                ) / total_w
                vals = [val for _, _, _, val in contributing]
                spread = float(pd.Series(vals).std(ddof=0)) if len(vals) > 1 else vals[0] * 0.25
                uncertainty_band = round(max(1.0, spread * 0.6), 2)
                donor_names = [f"{sid} ({round(d, 1)} km)" for d, sid, _, _ in contributing]
                for d, sid, _, _ in contributing:
                    used_donors_overall[sid] = d
                ts_str = contributing[0][2]
                estimates.append({
                    "timestamp": ts_str,
                    "estimated_value": round(max(0.0, weighted_val), 3),
                    "unit": unit,
                    "data_origin": "modelled",
                    "classification": "Estimated",
                    "generation_method": "regional_basin_donor_idw_exact_timestamp",
                    "generated_at": generated_at,
                    "source_inputs": (
                        f"IDW from {len(contributing)} nearby KWD stations at exact timestamp: "
                        f"{', '.join(donor_names)}"
                    ),
                    "replaced_quality_flag": "MISSING_STATION_SERIES",
                    "uncertainty": f"±{uncertainty_band} ({unit})",
                    "validated_for_flood_decisions": False,
                })

            return estimates, (
                "Regional inverse-distance weighted estimate aligned on exact matching timestamps "
                f"from up to {len(used_donors_overall)} nearby KWD donor stations."
            )

        # No exact timestamp overlap across donors: use the single nearest donor's
        # recent observations without mixing unrelated timestamps.
        nearest_dist, nearest_sid, nearest_rows = donor_series[0]
        recent_rows = nearest_rows[-12:]
        nearest_vals = [float(r["discharge"]) for r in recent_rows]
        spread = float(pd.Series(nearest_vals).std(ddof=0)) if len(nearest_vals) > 1 else nearest_vals[0] * 0.25
        estimates = []
        for row in recent_rows:
            val = float(row["discharge"])
            uncertainty_band = round(max(1.0, spread * 0.6, abs(val) * 0.25), 2)
            estimates.append({
                "timestamp": row["timestamp"],
                "estimated_value": round(max(0.0, val), 3),
                "unit": unit,
                "data_origin": "modelled",
                "classification": "Estimated",
                "generation_method": "nearest_donor_recent_series_no_timestamp_overlap",
                "generated_at": generated_at,
                "source_inputs": (
                    f"Single nearest KWD donor {nearest_sid} ({round(nearest_dist, 1)} km); "
                    "no exact overlapping timestamps across candidate donors"
                ),
                "replaced_quality_flag": "MISSING_STATION_SERIES",
                "uncertainty": f"±{uncertainty_band} ({unit})",
                "validated_for_flood_decisions": False,
            })

        return estimates, (
            f"Nearest KWD donor recent series from {nearest_sid} ({round(nearest_dist, 1)} km); "
            "no exact overlapping timestamps across nearby donor stations."
        )

    # CWC / Phase5B fallback — strictly match measurement_type so m and m3/sec never mix
    target_mtype = str(target_station.get("measurement_type") or "WATER_LEVEL").strip().upper()
    candidates = get_all_indian_stations(measurement_type=target_mtype)
    ranked = []
    for cand in candidates:
        cid = cand.get("station_id")
        if not cid or cid == target_id:
            continue
        c_lat = _finite_number(cand.get("latitude"))
        c_lon = _finite_number(cand.get("longitude"))
        if c_lat is None or c_lon is None:
            continue
        same_basin = target_basin and str(cand.get("basin") or "").strip().lower() == target_basin
        dist = _haversine_km(t_lat, t_lon, c_lat, c_lon)
        if same_basin or dist <= 250.0:
            ranked.append((0 if same_basin else 1, dist, cand))
    ranked.sort(key=lambda item: (item[0], item[1]))

    donor_points: list[tuple[float, str, float, str]] = []
    for _, dist, cand in ranked[:12]:
        latest = get_latest_station_observation(cand["station_id"])
        val = _finite_number(latest.get("numeric_reading")) if latest else None
        if val is not None and val >= 0 and _in_date_range(latest.get("timestamp"), start_date, end_date):
            donor_points.append((max(dist, 1.0), cand["station_id"], val, latest["timestamp"]))
        if len(donor_points) >= 3:
            break

    if not donor_points:
        return [], None

    weights = [1.0 / (d * d) for d, _, _, _ in donor_points]
    weighted_val = sum(w * v for w, (_, _, v, _) in zip(weights, donor_points)) / sum(weights)
    spread = float(pd.Series([v for _, _, v, _ in donor_points]).std(ddof=0)) if len(donor_points) > 1 else 0.5
    uncertainty_band = round(max(0.5, spread * 0.5), 3)
    donor_names = [f"{sid} ({round(d, 1)} km)" for d, sid, _, _ in donor_points]

    estimates = [{
        "timestamp": donor_points[0][3],
        "estimated_value": round(max(0.0, weighted_val), 3),
        "unit": unit,
        "data_origin": "modelled",
        "classification": "Estimated",
        "generation_method": "regional_basin_donor_idw_median",
        "generated_at": generated_at,
        "source_inputs": f"IDW from {len(donor_points)} nearby CWC stations: {', '.join(donor_names)}",
        "replaced_quality_flag": "MISSING_STATION_SERIES",
        "uncertainty": f"±{uncertainty_band} ({unit})",
        "validated_for_flood_decisions": False,
    }]
    return estimates, (
        f"Regional inverse-distance weighted estimate from {len(donor_points)} nearby CWC donor stations."
    )


def get_hybrid_station_series(
    source: str,
    station_id: str,
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 120,
    include_modelled: bool = True,
    latest_first: bool = True,
) -> dict | None:
    normalized_source = source.strip().upper()
    if normalized_source not in {"CWC", "KWD"}:
        raise ValueError("source must be CWC or KWD")

    if normalized_source == "CWC":
        station = get_indian_station(station_id)
        if station is None:
            return None
        obs_payload = get_station_observations(
            station_id=station_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=0,
            latest_first=latest_first,
        )
        raw_rows = obs_payload["observations"] if obs_payload else []
        if latest_first and raw_rows:
            raw_rows = list(reversed(raw_rows))
        station_mtype = str(station.get("measurement_type") or "WATER_LEVEL").strip().upper()
        unit = "m3/sec" if station_mtype == "DISCHARGE" else "m (convention unverified)"
        measurement_convention_status = "unverified"
        value_key = "numeric_reading"
        availability = (
            obs_payload.get("observation_availability", "unavailable")
            if obs_payload
            else "unavailable"
        )
    else:
        station = get_discharge_station(station_id)
        if station is None:
            return None
        status = get_discharge_station_status(station_id)
        obs_payload = get_discharge_observations(
            station_id=station_id,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
            offset=0,
            latest_first=latest_first,
        )
        raw_rows = obs_payload["observations"] if obs_payload else []
        if latest_first and raw_rows:
            raw_rows = list(reversed(raw_rows))
        unit = "m3/sec"
        measurement_convention_status = "agency_reported"
        value_key = "discharge"
        availability = status["observation_availability"]

    real_observations = []
    valid_points: list[tuple[int, pd.Timestamp, float]] = []
    missing_indices: list[tuple[int, str, str | None]] = []

    for idx, row in enumerate(raw_rows):
        ts_str = row.get("timestamp")
        raw_numeric = _finite_number(row.get(value_key))
        val = raw_numeric
        qflag = str(row.get("quality_flag") or "").upper()
        plausibility_meta = None
        if normalized_source == "KWD":
            plausibility_meta = (
                {
                    "plausibility_status": row["plausibility_status"],
                    "plausibility_eligible_for_calculations": row["plausibility_eligible_for_calculations"],
                    "plausibility_reason": row.get("plausibility_reason"),
                }
                if "plausibility_status" in row
                else {
                    k: v
                    for k, v in classify_kwd_discharge_plausibility(
                        row.get(value_key),
                        quality_flag=row.get("quality_flag"),
                        station_category=station.get("station_category"),
                    ).items()
                    if k != "plausibility_threshold_m3s"
                }
            )
            if not plausibility_meta["plausibility_eligible_for_calculations"]:
                val = None
        if (val is not None and val < 0) or qflag in INVALID_QUALITY_FLAGS:
            val = None
        preserved_raw = row.get("raw_reading")
        if preserved_raw is None and raw_numeric is not None:
            preserved_raw = str(raw_numeric)
        entry = {
            "timestamp": ts_str,
            "value": val,
            "raw_reading": preserved_raw,
            "quality_flag": row.get("quality_flag"),
            "reading_status": row.get("reading_status"),
            "source_count": row.get("source_count"),
            "data_origin": "real",
            "classification": "Observed",
        }
        if plausibility_meta is not None:
            entry.update(plausibility_meta)
        real_observations.append(entry)
        parsed_ts = pd.Timestamp(ts_str) if ts_str else pd.NaT
        if val is not None and not pd.isna(parsed_ts):
            valid_points.append((idx, parsed_ts, val))
        elif ts_str:
            missing_indices.append((idx, ts_str, row.get("quality_flag")))

    generated_at = datetime.now(timezone.utc).isoformat()
    modelled_estimates = []
    modelled_method = None
    modelled_status = "not_needed"

    if include_modelled and valid_points:
        valid_values = [pt[2] for pt in valid_points]
        recent_median = float(pd.Series(valid_values).median())
        spread = float(pd.Series(valid_values).std(ddof=0)) if len(valid_values) > 1 else 0.0
        uncertainty_band = round(max(0.25, spread * 0.35), 3)

        for idx, ts_str, quality_flag in missing_indices:
            prior = [pt for pt in valid_points if pt[0] < idx]
            following = [pt for pt in valid_points if pt[0] > idx]
            if prior and following:
                p_idx, _, p_val = prior[-1]
                f_idx, _, f_val = following[0]
                weight = (idx - p_idx) / max(1, f_idx - p_idx)
                estimate = p_val + weight * (f_val - p_val)
                method = "linear_temporal_interpolation_from_real_neighbors"
            elif prior:
                estimate = prior[-1][2]
                method = "last_real_observation_persistence"
            else:
                estimate = recent_median
                method = "station_sample_median_fallback"

            modelled_estimates.append({
                "timestamp": ts_str,
                "estimated_value": round(max(0.0, estimate), 4),
                "unit": unit,
                "data_origin": "modelled",
                "classification": "Estimated",
                "generation_method": method,
                "generated_at": generated_at,
                "source_inputs": f"{normalized_source}:{station_id} ({len(valid_points)} valid real samples)",
                "replaced_quality_flag": quality_flag,
                "uncertainty": f"±{uncertainty_band} ({unit})",
                "validated_for_flood_decisions": False,
            })

        if normalized_source == "CWC" and len(valid_points) >= 2 and len(modelled_estimates) < 12:
            for pos in range(1, len(valid_points)):
                if len(modelled_estimates) >= 12:
                    break
                _, prev_ts, prev_val = valid_points[pos - 1]
                _, curr_ts, curr_val = valid_points[pos]
                gap_hours = (curr_ts - prev_ts).total_seconds() / 3600.0
                if 2.0 <= gap_hours <= 6.0:
                    mid_ts = prev_ts + (curr_ts - prev_ts) / 2
                    mid_ts_iso = mid_ts.isoformat()
                    if not _in_date_range(mid_ts_iso, start_date, end_date):
                        continue
                    mid_val = round((prev_val + curr_val) / 2.0, 4)
                    modelled_estimates.append({
                        "timestamp": mid_ts_iso,
                        "estimated_value": max(0.0, mid_val),
                        "unit": unit,
                        "data_origin": "modelled",
                        "classification": "Estimated",
                        "generation_method": "hourly_gap_midpoint_interpolation",
                        "generated_at": generated_at,
                        "source_inputs": f"Interpolated between {prev_ts.isoformat()} and {curr_ts.isoformat()}",
                        "replaced_quality_flag": "TEMPORAL_GAP",
                        "uncertainty": f"±{uncertainty_band} ({unit})",
                        "validated_for_flood_decisions": False,
                    })

        if modelled_estimates:
            modelled_status = "available"
            modelled_method = (
                "Causal/neighbor interpolation and median fallback computed strictly "
                "from verified finite station records; stored separately from real observations."
            )
    elif include_modelled and not valid_points:
        donor_estimates, donor_method = _regional_donor_estimates(
            normalized_source=normalized_source,
            target_station=station,
            unit=unit,
            generated_at=generated_at,
            start_date=start_date,
            end_date=end_date,
        )
        if donor_estimates:
            modelled_estimates = donor_estimates
            modelled_method = donor_method
            modelled_status = "estimated_from_regional_donors"
        else:
            modelled_status = "unavailable"

    modelled_estimates = [
        est
        for est in modelled_estimates
        if _in_date_range(est.get("timestamp"), start_date, end_date)
    ]

    return {
        "station_id": f"{normalized_source}:{station_id}",
        "original_station_id": station_id,
        "source": normalized_source,
        "station": station,
        "unit": unit,
        "measurement_convention_status": measurement_convention_status,
        "validated_for_flood_decisions": False,
        "observation_availability": availability,
        "freshness": obs_payload["freshness"] if obs_payload else "unavailable",
        "latest_observation": obs_payload["latest_observation"] if obs_payload else None,
        "available_date_range": (
            obs_payload.get("station_actual_period") if obs_payload else None
        ),
        "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
        "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
        "applied_date_range": {
            "start": start_date.isoformat() if start_date else None,
            "end": end_date.isoformat() if end_date else None,
        },
        "total_records": obs_payload["total_records"] if obs_payload else 0,
        "real_observations": real_observations,
        "modelled_estimates": sorted(
            modelled_estimates,
            key=lambda item: item["timestamp"],
        ),
        "provenance_summary": {
            "real_record_count": len(real_observations),
            "valid_real_count": len(valid_points),
            "missing_or_flagged_count": len(missing_indices),
            "modelled_estimate_count": len(modelled_estimates),
            "modelled_status": modelled_status if modelled_estimates else "unavailable" if (start_date or end_date) and not valid_points else modelled_status,
            "modelled_method": modelled_method if modelled_estimates else None,
            "storage_category": "separate_modelled_estimates",
            "original_dataset_modified": False,
        },
    }


def get_station_short_term_projections(
    source: str,
    station_id: str,
) -> dict | None:
    """Short-term 1h, 6h, 24h Scenario Forecast projections grounded on continuity benchmarks."""
    hybrid = get_hybrid_station_series(
        source=source,
        station_id=station_id,
        limit=72,
        include_modelled=True,
        latest_first=True,
    )
    if hybrid is None:
        return None

    valid_real = [
        item for item in hybrid["real_observations"]
        if item["value"] is not None and item["timestamp"]
    ]

    if valid_real:
        latest_val = float(valid_real[-1]["value"])
        latest_ts = pd.Timestamp(valid_real[-1]["timestamp"])
        basis = "Observed"
        recent_vals = [float(item["value"]) for item in valid_real[-12:]]
        spread = float(pd.Series(recent_vals).std(ddof=0)) if len(recent_vals) > 1 else 0.0
        slope_per_step = (
            (recent_vals[-1] - recent_vals[0]) / max(1, len(recent_vals) - 1)
            if len(recent_vals) >= 4
            else 0.0
        )
        # Damped trend bounded to small conservative change around persistence baseline
        method = "damped_recent_trend_over_persistence_baseline"
    elif hybrid["modelled_estimates"]:
        latest_est = hybrid["modelled_estimates"][-1]
        latest_val = float(latest_est["estimated_value"])
        latest_ts = pd.Timestamp(latest_est["timestamp"])
        basis = "Estimated"
        spread = max(0.5, latest_val * 0.15)
        slope_per_step = 0.0
        method = "regional_donor_estimated_persistence"
    else:
        return {
            "status": "unavailable",
            "station_id": hybrid["station_id"],
            "source": hybrid["source"],
            "unit": hybrid["unit"],
            "freshness": hybrid["freshness"],
            "anchor_age_days": None,
            "stale_baseline_warning": False,
            "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
            "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
            "supported_horizons": ["1h", "6h", "24h"],
            "unsupported_horizons": [
                {
                    "horizon": "12h",
                    "reason": "12h is not included in the validated short-term persistence baseline horizons (1h, 6h, 24h only).",
                }
            ],
            "projections": [],
            "reason": "No observed or regional donor baseline is available for this station.",
            "validated_for_flood_decisions": False,
        }

    if pd.isna(latest_ts):
        latest_ts = pd.Timestamp(datetime.now(timezone.utc))

    now_utc = datetime.now(timezone.utc)
    parsed_anchor = parse_observation_timestamp(latest_ts.isoformat())
    anchor_age_days = (
        round((now_utc - parsed_anchor).total_seconds() / 86400.0, 1)
        if parsed_anchor is not None
        else None
    )
    anchor_is_future = anchor_age_days is not None and anchor_age_days < 0
    anchor_is_stale = (
        hybrid["freshness"] in {"stale", "unavailable", "future_timestamp"}
        or (anchor_age_days is not None and anchor_age_days > STALE_AFTER_DAYS)
        or anchor_is_future
    )
    stale_baseline_warning = bool(basis == "Estimated" or anchor_is_stale)

    limitations = [
        "Short-term Scenario Forecast derived from historical station continuity or regional donor estimates; not an operational flood warning.",
        "Only 1h, 6h, and 24h horizons are supported by the implemented persistence/trend benchmarks.",
        TIMESTAMP_TIMEZONE_NOTE,
    ]
    if basis == "Estimated":
        limitations.append(
            "Warning: Anchor value is estimated from nearby regional donor stations because valid observations were unavailable at this station."
        )
    if anchor_is_future:
        limitations.append(
            "Warning: Anchor timestamp is in the future relative to current UTC time; baseline freshness cannot be treated as current."
        )
    elif anchor_age_days is not None and anchor_age_days > STALE_AFTER_DAYS:
        limitations.append(
            f"Warning: Baseline observation is stale ({anchor_age_days} days old, exceeding the {STALE_AFTER_DAYS}-day threshold). Projections reflect historical continuity only, not current river conditions."
        )
    elif hybrid["freshness"] != "fresh":
        limitations.append(
            f"Warning: Station freshness is '{hybrid['freshness']}'; treat projections as historical scenario continuity only."
        )

    projections = []
    for label, minutes in (("1h", 60), ("6h", 360), ("24h", 1440)):
        hours = minutes / 60.0
        damped_delta = max(
            -latest_val * 0.15,
            min(latest_val * 0.15, slope_per_step * min(hours, 6.0) * 0.25),
        )
        projected_val = round(max(0.0, latest_val + damped_delta), 3)
        uncertainty_val = round(max(0.15, spread * math.sqrt(hours / 6.0) + (0.05 * latest_val if basis == "Estimated" else 0.0)), 3)
        projections.append({
            "horizon": label,
            "horizon_minutes": minutes,
            "target_timestamp": (latest_ts + timedelta(minutes=minutes)).isoformat(),
            "projected_value": projected_val,
            "predicted_change": round(projected_val - latest_val, 3),
            "uncertainty_band": f"±{uncertainty_val} ({hybrid['unit']})",
            "classification": "Scenario Forecast",
            "basis": basis,
        })

    return {
        "status": "available",
        "station_id": hybrid["station_id"],
        "source": hybrid["source"],
        "station": hybrid["station"],
        "unit": hybrid["unit"],
        "measurement_convention_status": hybrid["measurement_convention_status"],
        "freshness": hybrid["freshness"],
        "basis": basis,
        "anchor_value": round(latest_val, 3),
        "anchor_timestamp": latest_ts.isoformat(),
        "anchor_age_days": anchor_age_days,
        "stale_baseline_warning": stale_baseline_warning,
        "timestamp_timezone_status": TIMESTAMP_TIMEZONE_STATUS,
        "timestamp_timezone_note": TIMESTAMP_TIMEZONE_NOTE,
        "method": method,
        "supported_horizons": ["1h", "6h", "24h"],
        "unsupported_horizons": [
            {
                "horizon": "12h",
                "reason": "12h is not included in the persistence benchmark horizons (1h, 6h, 24h only) and is not fabricated.",
            }
        ],
        "projections": projections,
        "validated_for_flood_decisions": False,
        "limitations": limitations,
    }
