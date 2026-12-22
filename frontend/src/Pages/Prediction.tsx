
import { useEffect, useMemo, useRef, useState, type CSSProperties, type FormEvent } from 'react'

import {
  CloudRain,
  Activity,
  MapPin,
  Waves,
  AlertCircle,
  Loader2,
  Search,
  Database,
  CalendarDays,
  Droplets,
  Gauge,
  Filter,
  ShieldCheck,
  BrainCircuit,
  ChevronLeft,
  ChevronRight,
  FlaskConical,
} from 'lucide-react'
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import TopNavHeader, { type AppPage } from '../components/TopNavHeader'
import {
  formatFreshnessLabel,
  formatQualityLabel,
  getCwcStationLatest,
  getCwcSummary,
  getHybridStationSeries,
  getIndiaBasinOverview,
  getIndiaBasinSummaries,
  getIndianMonitoringStations,
  getKwdStationDetails,
  getKwdSummary,
  getPachegaonExperimentalForecast,
  getPachegaonImdRainfall,
  getProductionPredictionStatus,
  getStationObservations,
  parseObservationTimestamp,
  type BasinOverviewResponse,
  type BasinSummaryItem,
  type CwcLatestObservationResponse,
  type CwcSummaryResponse,
  type HybridStationSeriesResponse,
  type IndiaMonitoringStation,
  type IndiaObservation,
  type KwdStationDetailsResponse,
  type KwdSummaryResponse,
  type PachegaonExperimentalForecastResponse,
  type PachegaonImdRainfallResponse,
  type ProductionPredictionGateStatus,
  type StationObservationResponse,
} from '../services/indiaHydrologyApi'

interface PredictionProps {
  onNavigate: (page: AppPage) => void
  onLogout: () => void
  backendStatus: 'checking' | 'connected' | 'offline'
  initialStation?: string
  initialBasin?: string
}

const PAGE_SIZE = 100

