# Pachegaon Experimental Forecast Report

Station: `Pachegaon`
Input: `data\processed\india\cwc_godavari_observations.csv`

## Eligibility
- Source rows: 32594
- Duplicate timestamp rows: 10
- Suspicious transition threshold: 1.000000 m
- Suspicious transitions: 39

## Metrics

### core
- 1h: pair_count=29166, train=20415, validation=4374, test=4376
  - persistence: MAE=0.187376 m, RMSE=8.722436 m, median_abs=0.000000 m, P90_abs=0.001000 m, P95_abs=0.001000 m, max_abs=408.000000 m
  - random_forest: MAE=0.279797 m, RMSE=6.873652 m, median_abs=0.000327 m, P90_abs=0.364358 m, P95_abs=0.747986 m, max_abs=408.000435 m
  - hist_gradient_boosting: MAE=0.217937 m, RMSE=7.464157 m, median_abs=0.030015 m, P90_abs=0.040612 m, P95_abs=0.061856 m, max_abs=408.022148 m
- 6h: pair_count=27617, train=19327, validation=4142, test=4144
  - persistence: MAE=0.198115 m, RMSE=8.963279 m, median_abs=0.001000 m, P90_abs=0.001000 m, P95_abs=0.002000 m, max_abs=408.001000 m
  - random_forest: MAE=0.398808 m, RMSE=6.650258 m, median_abs=0.000756 m, P90_abs=0.216526 m, P95_abs=1.980219 m, max_abs=408.001043 m
  - hist_gradient_boosting: MAE=0.533366 m, RMSE=7.226224 m, median_abs=0.093640 m, P90_abs=0.485912 m, P95_abs=1.735335 m, max_abs=408.134594 m
- 24h: pair_count=27056, train=18915, validation=4058, test=4059
  - persistence: MAE=0.201965 m, RMSE=9.056635 m, median_abs=0.000000 m, P90_abs=0.001000 m, P95_abs=0.001000 m, max_abs=408.000000 m
  - random_forest: MAE=0.262554 m, RMSE=7.119467 m, median_abs=0.001388 m, P90_abs=0.067326 m, P95_abs=0.266018 m, max_abs=407.984542 m
  - hist_gradient_boosting: MAE=0.597877 m, RMSE=6.665711 m, median_abs=0.123718 m, P90_abs=0.777801 m, P95_abs=2.365421 m, max_abs=407.764009 m

## Conservative/anomaly experiment
- Status: exploratory and not independently evaluated.
- The threshold was derived only from exact 1-hour observations in the core chronological training partition.
- Conservative holdout metrics are not reported because excluding test-period transitions would create selection bias.

## Limitations
- Measurement convention remains unverified.
- No authoritative flood thresholds were used.
- The 2026 file is not merged into training.
- This is an experimental benchmark, not an operational warning model.