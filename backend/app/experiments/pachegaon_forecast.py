import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error


ROOT = Path(__file__).resolve().parents[3]
PACHEGAON_INPUT = (
    ROOT
    / "data"
    / "processed"
    / "india"
    / "cwc_godavari_observations.csv"
)
PACHEGAON_2026_INPUT = (
    ROOT
    / "data"
    / "raw"
    / "india"
    / "cwc_godavari_2026_2030.csv"
)
PACHEGAON_STATION = "Pachegaon"


@dataclass(frozen=True)
class SplitResult:
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame
    train_bounds: tuple[str, str]
    validation_bounds: tuple[str, str]
    test_bounds: tuple[str, str]


def load_pachegaon_observations(
    input_path: Path | None = None,
) -> pd.DataFrame:
    path = input_path or PACHEGAON_INPUT
    frame = pd.read_csv(path)
    frame = frame.loc[
        frame["station"].astype(str).str.strip() == PACHEGAON_STATION
    ].copy()
    frame["timestamp"] = pd.to_datetime(
        frame["timestamp"],
        format="mixed",
        errors="coerce",
    )
    frame["numeric_reading"] = pd.to_numeric(
        frame["numeric_reading"],
        errors="coerce",
    )
    frame["source_row"] = pd.to_numeric(
        frame["source_row"],
        errors="coerce",
    )
    frame = frame.sort_values(
        ["timestamp", "source_row"],
        na_position="last",
    ).reset_index(drop=True)
    return frame


def load_pachegaon_2026_observations(
    input_path: Path | None = None,
) -> pd.DataFrame:
    path = input_path or PACHEGAON_2026_INPUT
    if not path.exists():
        return pd.DataFrame()

    frame = pd.read_csv(path)
    frame = frame.loc[
        frame["Station"].astype(str).str.strip() == PACHEGAON_STATION
    ].copy()
    frame["timestamp"] = pd.to_datetime(
        frame["Data Acquisition Time"].astype(str).str.strip(),
        format="%d-%m-%Y %H:%M",
        errors="coerce",
    )
    frame["numeric_reading"] = pd.to_numeric(
        frame["River Water Level Telemetry Hourly (meter)"],
        errors="coerce",
    )
    frame["source_row"] = pd.to_numeric(
        frame["SlNo"],
        errors="coerce",
    )
    frame["raw_reading"] = frame[
        "River Water Level Telemetry Hourly (meter)"
    ].astype(str)
    frame["quality_flag"] = None
    frame = frame.sort_values(
        ["timestamp", "source_row"],
        na_position="last",
    ).reset_index(drop=True)
    return frame


def duplicate_timestamp_groups(frame: pd.DataFrame) -> pd.DataFrame:
    duplicate_mask = frame.duplicated(
        ["timestamp"],
        keep=False,
    )
    return frame.loc[
        duplicate_mask
    ].sort_values(["timestamp", "source_row"]).copy()


def core_eligibility(frame: pd.DataFrame) -> pd.Series:
    if frame.empty:
        return pd.Series(dtype=bool)

    duplicate_mask = frame.duplicated(
        ["timestamp"],
        keep=False,
    )
    numeric = pd.to_numeric(
        frame["numeric_reading"],
        errors="coerce",
    )
    finite = numeric.map(
        lambda value: (
            isinstance(value, (int, float, np.number))
            and math.isfinite(float(value))
        )
    )
    raw_numeric = pd.to_numeric(
        frame["raw_reading"],
        errors="coerce",
    )
    raw_matches = (
        raw_numeric.isna()
        | numeric.isna()
        | np.isclose(
            raw_numeric,
            numeric,
            rtol=1e-9,
            atol=1e-9,
        )
    )
    quality_allowed = ~frame["quality_flag"].isin(
        {
            "MISSING_NONFINITE",
            "NEGATIVE_REVIEW",
            "EXTREME_NEGATIVE_REVIEW",
            "NON_NUMERIC_REVIEW",
        }
    )
    if frame["quality_flag"].isna().any():
        quality_allowed = quality_allowed & frame["quality_flag"].notna()

    eligible = (
        frame["timestamp"].notna()
        & finite
        & (numeric >= 0)
        & raw_matches
        & ~duplicate_mask
        & quality_allowed
    )
    return eligible.fillna(False)