function Prediction({
  onNavigate,
  onLogout,
  backendStatus,
  initialStation = '',
  initialBasin = 'ALL',
}: PredictionProps) {
  const [stations, setStations] = useState<IndiaMonitoringStation[]>([])
  const [selectedStationId, setSelectedStationId] = useState('')
  const [search, setSearch] = useState('')
  const [selectedState, setSelectedState] = useState('ALL')
  const [selectedBasin, setSelectedBasin] = useState(initialBasin || 'ALL')
  const [selectedSource, setSelectedSource] = useState('ALL')
  const [selectedMeasurement, setSelectedMeasurement] = useState('ALL')

  const [loadingStations, setLoadingStations] = useState(true)
  const [loadingObservations, setLoadingObservations] = useState(false)

  const [observations, setObservations] =
    useState<StationObservationResponse | null>(null)

  const [startDate, setStartDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [offset, setOffset] = useState(0)

  const [error, setError] = useState('')
  const [stationError, setStationError] = useState('')

  const [cwcSummary, setCwcSummary] = useState<CwcSummaryResponse | null>(null)
  const [kwdSummary, setKwdSummary] = useState<KwdSummaryResponse | null>(null)
  const [summaryError, setSummaryError] = useState('')

  const [kwdDetails, setKwdDetails] =
    useState<KwdStationDetailsResponse | null>(null)
  const [kwdDetailsLoading, setKwdDetailsLoading] = useState(false)
  const [cwcLatest, setCwcLatest] =
    useState<CwcLatestObservationResponse | null>(null)
  const [cwcLatestLoading, setCwcLatestLoading] = useState(false)
  const [basinSummaries, setBasinSummaries] = useState<BasinSummaryItem[]>([])

  const [predictionGate, setPredictionGate] =
    useState<ProductionPredictionGateStatus | null>(null)
  const [predictionGateError, setPredictionGateError] = useState('')

  const [pachegaonForecast, setPachegaonForecast] =
    useState<PachegaonExperimentalForecastResponse | null>(null)
  const [pachegaonForecastLoading, setPachegaonForecastLoading] = useState(false)
  const [pachegaonForecastError, setPachegaonForecastError] = useState('')

  const [imdDate, setImdDate] = useState('2024-07-15')
  const [imdRainfall, setImdRainfall] =
    useState<PachegaonImdRainfallResponse | null>(null)
  const [imdRainfallLoading, setImdRainfallLoading] = useState(false)
  const [imdRainfallError, setImdRainfallError] = useState('')

  const [hybridSeries, setHybridSeries] =
    useState<HybridStationSeriesResponse | null>(null)
  const [showModelledEstimates, setShowModelledEstimates] = useState(true)
  const [basinOverview, setBasinOverview] = useState<BasinOverviewResponse | null>(null)
  const contextReqSeqRef = useRef(0)
  const obsReqSeqRef = useRef(0)

  useEffect(() => {
    let active = true

    async function loadSelectedBasinOverview() {
      if (!selectedBasin || selectedBasin === 'ALL') {
        setBasinOverview(null)
        return
      }
      try {
        const res = await getIndiaBasinOverview(selectedBasin, 'monsoon_jjas')
        if (active) setBasinOverview(res)
      } catch {
        if (active) setBasinOverview(null)
      }
    }

    void loadSelectedBasinOverview()
    return () => {
      active = false
    }
  }, [selectedBasin])

  useEffect(() => {
    let active = true

    async function loadPlatformContext() {
      const [cwcRes, kwdRes, gateRes, basinsRes] = await Promise.allSettled([
        getCwcSummary(),
        getKwdSummary(),
        getProductionPredictionStatus(),
        getIndiaBasinSummaries(),
      ])

      if (!active) return

      if (cwcRes.status === 'fulfilled') {
        setCwcSummary(cwcRes.value)
      }
      if (kwdRes.status === 'fulfilled') {
        setKwdSummary(kwdRes.value)
      }
      if (basinsRes.status === 'fulfilled') {
        setBasinSummaries(basinsRes.value.basins)
      }
      if (cwcRes.status === 'rejected' && kwdRes.status === 'rejected') {
        setSummaryError('Unable to load dataset summaries from backend.')
      }

      if (gateRes.status === 'fulfilled') {
        setPredictionGate(gateRes.value)
        setPredictionGateError('')
      } else {
        setPredictionGateError('Unable to reach /api/predictions/ endpoint.')
      }
    }

    async function loadPachegaonForecast() {
      try {
        setPachegaonForecastLoading(true)
        setPachegaonForecastError('')
        const result = await getPachegaonExperimentalForecast()
        if (active) setPachegaonForecast(result)
      } catch (err) {
        if (active) {
          setPachegaonForecastError(
            err instanceof Error
              ? err.message
              : 'Unable to load Pachegaon experimental forecast.',
          )
        }
      } finally {
        if (active) setPachegaonForecastLoading(false)
      }
    }

    async function loadInitialImdRainfall() {
      try {
        setImdRainfallLoading(true)
        setImdRainfallError('')
        const result = await getPachegaonImdRainfall('2024-07-15T00:00:00')
        if (active) setImdRainfall(result)
      } catch (err) {
        if (active) {
          setImdRainfallError(
            err instanceof Error
              ? err.message
              : 'Unable to load IMD 2024 gridded rainfall.',
          )
        }
      } finally {
        if (active) setImdRainfallLoading(false)
      }
    }

    void loadPlatformContext()
    void loadPachegaonForecast()
    void loadInitialImdRainfall()

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true

    async function loadStations() {
      try {
        setLoadingStations(true)
        setStationError('')

        const data = await getIndianMonitoringStations()

        if (!active) return

        setStations(data)

        const requested = initialStation.trim().toLowerCase()

        const match = requested
          ? data.find(
              (station) =>
                station.name.toLowerCase() === requested ||
                station.stationId.toLowerCase() === requested ||
                station.originalStationId.toLowerCase() === requested,
            ) ||
            data.find((station) =>
              station.name.toLowerCase().includes(requested),
            )
          : undefined

        setSelectedStationId(
          match?.stationId || data[0]?.stationId || '',
        )

        if (data.length === 0) {
          setStationError('No Indian monitoring stations are currently available.')
        }
      } catch (err) {
        if (!active) return

        setStationError(
          err instanceof Error
            ? err.message
            : 'Unable to load Indian monitoring stations.',
        )
      } finally {
        if (active) setLoadingStations(false)
      }
    }

    loadStations()

    return () => {
      active = false
    }
  }, [initialStation])

  const states = useMemo(
    () =>
      [...new Set(stations.map((station) => station.state))]
        .sort((a, b) => a.localeCompare(b)),
    [stations],
  )

  const basins = useMemo(() => {
    const names = new Set<string>()
    basinSummaries.forEach((b) => {
      if (b.name) names.add(b.name)
    })
    stations.forEach((station) => {
      if (station.basin && station.basin !== 'Basin metadata unavailable') {
        names.add(station.basin)
      }
    })
    return [...names].sort((a, b) => a.localeCompare(b))
  }, [basinSummaries, stations])

  function filterStationList(
    sourceStations: IndiaMonitoringStation[],
    filters: {
      search: string
      state: string
      basin: string
      source: string
      measurement: string
    },
  ) {
    const query = filters.search.trim().toLowerCase()
    return sourceStations.filter((station) => {
      const matchesSearch =
        !query ||
        station.name.toLowerCase().includes(query) ||
        station.stationId.toLowerCase().includes(query) ||
        station.river.toLowerCase().includes(query) ||
        station.district.toLowerCase().includes(query) ||
        station.state.toLowerCase().includes(query)

      const matchesState =
        filters.state === 'ALL' || station.state === filters.state

      const matchesBasin =
        filters.basin === 'ALL' || station.basin === filters.basin

      const matchesSource =
        filters.source === 'ALL' ||
        (filters.source === 'STATE_PARTNER'
          ? station.sourceType === 'STATE_PARTNER'
          : filters.source === 'CWC'
            ? station.sourceType === 'CWC'
            : station.source === filters.source)

      const matchesMeasurement =
        filters.measurement === 'ALL' ||
        station.measurementType === filters.measurement

      return (
        matchesSearch &&
        matchesState &&
        matchesBasin &&
        matchesSource &&
        matchesMeasurement
      )
    })
  }

  function applyFilterChange(
    patch: Partial<{
      search: string
      state: string
      basin: string
      source: string
      measurement: string
    }>,
  ) {
    const nextFilters = {
      search: patch.search ?? search,
      state: patch.state ?? selectedState,
      basin: patch.basin ?? selectedBasin,
      source: patch.source ?? selectedSource,
      measurement: patch.measurement ?? selectedMeasurement,
    }
    if (patch.search !== undefined) setSearch(patch.search)
    if (patch.state !== undefined) setSelectedState(patch.state)
    if (patch.basin !== undefined) setSelectedBasin(patch.basin)
    if (patch.source !== undefined) setSelectedSource(patch.source)
    if (patch.measurement !== undefined) setSelectedMeasurement(patch.measurement)

    const nextFiltered = filterStationList(stations, nextFilters)
    const stillValid = nextFiltered.some(
      (station) => station.stationId === selectedStationId,
    )
    if (!stillValid) {
      handleStationChange(nextFiltered[0]?.stationId ?? '')
    }
  }

  const filteredStations = useMemo(
    () =>
      filterStationList(stations, {
        search,
        state: selectedState,
        basin: selectedBasin,
        source: selectedSource,
        measurement: selectedMeasurement,
      }),
    [
      stations,
      search,
      selectedState,
      selectedBasin,
      selectedSource,
      selectedMeasurement,
    ],
  )

  // Single source of truth: selectedStation is always inside filteredStations (or null).
  const selectedStation = useMemo(
    () =>
      filteredStations.find(
        (station) => station.stationId === selectedStationId,
      ) ??
      filteredStations[0] ??
      null,
    [filteredStations, selectedStationId],
  )

  useEffect(() => {
    let active = true
    const reqSeq = ++contextReqSeqRef.current

    async function loadSelectedStationContext() {
      if (!selectedStation) {
        setKwdDetails(null)
        setCwcLatest(null)
        setKwdDetailsLoading(false)
        setCwcLatestLoading(false)
        return
      }

      if (selectedStation.stationId.startsWith('KWD:')) {
        setCwcLatest(null)
        setCwcLatestLoading(false)
        setKwdDetails(null)
        try {
          setKwdDetailsLoading(true)
          const details = await getKwdStationDetails(selectedStation)
          if (active && reqSeq === contextReqSeqRef.current) {
            setKwdDetails(details)
          }
        } catch {
          if (active && reqSeq === contextReqSeqRef.current) {
            setKwdDetails(null)
          }
        } finally {
          if (active && reqSeq === contextReqSeqRef.current) {
            setKwdDetailsLoading(false)
          }
        }
      } else {
        setKwdDetails(null)
        setKwdDetailsLoading(false)
        setCwcLatest(null)
        try {
          setCwcLatestLoading(true)
          const latest = await getCwcStationLatest(selectedStation)
          if (active && reqSeq === contextReqSeqRef.current) {
            setCwcLatest(latest)
          }
        } catch {
          if (active && reqSeq === contextReqSeqRef.current) {
            setCwcLatest(null)
          }
        } finally {
          if (active && reqSeq === contextReqSeqRef.current) {
            setCwcLatestLoading(false)
          }
        }
      }
    }

    void loadSelectedStationContext()
    return () => {
      active = false
    }
  }, [selectedStation])

  async function handleImdLookup(targetDate: string) {
    try {
      setImdRainfallLoading(true)
      setImdRainfallError('')
      const timestamp = targetDate.trim()
        ? `${targetDate.trim()}T00:00:00`
        : undefined
      const result = await getPachegaonImdRainfall(timestamp)
      setImdRainfall(result)
    } catch (err) {
      setImdRainfall(null)
      setImdRainfallError(
        err instanceof Error
          ? err.message
          : 'Unable to query IMD gridded rainfall.',
      )
    } finally {
      setImdRainfallLoading(false)
    }
  }

  async function loadObservationPage(
    nextOffset: number,
    overrideStart?: string,
    overrideEnd?: string,
  ) {
    if (!selectedStation) return
    const reqSeq = ++obsReqSeqRef.current
    const targetStation = selectedStation
    const effectiveStart = overrideStart !== undefined ? overrideStart : startDate
    const effectiveEnd = overrideEnd !== undefined ? overrideEnd : endDate

    try {
      setLoadingObservations(true)
      setError('')

      const [result, hybridRes] = await Promise.allSettled([
        getStationObservations(targetStation, {
          startDate: effectiveStart || undefined,
          endDate: effectiveEnd || undefined,
          limit: PAGE_SIZE,
          offset: nextOffset,
        }),
        getHybridStationSeries(targetStation, {
          startDate: effectiveStart || undefined,
          endDate: effectiveEnd || undefined,
          limit: 120,
          includeModelled: true,
        }),
      ])

      if (reqSeq !== obsReqSeqRef.current) return

      if (result.status === 'fulfilled') {
        setObservations(result.value)
        setOffset(nextOffset)
      } else {
        throw result.reason
      }

      if (hybridRes.status === 'fulfilled') {
        setHybridSeries(hybridRes.value)
      } else {
        setHybridSeries(null)
      }
    } catch (err) {
      if (reqSeq !== obsReqSeqRef.current) return
      setObservations(null)
      setHybridSeries(null)
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to retrieve historical observations.',
      )
    } finally {
      if (reqSeq === obsReqSeqRef.current) {
        setLoadingObservations(false)
      }
    }
  }

  useEffect(() => {
    if (!selectedStation) return
    let active = true
    const reqSeq = ++obsReqSeqRef.current
    const targetStation = selectedStation

    async function autoLoadStationObservations() {
      try {
        setLoadingObservations(true)
        setObservations(null)
        setHybridSeries(null)
        setError('')
        const [result, hybridRes] = await Promise.allSettled([
          getStationObservations(targetStation, {
            limit: PAGE_SIZE,
            offset: 0,
          }),
          getHybridStationSeries(targetStation, {
            limit: 120,
            includeModelled: true,
          }),
        ])
        if (!active || reqSeq !== obsReqSeqRef.current) return
        if (result.status === 'fulfilled') {
          setObservations(result.value)
          setOffset(0)
        } else {
          throw result.reason
        }
        if (hybridRes.status === 'fulfilled') {
          setHybridSeries(hybridRes.value)
        } else {
          setHybridSeries(null)
        }
      } catch (err) {
        if (!active || reqSeq !== obsReqSeqRef.current) return
        setObservations(null)
        setHybridSeries(null)
        setError(
          err instanceof Error
            ? err.message
            : 'Unable to retrieve historical observations.',
        )
      } finally {
        if (active && reqSeq === obsReqSeqRef.current) {
          setLoadingObservations(false)
        }
      }
    }

    void autoLoadStationObservations()
    return () => {
      active = false
    }
  }, [selectedStation])

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (startDate && endDate && startDate > endDate) {
      setError('Start date cannot be after end date.')
      return
    }

    void loadObservationPage(0)
  }

  function handleStationChange(stationId: string) {
    contextReqSeqRef.current += 1
    obsReqSeqRef.current += 1
    setSelectedStationId(stationId)
    setStartDate('')
    setEndDate('')
    setOffset(0)
    setObservations(null)
    setHybridSeries(null)
    setCwcLatest(null)
    setKwdDetails(null)
    setError('')
  }

  // Strictly verify fetched records belong to the currently selected station.
  const activeCwcLatest = useMemo(
    () =>
      selectedStation &&
      cwcLatest &&
      cwcLatest.station_id === selectedStation.originalStationId
        ? cwcLatest
        : null,
    [selectedStation, cwcLatest],
  )
  const activeKwdDetails = useMemo(
    () =>
      selectedStation &&
      kwdDetails &&
      kwdDetails.station_id === selectedStation.originalStationId
        ? kwdDetails
        : null,
    [selectedStation, kwdDetails],
  )
  const activeObservations = useMemo(
    () =>
      selectedStation &&
      observations &&
      observations.station_id === selectedStation.originalStationId
        ? observations
        : null,
    [selectedStation, observations],
  )
  const activeHybridSeries = useMemo(
    () =>
      selectedStation &&
      hybridSeries &&
      hybridSeries.station_id === selectedStation.stationId
        ? hybridSeries
        : null,
    [selectedStation, hybridSeries],
  )

  const hybridChartData = useMemo(() => {
    if (!activeHybridSeries) return []
    const appliedStart = activeHybridSeries.applied_date_range?.start ?? null
    const appliedEnd = activeHybridSeries.applied_date_range?.end ?? null
    const inRange = (ts: string) => {
      const dayPart = ts.slice(0, 10)
      if (appliedStart && dayPart < appliedStart) return false
      if (appliedEnd && dayPart > appliedEnd) return false
      return true
    }

    const byTimestamp = new Map<
      string,
      { timestamp: string; realValue: number | null; modelledValue: number | null }
    >()
    for (const row of activeHybridSeries.real_observations) {
      if (!row.timestamp || !inRange(row.timestamp)) continue
      byTimestamp.set(row.timestamp, {
        timestamp: row.timestamp,
        realValue: row.value,
        modelledValue: null,
      })
    }
    if (showModelledEstimates) {
      for (const est of activeHybridSeries.modelled_estimates) {
        if (!est.timestamp || !inRange(est.timestamp)) continue
        const existing = byTimestamp.get(est.timestamp)
        if (existing) {
          existing.modelledValue = est.estimated_value
        } else {
          byTimestamp.set(est.timestamp, {
            timestamp: est.timestamp,
            realValue: null,
            modelledValue: est.estimated_value,
          })
        }
      }
    }
    return [...byTimestamp.values()].sort((a, b) =>
      a.timestamp.localeCompare(b.timestamp),
    )
  }, [activeHybridSeries, showModelledEstimates])

  const chartHasObserved = useMemo(
    () => hybridChartData.some((pt) => pt.realValue !== null),
    [hybridChartData],
  )
  const chartHasEstimated = useMemo(
    () => hybridChartData.some((pt) => pt.modelledValue !== null),
    [hybridChartData],
  )

  function formatReading(observation: IndiaObservation) {
    if (observation.numeric_reading !== undefined &&
        observation.numeric_reading !== null) {
      return observation.numeric_reading.toLocaleString('en-IN', {
        maximumFractionDigits: 4,
      })
    }

    if (observation.discharge !== undefined &&
        observation.discharge !== null) {
      return observation.discharge.toLocaleString('en-IN', {
        maximumFractionDigits: 4,
      })
    }

    return observation.raw_reading ?? 'Unavailable'
  }

  function formatTimestamp(timestamp: string) {
    const date = parseObservationTimestamp(timestamp)

    if (!date) return timestamp

    return date.toLocaleString('en-IN', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    })
  }

  function qualityColor(flag: string | null) {
    if (!flag) return '#e6bd75'
    if (flag.includes('REVIEW')) return '#e6bd75'
    if (flag.includes('UNVERIFIED')) return '#e6bd75'
    if (flag.includes('POSITIVE')) return '#e6bd75'
    return '#e6bd75'
  }

  function readingStatusLabel(observation: IndiaObservation) {
    return formatQualityLabel(observation.quality_flag, observation.reading_status)
  }

  const inputStyle: CSSProperties = {
    width: '100%',
    padding: '12px 13px',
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
    marginBottom: '8px',
    color: '#b7c9be',
    fontSize: '11px',
    fontWeight: 600,
  }

  const cardStyle: CSSProperties = {
    padding: '17px',
    background: '#0b1913',
    border: '1px solid rgba(255,255,255,0.08)',
    borderRadius: '10px',
    minWidth: 0,
  }

  const sourceName =
    selectedStation?.source === 'CWC'
      ? `${selectedStation.agency} · historical ${selectedStation.measurementType === 'DISCHARGE' ? 'river discharge' : 'river water level'}`
      : 'Karnataka Water Department · historical river discharge'

  const measurementName =
    selectedStation?.measurementType === 'WATER_LEVEL'
      ? 'Water level'
      : 'River discharge'

  const measurementUnit =
    selectedStation?.measurementType === 'DISCHARGE'
      ? 'm³/s'
      : 'Original source unit/reference not yet verified'

  return (
    <main className="dashboard" style={{ paddingBottom: '48px' }}>
      <TopNavHeader
        currentPage="hydrology"
        onNavigate={onNavigate}
        onLogout={onLogout}
        backendStatus={backendStatus}
        breadcrumb="FLOODCAST / MONITORING OVERVIEW"
      />

      <section style={{ maxWidth: '1360px', margin: '10px auto 0' }}>
        <div
          style={{
            color: '#00ff9d',
            fontSize: '11px',
            fontWeight: 700,
            letterSpacing: '2px',
            marginBottom: '12px',
          }}
        >
          MONITORING OVERVIEW · HYDROLOGICAL INTELLIGENCE / 02
        </div>

        <h1
          style={{
            fontSize: 'clamp(26px, 3.8vw, 38px)',
            margin: '0 0 10px',
            color: '#f0f7f2',
          }}
        >
          Monitoring <span style={{ color: '#00ff9d' }}>Overview.</span>
        </h1>

        <p
          style={{
            color: '#91a69a',
            fontSize: '13px',
            lineHeight: 1.75,
            maxWidth: '780px',
            marginBottom: '26px',
          }}
        >
          Inspect station-level CWC water levels, KWD discharge time series,
          estimated gap-fill records, IMD 0.25° rainfall alignment, and basin-level
          hydrological provenance across India.
        </p>

        {/* DATASET OVERVIEW */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
            gap: '13px',
            marginBottom: '28px',
          }}
        >
          <div style={cardStyle}>
            <Database color="#00ff9d" size={19} />
            <div style={{ color: '#82968c', fontSize: '10px', marginTop: '12px' }}>
              CWC &amp; STATE PARTNER DATASET
            </div>
            <div style={{ fontSize: '22px', fontWeight: 800, marginTop: '5px' }}>
              {cwcSummary
                ? cwcSummary.observations.toLocaleString('en-IN')
                : summaryError
                  ? 'Unavailable'
                  : '...'}
            </div>
            <small style={{ color: '#82968c' }}>
              {cwcSummary
                ? `${cwcSummary.stations} stations · WL + Q · ${formatFreshnessLabel(cwcSummary.freshness)}`
                : 'Central Water Commission & State Partner historical records'}
            </small>
          </div>

          <div style={cardStyle}>
            <Waves color="#00ff9d" size={19} />
            <div style={{ color: '#82968c', fontSize: '10px', marginTop: '12px' }}>
              KWD DISCHARGE DATASET
            </div>
            <div style={{ fontSize: '22px', fontWeight: 800, marginTop: '5px' }}>
              {kwdSummary
                ? kwdSummary.canonical_observations.toLocaleString('en-IN')
                : summaryError
                  ? 'Unavailable'
                  : '...'}
            </div>
            <small style={{ color: '#82968c' }}>
              {kwdSummary
                ? `${kwdSummary.stations} stations · ${kwdSummary.conflicting_timestamps.toLocaleString('en-IN')} review items · ${formatFreshnessLabel(kwdSummary.freshness)}`
                : 'Karnataka Water Department discharge records'}
            </small>
          </div>

          <div style={cardStyle}>
            <MapPin color="#00ff9d" size={19} />
            <div style={{ color: '#82968c', fontSize: '10px', marginTop: '12px' }}>
              AVAILABLE STATIONS
            </div>
            <div style={{ fontSize: '22px', fontWeight: 800, marginTop: '5px' }}>
              {loadingStations
                ? '...'
                : stationError
                  ? 'Unavailable'
                  : stations.length.toLocaleString('en-IN')}
            </div>
            <small style={{ color: '#82968c' }}>
              Combined CWC, State Partner &amp; KWD catalogue
            </small>
          </div>

          <div style={cardStyle}>
            <Activity color="#e6bd75" size={19} />
            <div style={{ color: '#82968c', fontSize: '10px', marginTop: '12px' }}>
              FORECAST STATUS
            </div>
            <div style={{ fontSize: '18px', fontWeight: 800, marginTop: '8px', color: '#e6bd75' }}>
              {predictionGate
                ? 'Research Preview'
                : predictionGateError
                  ? 'Data unavailable'
                  : '...'}
            </div>
            <small style={{ color: '#82968c' }}>
              Experimental flood scenario analysis in Flood Prediction
            </small>
          </div>
        </div>

        {basinOverview && (
          <div
            style={{
              marginBottom: '22px',
              padding: '18px 20px',
              background: '#07130e',
              border: '1px solid rgba(0,255,157,0.2)',
              borderRadius: '14px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
              <div>
                <div style={{ color: '#00ff9d', fontSize: '10px', fontWeight: 700, letterSpacing: '1.5px' }}>
                  BASIN INTELLIGENCE · {basinOverview.basin.name.toUpperCase()}
                </div>
                <div style={{ fontSize: '13px', color: '#d8e9e0', marginTop: '6px' }}>
                  Area: <strong>{basinOverview.basin.area_sqkm ? `${Math.round(basinOverview.basin.area_sqkm).toLocaleString('en-IN')} km²` : 'N/A'}</strong> ·
                  Stations: <strong>{basinOverview.stations.cwc_count} CWC</strong> / <strong>{basinOverview.stations.kwd_count} KWD</strong> ·
                  {basinOverview.imd_rainfall_2024.period_label ?? `${basinOverview.imd_rainfall_2024.year ?? 2024} Monsoon`} Rainfall ({basinOverview.imd_rainfall_2024.classification ?? 'Observed'}):{' '}
                  <strong>
                    {basinOverview.imd_rainfall_2024.mean_rainfall_mm != null
                      ? `${basinOverview.imd_rainfall_2024.mean_rainfall_mm} mm`
                      : 'Unavailable'}
                  </strong>
                </div>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('prediction')}
                style={{
                  padding: '9px 14px',
                  borderRadius: '8px',
                  border: 'none',
                  background: '#00ff9d',
                  color: '#031009',
                  fontSize: '11px',
                  fontWeight: 800,
                  cursor: 'pointer',
                }}
              >
                Simulate {basinOverview.basin.name} Scenario →
              </button>
            </div>
          </div>
        )}

        {/* STATION EXPLORER */}
        <div
          style={{
            padding: 'clamp(20px, 4vw, 32px)',
            background: '#07130e',
            border: '1px solid rgba(0,255,157,0.13)',
            borderRadius: '16px',
          }}
        >
          <h2
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              fontSize: '17px',
              marginTop: 0,
              marginBottom: '22px',
            }}
          >
            <Filter color="#00ff9d" size={19} />
            India station explorer
          </h2>

          <label style={labelStyle}>Search stations</label>

          <div style={{ position: 'relative', marginBottom: '18px' }}>
            <Search
              size={16}
              color="#82968c"
              style={{
                position: 'absolute',
                left: '13px',
                top: '50%',
                transform: 'translateY(-50%)',
              }}
            />
            <input
              style={{ ...inputStyle, paddingLeft: '39px' }}
              placeholder="Search station, river, district or state..."
              value={search}
              onChange={(event) => applyFilterChange({ search: event.target.value })}
            />
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
              gap: '13px',
              marginBottom: '20px',
            }}
          >
            <div>
              <label style={labelStyle}>State</label>
              <select
                style={inputStyle}
                value={selectedState}
                onChange={(event) => applyFilterChange({ state: event.target.value })}
              >
                <option value="ALL">All available states</option>
                {states.map((state) => (
                  <option key={state} value={state}>{state}</option>
                ))}
              </select>
            </div>

            <div>
              <label style={labelStyle}>River basin</label>
              <select
                style={inputStyle}
                value={selectedBasin}
                onChange={(event) => applyFilterChange({ basin: event.target.value })}
              >
                <option value="ALL">All available basins</option>
                {basins.map((basin) => (
                  <option key={basin} value={basin}>{basin}</option>
                ))}
              </select>
            </div>

            <div>
              <label style={labelStyle}>Data source</label>
              <select
                style={inputStyle}
                value={selectedSource}
                onChange={(event) => applyFilterChange({ source: event.target.value })}
              >
                <option value="ALL">All sources</option>
                <option value="CWC">Central Water Commission (CWC)</option>
                <option value="STATE_PARTNER">State Water Resources Partners</option>
                <option value="KARNATAKA_WATER_DEPARTMENT">
                  Karnataka Water Department (KWD)
                </option>
              </select>
            </div>

            <div>
              <label style={labelStyle}>Measurement</label>
              <select
                style={inputStyle}
                value={selectedMeasurement}
                onChange={(event) => applyFilterChange({ measurement: event.target.value })}
              >
                <option value="ALL">All measurements</option>
                <option value="WATER_LEVEL">Water level</option>
                <option value="DISCHARGE">Discharge</option>
              </select>
            </div>
          </div>

          <div style={{ color: '#82968c', fontSize: '11px', marginBottom: '10px' }}>
            {loadingStations
              ? 'Loading Indian station catalogue...'
              : `${filteredStations.length} matching stations`}
          </div>

          {stationError && (
            <div
              role="alert"
              style={{
                padding: '13px',
                marginBottom: '16px',
                color: '#ff9999',
                background: 'rgba(255,100,100,0.08)',
                borderRadius: '8px',
                fontSize: '12px',
              }}
            >
              <AlertCircle size={15} style={{ verticalAlign: 'middle', marginRight: '8px' }} />
              {stationError}
            </div>
          )}

          <label style={labelStyle}>Select monitoring station</label>

          <select
            style={{ ...inputStyle, cursor: 'pointer', maxWidth: '100%', textOverflow: 'ellipsis' }}
            value={selectedStation?.stationId ?? ''}
            onChange={(event) => handleStationChange(event.target.value)}
            disabled={loadingStations || filteredStations.length === 0}
          >
              {filteredStations.length === 0 ? (
              <option value="">No verified gauge stations indexed for selected filter</option>
            ) : (
              filteredStations.map((station) => (
                <option key={station.stationId} value={station.stationId}>
                  {station.name} — {station.state} — {station.agency} ({station.measurementType === 'DISCHARGE' ? 'm³/s' : 'm'})
                </option>
              ))
            )}
          </select>

          {!loadingStations && filteredStations.length === 0 && (
            <p style={{ color: '#e6bd75', fontSize: '12px', marginTop: '10px' }}>
              No verified monitoring stations are currently indexed for this filter/basin combination.
              Select &ldquo;All available basins&rdquo; or simulate catchment rainfall scenarios in Flood Prediction.
            </p>
          )}

          {/* SELECTED STATION */}
          {selectedStation && (
            <div style={{ marginTop: '25px' }}>
              <h3
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '9px',
                  fontSize: '15px',
                  marginBottom: '17px',
                }}
              >
                <MapPin color="#00ff9d" size={17} />
                Station profile
              </h3>

              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
                  gap: '12px',
                }}
              >
                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>STATION</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px', overflowWrap: 'anywhere', wordBreak: 'break-word' }}>
                    {selectedStation.name}
                  </div>
                  <small
                    title={selectedStation.stationId}
                    style={{
                      color: '#82968c',
                      display: 'block',
                      marginTop: '4px',
                      fontSize: '10px',
                      lineHeight: 1.4,
                      overflowWrap: 'anywhere',
                      wordBreak: 'break-word',
                    }}
                  >
                    {selectedStation.stationId}
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>STATE / DISTRICT</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px', overflowWrap: 'anywhere' }}>
                    {selectedStation.state}
                  </div>
                  <small style={{ color: '#82968c', display: 'block', marginTop: '4px', overflowWrap: 'anywhere' }}>
                    {selectedStation.district}
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>RIVER / BASIN</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px', overflowWrap: 'anywhere' }}>
                    {selectedStation.river}
                  </div>
                  <small style={{ color: '#82968c', display: 'block', marginTop: '4px', overflowWrap: 'anywhere' }}>
                    {selectedStation.basin}
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>MEASUREMENT</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px' }}>
                    {measurementName}
                  </div>
                  <small style={{ color: '#82968c' }}>{measurementUnit}</small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>LATEST OBSERVED READING</small>
                  <div
                    style={{
                      fontSize: '16px',
                      fontWeight: 800,
                      marginTop: '8px',
                      color:
                        selectedStation.source === 'CWC'
                          ? activeCwcLatest?.observation?.numeric_reading != null
                            ? '#e6bd75'
                            : '#91a69a'
                          : activeKwdDetails?.latest_value != null
                            ? '#00ff9d'
                            : '#91a69a',
                    }}
                  >
                    {selectedStation.source === 'CWC'
                      ? cwcLatestLoading
                        ? 'Loading...'
                        : activeCwcLatest?.observation?.numeric_reading != null
                          ? selectedStation.measurementType === 'DISCHARGE'
                            ? `${activeCwcLatest.observation.numeric_reading.toFixed(2)} m³/s`
                            : `${activeCwcLatest.observation.numeric_reading.toFixed(3)} m`
                          : 'No verified observation available'
                      : kwdDetailsLoading
                        ? 'Loading...'
                        : activeKwdDetails?.latest_value != null
                          ? `${activeKwdDetails.latest_value.toFixed(2)} m³/s`
                          : 'No verified observation available'}
                  </div>
                  <small style={{ color: '#82968c' }}>
                    {selectedStation.source === 'CWC'
                      ? activeCwcLatest?.latest_observation
                        ? `${formatTimestamp(activeCwcLatest.latest_observation)} · ${formatFreshnessLabel(activeCwcLatest.freshness)}`
                        : 'Historical observation'
                      : activeKwdDetails?.latest_observation
                        ? `${formatTimestamp(activeKwdDetails.latest_observation)} · ${formatFreshnessLabel(activeKwdDetails.freshness)}`
                        : 'Karnataka Water Dept'}
                  </small>
                </div>
              </div>

              <div
                style={{
                  marginTop: '13px',
                  padding: '14px',
                  background: 'rgba(0,255,157,0.04)',
                  borderRadius: '9px',
                  color: '#a9bbb0',
                  fontSize: '12px',
                  lineHeight: 1.9,
                }}
              >
                <div>Data agency: {sourceName}</div>
                <div>
                  Coordinates: {selectedStation.latitude.toFixed(5)},{' '}
                  {selectedStation.longitude.toFixed(5)}
                </div>
                <details style={{ marginTop: '8px', fontSize: '11px', color: '#8fa69b' }}>
                  <summary style={{ cursor: 'pointer', color: '#a9bbb0', fontWeight: 600 }}>
                    Technical provenance &amp; data details
                  </summary>
                  <div style={{ marginTop: '6px', lineHeight: 1.8 }}>
                    <div>Station type: {selectedStation.stationType}</div>
                    <div>Data status: {selectedStation.status}</div>
                    {selectedStation.basinAssignmentMethod && (
                      <div>Basin assignment: {selectedStation.basinAssignmentMethod}</div>
                    )}
                    {selectedStation.qualityNotes && (
                      <div>Provenance notes: {selectedStation.qualityNotes}</div>
                    )}
                    {selectedStation.source === 'CWC' && (
                      <div style={{ color: '#e6bd75' }}>
                        Historical agency archive · measurement convention pending verification
                      </div>
                    )}
                    {selectedStation.source === 'KARNATAKA_WATER_DEPARTMENT' && (
                      <div>
                        {kwdDetailsLoading
                          ? 'Checking KWD station availability...'
                          : activeKwdDetails
                            ? `Metadata: ${activeKwdDetails.station_metadata} · Availability: ${activeKwdDetails.observation_availability} · Status: ${formatFreshnessLabel(activeKwdDetails.freshness)}`
                            : 'KWD availability status unavailable'}
                      </div>
                    )}
                  </div>
                </details>
              </div>
            </div>
          )}

          {/* DATE FILTERS */}
          <form onSubmit={handleSubmit} style={{ marginTop: '28px' }}>
            <h3
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '9px',
                fontSize: '15px',
                marginBottom: '17px',
              }}
            >
              <CalendarDays color="#00ff9d" size={17} />
              Historical observation filters
            </h3>

            {activeObservations?.station_actual_period?.start && (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '12px', fontSize: '11px', color: '#91a69a' }}>
                <span>
                  Available archive window:{' '}
                  <strong style={{ color: '#d8e9e0' }}>
                    {activeObservations.station_actual_period.start.slice(0, 10)}
                  </strong>{' '}
                  to{' '}
                  <strong style={{ color: '#d8e9e0' }}>
                    {activeObservations.station_actual_period.end?.slice(0, 10) ?? 'Latest'}
                  </strong>
                </span>
                {(startDate || endDate) && (
                  <button
                    type="button"
                    onClick={() => {
                      setStartDate('')
                      setEndDate('')
                      void loadObservationPage(0, '', '')
                    }}
                    style={{
                      padding: '5px 10px',
                      borderRadius: '6px',
                      border: '1px solid rgba(0,255,157,0.3)',
                      background: 'rgba(0,255,157,0.08)',
                      color: '#00ff9d',
                      fontSize: '10px',
                      fontWeight: 700,
                      cursor: 'pointer',
                    }}
                  >
                    Reset to full archive window
                  </button>
                )}
              </div>
            )}

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
                gap: '13px',
                marginBottom: '18px',
              }}
            >
              <div>
                <label style={labelStyle}>Start date</label>
                <input
                  type="date"
                  style={inputStyle}
                  value={startDate}
                  onChange={(event) => setStartDate(event.target.value)}
                />
              </div>

              <div>
                <label style={labelStyle}>End date</label>
                <input
                  type="date"
                  style={inputStyle}
                  value={endDate}
                  onChange={(event) => setEndDate(event.target.value)}
                />
              </div>
            </div>

            {error && (
              <div
                role="alert"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '9px',
                  padding: '13px',
                  marginBottom: '17px',
                  borderRadius: '8px',
                  background: 'rgba(255,100,100,0.08)',
                  color: '#ff9999',
                  fontSize: '12px',
                }}
              >
                <AlertCircle size={16} />
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={!selectedStation || loadingObservations}
              style={{
                width: '100%',
                padding: '15px',
                border: 'none',
                borderRadius: '8px',
                background:
                  !selectedStation || loadingObservations
                    ? '#527765'
                    : '#00ff9d',
                color: '#031009',
                fontSize: '13px',
                fontWeight: 800,
                letterSpacing: '0.5px',
                cursor:
                  !selectedStation || loadingObservations
                    ? 'not-allowed'
                    : 'pointer',
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                gap: '10px',
              }}
            >
              {loadingObservations ? (
                <>
                  <Loader2 size={17} className="animate-spin" />
                  LOADING OBSERVATIONS...
                </>
              ) : (
                <>
                  <Activity size={17} />
                  LOAD HISTORICAL OBSERVATIONS
                </>
              )}
            </button>
          </form>
        </div>

        {/* OBSERVATION RESULTS */}
        {activeObservations && selectedStation && (
          <section
            style={{
              marginTop: '25px',
              padding: 'clamp(18px, 4vw, 28px)',
              background: '#07130e',
              border: '1px solid rgba(0,255,157,0.2)',
              borderRadius: '16px',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '9px',
                color: '#00ff9d',
                fontSize: '11px',
                fontWeight: 700,
                letterSpacing: '2px',
              }}
            >
              <Database size={17} />
              HISTORICAL DATA / 03
            </div>

            <h2 style={{ fontSize: '21px', marginTop: '12px' }}>
              {selectedStation.name} observations
            </h2>

            <p style={{ color: '#91a69a', fontSize: '12px', lineHeight: 1.8 }}>
              {activeObservations.data_source} ·{' '}
              {activeObservations.total_records.toLocaleString('en-IN')} matching records ·{' '}
              Status: {formatFreshnessLabel(activeObservations.freshness)}
            </p>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
                gap: '12px',
                margin: '20px 0',
              }}
            >
              <div style={cardStyle}>
                <Droplets color="#00ff9d" size={18} />
                <small style={{ display: 'block', color: '#82968c', marginTop: '10px' }}>
                  MEASUREMENT
                </small>
                <strong>{measurementName}</strong>
              </div>

              <div style={cardStyle}>
                <Gauge color="#00ff9d" size={18} />
                <small style={{ display: 'block', color: '#82968c', marginTop: '10px' }}>
                  DISPLAY UNIT
                </small>
                <strong>
                  {activeObservations.unit || (
                    selectedStation.measurementType === 'DISCHARGE'
                      ? 'm³/s'
                      : 'Unverified'
                  )}
                </strong>
              </div>

              <div style={cardStyle}>
                <Activity color="#00ff9d" size={18} />
                <small style={{ display: 'block', color: '#82968c', marginTop: '10px' }}>
                  CURRENT PAGE
                </small>
                <strong>
                  {activeObservations.observations.length.toLocaleString('en-IN')} records
                </strong>
              </div>
            </div>

            {activeHybridSeries && (chartHasObserved || (showModelledEstimates && chartHasEstimated)) ? (
              <div
                style={{
                  marginBottom: '20px',
                  padding: '16px',
                  background: '#0b1913',
                  border: '1px solid rgba(255,255,255,0.08)',
                  borderRadius: '10px',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '10px',
                    marginBottom: '10px',
                  }}
                >
                  <div>
                    <strong style={{ fontSize: '13px' }}>
                      {chartHasObserved
                        ? 'Observed series & separate Estimated gap-fill overlay'
                        : 'Estimated regional donor series (no direct Observed records in selected range)'}
                    </strong>
                    <div style={{ color: '#82968c', fontSize: '11px', marginTop: '3px' }}>
                      Observed records in view: {activeHybridSeries.provenance_summary.valid_real_count} ·
                      Missing/flagged: {activeHybridSeries.provenance_summary.missing_or_flagged_count} ·
                      Estimated points in range: {activeHybridSeries.provenance_summary.modelled_estimate_count} (
                      {activeHybridSeries.provenance_summary.modelled_status})
                    </div>
                  </div>

                  <label style={{ display: 'inline-flex', alignItems: 'center', gap: '7px', fontSize: '11px', color: '#e6bd75', cursor: 'pointer' }}>
                    <input
                      type="checkbox"
                      checked={showModelledEstimates}
                      onChange={(e) => setShowModelledEstimates(e.target.checked)}
                    />
                    Overlay Estimated gap points
                  </label>
                </div>

                <div style={{ width: '100%', height: '240px' }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={hybridChartData}>
                      <CartesianGrid stroke="rgba(255,255,255,0.06)" strokeDasharray="3 3" />
                      <XAxis dataKey="timestamp" hide />
                      <YAxis stroke="#82968c" fontSize={11} />
                      <Tooltip
                        contentStyle={{
                          background: '#07130e',
                          border: '1px solid rgba(0,255,157,0.25)',
                          borderRadius: '8px',
                          fontSize: '11px',
                          color: '#e0eee6',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '11px' }} />
                      {chartHasObserved && (
                        <Line
                          type="monotone"
                          dataKey="realValue"
                          name={`Observed (${activeHybridSeries.unit})`}
                          stroke="#00ff9d"
                          strokeWidth={2}
                          dot={false}
                          connectNulls={false}
                        />
                      )}
                      {showModelledEstimates && chartHasEstimated && (
                        <Line
                          type="monotone"
                          dataKey="modelledValue"
                          name={`Estimated (${activeHybridSeries.unit})`}
                          stroke="#e6bd75"
                          strokeDasharray="4 4"
                          strokeWidth={2}
                          dot={{ r: 3 }}
                          connectNulls={false}
                        />
                      )}
                    </LineChart>
                  </ResponsiveContainer>
                </div>

                {activeHybridSeries.provenance_summary.modelled_method && (
                  <p style={{ color: '#91a69a', fontSize: '10px', margin: '8px 0 0', lineHeight: 1.5 }}>
                    Method: {activeHybridSeries.provenance_summary.modelled_method}
                  </p>
                )}
              </div>
            ) : (
              <div
                style={{
                  marginBottom: '20px',
                  padding: '16px',
                  background: '#0b1913',
                  border: '1px solid rgba(255,255,255,0.08)',
                  borderRadius: '10px',
                  color: '#91a69a',
                  fontSize: '12px',
                }}
              >
                {activeObservations.observations.length > 0 && !showModelledEstimates
                  ? 'Observed records loaded in table below; Estimated overlay is toggled off.'
                  : 'No Observed or Estimated series found inside the selected date range.'}
              </div>
            )}

            <div
              style={{
                overflowX: 'auto',
                border: '1px solid rgba(255,255,255,0.08)',
                borderRadius: '9px',
              }}
            >
              <table
                style={{
                  width: '100%',
                  borderCollapse: 'collapse',
                  fontSize: '12px',
                  minWidth: '600px',
                  textAlign: 'left',
                }}
              >
                <thead>
                  <tr style={{ background: '#0b1913', color: '#91a69a' }}>
                    {['Timestamp', 'Recorded value', 'Quality flag', 'Source count'].map((heading) => (
                      <th key={heading} style={{ padding: '13px', fontWeight: 600 }}>
                        {heading}
                      </th>
                    ))}
                  </tr>
                </thead>

                <tbody>
                  {activeObservations.observations.map((observation, index) => (
                    <tr
                      key={`${observation.timestamp}-${observation.source_row ?? index}`}
                      style={{ borderTop: '1px solid rgba(255,255,255,0.07)' }}
                    >
                      <td style={{ padding: '13px', color: '#c8d7ce' }}>
                        {formatTimestamp(observation.timestamp)}
                      </td>

                      <td style={{ padding: '13px', color: '#e6bd75', fontWeight: 700 }}>
                        {formatReading(observation)}
                      </td>

                      <td style={{ padding: '13px' }}>
                        <span
                          title={observation.quality_flag ?? undefined}
                          style={{
                            color: qualityColor(observation.quality_flag),
                            fontWeight: 700,
                            display: 'block',
                          }}
                        >
                          {readingStatusLabel(observation)}
                        </span>
                      </td>

                      <td style={{ padding: '13px', color: '#a9bbb0' }}>
                        {observation.source_count ?? '—'}
                      </td>
                    </tr>
                  ))}

                  {activeObservations.observations.length === 0 && (
                    <tr>
                      <td
                        colSpan={4}
                        style={{
                          padding: '25px',
                          textAlign: 'center',
                          color: '#82968c',
                        }}
                      >
                        No direct Observed records found for this date range
                        {showModelledEstimates && chartHasEstimated
                          ? ' (see separate Estimated regional donor series plotted above).'
                          : '.'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                flexWrap: 'wrap',
                gap: '12px',
                marginTop: '17px',
              }}
            >
              <small style={{ color: '#82968c' }}>
                Showing {activeObservations.total_records === 0 ? 0 : offset + 1}–{Math.min(offset + activeObservations.observations.length, activeObservations.total_records)} of {activeObservations.total_records.toLocaleString('en-IN')}
              </small>

              <div style={{ display: 'flex', gap: '9px' }}>
                <button
                  type="button"
                  disabled={offset === 0 || loadingObservations}
                  onClick={() => loadObservationPage(Math.max(0, offset - PAGE_SIZE))}
                  style={{
                    ...inputStyle,
                    width: 'auto',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    cursor: offset === 0 ? 'not-allowed' : 'pointer',
                    opacity: offset === 0 ? 0.5 : 1,
                  }}
                >
                  <ChevronLeft size={15} />
                  Previous
                </button>

                <button
                  type="button"
                  disabled={
                    offset + activeObservations.observations.length >= activeObservations.total_records ||
                    loadingObservations
                  }
                  onClick={() => loadObservationPage(offset + PAGE_SIZE)}
                  style={{
                    ...inputStyle,
                    width: 'auto',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '6px',
                    cursor: 'pointer',
                  }}
                >
                  Next
                  <ChevronRight size={15} />
                </button>
              </div>
            </div>

            <div
              style={{
                marginTop: '19px',
                padding: '15px',
                background: 'rgba(230,189,117,0.06)',
                border: '1px solid rgba(230,189,117,0.18)',
                borderRadius: '9px',
                color: '#c5b99f',
                fontSize: '11px',
                lineHeight: 1.8,
              }}
            >
              <ShieldCheck size={16} style={{ verticalAlign: 'middle', marginRight: '8px' }} />
              Quality flags are displayed as supplied by the source dataset.
              Review flags do not mean the observation has been corrected or
              independently verified. Original readings and timestamps are
              preserved.
            </div>
          </section>
        )}

        {/* EXPERIMENTAL PACHEGAON PERSISTENCE FORECAST */}
        <section
          style={{
            marginTop: '25px',
            padding: '22px',
            background: '#07130e',
            border: '1px solid rgba(230,189,117,0.22)',
            borderRadius: '14px',
          }}
        >
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: '10px',
            }}
          >
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                color: '#e6bd75',
                fontSize: '11px',
                fontWeight: 700,
                letterSpacing: '1.5px',
              }}
            >
              <FlaskConical size={18} />
              PACHEGAON EXPERIMENTAL BASELINE
            </div>

            <span
              style={{
                fontSize: '10px',
                fontWeight: 700,
                padding: '5px 10px',
                borderRadius: '6px',
                background: 'rgba(230,189,117,0.10)',
                color: '#e6bd75',
              }}
            >
              NOT FOR FLOOD WARNINGS
            </span>
          </div>

          <h3 style={{ fontSize: '17px', marginBottom: '10px' }}>
            Godavari · Pachegaon persistence forecast status
          </h3>

          {pachegaonForecastLoading && (
            <p style={{ color: '#91a69a', fontSize: '12px' }}>
              Checking /api/experimental/pachegaon/forecast...
            </p>
          )}

          {pachegaonForecastError && (
            <div
              role="alert"
              style={{
                padding: '12px',
                borderRadius: '8px',
                background: 'rgba(255,100,100,0.08)',
                color: '#ff9999',
                fontSize: '12px',
              }}
            >
              {pachegaonForecastError}
            </div>
          )}

          {!pachegaonForecastLoading && pachegaonForecast && (
            <>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
                  gap: '12px',
                  marginTop: '14px',
                }}
              >
                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>STATUS / FRESHNESS</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '7px', color: '#e6bd75' }}>
                    {pachegaonForecast.status.toUpperCase()} ({pachegaonForecast.data_freshness})
                  </div>
                  <small style={{ color: '#82968c' }}>{pachegaonForecast.forecast_method}</small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>LATEST ELIGIBLE LEVEL</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '7px' }}>
                    {pachegaonForecast.latest_observed_water_level != null
                      ? pachegaonForecast.latest_observed_water_level.toFixed(3)
                      : 'Unavailable'}
                  </div>
                  <small style={{ color: '#82968c' }}>
                    {pachegaonForecast.latest_observation_timestamp
                      ? formatTimestamp(pachegaonForecast.latest_observation_timestamp)
                      : 'No eligible timestamp'}
                  </small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>CONVENTION / VALIDATION</small>
                  <div style={{ fontSize: '14px', fontWeight: 700, marginTop: '7px', color: '#e6bd75' }}>
                    {pachegaonForecast.measurement_convention_status}
                  </div>
                  <small style={{ color: '#82968c' }}>
                    Flood decisions: {pachegaonForecast.validated_for_flood_decisions ? 'yes' : 'false'}
                  </small>
                </div>
              </div>

              {pachegaonForecast.reason && (
                <p style={{ color: '#e6bd75', fontSize: '12px', marginTop: '14px', lineHeight: 1.6 }}>
                  Status reason: {pachegaonForecast.reason}
                </p>
              )}

              {pachegaonForecast.forecasts.length > 0 && (
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
                    gap: '10px',
                    marginTop: '14px',
                  }}
                >
                  {pachegaonForecast.forecasts.map((item) => (
                    <div key={item.horizon} style={cardStyle}>
                      <small style={{ color: '#82968c' }}>HORIZON {item.horizon}</small>
                      <div style={{ fontSize: '16px', fontWeight: 700, marginTop: '6px' }}>
                        {item.forecast_water_level.toFixed(3)}
                      </div>
                      <small style={{ color: '#82968c' }}>
                        {formatTimestamp(item.forecast_timestamp)} · {item.uncertainty}
                      </small>
                    </div>
                  ))}
                </div>
              )}

              <ul style={{ margin: '14px 0 0', paddingLeft: '18px', color: '#91a69a', fontSize: '11px', lineHeight: 1.8 }}>
                {pachegaonForecast.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </>
          )}
        </section>

        {/* IMD DAILY GRIDDED RAINFALL EXPLORER */}
        <section
          style={{
            marginTop: '25px',
            padding: '22px',
            background: '#07130e',
            border: '1px solid rgba(56,189,248,0.22)',
            borderRadius: '14px',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '10px',
              color: '#38bdf8',
              fontSize: '11px',
              fontWeight: 700,
              letterSpacing: '1.5px',
            }}
          >
            <CloudRain size={18} />
            IMD DAILY GRIDDED RAINFALL (2024)
          </div>

          <h3 style={{ fontSize: '17px', marginBottom: '8px' }}>
            Pachegaon nearest 0.25° IMD grid point lookup
          </h3>

          <p style={{ color: '#91a69a', fontSize: '12px', lineHeight: 1.7, marginTop: 0 }}>
            Queries <code>/api/experimental/pachegaon/rainfall</code> for exact daily
            alignment. This represents the nearest 0.25° IMD grid cell (19.50° N,
            74.75° E), <strong>not</strong> a Pachegaon rain-gauge observation, and is
            not used in forecasts.
          </p>

          <div
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: '10px',
              alignItems: 'flex-end',
              marginTop: '14px',
            }}
          >
            <div>
              <label style={labelStyle}>Calendar date (2024 coverage)</label>
              <input
                type="date"
                style={{ ...inputStyle, width: '190px' }}
                value={imdDate}
                onChange={(event) => setImdDate(event.target.value)}
              />
            </div>

            <button
              type="button"
              onClick={() => void handleImdLookup(imdDate)}
              disabled={imdRainfallLoading}
              style={{
                padding: '12px 16px',
                borderRadius: '8px',
                border: 'none',
                background: '#38bdf8',
                color: '#031009',
                fontWeight: 800,
                fontSize: '12px',
                cursor: imdRainfallLoading ? 'wait' : 'pointer',
              }}
            >
              {imdRainfallLoading ? 'Loading...' : 'Query IMD Grid'}
            </button>

            {['2024-07-15', '2024-06-01', '2024-08-15', '2026-03-01'].map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => {
                  setImdDate(preset)
                  void handleImdLookup(preset)
                }}
                style={{
                  padding: '11px 12px',
                  borderRadius: '8px',
                  border: '1px solid rgba(255,255,255,0.12)',
                  background: '#0b1913',
                  color: '#c8d7ce',
                  fontSize: '11px',
                  cursor: 'pointer',
                }}
              >
                {preset}
              </button>
            ))}
          </div>

          {imdRainfallError && (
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
              {imdRainfallError}
            </div>
          )}

          {!imdRainfallLoading && imdRainfall && (
            <div
              style={{
                marginTop: '16px',
                padding: '15px',
                background: '#0b1913',
                border: '1px solid rgba(255,255,255,0.08)',
                borderRadius: '10px',
                fontSize: '12px',
                lineHeight: 1.8,
              }}
            >
              <div>
                Status:{' '}
                <strong
                  style={{
                    color: imdRainfall.status === 'available' ? '#38bdf8' : '#e6bd75',
                  }}
                >
                  {imdRainfall.status.toUpperCase()}
                </strong>{' '}
                · Spatial coverage: {imdRainfall.spatial_coverage} · Used in forecast:{' '}
                {imdRainfall.used_in_forecast ? 'true' : 'false'}
              </div>

              {imdRainfall.status === 'available' && imdRainfall.observations[0] ? (
                <>
                  <div>
                    Observed grid rainfall:{' '}
                    <strong style={{ color: '#00ff9d' }}>
                      {imdRainfall.observations[0].rainfall_mm} {imdRainfall.observations[0].unit}
                    </strong>{' '}
                    on {imdRainfall.observations[0].timestamp}
                  </div>
                  <div style={{ color: '#91a69a', fontSize: '11px' }}>
                    Grid ID: {imdRainfall.observations[0].grid_station_id} (
                    {imdRainfall.observations[0].latitude}, {imdRainfall.observations[0].longitude}) ·
                    Quality: {imdRainfall.observations[0].quality_status} · Validation:{' '}
                    {imdRainfall.observations[0].validation_status}
                  </div>
                  <div style={{ color: '#e6bd75', fontSize: '11px', marginTop: '6px' }}>
                    {imdRainfall.alignment} · Source: {imdRainfall.source}
                  </div>
                </>
              ) : (
                <div style={{ color: '#e6bd75', fontSize: '11px', marginTop: '6px' }}>
                  {imdRainfall.reason}
                  {imdRainfall.coverage ? ` (Coverage: ${imdRainfall.coverage})` : ''}
                </div>
              )}
            </div>
          )}
        </section>

        {/* HYBRID DATA PROVENANCE & SCENARIO SIMULATOR LINK */}
        <section
          style={{
            marginTop: '25px',
            padding: '22px',
            background: '#07130e',
            border: '1px solid rgba(0,255,157,0.16)',
            borderRadius: '14px',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '16px',
          }}
        >
          <div style={{ maxWidth: '720px' }}>
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                color: '#00ff9d',
                fontSize: '11px',
                fontWeight: 700,
                letterSpacing: '1.5px',
              }}
            >
              <Database size={18} />
              DATA PROVENANCE &amp; SCENARIO FORECASTING
            </div>

            <h3 style={{ fontSize: '17px', margin: '10px 0 8px' }}>
              Observed records, Estimated gap fills, and Scenario Forecasts
            </h3>

            <p style={{ color: '#91a69a', fontSize: '12px', lineHeight: 1.8, margin: 0 }}>
              FloodCast keeps Observed agency telemetry (CWC, KWD, IMD 0.25° grid),
              Estimated gap-fill records, and Scenario Forecasts strictly separated.
              Open Flood Prediction to run basin-level simulations and compare scenarios.
            </p>
          </div>

          <button
            type="button"
            onClick={() => onNavigate('prediction')}
            style={{
              padding: '12px 18px',
              borderRadius: '8px',
              border: 'none',
              background: '#00ff9d',
              color: '#031009',
              fontWeight: 800,
              fontSize: '12px',
              cursor: 'pointer',
              whiteSpace: 'nowrap',
            }}
          >
            OPEN FLOOD PREDICTION →
          </button>
        </section>

        {/* METHODOLOGY & SAFETY GATE DETAILS (COLLAPSIBLE) */}
        <details
          style={{
            marginTop: '20px',
            padding: '18px 22px',
            background: '#07130e',
            border: '1px solid rgba(0,255,157,0.13)',
            borderRadius: '14px',
          }}
        >
          <summary
            style={{
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              fontSize: '14px',
              fontWeight: 700,
              color: '#d8e9e0',
            }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
              <BrainCircuit size={17} color="#00ff9d" />
              Forecast status &amp; data methodology
            </span>
            <span style={{ fontSize: '10px', color: '#e6bd75' }}>
              RESEARCH PREVIEW
            </span>
          </summary>

          <div style={{ marginTop: '12px', color: '#91a69a', fontSize: '12px', lineHeight: 1.8 }}>
            <p style={{ margin: '0 0 8px' }}>
              {predictionGate
                ? `Production /api/predictions/ returns HTTP ${predictionGate.httpStatus} (${predictionGate.status}) — ${predictionGate.message}`
                : 'Operational flood alerts remain disabled until CWC water-level measurement conventions and official warning thresholds are verified.'}
            </p>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', color: '#e6bd75', fontSize: '11px' }}>
              <AlertCircle size={15} />
              Observed records preserve genuine zeros; missing values are never silently converted to zero.
            </div>
          </div>
        </details>

        <p
          style={{
            color: '#72877b',
            fontSize: '10px',
            lineHeight: 1.7,
            textAlign: 'center',
            marginTop: '25px',
          }}
        >
          Current integration covers CWC &amp; State Partner river observations across indexed
          Indian basins, Karnataka Water Department discharge records, and IMD 2019–2025 0.25°
          gridded rainfall (plus Pachegaon 2024 nearest-grid point alignment).
        </p>
      </section>
    </main>
  )
}

export default Prediction
