import csv
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

FILE = Path("../data/raw/india/karnataka_discharge_1970_2025.csv")
times = defaultdict(set)

with FILE.open("r", encoding="utf-8-sig", newline="") as f:
    for row in csv.DictReader(f):
        station = row["Station"].strip()
        try:
            dt = datetime.strptime(
                row["Data Acquisition Time"].strip(),
                "%d-%m-%Y %H:%M"
            )
            times[station].add(dt)
        except ValueError:
            pass

print("STATION | UNIQUE TIMESTAMPS | MEDIAN INTERVAL | COMMON INTERVALS")

for station in sorted(times):
    ordered = sorted(times[station])
    intervals = [
        int((b - a).total_seconds() / 60)
        for a, b in zip(ordered, ordered[1:])
    ]

    counts = Counter(intervals)
    common = ", ".join(
        f"{minutes} min ({count})"
        for minutes, count in counts.most_common(3)
    )

    print(
        f"{station} | {len(ordered)} | "
        f"{median(intervals):.1f} min | {common}"
    )
