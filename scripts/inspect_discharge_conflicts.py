import csv
from pathlib import Path

FILE = Path("../data/raw/india/karnataka_discharge_1970_2025.csv")

targets = {
    ("Karanja_1", "25-06-2025 00:00"),
    ("Bhadra_5", "02-07-2024 00:30"),
    ("Jadkal_1", "07-06-2024 12:00"),
    ("Govindakoppa", "02-08-2024 09:45"),
}

with FILE.open("r", encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)

    for row in reader:
        key = (
            row["Station"].strip(),
            row["Data Acquisition Time"].strip()
        )

        if key in targets:
            print("\n", key)
            print(" | ".join(
                f"{field}={row[field]}"
                for field in reader.fieldnames
            ))