def calculate_suspicious_transition_threshold(
    frame: pd.DataFrame,
    core_mask: pd.Series,
    start_timestamp: pd.Timestamp | None = None,
    end_timestamp: pd.Timestamp | None = None,
) -> dict:
    eligible = frame.loc[core_mask].copy()
    if start_timestamp is not None:
        eligible = eligible.loc[
            eligible["timestamp"] >= start_timestamp
        ]
    if end_timestamp is not None:
        eligible = eligible.loc[
            eligible["timestamp"] <= end_timestamp
        ]
    eligible = eligible.sort_values(
        ["timestamp", "source_row"],
    )
    eligible = eligible.drop_duplicates(
        ["timestamp"],
        keep="first",
    )

    exact_one_hour = eligible[
        eligible["timestamp"].diff() == pd.Timedelta(hours=1)
    ].copy()
    exact_one_hour["absolute_change"] = (
        eligible["numeric_reading"].diff().abs()
    )
    differences = exact_one_hour[
        "absolute_change"
    ].dropna().to_numpy(dtype=float)

    if len(differences) == 0:
        threshold = 1.0
    else:
        median = float(np.median(differences))
        mad = float(
            np.median(
                np.abs(differences - median)
            )
        )
        p995 = float(np.quantile(differences, 0.995))
        threshold = max(1.0, median + 6 * mad, p995)

    exact_one_hour["suspicious"] = (
        exact_one_hour["absolute_change"] > threshold
    )
    suspicious = exact_one_hour.loc[
        exact_one_hour["suspicious"],
        ["timestamp", "absolute_change", "source_row"],
    ].copy()

    return {
        "threshold_m": threshold,
        "method": (
            "maximum of 1.0 metre, median+6*MAD of exact "
            "one-hour absolute changes, and P99.5; when used "
            "for conservative evaluation, derived from training "
            "period observations only"
        ),
        "exact_one_hour_changes": int(len(differences)),
        "suspicious_transition_count": int(len(suspicious)),
        "suspicious_transitions": [
            {
                "timestamp": row["timestamp"].isoformat(),
                "absolute_change_m": float(row["absolute_change"]),
                "source_row": int(row["source_row"])
                if not pd.isna(row["source_row"]) else None,
            }
            for _, row in suspicious.iterrows()
        ],
    }


def conservative_eligibility(
    frame: pd.DataFrame,
    core_mask: pd.Series,
    suspicious_threshold: float,
) -> pd.Series:
    eligible = core_mask.copy()
    frame = frame.reset_index(drop=True)
    if len(frame) == 0:
        return eligible

    suspicious_right_boundaries = set()
    working = frame.loc[eligible].copy().sort_values(
        ["timestamp", "source_row"],
    )
    working = working.drop_duplicates(
        ["timestamp"],
        keep="first",
    )
    previous = working["numeric_reading"].shift(1)
    elapsed = working["timestamp"].diff()
    change = (
        working["numeric_reading"] - previous
    ).abs()
    suspicious = (
        (elapsed == pd.Timedelta(hours=1))
        & (change > suspicious_threshold)
    )
    suspicious_right_boundaries = set(
        working.loc[suspicious, "timestamp"].tolist()
    )
    suspicious_left_boundaries = set(
        working.loc[
            suspicious,
            "timestamp",
        ].index
    )
    suspicious_left_timestamps = set()
    for timestamp in suspicious_right_boundaries:
        preceding = working.loc[
            working["timestamp"] < timestamp,
            "timestamp",
        ].tail(1)
        if not preceding.empty:
            suspicious_left_timestamps.add(
                preceding.iloc[-1]
            )

    timestamps = frame["timestamp"]
    eligible = eligible & ~timestamps.isin(
        suspicious_right_boundaries
    )
    eligible = eligible & ~timestamps.isin(
        suspicious_left_timestamps
    )

    return eligible.fillna(False)


