from dataclasses import dataclass
from bisect import bisect_right
from pathlib import Path
from typing import Callable, Iterable

import numpy as np
import pandas as pd

from app.experiments.pachegaon_forecast import (
    add_leakage_safe_features,
    build_horizon_pairs,
    core_eligibility,
    split_chronological,
)


@dataclass(frozen=True)
class HorizonBaselineMetrics:
    mae_m: float
    rmse_m: float
    median_absolute_error_m: float
    p90_absolute_error_m: float
    p95_absolute_error_m: float
    max_absolute_error_m: float
    test_count: int


def _past_history(
    eligible_history: pd.DataFrame,
    origin_timestamp: pd.Timestamp,
) -> pd.DataFrame:
    return eligible_history.loc[
        eligible_history["timestamp"] <= origin_timestamp
    ].sort_values(["timestamp", "source_row"]).copy()


def recent_median_horizon_change(
    eligible_history: pd.DataFrame,
    pairs_window: int,
    horizon_minutes: int,
) -> Callable[[pd.Timestamp], float]:
    horizon = pd.Timedelta(minutes=horizon_minutes)
    level_by_timestamp = (
        eligible_history.sort_values(["timestamp", "source_row"])
        .drop_duplicates(["timestamp"], keep="first")
        .set_index("timestamp")["numeric_reading"]
        .astype(float)
        .to_dict()
    )
    target_timestamps = sorted(level_by_timestamp)
    horizon_changes = []
    for target_timestamp in target_timestamps:
        prior_timestamp = target_timestamp - horizon
        prior = level_by_timestamp.get(prior_timestamp)
        target = level_by_timestamp.get(target_timestamp)
        if prior is not None and target is not None:
            horizon_changes.append(
                (
                    target_timestamp,
                    float(target - prior),
                )
            )
    change_timestamps = [
        timestamp for timestamp, _ in horizon_changes
    ]
    change_values = [
        value for _, value in horizon_changes
    ]

    def predict(origin_timestamp: pd.Timestamp) -> float:
        change_count = bisect_right(
            change_timestamps,
            origin_timestamp,
        )
        if change_count == 0:
            return 0.0
        return float(
            np.median(
                change_values[
                    max(0, change_count - pairs_window):
                    change_count
                ]
            )
        )

    return predict


def robust_past_trend_change(
    eligible_history: pd.DataFrame,
    observation_window: int,
    horizon_minutes: int,
) -> Callable[[pd.Timestamp], float]:
    history = (
        eligible_history.sort_values(["timestamp", "source_row"])
        .drop_duplicates(["timestamp"], keep="first")
        .copy()
    )

    def predict(origin_timestamp: pd.Timestamp) -> float:
        past = history.loc[
            history["timestamp"] <= origin_timestamp
        ].tail(observation_window)
        if len(past) < 2:
            return 0.0

        ordered = past.sort_values("timestamp")
        timestamps = ordered["timestamp"]
        levels = ordered["numeric_reading"].astype(float).to_numpy()
        elapsed_hours = (
            timestamps - timestamps.iloc[0]
        ).dt.total_seconds().to_numpy(dtype=float) / 3600.0

        slopes = []
        for left in range(len(levels)):
            for right in range(left + 1, len(levels)):
                elapsed = elapsed_hours[right] - elapsed_hours[left]
                if elapsed > 0:
                    slopes.append(
                        (levels[right] - levels[left]) / elapsed
                    )
        if not slopes:
            return 0.0
        median_hourly_slope = float(np.median(slopes))
        return median_hourly_slope * (
            horizon_minutes / 60.0
        )

    return predict


def calculate_absolute_error_metrics(
    observed: Iterable,
    predicted: Iterable,
) -> HorizonBaselineMetrics:
    observed_array = np.asarray(list(observed), dtype=float)
    predicted_array = np.asarray(list(predicted), dtype=float)
    absolute_errors = np.abs(
        observed_array - predicted_array
    )
    residuals = observed_array - predicted_array
    return HorizonBaselineMetrics(
        mae_m=float(np.mean(absolute_errors)),
        rmse_m=float(np.sqrt(np.mean(residuals ** 2))),
        median_absolute_error_m=float(
            np.median(absolute_errors)
        ),
        p90_absolute_error_m=float(
            np.quantile(absolute_errors, 0.90)
        ),
        p95_absolute_error_m=float(
            np.quantile(absolute_errors, 0.95)
        ),
        max_absolute_error_m=float(
            np.max(absolute_errors)
        ),
        test_count=int(len(observed_array)),
    )


