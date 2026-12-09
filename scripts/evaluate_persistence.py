from pathlib import Path
import json
import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

ROOT = Path(r"D:\FLOODCAST")
PREDICTIONS = ROOT / "data" / "processed" / "caravan_nextday_test_predictions.csv"
TIMESERIES = ROOT / "data" / "processed" / "caravan_us_v1_2" / "timeseries"
OUTPUT = ROOT / "backend" / "models" / "caravan_persistence_comparison.json"

pred = pd.read_csv(PREDICTIONS, parse_dates=["date"])
basins = set(pred["basin_id"].astype(str))

frames = []
for basin_id in sorted(basins):
    file = TIMESERIES / f"{basin_id}.parquet"
    if not file.exists():
        print(f"WARNING: Missing file for {basin_id}")
        continue

    df = pd.read_parquet(file, columns=["basin_id", "date", "streamflow"])
    df["date"] = pd.to_datetime(df["date"])
    frames.append(df)

observed = pd.concat(frames, ignore_index=True)

# The prediction date is day 0; persistence uses day-0 streamflow.
data = pred.merge(
    observed,
    on=["basin_id", "date"],
    how="left",
    validate="one_to_one"
)

data = data.rename(columns={"streamflow": "persistence_streamflow_mm_day"})
data = data.dropna(subset=[
    "actual_streamflow_mm_day",
    "predicted_streamflow_mm_day",
    "persistence_streamflow_mm_day"
])

def metrics(actual, predicted):
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    return {
        "RMSE_mm_day": float(np.sqrt(mean_squared_error(actual, predicted))),
        "MAE_mm_day": float(mean_absolute_error(actual, predicted)),
        "R2": float(r2_score(actual, predicted)),
        "NSE": float(
            1 - np.sum((actual - predicted) ** 2)
            / np.sum((actual - np.mean(actual)) ** 2)
        )
    }

actual = data["actual_streamflow_mm_day"]
model = data["predicted_streamflow_mm_day"]
persistence = data["persistence_streamflow_mm_day"]

extreme_mask = data.groupby("basin_id")["actual_streamflow_mm_day"].transform(
    lambda x: x >= x.quantile(0.90)
)

report = {
    "evaluation": "Held-out catchment next-day comparison",
    "rows_compared": int(len(data)),
    "rows_in_original_prediction_file": int(len(pred)),
    "basins_compared": int(data["basin_id"].nunique()),
    "missing_persistence_rows": int(len(pred) - len(data)),
    "model": metrics(actual, model),
    "persistence_baseline": metrics(actual, persistence),
    "extreme_event_rows": int(extreme_mask.sum()),
    "extreme_event_model_RMSE_mm_day": float(
        np.sqrt(mean_squared_error(
            actual[extreme_mask], model[extreme_mask]
        ))
    ),
    "extreme_event_persistence_RMSE_mm_day": float(
        np.sqrt(mean_squared_error(
            actual[extreme_mask], persistence[extreme_mask]
        ))
    )
}

OUTPUT.write_text(json.dumps(report, indent=4))
print(json.dumps(report, indent=4))
print(f"\nSaved comparison: {OUTPUT}")
