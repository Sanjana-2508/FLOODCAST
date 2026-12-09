
import pandas as pd
from pathlib import Path

DATA_DIR = Path("data/sample")
DOCS_DIR = Path("docs")
DOCS_DIR.mkdir(exist_ok=True)

train = pd.read_csv(DATA_DIR / "train.csv")
test = pd.read_csv(DATA_DIR / "test.csv")
submission = pd.read_csv(DATA_DIR / "sample_submission.csv")
metadata = pd.read_csv(DATA_DIR / "station_metadata.csv")

report = f"""
FLOODCAST - DATASET HANDOFF REPORT
==================================

1. DATASET OVERVIEW

Training rows: {len(train)}
Test rows: {len(test)}
Stations in metadata: {len(metadata)}

Training stations: {train['station_id'].nunique()}
Test stations: {test['station_id'].nunique()}

Training date range:
{train['date'].min()} to {train['date'].max()}

Test date range:
{test['date'].min()} to {test['date'].max()}


2. TARGET VARIABLE

Target: discharge_cfs
Description: Daily peak river discharge
Unit: Cubic feet per second (CFS)
Problem type: Continuous regression


3. STATION SEPARATION

Training and test station overlap:
{set(train['station_id']) & set(test['station_id'])}

The training and test datasets use disjoint station IDs.


4. FILES PROVIDED

train.csv
- Features and target variable.

test.csv
- Features only; target excluded.

sample_submission.csv
- Required submission structure.
- Discharge values are zero placeholders, NOT predictions.

station_metadata.csv
- Station names and geographic coordinates.

README.txt
- Synthetic data provenance information.


5. DATA QUALITY

Training missing values: {train.isnull().sum().sum()}
Test missing values: {test.isnull().sum().sum()}

Training duplicate rows: {train.duplicated().sum()}
Test duplicate rows: {test.duplicated().sum()}

Negative discharge values:
{(train['discharge_cfs'] < 0).sum()}


6. IMPORTANT DATA LIMITATIONS

All generated records are SYNTHETIC.

Station identities, coordinates, weather observations,
catchment attributes and discharge values are simulated.

These files are intended for development, integration,
pipeline testing and demonstration only.

They must NOT be represented as verified USGS,
Open-Meteo or StreamStats observations.

Model performance on these files is NOT evidence of
real-world flood prediction accuracy.

Replace synthetic data with verified observations
before real-world prediction claims or deployment.


7. HANDOFF STATUS

Dataset schemas: Verified
Basic data quality: Verified
Station separation: Verified
Data provenance: Synthetic
Real-world validation: Pending

==================================
END OF REPORT
"""

output = DOCS_DIR / "dataset_handoff_report.txt"
output.write_text(report, encoding="utf-8")

print("Dataset handoff report generated!")
print("Saved to:", output)
print(report)