def apply_candidate(
    feature_pairs: pd.DataFrame,
    eligible_history: pd.DataFrame,
    predict_for_origin: Callable[[pd.Timestamp], float],
) -> pd.DataFrame:
    prepared = feature_pairs.copy()
    prepared["predicted_change"] = prepared[
        "origin_timestamp"
    ].map(predict_for_origin)
    return prepared


def build_phase2h_evaluation(
    frame: pd.DataFrame,
    horizon_minutes: int,
) -> dict:
    core_mask = core_eligibility(frame)
    eligible_history = frame.loc[core_mask].copy()
    pairs = build_horizon_pairs(
        frame,
        core_mask,
        horizon_minutes,
    )
    feature_pairs = add_leakage_safe_features(
        pairs,
        eligible_history,
    )
    split = split_chronological(feature_pairs)

    def partition(partition_rows: pd.DataFrame) -> pd.DataFrame:
        return feature_pairs.merge(
            partition_rows[
                ["origin_timestamp", "target_timestamp"]
            ],
            on=["origin_timestamp", "target_timestamp"],
            how="inner",
        )

    train_rows = partition(split.train)
    validation_rows = partition(split.validation)
    test_rows = partition(split.test)

    candidates = []
    horizon_name = (
        "1h" if horizon_minutes == 60
        else "6h" if horizon_minutes == 360
        else "24h"
    )
    for window in (6, 24, 72):
        candidates.append(
            (
                f"recent_median_change_{window}",
                recent_median_horizon_change(
                    eligible_history,
                    window,
                    horizon_minutes,
                ),
            )
        )
    for window in (6, 24, 72):
        candidates.append(
            (
                f"robust_trend_{window}",
                robust_past_trend_change(
                    eligible_history,
                    window,
                    horizon_minutes,
                ),
            )
        )

    validation_results = []
    for name, predictor in candidates:
        validation = apply_candidate(
            validation_rows,
            eligible_history,
            predictor,
        )
        metrics = calculate_absolute_error_metrics(
            validation["target_change"],
            validation["predicted_change"],
        )
        validation_results.append(
            (name, predictor, metrics.mae_m)
        )

    selected_name, selected_predictor, validation_mae = min(
        validation_results,
        key=lambda item: item[2],
    )

    test = apply_candidate(
        test_rows,
        eligible_history,
        selected_predictor,
    )
    test_metrics = calculate_absolute_error_metrics(
        test["target_change"],
        test["predicted_change"],
    )

    return {
        "horizon": horizon_name,
        "horizon_minutes": horizon_minutes,
        "pair_count": int(len(feature_pairs)),
        "eligible_source_rows": int(core_mask.sum()),
        "split": {
            "train_bounds": split.train_bounds,
            "validation_bounds": split.validation_bounds,
            "test_bounds": split.test_bounds,
            "train_count": int(len(train_rows)),
            "validation_count": int(len(validation_rows)),
            "test_count": int(len(test_rows)),
        },
        "hyperparameter_selection": {
            "criterion": "minimum validation MAE",
            "validation_mae_m": float(validation_mae),
            "validation_results": [
                {"candidate": name, "validation_mae_m": mae}
                for name, _, mae in validation_results
            ],
            "selected_candidate": selected_name,
        },
        "test_metrics": {
            "model": "phase2h_selected_baseline",
            "candidate": selected_name,
            "mae_m": test_metrics.mae_m,
            "rmse_m": test_metrics.rmse_m,
            "median_absolute_error_m": (
                test_metrics.median_absolute_error_m
            ),
            "p90_absolute_error_m": (
                test_metrics.p90_absolute_error_m
            ),
            "p95_absolute_error_m": (
                test_metrics.p95_absolute_error_m
            ),
            "max_absolute_error_m": (
                test_metrics.max_absolute_error_m
            ),
            "test_count": test_metrics.test_count,
        },
    }
