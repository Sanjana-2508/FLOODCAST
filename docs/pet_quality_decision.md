# PET Data Quality Investigation and Decision

## Dataset
- Source: Caravan v1.2, CAMELS-US
- Variable: `potential_evaporation_sum`
- Expected unit: mm/day
- Number of basins: 482
- Total daily observations: 7,041,538

## Observed quality findings

### Negative values
- Negative observations: 13,987
- Affected basins: 341 / 482
- Minimum observed value: -4.34 mm/day
- Negative values were confirmed in the original NetCDF source, not introduced by CSV conversion.
- CSV-to-NetCDF comparisons for three representative basins matched to floating-point precision.

### High positive values
- Values above 20 mm/day: 1,602,615
- Values above 30 mm/day: 490,824
- Values above 50 mm/day: 13,099
- Affected basins above 20 mm/day: 423 / 482
- Maximum observed value: 102.13 mm/day

These are investigation thresholds, not universal physical validity limits.

## Caravan processing verified from source code

1. ERA5-Land PET is multiplied by -1 to convert its upward-flux sign convention to positive hydrological convention.
2. Cumulative hourly values are disaggregated using consecutive differences.
3. At hour 1, the original accumulated value is used to handle the daily accumulation reset.
4. PET is converted from metres to millimetres by multiplying by 1,000.
5. Hourly data is converted to local standard time.
6. PET is included in the daily sum aggregation.
7. The processing code does not clip negative PET values.

## Interpretation

Negative hourly differences can arise during cumulative-value disaggregation. This is a plausible contributor to negative daily PET, but the available investigation does not establish the cause of every negative daily observation.

The high positive values are widespread and require caution. They should not automatically be classified as invalid or removed using an arbitrary threshold.

## Data handling decision

- Preserve original raw NetCDF and Caravan CSV files.
- Do not reverse the sign of existing CSV PET values again.
- Do not apply absolute values or replace negative PET with zero.
- Do not arbitrarily clip high PET observations.
- Retain PET quality flags and investigation reports.
- Compare forecasting performance with and without PET.
- Document any PET exclusions or transformations in the model pipeline.

## Status

Source-code investigation completed. PET is retained in the dataset for controlled model comparison, not assumed to be fully reliable.
