
import requests
import pandas as pd
from io import StringIO
from pathlib import Path

# ==========================================
# FLOODCAST - DATA COLLECTION
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = BASE_DIR / "data" / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)

STATION_ID = "01646500"

START_DATE = "2015-01-01"
END_DATE = "2024-12-31"

HEADERS = {
    "User-Agent": "FLOODCAST-Hackathon/1.0 (educational project)"
}


# ==========================================
# HELPER: READ USGS RDB DATA
# ==========================================

def read_usgs_rdb(url):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=120
    )
    response.raise_for_status()

    df = pd.read_csv(
        StringIO(response.text),
        sep="\t",
        comment="#",
        dtype=str
    )

    # Remove USGS column-description row (example: 5s, 15s)
    first_col = df.columns[0]

    df = df[
        ~df[first_col].astype(str).str.match(
            r"^\d+[a-zA-Z]$"
        )
    ]

    return df.reset_index(drop=True)


# ==========================================
# 1. DOWNLOAD STATION METADATA
# ==========================================

def download_station_metadata():

    print("\n1. Downloading station metadata...")

    url = (
        "https://waterservices.usgs.gov/nwis/site/"
        f"?format=rdb&sites={STATION_ID}"
        "&siteOutput=expanded"
    )

    station = read_usgs_rdb(url)

    required_columns = [
        "site_no",
        "station_nm",
        "dec_lat_va",
        "dec_long_va"
    ]

    for column in required_columns:
        if column not in station.columns:
            raise ValueError(
                f"Missing station column: {column}"
            )

    station = station[required_columns].copy()

    station.rename(columns={
        "site_no": "station_id",
        "station_nm": "station_name",
        "dec_lat_va": "latitude",
        "dec_long_va": "longitude"
    }, inplace=True)

    station["latitude"] = pd.to_numeric(
        station["latitude"], errors="coerce"
    )

    station["longitude"] = pd.to_numeric(
        station["longitude"], errors="coerce"
    )

    station = station.dropna(
        subset=["latitude", "longitude"]
    )

    if station.empty:
        raise ValueError("No valid station coordinates returned.")

    station.to_csv(
        RAW_DIR / "station_metadata.csv",
        index=False
    )

    latitude = float(station.iloc[0]["latitude"])
    longitude = float(station.iloc[0]["longitude"])

    print("Station:", station.iloc[0]["station_name"])
    print("Latitude:", latitude)
    print("Longitude:", longitude)

    return latitude, longitude


# ==========================================
# 2. DOWNLOAD DAILY MAXIMUM DISCHARGE
# ==========================================

def download_discharge():

    print("\n2. Downloading USGS river discharge...")

    url = (
        "https://waterservices.usgs.gov/nwis/dv/"
        f"?format=rdb&sites={STATION_ID}"
        "&parameterCd=00060"
        f"&startDT={START_DATE}"
        f"&endDT={END_DATE}"
    )

    df = read_usgs_rdb(url)

    print("USGS returned columns:", list(df.columns))
    print(df.head())

    # Find the daily maximum discharge column
    value_columns = [
        col for col in df.columns
        if col.startswith("00060_00001")
        and not col.endswith("_cd")
    ]

    if not value_columns:
        raise ValueError(
            "Daily maximum discharge column not found. "
            f"Columns returned: {list(df.columns)}"
        )

    value_column = value_columns[0]

    discharge = df[
        ["site_no", "datetime", value_column]
    ].copy()

    discharge.rename(columns={
        "site_no": "station_id",
        "datetime": "date",
        value_column: "discharge_cfs"
    }, inplace=True)

    discharge["date"] = pd.to_datetime(
        discharge["date"], errors="coerce"
    )

    discharge["discharge_cfs"] = pd.to_numeric(
        discharge["discharge_cfs"], errors="coerce"
    )

    discharge.dropna(
        subset=["date", "discharge_cfs"],
        inplace=True
    )

    discharge = discharge[
        discharge["discharge_cfs"] >= 0
    ]

    discharge["station_id"] = discharge[
        "station_id"
    ].astype(str)

    discharge.to_csv(
        RAW_DIR / "usgs_discharge.csv",
        index=False
    )

    print("Discharge records:", len(discharge))

    return discharge


# ==========================================
# 3. DOWNLOAD HISTORICAL WEATHER
# ==========================================

def download_weather(latitude, longitude):

    print("\n3. Downloading historical weather...")

    url = "https://archive-api.open-meteo.com/v1/archive"

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "start_date": START_DATE,
        "end_date": END_DATE,
        "daily": [
            "precipitation_sum",
            "temperature_2m_max",
            "temperature_2m_min",
            "soil_moisture_0_to_7cm_mean"
        ],
        "timezone": "auto"
    }

    response = requests.get(
        url,
        params=params,
        timeout=180
    )

    response.raise_for_status()

    data = response.json()

    if "daily" not in data:
        raise ValueError(
            f"Weather data unavailable: {data}"
        )

    weather = pd.DataFrame(data["daily"])

    weather.rename(columns={
        "time": "date",
        "precipitation_sum": "precipitation_mm",
        "temperature_2m_max": "temp_max_c",
        "temperature_2m_min": "temp_min_c",
        "soil_moisture_0_to_7cm_mean": "soil_moisture"
    }, inplace=True)

    weather["date"] = pd.to_datetime(
        weather["date"], errors="coerce"
    )

    weather.to_csv(
        RAW_DIR / "weather.csv",
        index=False
    )

    print("Weather records:", len(weather))

    return weather


# ==========================================
# 4. COMBINE DISCHARGE AND WEATHER
# ==========================================

def combine_datasets(discharge, weather):

    print("\n4. Combining datasets...")

    final_df = discharge.merge(
        weather,
        on="date",
        how="left"
    )

    final_df["station_id"] = STATION_ID

    final_df.to_csv(
        RAW_DIR / "floodcast_training_data.csv",
        index=False
    )

    print("\nDataset successfully created!")
    print("Total records:", len(final_df))
    print("Columns:", list(final_df.columns))

    print("\nFirst five records:")
    print(final_df.head())

    print("\nMissing values:")
    print(final_df.isnull().sum())


# ==========================================
# MAIN EXECUTION
# ==========================================

if __name__ == "__main__":

    try:
        latitude, longitude = download_station_metadata()

        discharge = download_discharge()

        weather = download_weather(
            latitude,
            longitude
        )

        combine_datasets(discharge, weather)

        print("\nFLOODCAST DATA DOWNLOAD COMPLETED!")

    except Exception as error:
        print("\nDATA DOWNLOAD FAILED!")
        print("Error:", error)
        raise
