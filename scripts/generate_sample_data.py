
from pathlib import Path
import numpy as np
import pandas as pd

# ==========================================
# FLOODCAST - SYNTHETIC SAMPLE DATA GENERATOR
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[1]
OUTPUT_DIR = BASE_DIR / "data" / "sample"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

rng = np.random.default_rng(20261104)

# 20 fictional stations across different US regions
locations = [
    ("Texas", 29.8, -97.2), ("Oklahoma", 35.5, -97.5),
    ("Colorado", 39.0, -105.5), ("Montana", 46.8, -110.0),
    ("Washington", 47.4, -120.5), ("Oregon", 44.0, -120.6),
    ("California", 38.5, -120.0), ("Idaho", 44.2, -114.5),
    ("Minnesota", 46.0, -94.5), ("Wisconsin", 44.5, -89.5),
    ("Illinois", 40.0, -89.0), ("Missouri", 38.5, -92.5),
    ("Tennessee", 35.8, -86.0), ("Georgia", 32.8, -83.5),
    ("North Carolina", 35.5, -79.5), ("Virginia", 37.5, -79.0),
    ("New York", 42.8, -75.5), ("Pennsylvania", 41.0, -77.5),
    ("Maine", 45.0, -69.0), ("Arizona", 34.2, -111.5)
]

rivers = [
    "Cedar River", "Pine Creek", "Clearwater River",
    "Maple Fork", "Willow Creek", "Silver River",
    "Redstone Creek", "Eagle River", "North Fork",
    "Bear Creek", "Cottonwood River", "Mill Creek",
    "Rocky River", "Deer Creek", "Oak River",
    "Bluewater Creek", "Grand Fork", "Spring River",
    "Birch Creek", "Sage River"
]

# ==========================================
# 1. CREATE STATION METADATA
# ==========================================

metadata = []
station_parameters = {}

for i, (state, lat0, lon0) in enumerate(locations, 1):

    station_id = f"SYNTH-{i:03d}"

    latitude = lat0 + rng.uniform(-0.45, 0.45)
    longitude = lon0 + rng.uniform(-0.55, 0.55)

    drainage_area = round(rng.uniform(80, 4200), 2)
    elevation = round(rng.uniform(250, 7200), 2)
    slope = round(rng.uniform(0.15, 8.5), 2)
    forest = round(rng.uniform(8, 88), 2)

    metadata.append({
        "station_id": station_id,
        "station_name": f"Synthetic {rivers[i-1]} Gauge {i:02d}",
        "latitude": round(latitude, 6),
        "longitude": round(longitude, 6),
        "state": state,
        "river_name": rivers[i-1]
    })

    station_parameters[station_id] = {
        "area": drainage_area,
        "elevation": elevation,
        "slope": slope,
        "forest": forest,
        "latitude": latitude,
        "factor": rng.uniform(0.65, 1.45),
        "baseflow": rng.uniform(0.015, 0.08)
    }

metadata_df = pd.DataFrame(metadata)


# ==========================================
# 2. GENERATE DAILY HYDROLOGICAL DATA
# ==========================================

def generate_station_data(station_id, dates):

    p = station_parameters[station_id]

    n = len(dates)
    day = dates.day_of_year.to_numpy()

    # Seasonal temperature pattern
    seasonal = np.cos(
        2 * np.pi * (day - 200) / 365.25
    )

    mean_temp = (
        17
        - abs(p["latitude"] - 35) * 0.48
        + 13 * seasonal
        + rng.normal(0, 4, n)
    )

    temp_max = mean_temp + rng.uniform(3, 9, n)
    temp_min = mean_temp - rng.uniform(3, 9, n)

    # Precipitation
    wet_season = (
        0.65
        + 0.35 * np.cos(
            2 * np.pi * (day - 35) / 365.25
        )
    )

    rainy_day = rng.random(n) < np.clip(
        0.22 * wet_season + 0.08, 0.08, 0.42
    )

    precipitation = np.where(
        rainy_day,
        rng.gamma(1.7, 7.5, n),
        0.0
    )

    # Occasional heavy rainfall
    extreme_rain = rng.random(n) < 0.012

    precipitation += (
        extreme_rain * rng.gamma(2, 22, n)
    )

    # Soil moisture with rainfall memory
    soil = np.zeros(n)
    soil[0] = rng.uniform(0.12, 0.35)

    for j in range(1, n):
        soil[j] = np.clip(
            0.91 * soil[j-1]
            + 0.0019 * precipitation[j]
            + rng.normal(0, 0.012),
            0.04,
            0.62
        )

    # Recent rainfall contributes to river response
    rainfall_memory = (
        precipitation
        + 0.55 * np.roll(precipitation, 1)
        + 0.30 * np.roll(precipitation, 2)
        + 0.16 * np.roll(precipitation, 3)
    )

    rainfall_memory[:3] = precipitation[:3]

    area = p["area"]

    terrain_factor = 0.75 + p["slope"] * 0.055
    soil_factor = 0.65 + soil * 1.5
    forest_factor = 1.12 - (p["forest"] / 100) * 0.22
    elevation_factor = 0.9 + p["elevation"] / 14000

    base_flow = (
        area * p["baseflow"] * (0.65 + soil)
    )

    runoff = (
        area ** 0.72
        * rainfall_memory
        * 0.42
        * terrain_factor
        * soil_factor
        * forest_factor
        * elevation_factor
    )

    seasonal_flow = (
        1 + 0.12 * np.sin(
            2 * np.pi * (day - 90) / 365.25
        )
    )

    noise = rng.lognormal(0, 0.28, n)

    discharge = (
        (base_flow + runoff)
        * p["factor"]
        * seasonal_flow
        * noise
    )

    # Simulated flood peak days
    flood_days = rng.random(n) < 0.009

    discharge[flood_days] *= rng.uniform(
        2.0, 7.0, flood_days.sum()
    )

    return pd.DataFrame({
        "station_id": station_id,
        "date": dates.strftime("%Y-%m-%d"),
        "discharge_cfs": np.round(
            np.maximum(discharge, 0), 2
        ),
        "precipitation_mm": np.round(precipitation, 2),
        "temp_max_c": np.round(temp_max, 2),
        "temp_min_c": np.round(temp_min, 2),
        "soil_moisture": np.round(soil, 4),
        "drainage_area_sqmi": area,
        "mean_elevation_ft": p["elevation"],
        "slope_pct": p["slope"],
        "forest_cover_pct": p["forest"]
    })