def build_horizon_pairs(
    frame: pd.DataFrame,
    eligibility: pd.Series,
    horizon_minutes: int,
) -> pd.DataFrame:
    eligible = frame.loc[eligibility].copy()
    eligible = eligible.sort_values(
        ["timestamp", "source_row"],
    )
    eligible = eligible.drop_duplicates(
        ["timestamp"],
        keep="first",
    )
    timestamp_map = {
        timestamp: row
        for timestamp, row in eligible.set_index(
            "timestamp"
        ).iterrows()
    }

    pairs = []
    horizon = pd.Timedelta(minutes=horizon_minutes)
    for timestamp, current in eligible.set_index(
        "timestamp"
    ).iterrows():
        future = timestamp_map.get(timestamp + horizon)
        if future is None:
            continue

        pairs.append({
            "origin_timestamp": timestamp,
            "target_timestamp": timestamp + horizon,
            "current_level": float(current["numeric_reading"]),
            "target_level": float(future["numeric_reading"]),
            "target_change": (
                float(future["numeric_reading"])
                - float(current["numeric_reading"])
            ),
        })
    return pd.DataFrame(pairs)


FEATURE_COLUMNS = [
    "current_level",
    "lag_1_level",
    "lag_6_level",
    "lag_24_level",
    "previous_change",
    "rolling_mean_6",
    "rolling_std_6",
    "rolling_mean_24",
    "rolling_std_24",
    "elapsed_minutes",
    "gap_indicator",
    "hour",
    "dayofweek",
    "month",
]


def add_leakage_safe_features(
    pairs: pd.DataFrame,
    eligible_frame: pd.DataFrame,
) -> pd.DataFrame:
    prepared = pairs.copy()
    history = eligible_frame.sort_values(
        ["timestamp", "source_row"],
    ).drop_duplicates(
        ["timestamp"],
        keep="first",
    ).copy()
    history = history.set_index("timestamp")
    levels = history["numeric_reading"].astype(float)

    level_by_timestamp = levels.to_dict()
    elapsed_series = history.index.to_series().diff().dt.total_seconds().div(60)
    previous_change_series = levels.diff()
    rolling_mean_6 = levels.shift(1).rolling(6, min_periods=3).mean()
    rolling_std_6 = levels.shift(1).rolling(6, min_periods=3).std()
    rolling_mean_24 = levels.shift(1).rolling(24, min_periods=6).mean()
    rolling_std_24 = levels.shift(1).rolling(24, min_periods=6).std()

    prepared["lag_1_level"] = prepared["origin_timestamp"].apply(
        lambda timestamp: level_by_timestamp.get(
            timestamp - pd.Timedelta(hours=1),
            np.nan,
        )
    )
    prepared["lag_6_level"] = prepared["origin_timestamp"].apply(
        lambda timestamp: level_by_timestamp.get(
            timestamp - pd.Timedelta(hours=6),
            np.nan,
        )
    )
    prepared["lag_24_level"] = prepared["origin_timestamp"].apply(
        lambda timestamp: level_by_timestamp.get(
            timestamp - pd.Timedelta(hours=24),
            np.nan,
        )
    )

    def exact_elapsed(timestamp: pd.Timestamp) -> float:
        if timestamp not in elapsed_series.index:
            return 0.0
        value = elapsed_series.loc[:timestamp].iloc[-1]
        return float(value) if pd.notna(value) else 0.0

    prepared["elapsed_minutes"] = prepared[
        "origin_timestamp"
    ].map(exact_elapsed)
    prepared["gap_indicator"] = (
        prepared["elapsed_minutes"] > 60
    ).astype(int)

    def previous_change_at(timestamp: pd.Timestamp) -> float:
        if timestamp not in previous_change_series.index:
            return 0.0
        value = previous_change_series.loc[:timestamp].iloc[-1]
        return float(value) if pd.notna(value) else 0.0

    prepared["previous_change"] = prepared[
        "origin_timestamp"
    ].map(previous_change_at)

    def rolling_value(series, timestamp: pd.Timestamp) -> float:
        if timestamp not in series.index:
            return 0.0
        value = series.loc[:timestamp].iloc[-1]
        return float(value) if pd.notna(value) else 0.0

    prepared["rolling_mean_6"] = prepared[
        "origin_timestamp"
    ].map(lambda timestamp: rolling_value(rolling_mean_6, timestamp))
    prepared["rolling_std_6"] = prepared[
        "origin_timestamp"
    ].map(lambda timestamp: rolling_value(rolling_std_6, timestamp))
    prepared["rolling_mean_24"] = prepared[
        "origin_timestamp"
    ].map(lambda timestamp: rolling_value(rolling_mean_24, timestamp))
    prepared["rolling_std_24"] = prepared[
        "origin_timestamp"
    ].map(lambda timestamp: rolling_value(rolling_std_24, timestamp))

    prepared["hour"] = prepared[
        "origin_timestamp"
    ].dt.hour
    prepared["dayofweek"] = prepared[
        "origin_timestamp"
    ].dt.dayofweek
    prepared["month"] = prepared[
        "origin_timestamp"
    ].dt.month

    prepared["lag_1_level"] = prepared[
        "lag_1_level"
    ].fillna(prepared["current_level"])
    prepared["lag_6_level"] = prepared[
        "lag_6_level"
    ].fillna(prepared["current_level"])
    prepared["lag_24_level"] = prepared[
        "lag_24_level"
    ].fillna(prepared["current_level"])
    prepared["previous_change"] = prepared[
        "previous_change"
    ].fillna(0)
    for column in (
        "rolling_mean_6",
        "rolling_std_6",
        "rolling_mean_24",
        "rolling_std_24",
        "elapsed_minutes",
    ):
        prepared[column] = prepared[column].fillna(
            prepared["current_level"]
            if column.startswith("rolling_mean")
            else 0
        )
    prepared["rolling_std_6"] = prepared[
        "rolling_std_6"
    ].fillna(0)
    prepared["rolling_std_24"] = prepared[
        "rolling_std_24"
    ].fillna(0)
    return prepared


