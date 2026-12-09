# FLOODCAST — Model Evaluation Report

## 1. Model Information

- **Model:** HistGradientBoostingRegressor
- **Validation method:** GroupShuffleSplit by station_id
- **Data provenance:** Synthetic development dataset

## 2. Dataset and Validation

| Parameter | Value |
|---|---:|
| Training rows | 58,448 |
| Training stations | 12 |
| Validation stations | 4 |
| Station overlap | 0 |
| Extreme validation rows | 1,464 |

## 3. Evaluation Metrics

| Metric | Result |
|---|---:|
| Overall RMSE | 1743.78 CFS |
| Extreme-event RMSE | 5184.20 CFS |
| MAE | 635.43 CFS |
| R² Score | 0.5391 |

## 4. Model Features

- precipitation_mm
- temp_max_c
- temp_min_c
- soil_moisture
- drainage_area_sqmi
- mean_elevation_ft
- slope_pct
- forest_cover_pct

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
