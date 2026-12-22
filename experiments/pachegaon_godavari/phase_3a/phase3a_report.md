# Pachegaon Phase 3A Experimental Station Forecast Service

## Implemented method

Phase 3A implements an isolated last-observation persistence baseline:

- Forecast water level = latest eligible observed Pachegaon water level
- 1-hour predicted change = 0 metres
- 6-hour predicted change = 0 metres
- 24-hour predicted change = 0 metres

This is not a trained predictive model and is not claimed to improve on persistence.

## Forecast contract

The experimental endpoint is:

`GET /api/experimental/pachegaon/forecast`

It reports the station identifier, latest observation timestamp and level, forecast generation timestamp, method, freshness, experimental status, data limitations and exact horizon timestamps.

## Comparison with existing experiments

Phase 2G and Phase 2H remain unchanged:

- Persistence remains the reference baseline.
- Random Forest and HistGradientBoosting did not establish consistent superiority.
- Phase 2H median-change and robust-trend candidates did not materially outperform persistence.

No Phase 2G or 2H model artifact is loaded or exposed.

## Data handling

- Missing, non-finite, negative and nonnumeric readings are unavailable.
- Duplicate timestamps exclude both observations from modelling eligibility.
- Observations older than 30 calendar days are unavailable.
- Unverified CWC measurement convention remains explicitly unverified.
- No interpolation, resampling or missing-value fabrication occurs.

## Rainfall

No suitable Pachegaon or catchment rainfall observations are present in the local datasets.

The existing India weather service uses provider-modelled Open-Meteo data and is not aligned with Pachegaon historical station rainfall data. It is not used by Phase 3A or Phase 3B.

CAMELS US precipitation data is unrelated to Pachegaon and is not used.

Phase 3B exposes an explicit unavailable rainfall status through
`GET /api/experimental/pachegaon/rainfall`. It does not return
fabricated rainfall values.

## Limitations

- No authoritative station datum or threshold is used.
- No measurement-convention correction is applied.
- No uncertainty distribution or flood probability is estimated.
- Forecast values are persistence baselines rather than validated flood forecasts.
- Operational flood warnings remain blocked.

Before flood probability estimation can begin, the project needs validated measurement conventions, station-specific thresholds, aligned observed rainfall or other causal inputs, and a defensible held-out calibration dataset.