def split_chronological(
    pairs: pd.DataFrame,
    train_fraction: float = 0.70,
    validation_fraction: float = 0.15,
) -> SplitResult:
    pairs = pairs.sort_values(
        ["origin_timestamp", "target_timestamp"],
    ).reset_index(drop=True)
    if pairs.empty:
        empty = pairs.copy()
        return SplitResult(
            empty,
            empty,
            empty,
            ("", ""),
            ("", ""),
            ("", ""),
        )

    ordered_origins = pairs[
        "origin_timestamp"
    ].drop_duplicates().sort_values()
    origin_count = len(ordered_origins)
    train_origin_count = max(
        1,
        int(origin_count * train_fraction),
    )
    validation_origin_count = max(
        1,
        int(origin_count * validation_fraction),
    )
    train_cutoff = ordered_origins.iloc[
        train_origin_count - 1
    ]
    validation_origin_cutoff = ordered_origins.iloc[
        min(
            origin_count - 1,
            train_origin_count + validation_origin_count - 1,
        )
    ]

    validation_candidate_origins = pairs[
        (pairs["origin_timestamp"] > train_cutoff)
        & (pairs["origin_timestamp"] <= validation_origin_cutoff)
    ]
    validation_target_cutoff = (
        validation_candidate_origins["target_timestamp"].max()
        if not validation_candidate_origins.empty
        else validation_origin_cutoff
    )

    train = pairs[
        (pairs["origin_timestamp"] <= train_cutoff)
        & (pairs["target_timestamp"] <= train_cutoff)
    ].copy()
    validation = pairs[
        (pairs["origin_timestamp"] > train_cutoff)
        & (pairs["origin_timestamp"] <= validation_origin_cutoff)
        & (pairs["target_timestamp"] > train_cutoff)
        & (pairs["target_timestamp"] <= validation_target_cutoff)
    ].copy()
    test = pairs[
        (pairs["origin_timestamp"] > validation_origin_cutoff)
        & (pairs["target_timestamp"] > validation_target_cutoff)
    ].copy()

    if not train.empty and not validation.empty:
        assert (
            validation["origin_timestamp"].min()
            > train["origin_timestamp"].max()
        )
        assert (
            validation["target_timestamp"].min()
            > train["target_timestamp"].max()
        )
        assert not set(train[["origin_timestamp", "target_timestamp"]].itertuples(index=False, name=None)).intersection(
            set(validation[["origin_timestamp", "target_timestamp"]].itertuples(index=False, name=None))
        )
    if not validation.empty and not test.empty:
        assert (
            test["origin_timestamp"].min()
            > validation["origin_timestamp"].max()
        )
        assert (
            test["target_timestamp"].min()
            > validation["target_timestamp"].max()
        )
        assert not set(validation[["origin_timestamp", "target_timestamp"]].itertuples(index=False, name=None)).intersection(
            set(test[["origin_timestamp", "target_timestamp"]].itertuples(index=False, name=None))
        )

    def bounds(frame: pd.DataFrame) -> tuple[str, str]:
        if frame.empty:
            return ("", "")
        return (
            frame["origin_timestamp"].min().isoformat(),
            frame["target_timestamp"].max().isoformat(),
        )

    return SplitResult(
        train,
        validation,
        test,
        bounds(train),
        bounds(validation),
        bounds(test),
    )


