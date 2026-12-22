# Pachegaon Phase 3C Flood-Event Label and Threshold Readiness

## Decision

**NO-GO** for flood-risk modelling or flood-event label creation.

The available project evidence does not provide official Pachegaon
warning, danger or highest-flood thresholds, and it does not provide
provenance-backed Pachegaon flood-event dates.

## Evidence reviewed

### Pachegaon station metadata

Source:
- `data/processed/india/cwc_godavari_station_catalogue.csv`
- Pachegaon station ID:
  `GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR`

The catalogue provides:
- Latitude: `19.53527778`
- Longitude: `74.83361111`
- River: `Godavari`
- Basin: `Godavari`
- RL of zero gauge: `470.0000`
- Mean sea level: `484.00`
- Coverage: `2021-01-01T01:00:00` to `2025-12-23T06:30:00`
- Record count: `32594`

It does not provide warning level, danger level or highest flood level.

### Pachegaon observations

Sources:
- `data/processed/india/cwc_godavari_observations.csv`
- `data/raw/india/rwl_tel_hr_cwc_006_2021_2025.csv`
- `data/raw/india/cwc_godavari_2026_2030.csv`

Local processed 2021-2025 evidence:
- 32594 Pachegaon observations
- First timestamp: `2021-01-01T01:00:00`
- Last timestamp: `2025-12-23T06:30:00`
- 0 processed missing numeric values
- 5 duplicate timestamp pairs / 10 duplicate rows
- All Pachegaon 2021-2025 processed readings are
  `FINITE_UNVERIFIED`

The separate 2026 raw file contains 3148 Pachegaon rows.
It is not merged into the 2021-2025 Phase 2G or Phase 2H
evaluation and has not been validated as comparable provenance.

### Data-quality provenance

Source:
- `data/processed/india/cwc_godavari_quality_summary.json`

It explicitly warns that finite readings are not automatically
verified water levels and that reference conventions require provider
confirmation.

The station catalogue's zero-gauge and mean-sea-level fields are
metadata, not official threshold evidence. No station-specific
warning/danger/HFL schedule was found locally.

### Handoff and synthetic-data evidence

Sources:
- `docs/dataset_handoff_report.txt`
- `data/sample/README.txt`
- `docs/model_evaluation_report.md`

These records describe a synthetic US/Caravan-style demonstration
dataset and explicitly state that it must not be represented as
real-world observed flood evidence.

These files cannot provide Pachegaon flood-event labels.

### Pachegaon experimental evidence

Sources:
- `experiments/pachegaon_godavari/pachegaon_report.md`
- `experiments/pachegaon_godavari/pachegaon_metrics.json`
- `experiments/pachegaon_godavari/phase_2h/phase2h_report.md`

The experiments show temporal coverage and forecasting behavior, but
they do not establish flood thresholds or flood-event labels.
Large abrupt transitions remain `FINITE_UNVERIFIED` source readings
and are not treated as validated flood events.

## Historical event labels

No local source was found containing:
- Pachegaon flood-event dates
- Flood start/end dates
- Damages or impact records
- Official event declarations
- Source-agency event provenance

No Pachegaon event dates can therefore be aligned with CWC
observations.

## Coverage assessment

Observation coverage is extensive by count, but label readiness is
insufficient because:

- No independent event-date source exists
- No official station threshold exists
- CWC water-level measurement convention remains unverified
- Abrupt and duplicate readings require unresolved treatment
- The 2026 dataset remains separate
- No provenance-backed rainfall or event-validation series exists

Although 2021-2025 observations are temporally continuous enough for
technical time-series experiments, they do not provide sufficient
evidence for supervised flood-label validation.

## GO / NO-GO criteria

A future GO requires all of:

1. An official Pachegaon warning/danger/highest-flood schedule,
   with authority, units, datum and effective date
2. A provenance-backed historical flood-event table
3. Confirmed measurement convention and timezone semantics
4. Timestamp alignment rules for events and observations
5. Chronological positive/negative event coverage
6. Independent held-out validation data

None of these criteria is currently satisfied.

## Final status

**NO-GO**

Do not create Pachegaon flood-risk labels from:
- Historical maxima
- Statistical percentiles
- Abrupt transitions
- Synthetic demonstration files
- Unverified CWC readings

No flood probabilities or operational warnings should be enabled.
