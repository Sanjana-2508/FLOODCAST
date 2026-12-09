
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data" / "sample"

TRAIN_FILE = DATA_DIR / "train.csv"
TEST_FILE = DATA_DIR / "test.csv"


def get_dataset_coverage():
    """Generate dataset coverage information."""

    if not TRAIN_FILE.exists() or not TEST_FILE.exists():
        raise FileNotFoundError(
            "Training or testing dataset not found."
        )

    train = pd.read_csv(
        TRAIN_FILE,
        usecols=["station_id", "date"],
    )

    test = pd.read_csv(
        TEST_FILE,
        usecols=["station_id", "date"],
    )

    train["date"] = pd.to_datetime(train["date"])
    test["date"] = pd.to_datetime(test["date"])

    train_stations = train["station_id"].unique()
    test_stations = test["station_id"].unique()

    station_coverage = []

    for station_id in sorted(
        set(train_stations) | set(test_stations)
    ):
        train_rows = train[
            train["station_id"] == station_id
        ]

        test_rows = test[
            test["station_id"] == station_id
        ]

        source = (
            "train" if not train_rows.empty else "test"
        )

        combined = pd.concat(
            [train_rows["date"], test_rows["date"]]
        )

        station_coverage.append({
            "station_id": station_id,
            "dataset": source,
            "record_count": len(combined),
            "start_date": combined.min().strftime("%Y-%m-%d"),
            "end_date": combined.max().strftime("%Y-%m-%d"),
        })

    return {
        "total_stations": len(station_coverage),
        "training_stations": len(train_stations),
        "testing_stations": len(test_stations),
        "training_records": len(train),
        "testing_records": len(test),
        "station_overlap": len(
            set(train_stations) & set(test_stations)
        ),
        "stations": station_coverage,
    }