def rmse(y_true: Iterable, y_pred: Iterable) -> float:
    y_true_array = np.asarray(list(y_true), dtype=float)
    y_pred_array = np.asarray(list(y_pred), dtype=float)
    return float(
        np.sqrt(
            np.mean(
                (y_true_array - y_pred_array) ** 2
            )
        )
    )


def evaluate_pairs(
    feature_pairs: pd.DataFrame,
    split: SplitResult,
) -> dict:
    results = {}
    feature_pairs = feature_pairs.sort_values(
        ["origin_timestamp", "target_timestamp"],
    )

    train_frames = split.train
    validation_frames = split.validation
    test_frames = split.test

    train = feature_pairs.merge(
        train_frames[
            ["origin_timestamp", "target_timestamp"]
        ],
        on=["origin_timestamp", "target_timestamp"],
        how="inner",
    )
    validation = feature_pairs.merge(
        validation_frames[
            ["origin_timestamp", "target_timestamp"]
        ],
        on=["origin_timestamp", "target_timestamp"],
        how="inner",
    )
    test = feature_pairs.merge(
        test_frames[
            ["origin_timestamp", "target_timestamp"]
        ],
        on=["origin_timestamp", "target_timestamp"],
        how="inner",
    )

    X_train = train[FEATURE_COLUMNS].astype(float)
    y_train = train["target_change"].astype(float)
    X_validation = validation[FEATURE_COLUMNS].astype(float)
    y_validation = validation["target_change"].astype(float)
    X_test = test[FEATURE_COLUMNS].astype(float)
    y_test = test["target_change"].astype(float)

    if len(y_test) == 0:
        raise RuntimeError(
            "Chronological test split has no samples."
        )

    models = {
        "persistence": None,
        "random_forest": RandomForestRegressor(
            n_estimators=200,
            min_samples_leaf=5,
            random_state=42,
            n_jobs=-1,
        ),
        "hist_gradient_boosting": HistGradientBoostingRegressor(
            learning_rate=0.05,
            max_iter=200,
            l2_regularization=1.0,
            random_state=42,
        ),
    }

    for name, model in models.items():
        if name == "persistence":
            test_pred = np.zeros(len(y_test))
        else:
            model.fit(X_train, y_train)
            test_pred = model.predict(X_test)

        absolute_errors = np.abs(
            np.asarray(y_test, dtype=float) - test_pred
        )
        results[name] = {
            "mae_m": mean_absolute_error(
                y_test,
                test_pred,
            ),
            "rmse_m": rmse(y_test, test_pred),
            "median_absolute_error_m": float(
                np.median(absolute_errors)
            ),
            "p90_absolute_error_m": float(
                np.quantile(absolute_errors, 0.90)
            ),
            "p95_absolute_error_m": float(
                np.quantile(absolute_errors, 0.95)
            ),
            "max_absolute_error_m": float(
                np.max(absolute_errors)
            ),
        }

    return {
        "train_count": len(y_train),
        "validation_count": len(y_validation),
        "test_count": len(y_test),
        "models": results,
    }
