
from pathlib import Path
import json

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORT_FILE = PROJECT_ROOT / "backend" / "models" / "evaluation_report.json"
OUTPUT_FILE = PROJECT_ROOT / "docs" / "model_evaluation_report.md"

with open(REPORT_FILE, "r", encoding="utf-8") as file:
    report = json.load(file)

content = f"""# FLOODCAST — Model Evaluation Report

## 1. Model Information

- **Model:** {report['model']}
- **Validation method:** {report['validation_method']}
- **Data provenance:** {report['data_provenance']}

## 2. Dataset and Validation

| Parameter | Value |
|---|---:|
| Training rows | {report['training_rows']:,} |
| Training stations | {report['training_stations']} |
| Validation stations | {report['validation_stations']} |
| Station overlap | {report['station_overlap']} |
| Extreme validation rows | {report['extreme_event_rows']:,} |

## 3. Evaluation Metrics

| Metric | Result |
|---|---:|
| Overall RMSE | {report['overall_rmse_cfs']:.2f} CFS |
| Extreme-event RMSE | {report['extreme_rmse_cfs']:.2f} CFS |
| MAE | {report['mae_cfs']:.2f} CFS |
| R² Score | {report['r2_score']:.4f} |

## 4. Model Features

{chr(10).join('- ' + feature for feature in report['features'])}

## 5. Interpretation

The model was evaluated using a station-based group split.
Twelve stations were used for training and four separate stations
were used for validation. No station overlap occurred.

The R² score indicates the proportion of target variance explained
by the model on this validation split.

Extreme-event RMSE is higher than overall RMSE, indicating that
high-discharge predictions remain an important improvement area.

## 6. Limitations

- The current dataset is synthetic and intended for development.
- These metrics do not represent real-world USGS prediction accuracy.
- Real-world performance must be evaluated using verified observed
  discharge, weather, and station attributes.
- Further validation across geographically diverse unseen stations
  is required before operational use.

---
**FLOODCAST | Predict the Surge Before It Strikes**
"""

OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
OUTPUT_FILE.write_text(content, encoding="utf-8")

print("Evaluation report created successfully!")
print(f"Output: {OUTPUT_FILE}")
