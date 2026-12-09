
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/sample")
OUTPUT_DIR = Path("docs")
OUTPUT_DIR.mkdir(exist_ok=True)

dictionary = [
    ["station_id", "Unique river monitoring station identifier", "Text", "Station-level"],
    ["date", "Observation date", "YYYY-MM-DD", "Daily"],
    ["discharge_cfs", "Daily peak river discharge", "CFS", "Daily target"],
    ["precipitation_mm", "Daily precipitation", "mm", "Daily"],
    ["temp_max_c", "Maximum daily temperature", "°C", "Daily"],
    ["temp_min_c", "Minimum daily temperature", "°C", "Daily"],
    ["soil_moisture", "Simulated soil moisture fraction", "Fraction", "Daily"],
    ["drainage_area_sqmi", "Catchment drainage area", "Square miles", "Station-level"],
    ["mean_elevation_ft", "Simulated mean catchment elevation", "Feet", "Station-level"],
    ["slope_pct", "Simulated catchment slope", "Percentage", "Station-level"],
    ["forest_cover_pct", "Simulated forest coverage", "Percentage", "Station-level"],
    ["station_name", "Monitoring station name", "Text", "Station-level"],
    ["latitude", "Station latitude", "Decimal degrees", "Station-level"],
    ["longitude", "Station longitude", "Decimal degrees", "Station-level"],
    ["state", "Station state", "Text", "Station-level"],
    ["river_name", "Associated river name", "Text", "Station-level"],
]

df = pd.DataFrame(
    dictionary,
    columns=["Column", "Description", "Unit / Format", "Frequency / Role"]
)

output_file = OUTPUT_DIR / "data_dictionary.csv"
df.to_csv(output_file, index=False)

print("Data dictionary created successfully!")
print("Saved to:", output_file)
print("\n")
print(df.to_string(index=False))
