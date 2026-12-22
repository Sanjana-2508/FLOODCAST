import { useEffect, useState, type CSSProperties, type FormEvent } from 'react'
import {
  AlertCircle,
  BrainCircuit,
  Clock,
  Download,
  FlaskConical,
  Loader2,
  Play,
  ShieldAlert,
  Sliders,
} from 'lucide-react'
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import TopNavHeader, { type AppPage } from '../components/TopNavHeader'
import {
  formatFreshnessLabel,
  getIndiaBasinOverview,
  getIndiaBasinSummaries,
  getPachegaonExperimentalForecast,
  getPhase4CScenarios,
  getProductionPredictionStatus,
  getStationShortTermProjections,
  parseObservationTimestamp,
  simulateHydrologicalScenario,
  type BasinOverviewResponse,
  type BasinSummaryItem,
  type PachegaonExperimentalForecastResponse,
  type Phase4CScenariosResponse,
  type ProductionPredictionGateStatus,
  type ScenarioIntensityProfile,
  type ScenarioSimulationResponse,
  type StationShortTermProjectionResponse,
} from '../services/indiaHydrologyApi'

interface FloodPredictionProps {
  onNavigate: (page: AppPage) => void
  onLogout: () => void
  backendStatus: 'checking' | 'connected' | 'offline'
  initialBasin?: string
  initialStationId?: string
}

interface ComparisonRun {
  label: string
  basin: string
  rainfallMmHr: number
  totalRainfallMm: number
  peakDischarge: number
  increasePct: number | null
  timeToPeakHr: number
}

const RAINFALL_PRESETS: Array<{
  label: string
  rainfall: number
  profile: ScenarioIntensityProfile
  saturation: number
}> = [
  { label: 'Light Rainfall', rainfall: 5, profile: 'uniform', saturation: 0.35 },
  { label: 'Moderate Rainfall', rainfall: 15, profile: 'monsoon_peak', saturation: 0.55 },
  { label: 'Heavy Rainfall', rainfall: 32, profile: 'monsoon_peak', saturation: 0.72 },
  { label: 'Extreme Rainfall', rainfall: 60, profile: 'cloudburst_pulse', saturation: 0.88 },
]

