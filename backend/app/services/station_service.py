
from pathlib import Path
from math import radians, sin, cos, sqrt, atan2

import pandas as pd

# Locate the FLOODCAST project directory
PROJECT_ROOT = Path(__file__).resolve().parents[3]

DATA_DIR = PROJECT_ROOT / "data" / "sample"

STATION_FILE = DATA_DIR / "station_metadata.csv"
TRAIN_FILE = DATA_DIR / "train.csv"
TEST_FILE = DATA_DIR / "test.csv"

CATCHMENT_COLUMNS = [
    "drainage_area_sqmi",
    "mean_elevation_ft",
    "slope_pct",
    "forest_cover_pct",
]


def load_stations():
    """Load station metadata and enrich it with dataset information."""

    if not STATION_FILE.exists():
        raise FileNotFoundError(
            f"Station metadata file not found: {STATION_FILE}"
        )

    stations = pd.read_csv(STATION_FILE)

    required_columns = [
        "station_id",
        "station_name",
        "latitude",
        "longitude",
        "state",
        "river_name",
    ]

    missing_columns = [
        column for column in required_columns
        if column not in stations.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    stations["station_id"] = stations["station_id"].astype(str)

    # Load training and testing datasets
    train = pd.read_csv(TRAIN_FILE, parse_dates=["date"])
    test = pd.read_csv(TEST_FILE, parse_dates=["date"])

    train["station_id"] = train["station_id"].astype(str)
    test["station_id"] = test["station_id"].astype(str)

    # Calculate training coverage
    train_coverage = train.groupby("station_id").agg(
        training_record_count=("date", "count"),
        training_start_date=("date", "min"),
        training_end_date=("date", "max"),
    )

    # Calculate testing coverage
    test_coverage = test.groupby("station_id").agg(
        testing_record_count=("date", "count"),
        testing_start_date=("date", "min"),
        testing_end_date=("date", "max"),
    )

    stations = stations.merge(
        train_coverage,
        on="station_id",
        how="left",
    )

    stations = stations.merge(
        test_coverage,
        on="station_id",
        how="left",
    )

    # Extract static catchment attributes
    feature_columns = ["station_id"] + CATCHMENT_COLUMNS

    train_features = train[feature_columns]
    test_features = test[feature_columns]

    all_features = pd.concat(
        [train_features, test_features],
        ignore_index=True,
    )

    catchment = (
        all_features
        .groupby("station_id")[CATCHMENT_COLUMNS]
        .first()
    )

    stations = stations.merge(
        catchment,
        on="station_id",
        how="left",
    )

    # Build common coverage information
    stations["training_record_count"] = (
        stations["training_record_count"].fillna(0).astype(int)
    )

    stations["testing_record_count"] = (
        stations["testing_record_count"].fillna(0).astype(int)
    )

    stations["total_record_count"] = (
        stations["training_record_count"]
        + stations["testing_record_count"]
    )

    stations["prediction_supported"] = (
        stations["testing_record_count"] > 0
    )

    stations["data_source"] = "synthetic"
    stations["country"] = "United States"

    # Determine overall available date range
    for column in [
        "training_start_date",
        "testing_start_date",
        "training_end_date",
        "testing_end_date",
    ]:
        if column not in stations.columns:
            stations[column] = pd.NaT

    stations["coverage_start_date"] = stations[
        ["training_start_date", "testing_start_date"]
    ].min(axis=1)

    stations["coverage_end_date"] = stations[
        ["training_end_date", "testing_end_date"]
    ].max(axis=1)

    # Convert missing dates to None and valid dates to YYYY-MM-DD
    date_columns = [
        "training_start_date",
        "training_end_date",
        "testing_start_date",
        "testing_end_date",
        "coverage_start_date",
        "coverage_end_date",
    ]

    for column in date_columns:
        stations[column] = stations[column].apply(
            lambda value: (
                value.strftime("%Y-%m-%d")
                if pd.notna(value)
                else None
            )
        )

    # Convert missing numeric values to None
    stations = stations.astype(object).where(
        pd.notna(stations),
        None,
    )

    return stations


def get_all_stations():
    """Return all available stations."""

    df = load_stations()

    return df.to_dict(orient="records")


def get_station_by_id(station_id: str):
    """Find a station using its station ID."""

    df = load_stations()

    result = df[df["station_id"] == station_id]

    if result.empty:
        return None

    return result.iloc[0].to_dict()


def calculate_distance(lat1, lon1, lat2, lon2):
    """Calculate distance between two coordinates in kilometres."""

    earth_radius = 6371.0

    lat1, lon1, lat2, lon2 = map(
        radians, [lat1, lon1, lat2, lon2]
    )

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        sin(dlat / 2) ** 2
        + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    )

    c = 2 * atan2(sqrt(a), sqrt(1 - a))

    return earth_radius * c


def get_nearby_stations(latitude, longitude, radius_km=100):
    """Find stations within a specified radius."""

    df = load_stations()

    df["distance_km"] = df.apply(
        lambda row: calculate_distance(
            latitude,
            longitude,
            row["latitude"],
            row["longitude"],
        ),
        axis=1,
    )

    nearby = df[df["distance_km"] <= radius_km].copy()

    nearby = nearby.sort_values("distance_km")

    nearby["distance_km"] = nearby["distance_km"].round(2)

    return nearby.to_dict(orient="records")


def search_stations(search_query: str):
    """Search stations by ID, name, state or river."""

    df = load_stations()

    search_query = search_query.strip().lower()

    if not search_query:
        return []

    searchable_columns = [
        "station_id",
        "station_name",
        "state",
        "river_name",
    ]

    mask = pd.Series(False, index=df.index)

    for column in searchable_columns:
        mask |= (
            df[column]
            .fillna("")
            .astype(str)
            .str.lower()
            .str.contains(search_query, regex=False)
        )

    results = df[mask]

    return results.to_dict(orient="records")
