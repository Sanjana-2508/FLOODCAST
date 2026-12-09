import sqlite3
from pathlib import Path

db = Path("../data/processed/india/karnataka_discharge.sqlite3")
con = sqlite3.connect(db)

checks = {
    "Stations": "SELECT COUNT(*) FROM stations",
    "Raw records": "SELECT COUNT(*) FROM raw_observations",
    "Unique timestamp groups": """
        SELECT COUNT(*) FROM (
            SELECT station_id, timestamp
            FROM raw_observations GROUP BY station_id, timestamp
        )
    """,
    "Duplicate extra rows": """
        SELECT COUNT(*) - COUNT(DISTINCT station_id || '|' || timestamp)
        FROM raw_observations
    """,
    "Conflicting timestamps": "SELECT COUNT(*) FROM conflicts",
    "Canonical observations": "SELECT COUNT(*) FROM observations",
    "All-missing timestamp groups": """
        SELECT COUNT(*) FROM (
            SELECT station_id, timestamp
            FROM raw_observations
            GROUP BY station_id, timestamp
            HAVING COUNT(discharge) = 0
        )
    """,
}

for label, query in checks.items():
    print(f"{label}: {con.execute(query).fetchone()[0]}")

print("\nQUALITY SUMMARY")
for flag, count in con.execute(
    "SELECT quality_flag, record_count FROM quality_summary ORDER BY quality_flag"
):
    print(f"{flag}: {count}")

con.close()
