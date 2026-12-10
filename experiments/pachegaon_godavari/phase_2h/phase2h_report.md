# Pachegaon Phase 2H Experimental Time-Series Baselines

Station: `Pachegaon`
Input: `data\processed\india\cwc_godavari_observations.csv`

## Method
- Persistence remains the fixed Phase 2G baseline.
- Candidates use only eligible Pachegaon observations with timestamps at or before the forecast origin.
- Candidate windows are selected only by validation MAE.
- The test partition is not used for candidate selection.
- Suspicious transitions remain in the core test set.

## Phase 2H results

### 1h
- Selected: `recent_median_change_6` (validation MAE 0.357737 m)
- Test: MAE=0.187396 m, RMSE=8.722436 m, median=0.000000 m, P90=0.001000 m, P95=0.001000 m
- Fixed Phase 2G test metrics:
  - persistence: MAE=0.187376 m, RMSE=8.722436 m
  - random_forest: MAE=0.279797 m, RMSE=6.873652 m
  - hist_gradient_boosting: MAE=0.217937 m, RMSE=7.464157 m

### 6h
- Selected: `recent_median_change_72` (validation MAE 0.577030 m)
- Test: MAE=0.198115 m, RMSE=8.963279 m, median=0.001000 m, P90=0.001000 m, P95=0.002000 m
- Fixed Phase 2G test metrics:
  - persistence: MAE=0.198115 m, RMSE=8.963279 m
  - random_forest: MAE=0.398808 m, RMSE=6.650258 m
  - hist_gradient_boosting: MAE=0.533366 m, RMSE=7.226224 m

### 24h
- Selected: `recent_median_change_72` (validation MAE 0.698944 m)
- Test: MAE=0.201965 m, RMSE=9.056635 m, median=0.000000 m, P90=0.001000 m, P95=0.001000 m
- Fixed Phase 2G test metrics:
  - persistence: MAE=0.201965 m, RMSE=9.056635 m
  - random_forest: MAE=0.262554 m, RMSE=7.119467 m
  - hist_gradient_boosting: MAE=0.597877 m, RMSE=6.665711 m

## Limitations
- This is an experimental baseline comparison.
- It does not establish flood-risk warning accuracy.
- Measurement convention and authoritative thresholds remain unverified.
- Abrupt source readings remain in the complete core test set.