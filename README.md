# FLOODCAST

**India-focused flood monitoring, hydrological data exploration, and experimental flood scenario analysis.**

FLOODCAST integrates multi-agency Indian river observations (Central Water Commission, official State Water Resources Department partners, and Karnataka Water Department), multi-year India Meteorological Department (`0.25°`) gridded rainfall (2019–2025), CWC river-basin geometries, and live Open-Meteo provider-modelled weather forecasts behind a FastAPI backend and a React + TypeScript + CesiumJS web interface.

> **Important scientific status:** FLOODCAST is currently a **Research Preview**. The operational flood-warning endpoint (`GET /api/predictions/`) intentionally remains **gated at HTTP 503** pending verified CWC gauge datums, official warning thresholds, catchment calibration, and historical flood-event validation. Experimental scenario simulations and short-term continuity projections are clearly separated from official observations and are **not** validated flood forecasts.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Architecture](#2-architecture)
3. [Repository Directory Map](#3-repository-directory-map)
4. [Important Files to Read First](#4-important-files-to-read-first)
5. [Data Sources and Data Catalogue](#5-data-sources-and-data-catalogue)
6. [Database Guide](#6-database-guide)
7. [API Reference](#7-api-reference)
8. [Installation and Running Locally (Windows PowerShell)](#8-installation-and-running-locally-windows-powershell)
9. [Testing and Validation](#9-testing-and-validation)
10. [Scientific Limitations and Safety](#10-scientific-limitations-and-safety)
11. [AI Assistant / Claude Developer Handover](#11-ai-assistant--claude-developer-handover)
12. [Current Project Status](#12-current-project-status)

---

## 1. Project Overview

- **Purpose:** Unified exploration of Indian river water-level and discharge observations, multi-year gridded rainfall, basin-level hydrological context, live modelled weather forecasts, and experimental rainfall-runoff scenario analysis.
- **Geographic Focus:** India-wide (21 basins with verified monitoring stations: 20 CWC/State Partner basins plus 1 additional Karnataka basin covered by KWD; 25 CWC basin polygons total), with **Karnataka** as an initial deep-dive focus (36 Karnataka Water Department discharge stations plus 23 CWC/State Partner stations).
- **Tech Stack:**
  - **Backend:** Python, FastAPI `0.162.0`, Uvicorn `0.54.0`, SQLite, Pandas `3.1.0`, NumPy `2.5.4`, SciPy `1.18.1`, Shapely `2.2.0`, Pydantic `2.14.2`, HTTPX `0.28.1`
  - **Frontend:** React `19.3.1`, TypeScript `~5.9.3`, Vite `8.3.5`, CesiumJS `1.147.0` (`vite-plugin-cesium`), Recharts `3.10.1`, Framer Motion `14.9.1`, Lucide React `1.68.0`

### Implemented vs. Experimental vs. Future

| Category | Capabilities |
| --- | --- |
| **Implemented** | Multi-agency station catalogue (556 unique stations: 351 CWC + 169 State Partner + 36 KWD), historical observation browsing with date filters and pagination, latest valid observation & freshness calculation, 3D CesiumJS globe with glowing markers (`BillboardCollection`, render-on-demand), lazy basin boundary polygons & rainfall grid overlays, multi-year IMD `0.25°` rainfall (2019–2025, default 2024), Basin Intelligence overviews (25 basins), KWD conflict & plausibility screening, live Open-Meteo 7-day weather forecast, Research Preview UI. |
| **Experimental** | Hybrid observed/estimated time-series view (`GET /api/experimental/hybrid/series`), short-term continuity projections (`1h`, `6h`, `24h`), deterministic rainfall-runoff basin scenario simulator (`POST /api/experimental/scenarios/simulate`), Pachegaon (Godavari) persistence baseline & 2024 nearest-grid rainfall alignment, Phase 4C synthetic 48-hour rainfall benchmark profiles. |
| **Gated / Future** | Operational flood warnings (`GET /api/predictions/` returns **HTTP 503**), datum/rating-curve verification, catchment-calibrated rainfall-runoff models, authoritative flood-threshold warning alerts, live agency telemetry ingestion. |

### End-to-End Application Workflow

```text
Official Raw Archives (CSVs, NetCDFs, GeoJSON)
    │  (offline reproducible scripts in scripts/ & backend/scripts/)
    ▼
Local Processed Store (data/processed/india/*.sqlite3 + basin_boundaries_wgs84.geojson
                       data/raw/india/imd_rainfall/ind{2019..2025}_rfp25.nc)
    │  (read-only access + lazy per-year NetCDF caching)
    ▼
FastAPI Backend Services (backend/app/services/)
    ├── Provenance, quality flags, plausibility screening, freshness checks
    ├── Live Open-Meteo API proxy (provider-modelled weather estimates)
    └── Safety-gated prediction status (/api/predictions/ → HTTP 503)
    │  (JSON over HTTP, CORS for localhost:5173 / 127.0.0.1:5173)
    ▼
React + Vite Frontend (frontend/src/services/indiaHydrologyApi.ts)
    ├── /dashboard   → 3D Cesium globe, KPIs, WeatherPanel, DischargePanel, FloodRiskPanel, SystemHealthPanel
    ├── /monitoring  → Station explorer (search/state/basin/source/measurement), profile, history & hybrid chart
    └── /prediction  → Short-term projections, scenario simulator, benchmark profiles, Pachegaon baseline
```

---

## 2. Architecture

```mermaid
flowchart TB
    subgraph Data["Local Data Store (gitignored, read-only at runtime)"]
        DB1["cwc_india.sqlite3<br/>(97 stations, 1,674,461 obs)"]
        DB2["cwc_expanded_india.sqlite3<br/>(129 stations, 223,719 obs)"]
        DB3["cwc_phase5b_india.sqlite3<br/>(294 stations, 1,443,316 obs)"]
        DB4["karnataka_discharge.sqlite3<br/>(36 stations, 799,194 canonical obs)"]
        NC["IMD 0.25° NetCDF<br/>ind2019–ind2025_rfp25.nc"]
        GEO["basin_boundaries_wgs84.geojson<br/>(25 CWC basin polygons)"]
        SYN["data/synthetic/<br/>Phase 4C benchmark CSVs"]
    end

    EXT["Open-Meteo API<br/>(api.open-meteo.com)"]

    subgraph Backend["FastAPI Backend (backend/app/)"]
        MAIN["main.py<br/>CORS + 10 routers"]
        R_HYD["india_hydrology.py<br/>/api/india/*"]
        R_KWD["karnataka_discharge.py<br/>/api/india/discharge/*"]
        R_BAS["basins.py<br/>/api/india/basins"]
        R_WTH["india_weather.py<br/>/api/india/weather"]
        R_EXP["exploration.py<br/>/api/experimental/* & /basins/*/overview"]
        R_PAC["pachegaon_experimental.py<br/>pachegaon_rainfall.py"]
        R_GATE["predictions.py<br/>GET /api/predictions/ → HTTP 503"]

        S_HYD["india_hydrology_service.py"]
        S_MON["india_monitoring_service.py"]
        S_KWD["karnataka_discharge_service.py"]
        S_WTH["india_weather_service.py"]
        S_IMD["imd_real_rainfall_service.py<br/>india_rainfall_grid_service.py"]
        S_PAC["pachegaon_experimental_service.py<br/>pachegaon_rainfall_service.py"]
        S_BAS["basin_intelligence_service.py"]
        S_HYB["hybrid_station_service.py<br/>hybrid_data_provenance.py"]
        S_SIM["scenario_simulator_service.py<br/>synthetic_rainfall_*.py"]
    end

    subgraph Frontend["React + TypeScript + Vite Frontend (frontend/src/)"]
        API["services/indiaHydrologyApi.ts<br/>(TTL cache + inflight dedup + formatters)"]
        APP["App.tsx<br/>(/dashboard, client routing, persisted state)"]
        GLOBE["components/Globe/EarthGlobe.tsx<br/>(CesiumJS BillboardCollection)"]
        PANELS["WeatherPanel · DischargePanel<br/>FloodRiskPanel · SystemHealthPanel"]
        MON["Pages/Prediction.tsx<br/>(/monitoring — Station Explorer)"]
        SIM["Pages/FloodPrediction.tsx<br/>(/prediction — Scenario Simulator)"]
    end

    DB1 & DB2 & DB3 --> S_HYD
    DB4 --> S_KWD
    NC --> S_IMD
    GEO --> R_BAS & S_BAS
    SYN --> S_SIM
    EXT --> S_WTH

    S_HYD --> R_HYD & S_MON & S_BAS & S_HYB
    S_KWD --> R_KWD & S_BAS & S_HYB
    S_WTH --> R_WTH & S_MON & R_KWD
    S_IMD --> R_EXP & S_BAS & S_PAC
    S_PAC --> R_PAC
    S_BAS --> R_EXP & S_SIM
    S_HYB & S_SIM --> R_EXP

    MAIN --> R_HYD & R_KWD & R_BAS & R_WTH & R_EXP & R_PAC & R_GATE
    R_HYD & R_KWD & R_BAS & R_WTH & R_EXP & R_PAC & R_GATE --> API
    API --> APP & GLOBE & PANELS & MON & SIM
```

### Backend Layer Responsibilities

- **Entry point:** [backend/app/main.py](backend/app/main.py) creates the FastAPI app, enables CORS for `http://localhost:5173` and `http://127.0.0.1:5173`, registers all 10 routers (8 active India/experimental/gate routers shown in the diagram above plus 2 legacy sample CSV routers), and exposes `/` and `/health`.
- **Hydrological monitoring:** [india_hydrology_service.py](backend/app/services/india_hydrology_service.py) unifies the three CWC/State SQLite databases (520 unique stations), validates reading quality flags, computes latest valid observations and freshness, and handles `latest_first` vs. chronological retrieval. [india_monitoring_service.py](backend/app/services/india_monitoring_service.py) merges a station's latest historical reading with live Open-Meteo weather.
- **Karnataka discharge:** [karnataka_discharge_service.py](backend/app/services/karnataka_discharge_service.py) serves the 36 KWD stations, canonical observations, timestamp conflicts (`conflicts` table), station-category classification (`canal`, `regulator`, `natural_river_gauge`, `unverified_water_station`), and non-destructive plausibility screening (`DEFAULT_MAX_PLAUSIBLE_DISCHARGE_M3S = 50000.0`).
- **IMD rainfall processing:** [imd_real_rainfall_service.py](backend/app/services/imd_real_rainfall_service.py) defines IMD metadata, citations, path discovery (`list_available_imd_years()`), and validation. [india_rainfall_grid_service.py](backend/app/services/india_rainfall_grid_service.py) lazily loads and caches one NetCDF year cube at a time (`@lru_cache(maxsize=8)`), defaulting summaries to `2024` for backward compatibility while supporting `2019–2025`.
- **Basin intelligence:** [basin_intelligence_service.py](backend/app/services/basin_intelligence_service.py) computes point-in-polygon station membership against the 25 CWC GeoJSON basin polygons and aggregates year-specific IMD rainfall summaries without summing across multiple years.
- **Hybrid series & projections:** [hybrid_station_service.py](backend/app/services/hybrid_station_service.py) separates valid observed records from missing/flagged rows and regional-donor estimates, enforces `natural_river_eligible=True` for KWD donors, anchors short-term projections (`1h`, `6h`, `24h`) to the newest valid reading (chronologically ordered), and emits `anchor_age_days` and `stale_baseline_warning`.
- **Scenario simulation:** [scenario_simulator_service.py](backend/app/services/scenario_simulator_service.py) runs deterministic rainfall-runoff sensitivity scenarios using reproducible random seeds and loads Phase 4C synthetic 48-hour benchmark profiles.
- **Weather integration:** [india_weather_service.py](backend/app/services/india_weather_service.py) proxies `https://api.open-meteo.com/v1/forecast` (`past_days=2`, `forecast_days=7`, `timezone=Asia/Kolkata`) and computes 6h/24h accumulations while preserving `None` for missing values and `0.0` for valid dry periods.
- **Legacy / sample routes:** [stations.py](backend/app/routers/stations.py) and [coverage.py](backend/app/routers/coverage.py) read CSVs from `data/sample/` via [station_service.py](backend/app/services/station_service.py), [observation_service.py](backend/app/services/observation_service.py), and [coverage_service.py](backend/app/services/coverage_service.py). These are **not** used by the India dashboard UI.
- **Operational safety gate:** [predictions.py](backend/app/routers/predictions.py) returns machine-readable status on `GET /api/predictions/status` (`http_gate_status: 503`, `status: "gated_unvalidated"`) and always raises **HTTP 503** on `GET /api/predictions/`.

### Frontend Layer Responsibilities

- **Entry point & routing:** [frontend/src/main.tsx](frontend/src/main.tsx) mounts [frontend/src/App.tsx](frontend/src/App.tsx). Routing is lightweight client-side pathname routing (`history.pushState` / `popstate`) without React Router:
  - `/` or `/login` → [Login.tsx](frontend/src/Pages/Login.tsx)
  - `/register` → [Register.tsx](frontend/src/Pages/Register.tsx)
  - `/dashboard` → `Dashboard` inside [App.tsx](frontend/src/App.tsx)
  - `/monitoring` (alias `/hydrology`) → lazy-loaded [Prediction.tsx](frontend/src/Pages/Prediction.tsx) (Monitoring Overview & Station Explorer)
  - `/prediction` → lazy-loaded [FloodPrediction.tsx](frontend/src/Pages/FloodPrediction.tsx) (Experimental Scenario Simulator & Short-Term Projections)
- **Shared API layer:** [frontend/src/services/indiaHydrologyApi.ts](frontend/src/services/indiaHydrologyApi.ts) centralizes all backend HTTP calls using `VITE_API_BASE_URL` (default `http://localhost:8000`), in-memory TTL caching (max 120 entries, 5-min TTL for weather), inflight request deduplication, UTC-deterministic timestamp parsing (`parseObservationTimestamp`), and UI label formatters (`formatFreshnessLabel`, `formatQualityLabel`). [healthApi.ts](frontend/src/services/healthApi.ts) handles `/health` polling.
- **3D Globe:** [EarthGlobe.tsx](frontend/src/components/Globe/EarthGlobe.tsx) renders the India satellite view via CesiumJS with GPU-efficient `BillboardCollection` glowing markers (yellow CWC, State Partner, green KWD, selected blue/cyan marker), render-on-demand (`requestRenderMode`), lazy basin GeoJSON loading (loaded only when needed, not at initial startup), and IMD rainfall grid overlay layers.
- **Dashboard Panels:**
  - [WeatherPanel.tsx](frontend/src/components/WeatherPanel.tsx): Open-Meteo 7-day forecast (IST-anchored daily buckets, dynamic Y-axis scaling, strict `null` vs `0.0` distinction), displayed separately from the historical IMD summary strip.
  - [DischargePanel.tsx](frontend/src/components/DischargePanel.tsx): Station-matched hybrid series summary/sparkline (or KWD network summary when no station is selected), guarded by `station_id`.
  - [FloodRiskPanel.tsx](frontend/src/components/FloodRiskPanel.tsx): Clean **Research Preview** status card and active hydrological indicator rows.
  - [SystemHealthPanel.tsx](frontend/src/components/SystemHealthPanel.tsx): Backend connectivity, dataset load status, scenario analysis availability, and Research Preview status.
  - [TopNavHeader.tsx](frontend/src/components/TopNavHeader.tsx): Shared top navigation bar across `/dashboard`, `/monitoring`, and `/prediction`.

---

## 3. Repository Directory Map

> Large local datasets, SQLite databases, virtual environments, `node_modules`, and `team_drop/` are excluded from Git via [.gitignore](.gitignore).

```text
FLOODCAST/
├── README.md                                 # Primary documentation & AI/developer handover (this file)
├── .gitignore                                # Excludes data/, team_drop/, *.sqlite3, .venv/, node_modules/, dist/
├── backend/
│   ├── app/
│   │   ├── main.py                           # FastAPI app entry point, CORS, router registration, /health
│   │   ├── routers/
│   │   │   ├── india_hydrology.py            # /api/india/* (CWC & State Partner stations, obs, latest, monitoring)
│   │   │   ├── karnataka_discharge.py        # /api/india/discharge/* (KWD stations, obs, weather, conflicts)
│   │   │   ├── basins.py                     # /api/india/basins (full WGS84 GeoJSON polygons)
│   │   │   ├── india_weather.py              # /api/india/weather (Open-Meteo proxy)
│   │   │   ├── exploration.py                # /api/experimental/*, /api/india/basins/summaries & /{name}/overview
│   │   │   ├── pachegaon_experimental.py     # /api/experimental/pachegaon/forecast
│   │   │   ├── pachegaon_rainfall.py         # /api/experimental/pachegaon/rainfall
│   │   │   ├── predictions.py                # /api/predictions/status & gated HTTP 503 /api/predictions/
│   │   │   ├── stations.py                   # Legacy sample CSV router (/api/stations/*)
│   │   │   └── coverage.py                   # Legacy sample CSV router (/api/coverage/)
│   │   ├── services/
│   │   │   ├── india_hydrology_service.py    # Unified reader for 3 CWC/State SQLite DBs, freshness & quality flags
│   │   │   ├── india_monitoring_service.py   # Combines latest station observation + Open-Meteo weather
│   │   │   ├── karnataka_discharge_service.py# KWD reader, station category & plausibility screening (>50k m³/s)
│   │   │   ├── india_weather_service.py      # Open-Meteo HTTP client & 6h/24h precipitation aggregation
│   │   │   ├── imd_real_rainfall_service.py  # IMD metadata, citations, NetCDF year discovery & validation
│   │   │   ├── india_rainfall_grid_service.py# Lazy per-year NetCDF cube loader & grid summary endpoints
│   │   │   ├── basin_intelligence_service.py # GeoJSON point-in-polygon mapping & year-specific basin summaries
│   │   │   ├── hybrid_station_service.py     # Observed/estimated separation, donor alignment, 1h/6h/24h projections
│   │   │   ├── hybrid_data_provenance.py     # Provenance schema validation helpers
│   │   │   ├── scenario_simulator_service.py # Deterministic rainfall-runoff simulator & Phase 4C loader
│   │   │   ├── pachegaon_experimental_service.py # Pachegaon persistence baseline status
│   │   │   ├── pachegaon_rainfall_service.py # Pachegaon 2024 nearest-grid IMD alignment
│   │   │   ├── synthetic_rainfall_scenarios.py   # Synthetic storm generators (offline)
│   │   │   ├── synthetic_rainfall_analysis.py    # Synthetic scenario metric computations
│   │   │   └── station_service.py / observation_service.py / coverage_service.py  # Legacy sample CSV services
│   │   └── experiments/
│   │       ├── pachegaon_forecast.py         # Pachegaon data loader & eligibility rules
│   │       └── pachegaon_phase2h.py          # Phase 2H experiment module
│   ├── scripts/                              # Reproducible Phase 5B/7A ingestion & download scripts
│   │   ├── backup_phase5b_dbs.py             # Pre-Phase-5B SQLite backup + manifest utility
│   │   ├── download_phase5b_nwdp_data.py     # NWDP official CSV downloader
│   │   ├── ingest_phase5b_india_stations.py  # Idempotent Phase 5B SQLite ingestion + quarantine logic
│   │   ├── index_expanded_cwc_csvs.py        # Builds cwc_expanded_india.sqlite3
│   │   ├── download_imd_multiyear_rainfall.py# Resumable IMD 2019–2025 NetCDF downloader & validator
│   │   ├── ingest_imd_pachegaon_rainfall.py  # Extracts Pachegaon 2024 nearest-grid CSV
│   │   ├── generate_synthetic_rainfall_scenarios.py / run_synthetic_rainfall_analysis.py
│   │   └── run_pachegaon_experiment.py / run_pachegaon_phase2h.py
│   ├── tests/                                # 16 unittest modules (131 tests)
│   └── models/                               # Local legacy model artifacts (untracked binaries)
├── frontend/
│   ├── package.json                          # React 19, Vite 8, CesiumJS, Recharts, TypeScript, ESLint
│   ├── vite.config.ts                        # Vite + vite-plugin-cesium + manual vendor chunking
│   └── src/
│       ├── main.tsx                          # React root + global CSS + Cesium widget CSS
│       ├── App.tsx                           # Client router + Dashboard view + persisted state
│       ├── services/
│       │   ├── indiaHydrologyApi.ts          # Central API client, caching, dedup, timestamp & label helpers
│       │   └── healthApi.ts                  # /health check helper
│       ├── Pages/
│       │   ├── Prediction.tsx                # /monitoring — Station Explorer, profile, history & hybrid chart
│       │   ├── FloodPrediction.tsx           # /prediction — Projections, Scenario Simulator, benchmark profiles
│       │   ├── Login.tsx / Register.tsx      # Authentication UI views
│       └── components/
│           ├── Globe/EarthGlobe.tsx          # 3D CesiumJS map (BillboardCollection, lazy basins & rainfall grid)
│           ├── TopNavHeader.tsx              # Shared navigation header
│           ├── WeatherPanel.tsx              # 7-day Open-Meteo forecast + historical IMD strip
│           ├── DischargePanel.tsx            # Selected station hybrid trend or KWD network summary
│           ├── FloodRiskPanel.tsx            # Research Preview status & hydrological indicators
│           └── SystemHealthPanel.tsx         # Backend & dataset status panel
├── scripts/                                  # Earlier data-building, inspection & legacy ML scripts
├── experiments/pachegaon_godavari/           # Saved Pachegaon experimental reports & metrics
├── docs/                                     # Historical data/model audit docs (dataset_handoff_report.txt, etc.)
└── data/                                     # Gitignored local raw, processed, synthetic & sample datasets
```

---

## 4. Important Files to Read First

For a developer or AI assistant onboarding without the full dataset ZIP, read in this order:

1. [backend/app/main.py](backend/app/main.py) — Registered routers, CORS, health endpoint.
2. [backend/app/routers/predictions.py](backend/app/routers/predictions.py) — Why operational predictions stay gated at HTTP 503.
3. [backend/app/services/india_hydrology_service.py](backend/app/services/india_hydrology_service.py) — Multi-DB CWC/State Partner reader, quality flags, freshness, timezone assumptions.
4. [backend/app/services/karnataka_discharge_service.py](backend/app/services/karnataka_discharge_service.py) — KWD schema access, station categories, plausibility screening (`50,000 m³/s`).
5. [backend/app/services/hybrid_station_service.py](backend/app/services/hybrid_station_service.py) — Observed vs. donor-estimated separation and short-term projection anchoring.
6. [backend/app/services/imd_real_rainfall_service.py](backend/app/services/imd_real_rainfall_service.py) & [backend/app/services/india_rainfall_grid_service.py](backend/app/services/india_rainfall_grid_service.py) — Multi-year IMD NetCDF loading (2019–2025) and 2024 default compatibility.
7. [backend/app/services/basin_intelligence_service.py](backend/app/services/basin_intelligence_service.py) — GeoJSON basin containment & year-specific rainfall aggregation.
8. [backend/app/services/india_weather_service.py](backend/app/services/india_weather_service.py) — Live Open-Meteo integration.
9. [frontend/src/services/indiaHydrologyApi.ts](frontend/src/services/indiaHydrologyApi.ts) — Complete frontend-to-backend contract, caching, timestamp parsing, and display label helpers.
10. [frontend/src/App.tsx](frontend/src/App.tsx), [frontend/src/Pages/Prediction.tsx](frontend/src/Pages/Prediction.tsx), [frontend/src/Pages/FloodPrediction.tsx](frontend/src/Pages/FloodPrediction.tsx), and [frontend/src/components/Globe/EarthGlobe.tsx](frontend/src/components/Globe/EarthGlobe.tsx).

---

## 5. Data Sources and Data Catalogue

### Current Verified Inventory

| Metric | Verified Value | Source / Endpoint |
| --- | ---: | --- |
| **Total unique monitoring stations** | **556** | `520` India + `36` KWD (`0` duplicates) |
| **By source type** | `351` CWC · `169` State Partner · `36` KWD | `/api/india/stations` & `/api/india/discharge/stations` |
| **By measurement type** | `332` Water Level (`m`) · `224` Discharge (`m³/s` / `m3/sec`) | `188` CWC/State discharge + `36` KWD discharge |
| **CWC & State Partner observations** | **3,341,496** rows | `2000-01-10T10:48:00` → `2026-12-13T23:00:00` (20 basins, 27 states/UTs) |
| **KWD canonical discharge observations** | **799,194** rows (`799,877` raw; `143` conflicting timestamps) | `2006-09-15 00:00:00` → `2025-12-31 10:55:00` (36 Karnataka stations, 5 basins) |
| **Unique basins with stations (combined)** | **21** basins | 20 CWC/State Partner basins + `West flowing rivers from Tadri to Kanyakumari` (KWD) |
| **CWC basin polygons** | **25** basins (WGS84 / `EPSG:4326`) | `basin_boundaries_wgs84.geojson` |
| **IMD `0.25°` daily gridded rainfall** | **7 years (`2019–2025`)**, 129 × 135 grid | `data/raw/india/imd_rainfall/manifest.json` |

### Data Provenance Table

| Data Category | Source & Agency | Classification | Spatial / Temporal Coverage | Units | Notes / Limitations |
| --- | --- | --- | --- | --- | --- |
| **River water level & discharge** | Central Water Commission (CWC) | Historical archived observation | 351 stations across India (`2000–2026`) | `m` (WL) / `m3/sec` (Q) | Not live telemetry. Measurement datum/convention unverified (`measurement_convention_status: "unverified"`). |
| **River water level & discharge** | Official State Water Resources Partners (`Andhra Pradesh SW`: 20, `Assam`: 3, `Bihar`: 15, `Bihar SW`: 89, `Himachal Pradesh`: 28, `Manipur`: 11, `Punjab SW`: 1, `West Bengal-Surface Water (Bengal-SW)`: 2) | Historical archived observation | 169 stations (`cwc_phase5b_india.sqlite3`) | `m` / `m3/sec` | Not live telemetry. Some stations (e.g., Bihar SW `Azamnagar`) have `0` valid numeric readings and report `unavailable`. |
| **River discharge** | Karnataka Water Department (KWD) | Historical archived observation | 36 Karnataka stations (`2006–2025`) | `m3/sec` | 5 classified `CANAL_OR_REGULATOR`, 31 `UNVERIFIED_WATER_STATION`. Extreme readings (`> 50,000 m³/s`) flagged non-destructively and excluded from calculations. |
| **Daily gridded rainfall** | India Meteorological Department (IMD), Pune | Official observed (gauge-derived gridded) | `6.5–38.5°N, 66.5–100.0°E`, `0.25°` (`129 × 135`), **2019–2025** | `mm` | Missing marker `-999.0`. Daily 24h accumulation ends `08:30 IST (03:00 UTC)`. NetCDF dates preserved verbatim. Citation: Pai et al. (2014), *MAUSAM* 65(1), 1–18. |
| **Weather forecast (7-day)** | Open-Meteo (`api.open-meteo.com/v1/forecast`) | Provider-modelled forecast | Requested Indian coordinate (`6–38°N, 67–99°E`), `past_days=2`, `forecast_days=7` | `mm`, `°C`, `%`, `km/h` | Model estimates, **not** IMD observed rainfall or local rain-gauge telemetry. Timezone requested: `Asia/Kolkata`. |
| **Regional donor estimates** | Derived internally (`hybrid_station_service.py`) | Derived / estimated | Up to 3 nearest same-agency stations (`<= 250 km`) | Matches target | Strictly separated from observed readings (`modelled_estimates`). KWD requires `natural_river_eligible=True`. |
| **Phase 4C benchmark rainfall** | `data/synthetic/*.csv` | Synthetic scenario input | 48-hour profiles (`normal_monsoon`, `heavy_rainfall`, `extreme_rainfall`) | `mm/hr` | Reproducible synthetic inputs for scenario testing only. |
| **Short-term & scenario outputs** | `hybrid_station_service.py`, `scenario_simulator_service.py` | Experimental projection | `1h`, `6h`, `24h` continuity; `6–168h` scenario simulations | `m` or `m³/s` | Always labeled `validated_for_flood_decisions: False`. |

### Multi-Year IMD Rainfall Archive (`data/raw/india/imd_rainfall/`)

Verified via `manifest.json` (`validation_status: "valid"` for all 7 years, `missing_value: -999.0`, `units: mm`, `CF-1.0`, `days since 1900-12-31 00:00:00`):

| Year | Filename | Days (Leap) | Size (bytes) | Valid Cells | Max Daily (mm) | SHA-256 (prefix) |
| --- | --- | :---: | ---: | ---: | ---: | --- |
| 2019 | `ind2019_rfp25.nc` | 365 | 25,431,832 | 1,811,860 | 487.105 | `C551C563B351...` |
| 2020 | `ind2020_rfp25.nc` | 366 (leap) | 25,501,500 | 1,816,824 | 539.9128 | `2E567F0F71F3...` |
| 2021 | `ind2021_rfp25.nc` | 365 | 25,431,832 | 1,811,860 | 526.7106 | `FB0F291FA7E2...` |
| 2022 | `ind2022_rfp25.nc` | 365 | 25,431,832 | 1,811,860 | 979.1448 | `83AE0D4E48F3...` |
| 2023 | `ind2023_rfp25.nc` | 365 | 25,431,832 | 1,811,781 | 689.0372 | `1FA0CBCB5676...` |
| 2024 | `ind2024_rfp25.nc` | 366 (leap) | 25,501,532 | 1,816,824 | 660.5492 | `1EF02AEBA569...` |
| 2025 | `ind2025_rfp25.nc` | 365 | 25,431,832 | 1,811,860 | 469.2101 | `7D03CD397EBB...` |

> **Note:** The dedicated Pachegaon nearest-grid CSV (`pachegaon_nearest_grid_imd_2024_daily.csv`) used by `/api/experimental/pachegaon/rainfall` covers **2024-01-01 through 2024-12-31 only**. The Dashboard IMD Grid and Basin Intelligence endpoints support all **2019–2025** years (defaulting to `2024`).

### Station IDs, Freshness, Timezone & Quality Flags

- **Station ID conventions:**
  - Backend native IDs are unprefixed (e.g., `MUTHANKERA`, `Kuganoli`, `STATE5B_WL_PENNAR_CHENNARAJASWAMY_GUDI_ANDHRA_PRADESH_ANANTAPUR`).
  - Frontend unified catalogue prefixes IDs with `CWC:` (covers both CWC and State Partners) or `KWD:`. Routers strip `CWC:`/`KWD:` prefixes before querying SQLite.
  - `/api/experimental/hybrid/series` and `/api/experimental/projections/station` require explicit `source=CWC|KWD` and return prefixed `station_id` (`CWC:...` / `KWD:...`).
- **Timestamp convention:** `timestamp_timezone_status = "assumed_utc_source_naive"`. Source observation timestamps omit timezone offsets; stored strings are preserved verbatim and parsed deterministically as UTC (`parseObservationTimestamp()` in the frontend).
- **Freshness rule:** Computed from the station's **latest valid observation** (independent of requested date filters): `fresh` (`<= 30` days), `stale` (`> 30` days), `future_timestamp` (ahead of current UTC), or `unavailable` (`0` valid readings).
- **Backend quality flags (preserved raw):**
  - CWC/State (`3,341,496` rows): `FINITE_UNVERIFIED` (`3,236,579`), `NEGATIVE_REVIEW` (`51,418`), `MISSING_NONFINITE` (`40,377`), `EXTREME_NEGATIVE_REVIEW` (`13,122`).
  - KWD raw (`799,877` rows): `POSITIVE_UNVERIFIED` (`617,399`), `ZERO_REVIEW` (`180,784`), `NEGATIVE_REVIEW` (`1,683`), `MISSING_NONFINITE` (`11`).
  - Invalid flags (`MISSING_NONFINITE`, `NEGATIVE_REVIEW`, `EXTREME_NEGATIVE_REVIEW`, `NON_NUMERIC_REVIEW`) and KWD values `> 50,000 m³/s` are excluded from numerical aggregations/projections while remaining preserved for audit.
- **UI display labels:** To keep the presentation clean without misrepresenting provenance, `formatFreshnessLabel()` and `formatQualityLabel()` map raw codes in main views (`FINITE_UNVERIFIED` → `Historical observation`, `STALE` → `Historical data`, `UNAVAILABLE` → `Data unavailable`, `POSITIVE_UNVERIFIED` / `NEGATIVE_REVIEW` → `Quality review`). Raw codes stay available inside backend JSON and collapsible **Technical details** sections.

---

## 6. Database Guide

All active SQLite databases live under `data/processed/india/` (resolved dynamically relative to `PROJECT_ROOT = Path(__file__).resolve().parents[3]` — no hardcoded machine paths).

| Database File | Size (bytes) | Read By | Type | Tables & Row Counts |
| --- | ---: | --- | --- | --- |
| `cwc_india.sqlite3` | `303,460,352` | `india_hydrology_service.py` | Historical | `stations` (`97`), `observations` (`1,674,461`) |
| `cwc_expanded_india.sqlite3` | `42,536,960` | `india_hydrology_service.py` | Historical | `stations` (`129`), `observations` (`223,719`) |
| `cwc_phase5b_india.sqlite3` | `532,889,600` | `india_hydrology_service.py` | Historical | `stations` (`294`), `observations` (`1,443,316`), `ingestion_audit` (`58`), `quarantined_records` (`335`) |
| `karnataka_discharge.sqlite3` | `222,646,272` | `karnataka_discharge_service.py` | Historical | `stations` (`36`), `observations` (`799,194` canonical), `raw_observations` (`799,877`), `conflicts` (`143`), `quality_summary` (`4`), `metadata` (`13`) |
| `cwc_cauvery.sqlite3` | `88,920,064` | Retained legacy subset | Historical | `stations` (`31`), `observations` (`618,724`) — not queried directly by active India service |

**Key schema columns:**
- `cwc_india` / `cwc_expanded_india` `observations`: `source_row, station_id, timestamp, raw_reading, numeric_reading, quality_flag`
- `cwc_phase5b_india` `observations`: adds `unit, measurement_type, source_dataset, observation_frequency`
- `cwc_phase5b_india` `stations`: includes `agency, source_type, measurement_type, unit, station_category, basin, csv_basin, basin_assignment_method, measurement_convention_status, quality_flag, quality_notes, source_url, source_dataset`
- `karnataka_discharge` `observations`: `id, station_id, timestamp, discharge, source_count, quality_flag`

**Missing-file handling:** Services check `.exists()` and return `None` / empty lists (or `HTTP 503` for `basins.py` GeoJSON and `unavailable` for missing NetCDF files) rather than crashing startup.

---

## 7. API Reference

All routes registered in [backend/app/main.py](backend/app/main.py):

### Health

| Method | Path | Purpose | Status |
| --- | --- | --- | --- |
| `GET` | `/` | Basic welcome / running status | Operational |
| `GET` | `/health` | Health check (`status`, `application`, `version`) | Operational |

### India Station Catalogue & Observations (`india_hydrology.py`)

| Method | Path | Query Params | Purpose | Status |
| --- | --- | --- | --- | --- |
| `GET` | `/api/india/summary` | — | Network totals, source/measurement breakdown, state coverage, quality counts | Historical |
| `GET` | `/api/india/stations` | `state`, `river`, `basin`, `source_type`, `measurement_type` | List 520 CWC & State Partner stations | Historical |
| `GET` | `/api/india/stations/{station_id}` | — | Single station metadata (`CWC:` prefix accepted) | Historical |
| `GET` | `/api/india/stations/{station_id}/observations` | `start_date`, `end_date`, `limit` (`1–5000`, def `500`), `offset` | Paginated chronological observations + `station_actual_period` & freshness | Historical |
| `GET` | `/api/india/stations/{station_id}/latest` | — | Latest valid observation + freshness + timezone metadata | Historical |
| `GET` | `/api/india/stations/{station_id}/monitoring` | — | Latest observation combined with Open-Meteo weather | Historical + Modelled |

### Karnataka Discharge (`karnataka_discharge.py`)

| Method | Path | Query Params | Purpose | Status |
| --- | --- | --- | --- | --- |
| `GET` | `/api/india/discharge/summary` | — | KWD totals (`36` stations, `799,194` canonical obs, `143` conflicts) | Historical |
| `GET` | `/api/india/discharge/stations` | `state`, `station_type` | List KWD stations (`KWD:` prefix stripped on detail routes) | Historical |
| `GET` | `/api/india/discharge/stations/{station_id}` | — | Station metadata + latest valid discharge & availability status | Historical |
| `GET` | `/api/india/discharge/stations/{station_id}/observations` | `start_date`, `end_date`, `limit` (`1–5000`), `offset` | Paginated canonical observations with plausibility flags | Historical |
| `GET` | `/api/india/discharge/stations/{station_id}/weather` | — | Open-Meteo weather at station coordinates | Modelled |
| `GET` | `/api/india/discharge/conflicts` | `station_id`, `limit` (`1–1000`), `offset` | Conflicting source timestamps (`143` total) | Historical |

### Basins & Weather (`basins.py`, `india_weather.py`, `exploration.py`)

| Method | Path | Query Params | Purpose | Status |
| --- | --- | --- | --- | --- |
| `GET` | `/api/india/basins` | — | Full WGS84 GeoJSON polygons for 25 CWC basins (`12,691,322` bytes / ~12.1 MiB; loaded lazily) | Historical |
| `GET` | `/api/india/basins/summaries` | — | Lightweight list of 25 basins with centroid, bounds, and area | Historical |
| `GET` | `/api/india/basins/{basin_name}/overview` | `period` (`daily`\|`monsoon_jjas`\|`annual`), `observation_date`, `year` (`1901–2100`, def `2024`) | Basin station counts + year-specific IMD rainfall summary | Historical |
| `GET` | `/api/india/weather` | `latitude` (`6–38`, req), `longitude` (`67–99`, req) | Open-Meteo current + hourly (`past_days=2`, `forecast_days=7`, `Asia/Kolkata`) | Modelled |

### Experimental Rainfall, Hybrid Series & Scenarios (`exploration.py`, `pachegaon_*.py`)

| Method | Path | Query / Body Params | Purpose | Status |
| --- | --- | --- | --- | --- |
| `GET` | `/api/experimental/rainfall/grid` | `observation_date`, `period` (`daily`\|`monthly`\|`monsoon_jjas`\|`annual`), `month` (`1–12`), `step` (`1–4`), `include_estimated`, `include_scenario_overlay`, `year` (def `2024`) | Multi-year (`2019–2025`) IMD `0.25°` rainfall grid; returns HTTP `400` for year outside `1901–2100` | Historical + Est./Overlay |
| `GET` | `/api/experimental/hybrid/series` | `source` (`CWC`\|`KWD`, req), `station_id` (req), `start_date`, `end_date`, `limit` (`1–500`), `include_modelled` | Separate `real_observations` and `modelled_estimates` | Experimental |
| `GET` | `/api/experimental/projections/station` | `source` (`CWC`\|`KWD`, req), `station_id` (req) | `1h`/`6h`/`24h` continuity projection with `anchor_age_days` & `stale_baseline_warning` | Experimental |
| `GET` | `/api/experimental/scenarios/phase4c` | — | Phase 4C 48-hour synthetic rainfall benchmark profiles | Experimental |
| `POST` | `/api/experimental/scenarios/simulate` | JSON (`ScenarioSimulationRequest`) | Deterministic basin rainfall-runoff sensitivity simulation (`validated_for_flood_decisions: false`) | Experimental |
| `GET` | `/api/experimental/pachegaon/forecast` | — | Pachegaon persistence baseline status | Experimental |
| `GET` | `/api/experimental/pachegaon/rainfall` | `observation_timestamp` (ISO datetime) | Pachegaon 2024 nearest-grid IMD daily alignment | Historical |

### Operational Prediction Safety Gate (`predictions.py`)

| Method | Path | Response | Status |
| --- | --- | --- | --- |
| `GET` | `/api/predictions/status` | `HTTP 200` (`http_gate_status: 503`, `operational_warnings_available: false`, `status: "gated_unvalidated"`) | Gate status |
| `GET` | `/api/predictions/` | **Always `HTTP 503`** (pending scientific validation; never bypass) | **Safely Gated** |

### Legacy Sample CSV Routes (`stations.py`, `coverage.py`)

`GET /api/stations/`, `GET /api/stations/nearby`, `GET /api/stations/search`, `GET /api/stations/{station_id}`, `GET /api/stations/{station_id}/observations`, `GET /api/coverage/` — read `data/sample/*.csv` only; unused by the active India dashboard.

### Example Requests

```powershell
# Multi-year IMD monsoon rainfall grid (2025)
Invoke-RestMethod "http://127.0.0.1:8000/api/experimental/rainfall/grid?period=monsoon_jjas&year=2025&step=4"

# Deterministic scenario simulation (experimental only)
$body = @{
  basin_name = "Godavari"
  rainfall_mm_per_hour = 15
  baseline_discharge_m3s = 180
  duration_hours = 48
  intensity_profile = "monsoon_peak"
  soil_saturation_factor = 0.55
  random_seed = 42001
} | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/experimental/scenarios/simulate" -ContentType "application/json" -Body $body
```

---

## 8. Installation and Running Locally (Windows PowerShell)

### Prerequisites

- **Python** 3.11+ (project `.venv` tested with Python `3.14.3`)
- **Node.js** 18+ and **npm**
- Local `data/` directory placed at the repository root (datasets/SQLite DBs are gitignored and not stored in GitHub)

### 1. Backend Setup

There is no root `requirements.txt` committed in the repository; install the backend runtime packages directly into a virtual environment:

```powershell
Set-Location D:\FLOODCAST\FLOODCAST\backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install fastapi uvicorn httpx pandas numpy scipy pydantic shapely
```

### 2. Frontend Setup

```powershell
Set-Location D:\FLOODCAST\FLOODCAST\frontend
npm install
```

### 3. Environment Configuration

- **Mandatory:** None. No API keys are required (`Open-Meteo` is unauthenticated; Cesium uses built-in/configured imagery without requiring paid keys in code).
- **Optional:** `VITE_API_BASE_URL` (frontend) — defaults to `http://localhost:8000` if unset. Only set this if running the backend on a different host/port.

### 4. Start Both Servers

**Terminal 1 — FastAPI Backend (port `8000`):**

```powershell
Set-Location D:\FLOODCAST\FLOODCAST\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Vite Frontend (port `5173`):**

```powershell
Set-Location D:\FLOODCAST\FLOODCAST\frontend
npm run dev
```

### Local URLs

- Frontend Sign In / Landing: `http://localhost:5173/`
- Dashboard (3D Globe): `http://localhost:5173/dashboard`
- Monitoring Overview: `http://localhost:5173/monitoring`
- Flood Prediction (Scenario Simulator): `http://localhost:5173/prediction`
- Backend Health Check: `http://127.0.0.1:8000/health`
- Interactive Swagger Docs: `http://127.0.0.1:8000/docs`

### Common Startup Issues

- **Port already in use / stale backend:** Ensure only **one** `uvicorn` process runs on port `8000` and only **one** `vite` process runs on port `5173`. If an older backend runs on port `8001` with `VITE_API_BASE_URL` pointing to it, newer query params (such as `year=2019–2025`) will be ignored.
- **CORS errors:** Always open the frontend via `http://localhost:5173` or `http://127.0.0.1:5173` (matches `allow_origins` in `backend/app/main.py`).
- **Missing local data:** Because `data/` is gitignored, SQLite station/observation endpoints require the processed databases in `data/processed/india/` and IMD NetCDFs in `data/raw/india/imd_rainfall/`.

---

## 9. Testing and Validation

### Backend Commands

```powershell
Set-Location D:\FLOODCAST\FLOODCAST\backend

# Syntax / bytecode compilation
.\.venv\Scripts\python.exe -m compileall -q app scripts tests

# Full unittest suite (16 test modules)
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py" -v
```

**Latest verified backend result:** `Ran 131 tests in 34.893s — OK` (`compileall` exit `0`). *(Harmless `ResourceWarning: unclosed database` notices appear on Windows from `sqlite3` connection lifecycle in tests.)*

**Test categories in `backend/tests/`:**
- `test_phase1_api.py` — Core health, station, coverage, and HTTP 503 prediction gate tests.
- `test_exploration_endpoints.py` — All 25 basin summaries/overviews, IMD grid, hybrid series, projections, scenario simulator.
- `test_phase3a_pachegaon.py`, `test_phase3b_pachegaon_rainfall.py`, `test_pachegaon_experiment.py`, `test_pachegaon_phase2h.py` — Pachegaon baselines & rainfall alignment.
- `test_phase4a_hybrid_data.py`, `test_phase4b_synthetic_rainfall.py`, `test_phase4c_synthetic_rainfall_analysis.py`, `test_phase4d_real_rainfall.py` — Provenance, synthetic scenarios, IMD real rainfall validation.
- `test_phase5b_station_expansion.py` — Deduplication, basin assignment, provenance across the expanded 556-station inventory.
- `test_phase6_latest_observations.py`, `test_phase6c_freshness_reliability.py` — `latest_first` retrieval, chronological restoration, donor alignment, zero-valid stations, negative KWD exclusion, `future_timestamp`, timezone metadata, stale projection warnings.
- `test_phase7a1_kwd_quality.py` — KWD physical plausibility screening (`> 50,000 m³/s`), station category separation, natural-river donor eligibility.
- `test_phase7a2_imd_multiyear.py` — Multi-year (2019–2025) discovery, leap years, missing-value preservation, manifest integrity, 2024 default compatibility, single-year basin aggregation.
- `test_weather_forecast.py` — Open-Meteo `0.0 mm` preservation, `None` handling, and multi-hour aggregation.

### Frontend Commands

```powershell
Set-Location D:\FLOODCAST\FLOODCAST\frontend
npx tsc --noEmit -p tsconfig.app.json
npx eslint src
npm run build
```

**Latest verified frontend result:** `tsc --noEmit` exit `0`, `eslint src` exit `0` (0 errors, 0 warnings), `npm run build` exit `0` (`2441` modules, built in `2.62s`).

---

## 10. Scientific Limitations and Safety

1. **Historical archives, not live telemetry:** CWC, State Partner, and KWD readings are historical datasets. They must not be presented as real-time flood telemetry.
2. **Unverified timestamp timezones:** Source timestamps lack explicit timezone offsets (`assumed_utc_source_naive`). Stored timestamps are preserved verbatim without silent shifting.
3. **Unverified water-level datums/conventions:** CWC water-level readings carry `measurement_convention_status: "unverified"` until official gauge zero/datum metadata is validated.
4. **Stale & unavailable stations:** Older stations show `Historical data` (`stale` in API); stations with zero valid numeric readings (e.g., Bihar SW `Azamnagar`) honestly show `Data unavailable` (`unavailable`). Missing values are never replaced with `0`.
5. **KWD discharge quality safeguards:** Readings `> 50,000 m³/s` (e.g., `Kuganoli` `2,165,013.8 m³/s`, `Lokapavani` `1,071,536.2 m³/s`, `Jadkal_1` `964,173.0 m³/s`) and negative readings are preserved raw for audit but flagged and excluded from calculations. `31` KWD stations are `unverified_water_station` and `5` are `canal`/`regulator`, so none currently qualify as verified natural-river donor gauges.
6. **Pachegaon baseline & rainfall limits:** The Pachegaon experimental persistence baseline uses an aged anchor (`stale_baseline_warning=True`, `validated_for_flood_decisions=False`), and its dedicated single-grid CSV covers 2024 only.
7. **Unvalidated hydrology / no warning thresholds:** The scenario simulator uses illustrative effective catchment scaling, runoff coefficients, and recession constants. No authoritative CWC flood-warning thresholds, rating curves, or historical flood-event validations are loaded yet.
8. **Scenario simulation ≠ validated flood prediction:** Scenarios test "what-if" sensitivity to rainfall inputs; they do **not** estimate calibrated flood probabilities or official danger levels.
9. **HTTP 503 safety gate:** `GET /api/predictions/` must remain locked at HTTP 503 until scientific validation is completed.
10. **Open-Meteo winter dryness:** Live 7-day forecasts for peninsular/central India in December can legitimately return `0.0 mm` (dry season); this is separate from historical monsoon IMD rainfall.

---

## 11. AI Assistant / Claude Developer Handover

### Quick Orientation

- **Backend logic:** `backend/app/routers/` (HTTP contracts) → `backend/app/services/` (data access, quality, science). Entry point: [backend/app/main.py](backend/app/main.py).
- **Frontend logic:** `frontend/src/App.tsx` (routing + `/dashboard`), `frontend/src/Pages/Prediction.tsx` (`/monitoring`), `frontend/src/Pages/FloodPrediction.tsx` (`/prediction`), `frontend/src/components/` (reusable panels & Cesium globe).
- **API contract bridge:** [frontend/src/services/indiaHydrologyApi.ts](frontend/src/services/indiaHydrologyApi.ts) maps every UI call to its exact backend route and handles `CWC:`/`KWD:` ID prefixing.
- **Data & database paths:** Defined via `PROJECT_ROOT = Path(__file__).resolve().parents[3]` inside each service (`india_hydrology_service.py`, `karnataka_discharge_service.py`, `imd_real_rainfall_service.py`, `basin_intelligence_service.py`, `scenario_simulator_service.py`).
- **Tests:** `backend/tests/test_*.py` (standard library `unittest`). No separate frontend test runner is configured; validation uses `tsc --noEmit`, `eslint src`, and `npm run build`.

### Strict Project Rules

1. Never download or add datasets unless explicitly requested.
2. Never modify existing SQLite databases or raw/processed datasets without explicit approval.
3. Never fabricate hydrological observations, station locations, or rainfall values.
4. Never use US Caravan / CAMELS-US data as Indian flood prediction input.
5. Preserve source provenance, raw quality flags, and original measurement units.
6. Keep historical, observed, provider-modelled, derived/estimated, and synthetic data strictly separated.
7. Never represent stale historical records as live telemetry.
8. Never bypass or weaken the operational `GET /api/predictions/` **HTTP 503** safety gate.
9. Do not claim scenario simulations are scientifically validated forecasts.
10. Preserve existing frontend features, performance optimizations (Cesium `BillboardCollection`, `requestRenderMode`, lazy basin loading, API caching), and visual design unless a change is requested.
11. Run backend compilation + full `unittest` suite and frontend TypeScript + ESLint + Vite build after changes.
12. Do not commit or push unless explicitly requested.

### Recommended Workflow for AI Assistants

1. Inspect the relevant router, service, frontend consumer, and existing tests before editing.
2. Trace the full data flow (including `CWC:`/`KWD:` ID normalization and `station_id` response guards).
3. Make the smallest targeted change that solves the task.
4. Run validation commands from [Section 9](#9-testing-and-validation).
5. Report exact files modified, root cause, test/build results, and any remaining limitations honestly.

---

## 12. Current Project Status

- **Implemented & Verified:** FastAPI backend (10 routers, 33 registered operations), 556 unique Indian monitoring stations across 4 active SQLite DBs, 7-year IMD `0.25°` gridded rainfall archive (2019–2025) with SHA-256 manifest, 25 CWC basin geometries, live Open-Meteo 7-day weather forecast, CesiumJS 3D globe dashboard, synchronized `/monitoring` station explorer, `/prediction` Research Preview UI, 131 passing backend tests, clean TypeScript/ESLint/Vite build.
- **Experimental:** Hybrid observed/estimated series, `1h`/`6h`/`24h` continuity projections, deterministic basin rainfall-runoff simulator, Phase 4C 48-hour benchmark profiles, Pachegaon persistence baseline & 2024 rainfall alignment.
- **Known Limitations:** Historical non-live archives, source-naive timestamps, unverified CWC datums/conventions, KWD extreme positive/negative spikes flagged non-destructively, no verified natural-river KWD donor stations yet, Pachegaon single-grid CSV limited to 2024, HTTP 503 safety gate locked.
- **Planned Future Work:** Official datum & rating-curve acquisition, station-level flood warning thresholds, calibrated catchment rainfall-runoff models, documented historical flood-event validation, and live telemetry connectors once authoritative feeds are available.