function FloodPrediction({
  onNavigate,
  onLogout,
  backendStatus,
  initialBasin = 'Godavari',
  initialStationId = '',
}: FloodPredictionProps) {
  const [basins, setBasins] = useState<BasinSummaryItem[]>([])
  const [basinsLoading, setBasinsLoading] = useState(true)
  const [basinsError, setBasinsError] = useState('')
  const [selectedBasin, setSelectedBasin] = useState(initialBasin || 'Godavari')
  const [basinOverview, setBasinOverview] = useState<BasinOverviewResponse | null>(null)
  const [basinLoading, setBasinLoading] = useState(false)
  const [selectedStationId, setSelectedStationId] = useState(initialStationId)

  const [selectedPreset, setSelectedPreset] = useState('Moderate Rainfall')
  const [rainfallMmPerHr, setRainfallMmPerHr] = useState(15)
  const [baselineDischarge, setBaselineDischarge] = useState(180)
  const [durationHours, setDurationHours] = useState(48)
  const [intensityProfile, setIntensityProfile] =
    useState<ScenarioIntensityProfile>('monsoon_peak')
  const [soilSaturation, setSoilSaturation] = useState(0.55)
  const [randomSeed, setRandomSeed] = useState(42001)

  const [simulation, setSimulation] = useState<ScenarioSimulationResponse | null>(null)
  const [comparisonRuns, setComparisonRuns] = useState<ComparisonRun[]>([])
  const [simulating, setSimulating] = useState(false)
  const [simError, setSimError] = useState('')

  const [projections, setProjections] =
    useState<StationShortTermProjectionResponse | null>(null)
  const [projectionsLoading, setProjectionsLoading] = useState(false)

  const [predictionGate, setPredictionGate] =
    useState<ProductionPredictionGateStatus | null>(null)
  const [phase4c, setPhase4c] = useState<Phase4CScenariosResponse | null>(null)
  const [activePhase4cId, setActivePhase4cId] = useState<string>('heavy_rainfall')
  const [pachegaonForecast, setPachegaonForecast] =
    useState<PachegaonExperimentalForecastResponse | null>(null)
  const [researchLoading, setResearchLoading] = useState(true)

  useEffect(() => {
    let active = true

    async function loadInitialData() {
      setResearchLoading(true)
      setBasinsLoading(true)
      setBasinsError('')
      const [basinsRes, gateRes, p4cRes, pachRes] = await Promise.allSettled([
        getIndiaBasinSummaries(),
        getProductionPredictionStatus(),
        getPhase4CScenarios(),
        getPachegaonExperimentalForecast(),
      ])

      if (!active) return
      if (basinsRes.status === 'fulfilled') {
        setBasins(basinsRes.value.basins)
      } else {
        setBasinsError(
          basinsRes.reason instanceof Error
            ? basinsRes.reason.message
            : 'Unable to load CWC basin catalogue.',
        )
      }
      setBasinsLoading(false)
      if (gateRes.status === 'fulfilled') setPredictionGate(gateRes.value)
      if (p4cRes.status === 'fulfilled') setPhase4c(p4cRes.value)
      if (pachRes.status === 'fulfilled') setPachegaonForecast(pachRes.value)
      setResearchLoading(false)
    }

    void loadInitialData()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true

    async function loadBasinContext() {
      if (!selectedBasin) return
      try {
        setBasinLoading(true)
        setBasinOverview(null)
        const overview = await getIndiaBasinOverview(selectedBasin, 'monsoon_jjas')
        if (!active) return
        setBasinOverview(overview)
        const allIds = [
          ...overview.stations.cwc.map((s) => s.station_id),
          ...overview.stations.kwd.map((s) => s.station_id),
        ]
        setSelectedStationId((prev) => {
          if (prev && allIds.includes(prev)) return prev
          return allIds[0] ?? ''
        })
        const estMean =
          overview.hydrological_patterns?.estimated_long_term_mean_discharge_m3s
        if (estMean && estMean > 0) {
          setBaselineDischarge(Math.min(2500, Math.max(20, Math.round(estMean))))
        }
      } catch {
        if (active) {
          setBasinOverview(null)
          setSelectedStationId('')
        }
      } finally {
        if (active) setBasinLoading(false)
      }
    }

    void loadBasinContext()
    return () => {
      active = false
    }
  }, [selectedBasin])

  useEffect(() => {
    let active = true

    async function loadStationProjection() {
      if (!selectedStationId) {
        setProjections(null)
        setProjectionsLoading(false)
        return
      }
      try {
        setProjectionsLoading(true)
        setProjections(null)
        const result = await getStationShortTermProjections({
          stationId: selectedStationId,
          name: selectedStationId,
          river: '',
          basin: selectedBasin,
          latitude: 0,
          longitude: 0,
          status: '',
        })
        if (active) setProjections(result)
      } catch {
        if (active) setProjections(null)
      } finally {
        if (active) setProjectionsLoading(false)
      }
    }

    void loadStationProjection()
    return () => {
      active = false
    }
  }, [selectedStationId, selectedBasin])

  useEffect(() => {
    let active = true
    async function runInitialSimulation() {
      try {
        setSimulating(true)
        const res = await simulateHydrologicalScenario({
          basin_name: selectedBasin || 'Godavari',
          station_id: selectedStationId || null,
          rainfall_mm_per_hour: 15,
          baseline_discharge_m3s: 180,
          duration_hours: 48,
          intensity_profile: 'monsoon_peak',
          soil_saturation_factor: 0.55,
          random_seed: 42001,
        })
        if (active) {
          setSimulation(res)
          setComparisonRuns([
            {
              label: 'Moderate Rainfall',
              basin: res.parameters.basin_name,
              rainfallMmHr: res.parameters.rainfall_mm_per_hour,
              totalRainfallMm: res.summary.total_rainfall_mm,
              peakDischarge: res.summary.peak_simulated_discharge_m3s,
              increasePct: res.summary.discharge_increase_pct,
              timeToPeakHr: res.summary.time_to_peak_hour,
            },
          ])
        }
      } catch {
        // User can run manually.
      } finally {
        if (active) setSimulating(false)
      }
    }
    void runInitialSimulation()
    return () => {
      active = false
    }
    // Initial mount simulation only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function executeSimulation(
    labelOverride?: string,
    overrideParams?: Partial<{
      rainfall: number
      profile: ScenarioIntensityProfile
      saturation: number
    }>,
  ) {
    const rain = overrideParams?.rainfall ?? rainfallMmPerHr
    const prof = overrideParams?.profile ?? intensityProfile
    const sat = overrideParams?.saturation ?? soilSaturation
    const label = labelOverride ?? selectedPreset

    try {
      setSimulating(true)
      setSimError('')
      const result = await simulateHydrologicalScenario({
        basin_name: selectedBasin,
        station_id: selectedStationId || null,
        rainfall_mm_per_hour: rain,
        baseline_discharge_m3s: baselineDischarge,
        duration_hours: durationHours,
        intensity_profile: prof,
        soil_saturation_factor: sat,
        random_seed: randomSeed,
      })
      setSimulation(result)
      setComparisonRuns((prev) => {
        const entry: ComparisonRun = {
          label,
          basin: result.parameters.basin_name,
          rainfallMmHr: result.parameters.rainfall_mm_per_hour,
          totalRainfallMm: result.summary.total_rainfall_mm,
          peakDischarge: result.summary.peak_simulated_discharge_m3s,
          increasePct: result.summary.discharge_increase_pct,
          timeToPeakHr: result.summary.time_to_peak_hour,
        }
        const filtered = prev.filter(
          (item) => !(item.label === entry.label && item.basin === entry.basin),
        )
        return [entry, ...filtered].slice(0, 6)
      })
    } catch (err) {
      setSimError(
        err instanceof Error ? err.message : 'Unable to execute scenario simulation.',
      )
    } finally {
      setSimulating(false)
    }
  }

  function handleSimulate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void executeSimulation(selectedPreset)
  }

  function applyPreset(preset: (typeof RAINFALL_PRESETS)[number]) {
    setSelectedPreset(preset.label)
    setRainfallMmPerHr(preset.rainfall)
    setIntensityProfile(preset.profile)
    setSoilSaturation(preset.saturation)
    void executeSimulation(preset.label, {
      rainfall: preset.rainfall,
      profile: preset.profile,
      saturation: preset.saturation,
    })
  }

  function downloadSimulation(format: 'json' | 'csv') {
    if (!simulation) return
    let content: string
    let mime = 'application/json'
    let filename = `floodcast_scenario_${simulation.parameters.basin_name.toLowerCase().replace(/\s+/g, '_')}.json`

    if (format === 'json') {
      content = JSON.stringify(simulation, null, 2)
    } else {
      mime = 'text/csv;charset=utf-8'
      filename = filename.replace('.json', '.csv')
      const headers = [
        'hour',
        'timestamp',
        'rainfall_mm',
        'cumulative_rainfall_mm',
        'simulated_discharge_m3s',
        'simulated_stage_rise_m',
        'data_origin',
      ]
      const rows = simulation.timeline.map((row) =>
        [
          row.hour,
          row.timestamp,
          row.rainfall_mm,
          row.cumulative_rainfall_mm,
          row.simulated_discharge_m3s,
          row.simulated_stage_rise_m,
          row.data_origin,
        ].join(','),
      )
      content = [headers.join(','), ...rows].join('\n')
    }

    const blob = new Blob([content], { type: mime })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
  }

  const cardStyle: CSSProperties = {
    padding: '17px',
    background: '#0b1913',
    border: '1px solid rgba(255,255,255,0.08)',
    borderRadius: '10px',
    minWidth: 0,
  }

  const inputStyle: CSSProperties = {
    width: '100%',
    padding: '11px 12px',
    background: '#0b1913',
    border: '1px solid rgba(255,255,255,0.12)',
    borderRadius: '8px',
    color: '#e0eee6',
    fontSize: '12px',
    outline: 'none',
    boxSizing: 'border-box',
  }

  const labelStyle: CSSProperties = {
    display: 'block',
    marginBottom: '6px',
    color: '#b7c9be',
    fontSize: '11px',
    fontWeight: 600,
  }

  const activeProjections =
    selectedStationId && projections && projections.station_id === selectedStationId
      ? projections
      : null

  const basinStations = basinOverview
    ? [...basinOverview.stations.cwc, ...basinOverview.stations.kwd]
    : []

  const selectedPhase4cMetrics =
    phase4c?.scenarios?.[activePhase4cId]?.metrics ?? null
  const selectedPhase4cSeries = phase4c?.series?.[activePhase4cId] ?? []

  return (
    <main className="dashboard" style={{ paddingBottom: '48px' }}>
      <TopNavHeader
        currentPage="prediction"
        onNavigate={onNavigate}
        onLogout={onLogout}
        backendStatus={backendStatus}
        breadcrumb="FLOODCAST / FLOOD PREDICTION"
      />

      <section style={{ maxWidth: '1360px', margin: '10px auto 0' }}>
        <div className="section-eyebrow">
          FLOOD PREDICTION &amp; SCENARIO WORKSPACE / 03
        </div>

        <h1 style={{ fontSize: 'clamp(26px, 3.8vw, 38px)', margin: '10px 0 10px' }}>
          Flood <span style={{ color: '#00ff9d' }}>Prediction.</span>
        </h1>

        <p style={{ color: '#91a69a', fontSize: '13px', lineHeight: 1.75, maxWidth: '840px' }}>
          Explore short-term station projections, run basin-specific rainfall-runoff
          scenario simulations, and compare hydrological responses against historical
          basin observations.
        </p>

        {/* RESEARCH PREVIEW NOTICE */}
        <div
          style={{
            marginTop: '16px',
            padding: '13px 16px',
            borderRadius: '10px',
            background: 'rgba(230,189,117,0.06)',
            border: '1px solid rgba(230,189,117,0.2)',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '10px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', fontSize: '11px', color: '#e6bd75' }}>
            <ShieldAlert size={18} />
            <span>
              <strong>Research Preview:</strong>{' '}
              Experimental flood scenario analysis. Official operational flood warnings are not enabled pending scientific validation.
            </span>
          </div>
          <span
            style={{
              padding: '4px 9px',
              borderRadius: '6px',
              background: 'rgba(0,255,157,0.1)',
              color: '#00ff9d',
              fontSize: '10px',
              fontWeight: 700,
            }}
          >
            {predictionGate?.operational_warnings_available ? 'OPERATIONAL' : 'RESEARCH PREVIEW'}
          </span>
        </div>

        {/* CAPABILITY A: SHORT-TERM STATION PROJECTIONS (1h, 6h, 24h) */}
        <section
          style={{
            marginTop: '22px',
            padding: '20px',
            background: '#07130e',
            border: '1px solid rgba(0,255,157,0.14)',
            borderRadius: '14px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#00ff9d', fontSize: '10px', fontWeight: 700, letterSpacing: '1.5px' }}>
                <Clock size={15} />
                SHORT-TERM HYDROLOGICAL PROJECTIONS (1H · 6H · 24H)
              </div>
              <h2 style={{ fontSize: '17px', margin: '6px 0 4px' }}>
                Station Scenario Forecast horizons
              </h2>
            </div>

            {activeProjections && (
              <span
                title={activeProjections.station_id}
                style={{
                  fontSize: '10px',
                  fontWeight: 700,
                  padding: '5px 10px',
                  borderRadius: '6px',
                  background: 'rgba(230,189,117,0.1)',
                  color: '#e6bd75',
                  maxWidth: '100%',
                  overflowWrap: 'anywhere',
                  wordBreak: 'break-word',
                }}
              >
                BASIS: {activeProjections.basis ?? 'Unavailable'} · {activeProjections.station_id}
              </span>
            )}
          </div>

          {projectionsLoading ? (
            <p style={{ color: '#82968c', fontSize: '12px', marginTop: '12px' }}>
              Computing supported short-term projections...
            </p>
          ) : activeProjections && activeProjections.status === 'available' ? (
            <>
              {activeProjections.stale_baseline_warning && (
                <div
                  role="alert"
                  style={{
                    marginTop: '12px',
                    padding: '10px 12px',
                    borderRadius: '8px',
                    background: 'rgba(230,189,117,0.1)',
                    border: '1px solid rgba(230,189,117,0.35)',
                    color: '#e6bd75',
                    fontSize: '11px',
                    lineHeight: 1.5,
                  }}
                >
                  <strong style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                    <AlertCircle size={13} />
                    {activeProjections.basis === 'Estimated'
                      ? 'Estimated regional-donor baseline'
                      : activeProjections.freshness === 'future_timestamp'
                        ? 'Baseline timestamp requires review'
                        : 'Historical baseline notice'}
                  </strong>{' '}
                  — Experimental continuity projection only (not an official flood forecast).
                  {activeProjections.anchor_age_days != null
                    ? ` Baseline age: ${activeProjections.anchor_age_days} days.`
                    : ''}
                  {activeProjections.anchor_timestamp
                    ? ` Anchor: ${activeProjections.anchor_timestamp}.`
                    : ''}
                </div>
              )}
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
                  gap: '12px',
                  marginTop: '14px',
                }}
              >
                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>ANCHOR ({activeProjections.basis})</small>
                  <div style={{ fontSize: '20px', fontWeight: 800, marginTop: '6px' }}>
                    {activeProjections.anchor_value} <span style={{ fontSize: '11px', fontWeight: 500, color: '#82968c' }}>{activeProjections.unit}</span>
                  </div>
                  <small
                    style={{
                      display: 'block',
                      color:
                        activeProjections.freshness === 'fresh' && activeProjections.basis !== 'Estimated'
                          ? '#00ff9d'
                          : activeProjections.freshness === 'unavailable'
                            ? '#ff8a80'
                            : '#e6bd75',
                    }}
                  >
                    {formatFreshnessLabel(activeProjections.freshness)}
                    {activeProjections.anchor_age_days != null
                      ? ` · ${activeProjections.anchor_age_days}d old`
                      : ''}
                  </small>
                  {activeProjections.anchor_timestamp && (
                    <small style={{ display: 'block', color: '#82968c', fontSize: '10px', marginTop: '2px' }}>
                      {(parseObservationTimestamp(activeProjections.anchor_timestamp)?.toLocaleDateString('en-IN', {
                        day: '2-digit',
                        month: 'short',
                        year: 'numeric',
                      }) ?? activeProjections.anchor_timestamp)}{' '}
                      ({activeProjections.timestamp_timezone_status === 'assumed_utc_source_naive' ? 'source-naive UTC*' : 'UTC'})
                    </small>
                  )}
                </div>

                {activeProjections.projections.map((item) => (
                  <div key={item.horizon} style={cardStyle}>
                    <small style={{ color: '#00ff9d', fontWeight: 700 }}>
                      {item.horizon.toUpperCase()} · {item.classification.toUpperCase()}
                    </small>
                    <div style={{ fontSize: '20px', fontWeight: 800, marginTop: '6px' }}>
                      {item.projected_value}
                    </div>
                    <small style={{ color: '#91a69a' }}>
                      Δ {item.predicted_change >= 0 ? `+${item.predicted_change}` : item.predicted_change} · {item.uncertainty_band}
                    </small>
                  </div>
                ))}
              </div>
              <p style={{ color: '#82968c', fontSize: '11px', margin: '10px 0 0' }}>
                Supported horizons: {activeProjections.supported_horizons.join(', ')}.{' '}
                {activeProjections.unsupported_horizons.map((u) => `${u.horizon} omitted (${u.reason})`).join(' ')}
                {activeProjections.limitations && activeProjections.limitations.length > 0
                  ? ` ${activeProjections.limitations[activeProjections.limitations.length - 1]}`
                  : ''}
              </p>
            </>
          ) : (
            <p style={{ color: '#e6bd75', fontSize: '12px', marginTop: '12px' }}>
              {activeProjections?.reason ??
                (basinStations.length === 0 && !basinLoading
                  ? `No verified river gauge station is currently indexed in the ${selectedBasin} basin. Catchment-scale Scenario Forecast rainfall simulation remains available below.`
                  : 'Select a river gauge station in the basin simulator below to view supported 1h, 6h, and 24h Scenario Forecast horizons.')}
            </p>
          )}
        </section>

        {/* CAPABILITY B & C: RAINFALL SCENARIO PRESETS & BASIN SIMULATOR */}
        <section
          style={{
            marginTop: '22px',
            padding: 'clamp(18px, 3vw, 26px)',
            background: '#07130e',
            border: '1px solid rgba(0,255,157,0.16)',
            borderRadius: '16px',
          }}
        >
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '12px',
              marginBottom: '16px',
            }}
          >
            <h2 style={{ display: 'flex', alignItems: 'center', gap: '10px', margin: 0, fontSize: '18px' }}>
              <Sliders size={19} color="#00ff9d" />
              Basin rainfall scenario simulator
            </h2>

            {simulation && (
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  onClick={() => downloadSimulation('csv')}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 12px',
                    borderRadius: '7px',
                    border: '1px solid rgba(0,255,157,0.25)',
                    background: '#0b1913',
                    color: '#00ff9d',
                    fontSize: '11px',
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  <Download size={14} /> Export CSV
                </button>
                <button
                  type="button"
                  onClick={() => downloadSimulation('json')}
                  style={{
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '6px',
                    padding: '8px 12px',
                    borderRadius: '7px',
                    border: '1px solid rgba(255,255,255,0.14)',
                    background: '#0b1913',
                    color: '#d3e1d9',
                    fontSize: '11px',
                    fontWeight: 600,
                    cursor: 'pointer',
                  }}
                >
                  <Download size={14} /> Export JSON
                </button>
              </div>
            )}
          </div>

          {/* QUICK RAINFALL PRESETS */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', marginBottom: '18px', alignItems: 'center' }}>
            <span style={{ fontSize: '11px', color: '#82968c', marginRight: '4px' }}>
              Scenario presets:
            </span>
            {RAINFALL_PRESETS.map((preset) => {
              const active = selectedPreset === preset.label
              return (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => applyPreset(preset)}
                  style={{
                    padding: '7px 12px',
                    borderRadius: '7px',
                    border: active
                      ? '1px solid #00ff9d'
                      : '1px solid rgba(255,255,255,0.12)',
                    background: active ? 'rgba(0,255,157,0.14)' : '#0b1913',
                    color: active ? '#00ff9d' : '#c8d7ce',
                    fontSize: '11px',
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  {preset.label} ({preset.rainfall} mm/hr)
                </button>
              )
            })}
          </div>

          <form onSubmit={handleSimulate}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
                gap: '14px',
              }}
            >
              <div>
                <label style={labelStyle}>
                  River basin ({basins.length > 0 ? `${basins.length} CWC basins` : basinsLoading ? 'loading...' : 'offline'})
                </label>
                <select
                  style={inputStyle}
                  value={selectedBasin}
                  disabled={basinsLoading}
                  onChange={(e) => {
                    setSelectedBasin(e.target.value)
                    setSelectedStationId('')
                  }}
                >
                  {basins.length === 0 ? (
                    <option value={selectedBasin}>
                      {basinsLoading ? 'Loading 25 CWC basins...' : `${selectedBasin} (Catalogue offline)`}
                    </option>
                  ) : (
                    basins.map((b) => (
                      <option key={b.name} value={b.name}>
                        {b.name} ({b.area_sqkm ? `${Math.round(b.area_sqkm).toLocaleString('en-IN')} km²` : 'CWC'})
                      </option>
                    ))
                  )}
                </select>
                {basinsError && (
                  <small style={{ color: '#ff8b8b', display: 'block', marginTop: '4px', fontSize: '10px' }}>
                    {basinsError}
                  </small>
                )}
              </div>

              <div>
                <label style={labelStyle}>
                  Reference station in basin ({basinLoading ? '...' : `${basinStations.length} available`})
                </label>
                <select
                  style={inputStyle}
                  value={selectedStationId}
                  onChange={(e) => setSelectedStationId(e.target.value)}
                >
                  <option value="">
                    {basinStations.length === 0
                      ? 'Basin catchment aggregate (0 gauge stations indexed)'
                      : 'Basin-wide aggregate'}
                  </option>
                  {basinStations.map((st) => (
                    <option key={st.station_id} value={st.station_id}>
                      {st.name} ({st.agency ?? (st.station_id.startsWith('CWC:') ? 'CWC' : 'KWD')} ·{' '}
                      {st.measurement_type === 'DISCHARGE' || !st.station_id.startsWith('CWC:')
                        ? 'm³/s'
                        : 'm'}
                      )
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label style={labelStyle}>
                  Rainfall intensity: <strong>{rainfallMmPerHr} mm/hr</strong>
                </label>
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={1}
                  value={rainfallMmPerHr}
                  onChange={(e) => {
                    setSelectedPreset('Custom Scenario')
                    setRainfallMmPerHr(Number(e.target.value))
                  }}
                  style={{ width: '100%', accentColor: '#00ff9d' }}
                />
              </div>

              <div>
                <label style={labelStyle}>
                  Initial discharge: <strong>{baselineDischarge} m³/s</strong>
                </label>
                <input
                  type="range"
                  min={10}
                  max={2500}
                  step={10}
                  value={baselineDischarge}
                  onChange={(e) => setBaselineDischarge(Number(e.target.value))}
                  style={{ width: '100%', accentColor: '#00ff9d' }}
                />
              </div>

              <div>
                <label style={labelStyle}>Simulation duration</label>
                <select
                  style={inputStyle}
                  value={durationHours}
                  onChange={(e) => setDurationHours(Number(e.target.value))}
                >
                  {[12, 24, 48, 72, 96, 120, 168].map((h) => (
                    <option key={h} value={h}>
                      {h} hours ({(h / 24).toFixed(1)} days)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label style={labelStyle}>Temporal rainfall profile</label>
                <select
                  style={inputStyle}
                  value={intensityProfile}
                  onChange={(e) =>
                    setIntensityProfile(e.target.value as ScenarioIntensityProfile)
                  }
                >
                  <option value="monsoon_peak">Monsoon peak</option>
                  <option value="cloudburst_pulse">Cloudburst pulse</option>
                  <option value="uniform">Uniform steady rain</option>
                  <option value="receding">Receding storm tail</option>
                </select>
              </div>

              <div>
                <label style={labelStyle}>
                  Soil saturation: <strong>{soilSaturation.toFixed(2)}</strong>
                </label>
                <input
                  type="range"
                  min={0.15}
                  max={0.95}
                  step={0.05}
                  value={soilSaturation}
                  onChange={(e) => setSoilSaturation(Number(e.target.value))}
                  style={{ width: '100%', accentColor: '#00ff9d' }}
                />
              </div>

              <div>
                <label style={labelStyle}>Reproducible seed</label>
                <input
                  type="number"
                  style={inputStyle}
                  value={randomSeed}
                  min={1}
                  max={9999999}
                  onChange={(e) => setRandomSeed(Math.max(1, Number(e.target.value) || 42001))}
                />
              </div>
            </div>

            {simError && (
              <div
                role="alert"
                style={{
                  marginTop: '14px',
                  padding: '12px',
                  borderRadius: '8px',
                  background: 'rgba(255,100,100,0.08)',
                  color: '#ff9999',
                  fontSize: '12px',
                }}
              >
                <AlertCircle size={14} style={{ verticalAlign: 'middle', marginRight: '6px' }} />
                {simError}
              </div>
            )}

            <button
              type="submit"
              disabled={simulating}
              style={{
                marginTop: '16px',
                padding: '12px 20px',
                border: 'none',
                borderRadius: '8px',
                background: simulating ? '#527765' : '#00ff9d',
                color: '#031009',
                fontWeight: 800,
                fontSize: '12px',
                cursor: simulating ? 'wait' : 'pointer',
                display: 'inline-flex',
                alignItems: 'center',
                gap: '8px',
              }}
            >
              {simulating ? <Loader2 size={16} /> : <Play size={16} />}
              {simulating ? 'RUNNING SCENARIO...' : 'RUN SCENARIO FORECAST'}
            </button>
          </form>

          {simulation && (
            <div style={{ marginTop: '24px' }}>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(165px, 1fr))',
                  gap: '12px',
                }}
              >
                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>CUMULATIVE RAINFALL</small>
                  <div style={{ fontSize: '20px', fontWeight: 800, marginTop: '6px', color: '#38bdf8' }}>
                    {simulation.summary.total_rainfall_mm.toFixed(1)} mm
                  </div>
                  <small style={{ color: '#82968c' }}>
                    Peak {simulation.summary.peak_rainfall_mm_hr.toFixed(1)} mm/hr
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>PEAK SCENARIO FLOW</small>
                  <div style={{ fontSize: '20px', fontWeight: 800, marginTop: '6px', color: '#00ff9d' }}>
                    {simulation.summary.peak_simulated_discharge_m3s.toFixed(1)} m³/s
                  </div>
                  <small style={{ color: '#82968c' }}>
                    Baseline {simulation.summary.baseline_discharge_m3s.toFixed(1)} m³/s
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>FLOW RESPONSE</small>
                  <div style={{ fontSize: '20px', fontWeight: 800, marginTop: '6px', color: '#e6bd75' }}>
                    {simulation.summary.discharge_increase_pct != null
                      ? `${simulation.summary.discharge_increase_pct >= 0 ? '+' : ''}${simulation.summary.discharge_increase_pct}%`
                      : 'N/A'}
                  </div>
                  <small style={{ color: '#82968c' }}>
                    Time to peak: Hr {simulation.summary.time_to_peak_hour}
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>OBSERVED BASIN CONTEXT</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '7px' }}>
                    {simulation.historical_context?.imd_2024_monsoon_mean_mm != null
                      ? `${simulation.historical_context.imd_2024_monsoon_mean_mm} mm`
                      : 'Unavailable'}
                  </div>
                  <small style={{ color: '#82968c' }}>
                    {simulation.historical_context?.cwc_station_count != null &&
                    simulation.historical_context?.kwd_station_count != null
                      ? `2024 Monsoon mean · ${simulation.historical_context.cwc_station_count} CWC / ${simulation.historical_context.kwd_station_count} KWD`
                      : '2024 Monsoon mean · Station counts unavailable'}
                  </small>
                </div>
              </div>

              <div
                style={{
                  marginTop: '18px',
                  padding: '16px',
                  background: '#0b1913',
                  border: '1px solid rgba(255,255,255,0.08)',
                  borderRadius: '12px',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '8px',
                    marginBottom: '12px',
                  }}
                >
                  <strong style={{ fontSize: '13px' }}>
                    Scenario Forecast hyetograph &amp; discharge hydrograph ({simulation.parameters.basin_name})
                  </strong>
                  <span style={{ color: '#e6bd75', fontSize: '10px', fontWeight: 700 }}>
                    SCENARIO FORECAST (SEED {simulation.parameters.random_seed})
                  </span>
                </div>

                <div style={{ width: '100%', height: '300px' }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <ComposedChart data={simulation.timeline}>
                      <CartesianGrid stroke="rgba(255,255,255,0.07)" strokeDasharray="3 3" />
                      <XAxis dataKey="hour" stroke="#82968c" fontSize={11} />
                      <YAxis yAxisId="left" stroke="#00ff9d" fontSize={11} />
                      <YAxis yAxisId="right" orientation="right" stroke="#38bdf8" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          background: '#07130e',
                          border: '1px solid rgba(0,255,157,0.3)',
                          borderRadius: '8px',
                          fontSize: '11px',
                          color: '#e0eee6',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '11px' }} />
                      <Bar
                        yAxisId="right"
                        dataKey="rainfall_mm"
                        name="Scenario Rainfall (mm/hr)"
                        fill="#38bdf8"
                        opacity={0.75}
                      />
                      <Area
                        yAxisId="left"
                        type="monotone"
                        dataKey="simulated_discharge_m3s"
                        name="Scenario Discharge (m³/s)"
                        stroke="#00ff9d"
                        fill="rgba(0,255,157,0.16)"
                        strokeWidth={2}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* SCENARIO COMPARISON TABLE */}
              {comparisonRuns.length > 0 && (
                <div style={{ marginTop: '18px' }}>
                  <strong style={{ fontSize: '12px', display: 'block', marginBottom: '10px' }}>
                    Executed scenario comparison ({comparisonRuns.length})
                  </strong>
                  <div style={{ overflowX: 'auto', border: '1px solid rgba(255,255,255,0.08)', borderRadius: '9px' }}>
                    <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12px', textAlign: 'left', minWidth: '560px' }}>
                      <thead>
                        <tr style={{ background: '#0b1913', color: '#91a69a' }}>
                          <th style={{ padding: '10px 12px' }}>Scenario</th>
                          <th style={{ padding: '10px 12px' }}>Basin</th>
                          <th style={{ padding: '10px 12px' }}>Rate (mm/hr)</th>
                          <th style={{ padding: '10px 12px' }}>Total Rain (mm)</th>
                          <th style={{ padding: '10px 12px' }}>Peak Flow (m³/s)</th>
                          <th style={{ padding: '10px 12px' }}>Surge</th>
                          <th style={{ padding: '10px 12px' }}>Peak Hour</th>
                        </tr>
                      </thead>
                      <tbody>
                        {comparisonRuns.map((run) => (
                          <tr key={`${run.label}-${run.basin}`} style={{ borderTop: '1px solid rgba(255,255,255,0.06)' }}>
                            <td style={{ padding: '10px 12px', fontWeight: 700, color: '#00ff9d' }}>{run.label}</td>
                            <td style={{ padding: '10px 12px' }}>{run.basin}</td>
                            <td style={{ padding: '10px 12px' }}>{run.rainfallMmHr}</td>
                            <td style={{ padding: '10px 12px' }}>{run.totalRainfallMm.toFixed(1)}</td>
                            <td style={{ padding: '10px 12px', fontWeight: 700 }}>{run.peakDischarge.toFixed(1)}</td>
                            <td style={{ padding: '10px 12px', color: '#e6bd75' }}>
                              {run.increasePct != null
                                ? `${run.increasePct >= 0 ? '+' : ''}${run.increasePct}%`
                                : 'N/A'}
                            </td>
                            <td style={{ padding: '10px 12px' }}>Hr {run.timeToPeakHr}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <details style={{ marginTop: '16px', padding: '12px 14px', background: '#0b1913', borderRadius: '9px', border: '1px solid rgba(255,255,255,0.07)' }}>
                <summary style={{ cursor: 'pointer', fontSize: '12px', fontWeight: 700, color: '#b7c9be' }}>
                  Model assumptions, provenance &amp; scientific limitations
                </summary>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: '14px', marginTop: '12px' }}>
                  <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '11px', color: '#a9bbb0', lineHeight: 1.75 }}>
                    {simulation.assumptions.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                  <ul style={{ margin: 0, paddingLeft: '18px', fontSize: '11px', color: '#c5b99f', lineHeight: 1.75 }}>
                    {simulation.limitations.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              </details>
            </div>
          )}
        </section>

        {/* BENCHMARK SCENARIO PROFILES */}
        <details
          style={{
            marginTop: '20px',
            padding: '18px 22px',
            background: '#07130e',
            border: '1px solid rgba(255,255,255,0.1)',
            borderRadius: '14px',
          }}
        >
          <summary style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontSize: '14px', fontWeight: 700, color: '#d8e9e0' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
              <FlaskConical size={17} color="#00ff9d" />
              Reference 48-hour rainfall benchmark profiles
            </span>
            <span style={{ fontSize: '10px', color: '#82968c' }}>SCENARIO FORECAST</span>
          </summary>

          <div style={{ marginTop: '16px' }}>
            {researchLoading ? (
              <p style={{ color: '#82968c', fontSize: '12px' }}>Loading reference profiles...</p>
            ) : phase4c ? (
              <>
                <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '14px' }}>
                  {Object.keys(phase4c.scenarios).map((scenarioId) => (
                    <button
                      key={scenarioId}
                      type="button"
                      onClick={() => setActivePhase4cId(scenarioId)}
                      style={{
                        padding: '8px 13px',
                        borderRadius: '8px',
                        border:
                          activePhase4cId === scenarioId
                            ? '1px solid #00ff9d'
                            : '1px solid rgba(255,255,255,0.1)',
                        background:
                          activePhase4cId === scenarioId
                            ? 'rgba(0,255,157,0.12)'
                            : '#0b1913',
                        color: activePhase4cId === scenarioId ? '#00ff9d' : '#b7c9be',
                        fontSize: '11px',
                        fontWeight: 700,
                        cursor: 'pointer',
                      }}
                    >
                      {scenarioId.replace(/_/g, ' ')}
                    </button>
                  ))}
                </div>

                {selectedPhase4cMetrics && (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '10px', marginBottom: '14px' }}>
                    <div style={cardStyle}>
                      <small style={{ color: '#82968c' }}>48H TOTAL</small>
                      <div style={{ fontSize: '17px', fontWeight: 800, marginTop: '6px' }}>
                        {selectedPhase4cMetrics.total_cumulative_rainfall_mm.toFixed(1)} mm
                      </div>
                    </div>
                    <div style={cardStyle}>
                      <small style={{ color: '#82968c' }}>MEAN / MAX HOURLY</small>
                      <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '6px' }}>
                        {selectedPhase4cMetrics.mean_hourly_rainfall_mm.toFixed(2)} /{' '}
                        {selectedPhase4cMetrics.maximum_hourly_rainfall_mm.toFixed(2)} mm
                      </div>
                    </div>
                    <div style={cardStyle}>
                      <small style={{ color: '#82968c' }}>ROLLING 3H / 6H MAX</small>
                      <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '6px' }}>
                        {selectedPhase4cMetrics.maximum_rolling_3_hour_mm?.toFixed(1) ?? 'N/A'} /{' '}
                        {selectedPhase4cMetrics.maximum_rolling_6_hour_mm?.toFixed(1) ?? 'N/A'} mm
                      </div>
                    </div>
                  </div>
                )}

                {selectedPhase4cSeries.length > 0 && (
                  <div style={{ width: '100%', height: '200px', background: '#0b1913', padding: '10px', borderRadius: '10px' }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart data={selectedPhase4cSeries}>
                        <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                        <XAxis dataKey="timestamp" hide />
                        <YAxis stroke="#38bdf8" fontSize={11} />
                        <Tooltip
                          contentStyle={{
                            background: '#07130e',
                            border: '1px solid rgba(56,189,248,0.3)',
                            borderRadius: '8px',
                            fontSize: '11px',
                            color: '#e0eee6',
                          }}
                        />
                        <Bar dataKey="rainfall_mm" name="Reference Hourly Rainfall (mm)" fill="#38bdf8" />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </>
            ) : (
              <p style={{ color: '#e6bd75', fontSize: '12px' }}>Reference profiles unavailable.</p>
            )}
          </div>
        </details>

        {/* SEPARATE PACHEGAON EXPERIMENTAL FORECAST */}
        <section
          style={{
            marginTop: '18px',
            padding: '18px 22px',
            background: '#07130e',
            border: '1px solid rgba(230,189,117,0.2)',
            borderRadius: '14px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#e6bd75', fontSize: '10px', fontWeight: 700, letterSpacing: '1.5px' }}>
            <BrainCircuit size={16} />
            PACHEGAON EXPERIMENTAL PERSISTENCE BASELINE (SEPARATE FROM SIMULATOR)
          </div>
          {pachegaonForecast ? (
            <div style={{ fontSize: '12px', color: '#c5b99f', lineHeight: 1.7, marginTop: '8px' }}>
              <div>
                Godavari · Pachegaon: <strong>{pachegaonForecast.status.toUpperCase()}</strong> ({pachegaonForecast.data_freshness}) ·
                Method: {pachegaonForecast.forecast_method} · Convention: {pachegaonForecast.measurement_convention_status}
              </div>
              {pachegaonForecast.reason && <div>{pachegaonForecast.reason}</div>}
            </div>
          ) : (
            <p style={{ color: '#82968c', fontSize: '12px', margin: '8px 0 0' }}>
              Checking Pachegaon experimental baseline...
            </p>
          )}
        </section>
      </section>
    </main>
  )
}

export default FloodPrediction
