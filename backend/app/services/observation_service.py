
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR = PROJECT_ROOT / "data" / "sample"

TRAIN_FILE = DATA_DIR / "train.csv"
TEST_FILE = DATA_DIR / "test.csv"


def get_station_observations(
    station_id: str,
    start_date: str = None,
    end_date: str = None,
    dataset: str = "train",
):
    """Retrieve daily observations for a station."""

    if dataset not in ["train", "test", "both"]:
        raise ValueError(
            "Dataset must be train, test or both."
        )

    frames = []

    if dataset in ["train", "both"]:
        if not TRAIN_FILE.exists():
            raise FileNotFoundError("Training dataset not found.")

        frames.append(pd.read_csv(TRAIN_FILE))

    if dataset in ["test", "both"]:
        if not TEST_FILE.exists():
            raise FileNotFoundError("Testing dataset not found.")

        frames.append(pd.read_csv(TEST_FILE))

    df = pd.concat(frames, ignore_index=True)

    df["station_id"] = df["station_id"].astype(str)
    df["date"] = pd.to_datetime(df["date"])

    result = df[df["station_id"] == station_id].copy()

    if start_date:
        result = result[
            result["date"] >= pd.to_datetime(start_date)
        ]

    if end_date:
        result = result[
            result["date"] <= pd.to_datetime(end_date)
        ]

    result = result.sort_values("date")

    result["date"] = result["date"].dt.strftime("%Y-%m-%d")

    return result.to_dict(orient="records")
