
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/sample")

files = [
    "train.csv",
    "test.csv",
    "sample_submission.csv",
    "station_metadata.csv"
]

for filename in files:
    file_path = DATA_DIR / filename
    df = pd.read_csv(file_path)

    print(f"\n{'=' * 45}")
    print(f"FILE: {filename}")
    print(f"{'=' * 45}")

    print("Rows:", len(df))
    print("Columns:", len(df.columns))

    print("\nMissing values:")
    print(df.isnull().sum())

    print("\nDuplicate rows:", df.duplicated().sum())

    print("\nData types:")
    print(df.dtypes)