# ==========================================
# 3. CREATE TRAINING DATA
# ==========================================

print("Generating training dataset...")

train_dates = pd.date_range(
    "2015-01-01",
    "2024-12-31",
    freq="D"
)

train_parts = []

# First 16 stations are training stations
for i in range(1, 17):

    station_id = f"SYNTH-{i:03d}"

    train_parts.append(
        generate_station_data(station_id, train_dates)
    )

train_df = pd.concat(
    train_parts,
    ignore_index=True
)


# ==========================================
# 4. CREATE TEST DATA
# ==========================================

print("Generating test dataset...")

test_dates = pd.date_range(
    "2023-01-01",
    "2024-12-31",
    freq="D"
)

test_parts = []

# Last four stations are completely unseen
for i in range(17, 21):

    station_id = f"SYNTH-{i:03d}"

    test_parts.append(
        generate_station_data(station_id, test_dates)
    )

test_full = pd.concat(
    test_parts,
    ignore_index=True
)

# Remove target from test.csv
test_columns = [
    "station_id",
    "date",
    "precipitation_mm",
    "temp_max_c",
    "temp_min_c",
    "soil_moisture",
    "drainage_area_sqmi",
    "mean_elevation_ft",
    "slope_pct",
    "forest_cover_pct"
]

test_df = test_full[test_columns].copy()


# ==========================================
# 5. CREATE SAMPLE SUBMISSION
# ==========================================

submission_df = test_df[
    ["station_id", "date"]
].copy()

# Zero is only a placeholder, not a prediction
submission_df["discharge_cfs"] = 0.0


# ==========================================
# 6. SAVE ALL FOUR CSV FILES
# ==========================================

train_df.to_csv(
    OUTPUT_DIR / "train.csv",
    index=False
)

test_df.to_csv(
    OUTPUT_DIR / "test.csv",
    index=False
)

submission_df.to_csv(
    OUTPUT_DIR / "sample_submission.csv",
    index=False
)

metadata_df.to_csv(
    OUTPUT_DIR / "station_metadata.csv",
    index=False
)


# ==========================================
# 7. SAVE DATA PROVENANCE INFORMATION
# ==========================================

readme = """
FLOODCAST - SYNTHETIC SAMPLE DATASET

IMPORTANT:
These are synthetic demonstration records.
They are NOT actual USGS, Open-Meteo or StreamStats observations.

Station IDs beginning with SYNTH- are fictional.
Station names, coordinates and catchment attributes are simulated.

TARGET:
discharge_cfs = synthetic daily maximum discharge in CFS.

TRAIN:
16 stations, 2015-01-01 to 2024-12-31.

TEST:
4 entirely unseen stations, 2023-01-01 to 2024-12-31.

SAMPLE SUBMISSION:
Contains zero placeholders, not model predictions.

Do not use these records to claim real-world flood prediction accuracy.
Replace with verified real observations before real-world deployment.
"""

(OUTPUT_DIR / "README.txt").write_text(
    readme,
    encoding="utf-8"
)


# ==========================================
# 8. VALIDATION REPORT
# ==========================================

print("\n========== DATASET GENERATED ==========")

for filename in [
    "train.csv",
    "test.csv",
    "sample_submission.csv",
    "station_metadata.csv"
]:

    df = pd.read_csv(OUTPUT_DIR / filename)

    print(
        f"{filename}: {len(df):,} rows | "
        f"{len(df.columns)} columns"
    )

print("\nTraining stations:", train_df.station_id.nunique())
print("Test stations:", test_df.station_id.nunique())

print(
    "Train dates:",
    train_df.date.min(),
    "to",
    train_df.date.max()
)

print(
    "Test dates:",
    test_df.date.min(),
    "to",
    test_df.date.max()
)

print(
    "Non-negative discharge:",
    (train_df.discharge_cfs >= 0).all()
)

print(
    "Train/test station overlap:",
    set(train_df.station_id) & set(test_df.station_id)
)

print("\nFiles saved in:", OUTPUT_DIR)
print("FLOODCAST sample data generation complete!")
