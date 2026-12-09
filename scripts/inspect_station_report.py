import pandas as pd

df = pd.read_csv("data/station_candidate_report.csv")

year_columns = [str(year) for year in range(2015, 2025)]

print("\n========== STATION COVERAGE ==========\n")

for _, row in df.iterrows():
    print(f"\n{row['station_id']} - {row['station_name']}")
    print(f"State: {row['state']}")
    print(f"Total records: {row['total_records']}")

    for year in year_columns:
        print(f"  {year}: {int(row[year])} records")