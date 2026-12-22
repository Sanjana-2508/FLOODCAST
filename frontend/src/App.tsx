
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import {
  AlertTriangle,
  CloudRain,
  Layers,
  MapPin,
  Search,
  Waves,
} from 'lucide-react'

import Login from './Pages/Login'
import Register from './Pages/Register'

const Prediction = lazy(() => import('./Pages/Prediction'))
const FloodPrediction = lazy(() => import('./Pages/FloodPrediction'))

import TopNavHeader, { type AppPage } from './components/TopNavHeader'
import WeatherPanel, { type HistoricalImdSummary } from './components/WeatherPanel'
import DischargePanel from './components/DischargePanel'
import FloodRiskPanel from './components/FloodRiskPanel'
import SystemHealthPanel from './components/SystemHealthPanel'

import EarthGlobe, {
  type MapLayer,
  type MonitoringStation,
  type SelectedRainfallCell,
} from './components/Globe/EarthGlobe'

import { checkBackendHealth } from './services/healthApi'
import {
  formatFreshnessLabel,
  formatQualityLabel,
  getCwcStationMonitoring,
  getIndiaBasinOverview,
  getIndiaBasinSummaries,
  getIndiaImdRainfallGrid,
  getIndianMonitoringStations,
  getKwdStationDetails,
  getKwdStationWeather,
  getProductionPredictionStatus,
  parseObservationTimestamp,
  type BasinOverviewResponse,
  type BasinSummaryItem,
  type IndiaImdGridResponse,
  type IndiaMonitoringStation,
  type KwdStationDetailsResponse,
  type KwdStationWeatherResponse,
  type ProductionPredictionGateStatus,
  type RainfallPeriod,
  type StationMonitoringResponse,
} from './services/indiaHydrologyApi'

import './styles/Dashboard.css'

type BackendStatus = 'checking' | 'connected' | 'offline'

interface Location {
  latitude: number
  longitude: number
}

interface SearchResult {
  place_id: number
  display_name: string
  lat: string
  lon: string
}

function getCwcReadingLabel(observation: {
  quality_flag: string | null
  reading_status?: string | null
} | null) {
  if (!observation) return 'Data unavailable'
  return formatQualityLabel(observation.quality_flag, observation.reading_status)
}

function formatCoordinate(
  value: number,
  type: 'latitude' | 'longitude',
) {
  const direction =
    type === 'latitude'
      ? value >= 0 ? 'N' : 'S'
      : value >= 0 ? 'E' : 'W'

  return `${Math.abs(value).toFixed(4)}° ${direction}`
}

function calculateDistance(first: Location, second: Location) {
  const earthRadius = 6371
  const toRadians = (degrees: number) => degrees * Math.PI / 180

  const latitudeDifference = toRadians(
    second.latitude - first.latitude,
  )

  const longitudeDifference = toRadians(
    second.longitude - first.longitude,
  )

  const a =
    Math.sin(latitudeDifference / 2) ** 2 +
    Math.cos(toRadians(first.latitude)) *
      Math.cos(toRadians(second.latitude)) *
      Math.sin(longitudeDifference / 2) ** 2

  return earthRadius * 2 * Math.atan2(
    Math.sqrt(a),
    Math.sqrt(1 - a),
  )
}

function formatDistance(distance: number) {
  return distance < 1
    ? `${Math.round(distance * 1000)} m`
    : `${distance.toFixed(1)} km`
}

interface DashboardSessionState {
  activeLayer: MapLayer
  selectedLocation: Location
  selectedStation: MonitoringStation | null
  selectedBasinName: string
  rainfallPeriod: RainfallPeriod
  rainfallYear: number
  rainfallDate: string
  rainfallMonth: number
  includeEstimated: boolean
  includeScenarioOverlay: boolean
  rainfallGrid: IndiaImdGridResponse | null
  basinOverview: BasinOverviewResponse | null
  selectedRainfallCell: SelectedRainfallCell | null
}

const DEFAULT_DASHBOARD_STATE: DashboardSessionState = {
  activeLayer: 'Stations',
  selectedLocation: {
    latitude: 19.5353,
    longitude: 74.8336,
  },
  selectedStation: null,
  selectedBasinName: '',
  rainfallPeriod: 'monsoon_jjas',
  rainfallYear: 2024,
  rainfallDate: '2024-07-15',
  rainfallMonth: 7,
  includeEstimated: true,
  includeScenarioOverlay: false,
  rainfallGrid: null,
  basinOverview: null,
  selectedRainfallCell: null,
}

function Dashboard({
  persisted,
  onUpdatePersisted,
  onLogout,
  onNavigate,
  onUseStation,
  onSimulateBasin,
  backendStatus,
  predictionGate,
}: {
  persisted: DashboardSessionState
  onUpdatePersisted: (
    updater: (prev: DashboardSessionState) => DashboardSessionState,
  ) => void
  onLogout: () => void
  onNavigate: (page: AppPage) => void
  onUseStation: (station: MonitoringStation, basin?: string) => void
  onSimulateBasin: (basinName: string, stationId?: string) => void
  backendStatus: BackendStatus
  predictionGate: ProductionPredictionGateStatus | null
}) {
  const [showAllNearbyStations, setShowAllNearbyStations] = useState(false)

  const {
    activeLayer,
    selectedLocation,
    selectedStation,
    selectedBasinName,
    rainfallPeriod,
    rainfallYear,
    rainfallDate,
    rainfallMonth,
    includeEstimated,
    includeScenarioOverlay,
    rainfallGrid,
    basinOverview,
    selectedRainfallCell,
  } = persisted

  const setActiveLayer = useCallback(
    (next: MapLayer) =>
      onUpdatePersisted((prev) => ({ ...prev, activeLayer: next })),
    [onUpdatePersisted],
  )
  const setSelectedLocation = useCallback(
    (next: Location) =>
      onUpdatePersisted((prev) => ({ ...prev, selectedLocation: next })),
    [onUpdatePersisted],
  )
  const setSelectedStation = useCallback(
    (next: MonitoringStation | null) =>
      onUpdatePersisted((prev) => ({ ...prev, selectedStation: next })),
    [onUpdatePersisted],
  )
  const setSelectedBasinName = useCallback(
    (next: string) =>
      onUpdatePersisted((prev) => ({ ...prev, selectedBasinName: next })),
    [onUpdatePersisted],
  )
  const setRainfallPeriod = useCallback(
    (next: RainfallPeriod) =>
      onUpdatePersisted((prev) => ({ ...prev, rainfallPeriod: next })),
    [onUpdatePersisted],
  )
  const setRainfallYear = useCallback(
    (next: number) =>
      onUpdatePersisted((prev) => ({ ...prev, rainfallYear: next })),
    [onUpdatePersisted],
  )
  const setRainfallDate = useCallback(
    (next: string) =>
      onUpdatePersisted((prev) => ({ ...prev, rainfallDate: next })),
    [onUpdatePersisted],
  )
  const setRainfallMonth = useCallback(
    (next: number) =>
      onUpdatePersisted((prev) => ({ ...prev, rainfallMonth: next })),
    [onUpdatePersisted],
  )
  const setIncludeEstimated = useCallback(
    (next: boolean) =>
      onUpdatePersisted((prev) => ({ ...prev, includeEstimated: next })),
    [onUpdatePersisted],
  )
  const setIncludeScenarioOverlay = useCallback(
    (next: boolean) =>
      onUpdatePersisted((prev) => ({ ...prev, includeScenarioOverlay: next })),
    [onUpdatePersisted],
  )
  const setRainfallGrid = useCallback(
    (next: IndiaImdGridResponse | null) =>
      onUpdatePersisted((prev) => ({ ...prev, rainfallGrid: next })),
    [onUpdatePersisted],
  )
  const setBasinOverview = useCallback(
    (next: BasinOverviewResponse | null) =>
      onUpdatePersisted((prev) => ({ ...prev, basinOverview: next })),
    [onUpdatePersisted],
  )
  const setSelectedRainfallCell = useCallback(
    (next: SelectedRainfallCell | null) =>
      onUpdatePersisted((prev) => ({ ...prev, selectedRainfallCell: next })),
    [onUpdatePersisted],
  )

  const [rainfallAssessment, setRainfallAssessment] = useState<{
    level: string
    highestRainfall: number | null
    day: string
    dateIso?: string
    available?: boolean
  } | null>(null)

  const handleRainfallSignal = useCallback((signal: {
    level: string
    highestRainfall: number | null
    day: string
    dateIso?: string
    available?: boolean
  }) => {
    setRainfallAssessment(signal)
  }, [])

  const [stations, setStations] = useState<IndiaMonitoringStation[]>([])
  const [stationsLoading, setStationsLoading] = useState(true)
  const [stationsError, setStationsError] = useState('')

  const [stationMonitoring, setStationMonitoring] =
    useState<StationMonitoringResponse | null>(null)

  const [kwdWeather, setKwdWeather] =
    useState<KwdStationWeatherResponse | null>(null)
  const [kwdDetails, setKwdDetails] =
    useState<KwdStationDetailsResponse | null>(null)

  const [monitoringLoading, setMonitoringLoading] =
    useState(false)

  const [monitoringError, setMonitoringError] = useState('')

  const [basinSummaries, setBasinSummaries] = useState<BasinSummaryItem[]>([])
  const [basinLoading, setBasinLoading] = useState(false)
  const [basinError, setBasinError] = useState('')

  const [rainfallGridLoading, setRainfallGridLoading] = useState(false)
  const [rainfallGridError, setRainfallGridError] = useState('')
  const gridRequestSeqRef = useRef(0)
  const basinRequestSeqRef = useRef(0)

  const [searchQuery, setSearchQuery] = useState('')
  const [searchResults, setSearchResults] =
    useState<SearchResult[]>([])
  const [searchLoading, setSearchLoading] = useState(false)
  const [searchError, setSearchError] = useState('')

  const [flyToLocation, setFlyToLocation] =
    useState<Location | null>(null)

  // Load basin summaries and Indian monitoring stations.
    useEffect(() => {
      let active = true

      const loadCatalogues = async () => {
        setStationsLoading(true)
        setStationsError('')
        const [stationsRes, basinsRes] = await Promise.allSettled([
          getIndianMonitoringStations(),
          getIndiaBasinSummaries(),
        ])

        if (!active) return

        if (stationsRes.status === 'fulfilled') {
          setStations(stationsRes.value)
          const initialMatch =
            stationsRes.value.find(
              (st) => st.stationId === 'CWC:GODAVARI_PACHEGAON_MAHARASHTRA_AHMADNAGAR',
            ) ?? stationsRes.value[0]
          if (initialMatch) {
            onUpdatePersisted((prev) => {
              if (prev.selectedStation) return prev
              return {
                ...prev,
                selectedStation: initialMatch,
                selectedLocation: {
                  latitude: initialMatch.latitude,
                  longitude: initialMatch.longitude,
                },
              }
            })
          }
        } else {
          setStationsError(
            stationsRes.reason instanceof Error
              ? stationsRes.reason.message
              : 'Unable to load Indian monitoring stations.',
          )
        }
        setStationsLoading(false)

        if (basinsRes.status === 'fulfilled') {
          setBasinSummaries(basinsRes.value.basins)
        }
      }

      void loadCatalogues()

      return () => {
        active = false
      }
    }, [onUpdatePersisted])

  // Load India-wide IMD gridded rainfall whenever Rainfall layer or period controls change.
  useEffect(() => {
    let active = true
    const reqId = ++gridRequestSeqRef.current

    const loadGrid = async () => {
      try {
        setRainfallGridLoading(true)
        setRainfallGridError('')
        const grid = await getIndiaImdRainfallGrid({
          period: rainfallPeriod,
          year: rainfallPeriod === 'daily' ? undefined : rainfallYear,
          observationDate: rainfallPeriod === 'daily' ? rainfallDate : undefined,
          month: rainfallPeriod === 'monthly' ? rainfallMonth : undefined,
          step: activeLayer === 'Rainfall' ? 2 : 4,
          includeEstimated,
          includeScenarioOverlay,
        })
        if (active && reqId === gridRequestSeqRef.current) {
          setRainfallGrid(grid)
        }
      } catch (err) {
        if (active && reqId === gridRequestSeqRef.current) {
          setRainfallGridError(
            err instanceof Error
              ? err.message
              : 'Unable to load IMD gridded rainfall.',
          )
        }
      } finally {
        if (active && reqId === gridRequestSeqRef.current) {
          setRainfallGridLoading(false)
        }
      }
    }

    void loadGrid()
    return () => {
      active = false
    }
  }, [activeLayer, rainfallPeriod, rainfallYear, rainfallDate, rainfallMonth, includeEstimated, includeScenarioOverlay, setRainfallGrid])

  // Load interactive basin overview whenever a basin is selected.
  useEffect(() => {
    let active = true
    const reqId = ++basinRequestSeqRef.current

    const loadBasin = async () => {
      if (!selectedBasinName) {
        setBasinOverview(null)
        setBasinError('')
        setBasinLoading(false)
        return
      }

      try {
        setBasinLoading(true)
        setBasinError('')
        const overview = await getIndiaBasinOverview(
          selectedBasinName,
          rainfallPeriod === 'annual'
            ? 'annual'
            : rainfallPeriod === 'daily'
              ? 'daily'
              : 'monsoon_jjas',
          rainfallPeriod === 'daily' ? rainfallDate : undefined,
          rainfallPeriod === 'daily' ? undefined : rainfallYear,
        )
        if (active && reqId === basinRequestSeqRef.current) {
          onUpdatePersisted((prev) => {
            const bounds = overview.basin.bounds
            if (!bounds) {
              return { ...prev, basinOverview: overview }
            }
            const inBasinIds = new Set([
              ...overview.stations.cwc.map((s) => s.station_id),
              ...overview.stations.kwd.map((s) => s.station_id),
            ])
            const currentStationInBasin =
              prev.selectedStation && inBasinIds.has(prev.selectedStation.stationId)
            if (currentStationInBasin) {
              return { ...prev, basinOverview: overview }
            }
            return {
              ...prev,
              basinOverview: overview,
              selectedStation: null,
              selectedLocation: {
                latitude: Number(((bounds.min_lat + bounds.max_lat) / 2).toFixed(4)),
                longitude: Number(((bounds.min_lon + bounds.max_lon) / 2).toFixed(4)),
              },
            }
          })
        }
      } catch (err) {
        if (active && reqId === basinRequestSeqRef.current) {
          setBasinOverview(null)
          setBasinError(
            err instanceof Error ? err.message : 'Unable to load basin details.',
          )
        }
      } finally {
        if (active && reqId === basinRequestSeqRef.current) {
          setBasinLoading(false)
        }
      }
    }

    void loadBasin()
    return () => {
      active = false
    }
  }, [selectedBasinName, rainfallPeriod, rainfallYear, rainfallDate, onUpdatePersisted, setBasinOverview])

    const handleSearch = async (
      event: FormEvent<HTMLFormElement>,
    ) => {
      event.preventDefault()

      const query = searchQuery.trim()

      if (!query) {
        setSearchError('Enter a station, city, river, or location.')
        setSearchResults([])
        return
      }

      setSearchLoading(true)
      setSearchError('')
      setSearchResults([])

      // Search FloodCast monitoring stations first.
      const normalizedQuery = query.toLowerCase()

      const stationMatch = stations.find(
        (station) =>
          station.name.toLowerCase().includes(normalizedQuery) ||
          station.stationId.toLowerCase().includes(normalizedQuery),
      )

      if (stationMatch) {
        handleStationSelect(stationMatch)
        setSearchQuery(stationMatch.name)
        setSearchLoading(false)
        return
      }

      // If no station matches, search geographic locations.
      try {
        const url = new URL(
          'https://nominatim.openstreetmap.org/search',
        )

        url.searchParams.set('format', 'jsonv2')
        url.searchParams.set('q', query)
        url.searchParams.set('limit', '5')

        const response = await fetch(url.toString())

        if (!response.ok) {
          throw new Error(
            'Location search is temporarily unavailable.',
          )
        }

        const results: SearchResult[] = await response.json()

        if (results.length === 0) {
          setSearchError(
            'No stations or locations found. Try another search.',
          )
        } else {
          setSearchResults(results)
        }
      } catch (error) {
        console.error('Location search failed:', error)

        setSearchError(
          error instanceof Error
            ? error.message
            : 'Something went wrong. Please try again.',
        )
      } finally {
        setSearchLoading(false)
      }
    }


    const handleSearchResultSelect = (result: SearchResult) => {
      const location: Location = {
        latitude: Number(result.lat),
        longitude: Number(result.lon),
      }

      setSelectedLocation(location)
      setSelectedStation(null)
      setFlyToLocation(location)
      setSearchQuery(result.display_name)
      setSearchResults([])
      setSearchError('')
    }

    const handleLocationSelect = useCallback(
      (location: Location) => {
        onUpdatePersisted((prev) => ({
          ...prev,
          selectedLocation: location,
          selectedStation: null,
        }))
        setFlyToLocation(location)
      },
      [onUpdatePersisted],
    )

    const handleStationSelect = useCallback(
      (station: MonitoringStation) => {
        const location: Location = {
          latitude: station.latitude,
          longitude: station.longitude,
        }
        onUpdatePersisted((prev) => ({
          ...prev,
          selectedStation: station,
          selectedLocation: location,
        }))
        setFlyToLocation(location)
      },
      [onUpdatePersisted],
    )

    const handleBasinSelect = useCallback(
      (basinName: string) => {
        setSelectedBasinName(basinName)
      },
      [setSelectedBasinName],
    )

    const handleRainfallCellSelect = useCallback(
      (cell: SelectedRainfallCell) => {
        setSelectedRainfallCell(cell)
      },
      [setSelectedRainfallCell],
    )

    const handleOpenSimulator = useCallback(() => {
      onSimulateBasin(selectedBasinName || 'Godavari', selectedStation?.stationId)
    }, [onSimulateBasin, selectedBasinName, selectedStation?.stationId])

    const activeStation = useMemo(
      () =>
        selectedStation &&
        selectedStation.latitude === selectedLocation.latitude &&
        selectedStation.longitude === selectedLocation.longitude
          ? selectedStation
          : null,
      [selectedStation, selectedLocation.latitude, selectedLocation.longitude],
    )

    // Load monitoring data for the selected CWC or KWD station.
  useEffect(() => {
    let active = true

    const loadMonitoring = async () => {
      if (
        !activeStation ||
        (!activeStation.stationId.startsWith('CWC:') &&
          !activeStation.stationId.startsWith('KWD:'))
      ) {
        setStationMonitoring(null)
        setKwdWeather(null)
        setKwdDetails(null)
        setMonitoringError('')
        setMonitoringLoading(false)
        return
      }

      setMonitoringLoading(true)
      setMonitoringError('')
      setStationMonitoring(null)
      setKwdWeather(null)
      setKwdDetails(null)

      try {
        if (activeStation.stationId.startsWith('CWC:')) {
          const data = await getCwcStationMonitoring(activeStation)
          if (active) setStationMonitoring(data)
        } else {
          const [details, weather] = await Promise.all([
            getKwdStationDetails(activeStation),
            getKwdStationWeather(activeStation),
          ])
          if (active) {
            setKwdDetails(details)
            setKwdWeather(weather)
          }
        }

      } catch (error) {
        if (active) {
          setMonitoringError(
            error instanceof Error
              ? error.message
              : 'Unable to load station monitoring data.',
          )
        }
      } finally {
        if (active) {
          setMonitoringLoading(false)
        }
      }
    }

    void loadMonitoring()

    return () => {
      active = false
    }
  }, [activeStation])

  const [selectedMeasurementFilter, setSelectedMeasurementFilter] = useState<'ALL' | 'WATER_LEVEL' | 'DISCHARGE'>('ALL')

  const visibleStations = useMemo(() => {
    let base = stations
    if (basinOverview) {
      const allowedIds = new Set([
        ...basinOverview.stations.cwc.map((s) => s.station_id),
        ...basinOverview.stations.kwd.map((s) => s.station_id),
      ])
      base = base.filter((s) => allowedIds.has(s.stationId))
    }
    if (selectedMeasurementFilter !== 'ALL') {
      base = base.filter((s) => s.measurementType === selectedMeasurementFilter)
    }
    return base
  }, [stations, basinOverview, selectedMeasurementFilter])

  const nearestImdCell = useMemo(() => {
    const observed = (rainfallGrid?.cells ?? []).map((c) => ({
      ...c,
      classification: 'Observed' as const,
    }))
    const estimated = (rainfallGrid?.estimated_cells ?? []).map((c) => ({
      ...c,
      classification: 'Estimated' as const,
    }))
    const candidates = observed.length > 0 ? observed : estimated
    if (candidates.length === 0) return null

    let best = candidates[0]
    let bestDist2 =
      (best.latitude - selectedLocation.latitude) ** 2 +
      (best.longitude - selectedLocation.longitude) ** 2
    for (let i = 1; i < candidates.length; i += 1) {
      const c = candidates[i]
      const d2 =
        (c.latitude - selectedLocation.latitude) ** 2 +
        (c.longitude - selectedLocation.longitude) ** 2
      if (d2 < bestDist2) {
        bestDist2 = d2
        best = c
      }
    }
    return best
  }, [rainfallGrid, selectedLocation.latitude, selectedLocation.longitude])

  const historicalImdSummary = useMemo<HistoricalImdSummary>(() => {
    const periodLabel =
      rainfallGrid?.period_label ??
      (rainfallPeriod === 'daily'
        ? rainfallDate
        : rainfallPeriod === 'monthly'
          ? `${rainfallYear}-${String(rainfallMonth).padStart(2, '0')}`
          : rainfallPeriod === 'annual'
            ? `${rainfallYear} Full Year`
            : `${rainfallYear} Monsoon (Jun–Sep)`)

    if (basinOverview) {
      const bRain = basinOverview.imd_rainfall_2024
      if (bRain.status !== 'unavailable' && bRain.mean_rainfall_mm != null) {
        return {
          available: true,
          valueMm: bRain.mean_rainfall_mm,
          classification: bRain.classification === 'Estimated' ? 'Estimated' : 'Observed',
          periodLabel: bRain.period_label ?? periodLabel,
          locationLabel: `${basinOverview.basin.name} Basin`,
          dateLabel: bRain.period_label ?? periodLabel,
          source: bRain.source ?? 'IMD 0.25° gridded rainfall',
        }
      }
      return {
        available: false,
        valueMm: null,
        classification: 'Unavailable',
        periodLabel: bRain.period_label ?? periodLabel,
        locationLabel: `${basinOverview.basin.name} Basin`,
        dateLabel: 'No mainland IMD grid cells inside basin',
        source: 'IMD 0.25° gridded rainfall',
      }
    }

    if (nearestImdCell) {
      return {
        available: true,
        valueMm: nearestImdCell.rainfall_mm,
        classification: nearestImdCell.classification,
        periodLabel,
        locationLabel: `Grid ${nearestImdCell.latitude.toFixed(2)}°N, ${nearestImdCell.longitude.toFixed(2)}°E`,
        dateLabel: periodLabel,
        source: 'IMD 0.25° gridded rainfall',
      }
    }

    if (rainfallGrid?.pachegaon_nearest_grid?.rainfall_mm != null) {
      const pach = rainfallGrid.pachegaon_nearest_grid
      return {
        available: true,
        valueMm: pach.rainfall_mm,
        classification: pach.classification === 'Estimated' ? 'Estimated' : 'Observed',
        periodLabel,
        locationLabel: `Pachegaon Grid ${pach.latitude.toFixed(2)}°N, ${pach.longitude.toFixed(2)}°E`,
        dateLabel: periodLabel,
        source: 'IMD 0.25° gridded rainfall',
      }
    }

    return {
      available: false,
      valueMm: null,
      classification: 'Unavailable',
      periodLabel,
      locationLabel: `${selectedLocation.latitude.toFixed(2)}°N, ${selectedLocation.longitude.toFixed(2)}°E`,
      dateLabel: periodLabel,
      source: 'IMD 0.25° gridded rainfall',
    }
  }, [
    basinOverview,
    nearestImdCell,
    rainfallGrid,
    rainfallPeriod,
    rainfallYear,
    rainfallDate,
    rainfallMonth,
    selectedLocation.latitude,
    selectedLocation.longitude,
  ])

  const nearbyStations = visibleStations
    .map((station) => ({
      station,
      distance: calculateDistance(selectedLocation, {
        latitude: station.latitude,
        longitude: station.longitude,
      }),
    }))
    .sort((a, b) => a.distance - b.distance)

  const cwcCount = visibleStations.filter((station) => station.sourceType === 'CWC').length
  const statePartnerCount = visibleStations.filter(
    (station) => station.sourceType === 'STATE_PARTNER',
  ).length
  const kwdCount = visibleStations.filter(
    (station) => station.sourceType === 'KWD' || station.source === 'KARNATAKA_WATER_DEPARTMENT',
  ).length
  const waterLevelCount = visibleStations.filter(
    (station) => station.measurementType === 'WATER_LEVEL',
  ).length
  const dischargeCount = visibleStations.filter(
    (station) => station.measurementType === 'DISCHARGE',
  ).length

  return (
    <main className="dashboard">
      <TopNavHeader
        currentPage="dashboard"
        onNavigate={onNavigate}
        onLogout={onLogout}
        backendStatus={backendStatus}
        breadcrumb="FLOODCAST / NATIONAL OVERVIEW"
      />

      {/* WELCOME */}
      <section className="dash-welcome">
        <div>
          <div className="section-eyebrow">
            NATIONAL MONITORING OVERVIEW / 01
          </div>

          <h1>
            India river &amp; rainfall <span>intelligence.</span>
          </h1>

          <p>
            National geospatial monitoring across CWC water levels, KWD discharge,
            IMD 0.25° gridded rainfall, and CWC river basins.
          </p>
        </div>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', alignItems: 'center' }}>
          <button
            type="button"
            onClick={() => onNavigate('hydrology')}
            style={{
              padding: '9px 14px',
              borderRadius: '8px',
              border: '1px solid rgba(0,255,157,0.3)',
              background: 'rgba(0,255,157,0.08)',
              color: '#00ff9d',
              fontSize: '11px',
              fontWeight: 700,
              cursor: 'pointer',
            }}
          >
            Explore Station Archive →
          </button>
          <button
            type="button"
            onClick={() => onSimulateBasin(selectedBasinName || 'Godavari', activeStation?.stationId)}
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
            Run Scenario Simulator →
          </button>
        </div>
      </section>

      {/* METRICS */}
      <section className="metric-grid">
        <article className="metric-card">
          <div className="metric-top">
            <span>MONITORING STATIONS</span>
            <MapPin size={18} />
          </div>

          <strong>
            {stationsLoading
              ? '...'
              : stationsError
                ? 'ERR'
                : visibleStations.length.toString().padStart(2, '0')}
          </strong>
          <small>
            {stationsError
              ? stationsError
              : stationsLoading
                ? 'Loading CWC, State & KWD catalogues...'
                : selectedBasinName
                  ? `${selectedBasinName}: ${cwcCount} CWC · ${statePartnerCount} State · ${kwdCount} KWD (${waterLevelCount} WL · ${dischargeCount} Q)`
                  : `${cwcCount} CWC · ${statePartnerCount} State · ${kwdCount} KWD (${waterLevelCount} WL · ${dischargeCount} Q)`}
          </small>
        </article>

        <article className="metric-card">
          <div className="metric-top">
            <span>RIVER OBSERVATION</span>
            <Waves size={18} />
          </div>

          <strong style={activeStation?.stationId.startsWith('CWC:') ? { color: activeStation.measurementType === 'DISCHARGE' ? '#00ff9d' : '#e6bd75' } : undefined}>
            {monitoringLoading
              ? '...'
              : !activeStation
                ? 'Select station'
                : activeStation.stationId.startsWith('KWD:')
                  ? kwdDetails?.latest_value != null
                    ? `${kwdDetails.latest_value.toFixed(2)} m³/s`
                    : 'No verified observation'
                  : stationMonitoring?.river_observation.observation?.numeric_reading != null
                    ? activeStation.measurementType === 'DISCHARGE'
                      ? `${stationMonitoring.river_observation.observation.numeric_reading.toFixed(2)} m³/s`
                      : `${stationMonitoring.river_observation.observation.numeric_reading.toFixed(3)} m`
                    : 'No verified observation'}
          </strong>

          <small>
            {activeStation?.stationId.startsWith('CWC:')
              ? monitoringLoading
                ? `Loading ${activeStation.name} observation...`
                : stationMonitoring?.river_observation.observation
                  ? `${activeStation.name} · ${activeStation.agency} · ${
                      activeStation.measurementType === 'DISCHARGE'
                        ? 'Discharge (m³/s)'
                        : getCwcReadingLabel(stationMonitoring.river_observation.observation)
                    } · ${parseObservationTimestamp(stationMonitoring.river_observation.observation.timestamp)?.toLocaleDateString('en-IN') ?? stationMonitoring.river_observation.observation.timestamp} · ${formatFreshnessLabel(stationMonitoring.river_observation.freshness)}`
                  : `${activeStation.name} · ${activeStation.agency} · No verified observation available`
              : activeStation?.stationId.startsWith('KWD:')
                ? monitoringLoading
                  ? `Checking ${activeStation.name} discharge...`
                  : kwdDetails
                    ? `${activeStation.name} · KWD · ${
                        kwdDetails.latest_observation
                          ? (parseObservationTimestamp(kwdDetails.latest_observation)?.toLocaleDateString('en-IN') ?? kwdDetails.latest_observation)
                          : 'No date'
                      } · ${formatFreshnessLabel(kwdDetails.freshness)}`
                    : `${activeStation.name} · KWD · Unavailable`
                : 'Select a river monitoring station'}
          </small>
        </article>

        <article className="metric-card">
          <div className="metric-top">
            <span>FORECAST STATUS</span>
            <AlertTriangle size={18} />
          </div>

          <strong style={{ color: '#00ff9d' }}>
            Research Preview
          </strong>

          <small>
            {predictionGate?.operational_warnings_available
              ? 'Operational flood warnings active'
              : 'Experimental flood scenario analysis'}
          </small>
        </article>

        <article className="metric-card">
          <div className="metric-top">
            <span>HISTORICAL IMD RAINFALL</span>
            <CloudRain size={18} />
          </div>

          <strong>
            {rainfallGridLoading && !rainfallGrid && !basinOverview
              ? '...'
              : historicalImdSummary.available && historicalImdSummary.valueMm !== null
                ? `${historicalImdSummary.valueMm.toFixed(1)} mm`
                : 'Unavailable'}
          </strong>

          <small>
            {historicalImdSummary.locationLabel} · {historicalImdSummary.periodLabel} · Historical IMD rainfall —{' '}
            {historicalImdSummary.classification} (IMD 0.25°)
            {rainfallAssessment
              ? rainfallAssessment.available && rainfallAssessment.highestRainfall !== null
                ? ` · Open-Meteo 7d Estimated forecast: ${rainfallAssessment.highestRainfall.toFixed(1)} mm`
                : ' · Open-Meteo 7d forecast: Unavailable'
              : ''}
          </small>
        </article>
      </section>

      {/* MAIN DASHBOARD */}
      <section className="dashboard-main">
        <div className="dashboard-main-primary">
          <div className="globe-panel">
          <div className="panel-heading">
            <div>
              <div className="section-eyebrow">
                GEOSPATIAL INTELLIGENCE
              </div>

              <h2>Global monitoring map</h2>
            </div>

            <span className="live-tag">
              ● SYSTEM READY
            </span>
          </div>

          {/* MAP TOOLBAR */}
          <div className="map-toolbar">
            <div
              style={{
                position: 'relative',
                flex: 1,
                minWidth: 0,
                zIndex: 20,
              }}
            >
              <form
                className="map-search"
                onSubmit={handleSearch}
              >
                <Search size={16} />

                <input
                  placeholder="Search a city, river, or location..."
                  value={searchQuery}
                  onChange={(event) => {
                    setSearchQuery(event.target.value)
                    setSearchError('')
                    setSearchResults([])
                  }}
                />

                <button
                  type="submit"
                  disabled={searchLoading}
                  style={{
                    border: 'none',
                    background: 'transparent',
                    color: '#00FF9D',
                    cursor: searchLoading ? 'wait' : 'pointer',
                    fontSize: '12px',
                    fontWeight: 700,
                    whiteSpace: 'nowrap',
                    padding: '6px 10px',
                  }}
                >
                  {searchLoading ? 'Searching...' : 'Search'}
                </button>
              </form>

              {(searchResults.length > 0 || searchError) && (
                <div
                  style={{
                    position: 'absolute',
                    top: 'calc(100% + 8px)',
                    left: 0,
                    right: 0,
                    background: '#07130F',
                    border: '1px solid rgba(0,255,157,0.25)',
                    borderRadius: '10px',
                    overflow: 'hidden',
                    boxShadow: '0 12px 35px rgba(0,0,0,0.45)',
                    zIndex: 100,
                  }}
                >
                  {searchError && (
                    <div
                      style={{
                        padding: '14px',
                        color: '#FF9999',
                        fontSize: '12px',
                      }}
                    >
                      {searchError}
                    </div>
                  )}

                  {searchResults.map((result) => (
                    <button
                      key={result.place_id}
                      type="button"
                      onClick={() =>
                        handleSearchResultSelect(result)
                      }
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '10px',
                        width: '100%',
                        padding: '13px 14px',
                        textAlign: 'left',
                        color: '#D8E9E0',
                        background: 'transparent',
                        border: 'none',
                        borderBottom:
                          '1px solid rgba(255,255,255,0.06)',
                        cursor: 'pointer',
                        fontSize: '12px',
                        lineHeight: 1.5,
                      }}
                      onMouseEnter={(event) => {
                        event.currentTarget.style.background =
                          'rgba(0,255,157,0.08)'
                      }}
                      onMouseLeave={(event) => {
                        event.currentTarget.style.background =
                          'transparent'
                      }}
                    >
                      <MapPin
                        size={15}
                        color="#00FF9D"
                        style={{ flexShrink: 0 }}
                      />

                      <span>{result.display_name}</span>
                    </button>
                  ))}

                  {searchResults.length > 0 && (
                    <div
                      style={{
                        padding: '8px 12px',
                        fontSize: '10px',
                        color: '#789087',
                      }}
                    >
                      Location data © OpenStreetMap contributors
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="layer-controls" style={{ flexWrap: 'wrap' }}>
              <Layers size={16} />

              {(
                [
                  'Stations',
                  'Rainfall',
                  'Basins',
                ] as MapLayer[]
              ).map((layer) => (
                <button
                  key={layer}
                  className={
                    activeLayer === layer ? 'active-layer' : ''
                  }
                  onClick={() => setActiveLayer(layer)}
                >
                  {layer}
                </button>
              ))}

              <select
                aria-label="Filter by river basin"
                value={selectedBasinName}
                onChange={(e) => setSelectedBasinName(e.target.value)}
                style={{
                  background: '#07130e',
                  border: '1px solid rgba(0,255,157,0.24)',
                  borderRadius: '7px',
                  color: '#d3e1d9',
                  padding: '6px 10px',
                  fontSize: '11px',
                  maxWidth: '200px',
                }}
              >
                <option value="">All 25 Indian basins</option>
                {basinSummaries.map((b) => (
                  <option key={b.name} value={b.name}>
                    {b.name}
                  </option>
                ))}
              </select>

              <select
                aria-label="Filter by measurement type"
                value={selectedMeasurementFilter}
                onChange={(e) =>
                  setSelectedMeasurementFilter(
                    e.target.value as 'ALL' | 'WATER_LEVEL' | 'DISCHARGE',
                  )
                }
                style={{
                  background: '#07130e',
                  border: '1px solid rgba(0,255,157,0.24)',
                  borderRadius: '7px',
                  color: '#d3e1d9',
                  padding: '6px 10px',
                  fontSize: '11px',
                  maxWidth: '170px',
                }}
              >
                <option value="ALL">All types (WL + Q)</option>
                <option value="WATER_LEVEL">Water level (m)</option>
                <option value="DISCHARGE">Discharge (m³/s)</option>
              </select>
            </div>
          </div>

          {activeLayer === 'Rainfall' && (
            <div
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                gap: '8px',
                alignItems: 'center',
                padding: '10px 12px',
                marginBottom: '12px',
                borderRadius: '10px',
                background: 'rgba(56,189,248,0.06)',
                border: '1px solid rgba(56,189,248,0.2)',
                fontSize: '11px',
              }}
            >
              <strong style={{ color: '#38bdf8' }}>IMD Grid:</strong>
              <select
                aria-label="Select IMD rainfall year"
                value={rainfallYear}
                onChange={(e) => {
                  const nextYear = Number(e.target.value)
                  setRainfallYear(nextYear)
                  if (rainfallPeriod === 'daily' && /^\d{4}-\d{2}-\d{2}$/.test(rainfallDate)) {
                    setRainfallDate(`${nextYear}${rainfallDate.slice(4)}`)
                  }
                }}
                style={{
                  background: '#07130e',
                  border: '1px solid rgba(56,189,248,0.35)',
                  borderRadius: '6px',
                  color: '#bae6fd',
                  padding: '4px 8px',
                  fontSize: '11px',
                }}
              >
                {(rainfallGrid?.available_years ?? [2019, 2020, 2021, 2022, 2023, 2024, 2025]).map((yr) => (
                  <option key={yr} value={yr}>
                    {yr}
                  </option>
                ))}
              </select>
              {(['daily', 'monthly', 'monsoon_jjas', 'annual'] as RainfallPeriod[]).map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setRainfallPeriod(p)}
                  style={{
                    padding: '5px 9px',
                    borderRadius: '6px',
                    border:
                      rainfallPeriod === p
                        ? '1px solid #38bdf8'
                        : '1px solid rgba(255,255,255,0.12)',
                    background:
                      rainfallPeriod === p ? 'rgba(56,189,248,0.18)' : '#07130e',
                    color: rainfallPeriod === p ? '#bae6fd' : '#b7c9be',
                    fontSize: '11px',
                    cursor: 'pointer',
                  }}
                >
                  {p === 'daily'
                    ? 'Daily'
                    : p === 'monthly'
                      ? 'Monthly'
                      : p === 'monsoon_jjas'
                        ? 'Monsoon JJAS'
                        : `Annual ${rainfallYear}`}
                </button>
              ))}

              {rainfallPeriod === 'daily' && (
                <input
                  type="date"
                  min="2019-01-01"
                  max="2025-12-31"
                  value={rainfallDate}
                  onChange={(e) => {
                    const nextDate = e.target.value
                    setRainfallDate(nextDate)
                    const parsedYear = Number(nextDate.slice(0, 4))
                    if (Number.isFinite(parsedYear) && parsedYear >= 2019 && parsedYear <= 2025) {
                      setRainfallYear(parsedYear)
                    }
                  }}
                  style={{
                    background: '#07130e',
                    border: '1px solid rgba(255,255,255,0.15)',
                    borderRadius: '6px',
                    color: '#e0eee6',
                    padding: '4px 8px',
                    fontSize: '11px',
                  }}
                />
              )}

              {rainfallPeriod === 'monthly' && (
                <select
                  value={rainfallMonth}
                  onChange={(e) => setRainfallMonth(Number(e.target.value))}
                  style={{
                    background: '#07130e',
                    border: '1px solid rgba(255,255,255,0.15)',
                    borderRadius: '6px',
                    color: '#e0eee6',
                    padding: '4px 8px',
                    fontSize: '11px',
                  }}
                >
                  {Array.from({ length: 12 }, (_, idx) => idx + 1).map((m) => (
                    <option key={m} value={m}>
                      {rainfallYear}-{String(m).padStart(2, '0')}
                    </option>
                  ))}
                </select>
              )}

              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', color: '#e6bd75', cursor: 'pointer', marginLeft: 'auto' }}>
                <input
                  type="checkbox"
                  checked={includeEstimated}
                  onChange={(e) => setIncludeEstimated(e.target.checked)}
                />
                Estimated gap-fill (IDW / Seasonal)
              </label>

              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', color: '#c084fc', cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={includeScenarioOverlay}
                  onChange={(e) => setIncludeScenarioOverlay(e.target.checked)}
                />
                Scenario Forecast overlay
              </label>
              {rainfallGridLoading && <span style={{ color: '#82968c' }}>Updating...</span>}
              {rainfallGridError && <span style={{ color: '#ff8b8b' }}>{rainfallGridError}</span>}
            </div>
          )}

          {/* CESIUM GLOBE */}
          <div className="dashboard-globe">
            <EarthGlobe
              onLocationSelect={handleLocationSelect}
              onStationSelect={handleStationSelect}
              onBasinSelect={handleBasinSelect}
              onRainfallCellSelect={handleRainfallCellSelect}
              flyToLocation={flyToLocation}
              selectedLocation={selectedLocation}
              activeLayer={activeLayer}
              stations={visibleStations}
              selectedStationId={activeStation?.stationId ?? null}
              selectedBasinName={selectedBasinName || null}
              selectedBasinBounds={basinOverview?.basin.bounds ?? null}
              rainfallGrid={rainfallGrid}
            />

            <div className="map-caption">
              <span>
                {activeLayer === 'Rainfall'
                  ? `IMD 0.25° GRID (${rainfallGrid?.period_label ?? rainfallPeriod})`
                  : selectedBasinName
                    ? `BASIN: ${selectedBasinName.toUpperCase()}`
                    : 'INDIA HYDROLOGICAL VIEW'}
              </span>

              <span>
                {formatCoordinate(
                  selectedLocation.latitude,
                  'latitude',
                )}
                {' · '}
                {formatCoordinate(
                  selectedLocation.longitude,
                  'longitude',
                )}
              </span>
            </div>
          </div>

          {/* MAP LEGEND */}
          <div className="map-legend" style={{ flexWrap: 'wrap', gap: '12px' }}>
            {activeLayer === 'Rainfall' ? (
              <>
                <span>
                  <i className="legend-station" style={{ background: '#475569' }} />
                  0.0 mm (Zero)
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#38bdf8' }} />
                  Light (&lt;7.5 mm/d)
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#00ff9d' }} />
                  Moderate (&lt;35.5)
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#facc15' }} />
                  Heavy (&lt;64.5)
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#f87171' }} />
                  Very heavy (≥64.5)
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#38bdf8', border: '2px solid #fff' }} />
                  Pachegaon IMD Grid (Not Gauge)
                </span>
                {includeEstimated && (
                  <span>
                    <i className="legend-station" style={{ background: '#38bdf8', border: '1.5px solid #e6bd75' }} />
                    Estimated (IDW / Seasonal)
                  </span>
                )}
                {includeScenarioOverlay && (
                  <span>
                    <i className="legend-station" style={{ background: '#c084fc' }} />
                    Scenario Forecast Overlay
                  </span>
                )}
              </>
            ) : (
              <>
                <span>
                  <i className="legend-station" style={{ background: '#facc15' }} />
                  CWC stations (WL / Q)
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#fb923c' }} />
                  State SW partners
                </span>
                <span>
                  <i className="legend-station" />
                  KWD discharge
                </span>
                <span>
                  <i className="legend-station" style={{ background: '#66d9ef' }} />
                  CWC basin polygon
                </span>
                <span>
                  <i className="legend-selected" />
                  Selected location
                </span>
              </>
            )}
          </div>
          </div>

          {/* NEARBY STATIONS (aligned below map to balance column heights) */}
          <div className="prediction-card nearby-stations-card">
            <div className="station-heading" style={{ justifyContent: 'space-between', width: '100%' }}>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '9px' }}>
                <MapPin size={17} />
                <strong>Nearby stations</strong>
              </span>
              <span style={{ color: '#82968C', fontSize: '10px' }}>
                Straight-line distance · Historical station data
              </span>
            </div>

            {stationsLoading && (
              <div style={{ color: '#82968C', fontSize: '11px', padding: '10px 0' }}>
                Loading monitoring stations...
              </div>
            )}

            {stationsError && (
              <div style={{ color: '#ff8b8b', fontSize: '11px', padding: '10px 0' }}>
                {stationsError}
              </div>
            )}

            {!stationsLoading && !stationsError && nearbyStations.length === 0 && (
              <div style={{ color: '#82968C', fontSize: '11px', padding: '10px 0' }}>
                No monitoring stations available.
              </div>
            )}

            <div className="nearby-stations-grid">
              {(showAllNearbyStations
                ? nearbyStations
                : nearbyStations.slice(0, 4)
              ).map(({ station, distance }, index) => {
                const isSelected =
                  activeStation?.stationId === station.stationId

                return (
                  <button
                    key={station.stationId}
                    type="button"
                    onClick={() => handleStationSelect(station)}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '10px',
                      width: '100%',
                      padding: '11px 10px',
                      textAlign: 'left',
                      color: '#D8E9E0',
                      background: isSelected
                        ? 'rgba(0,255,157,0.10)'
                        : 'rgba(255,255,255,0.025)',
                      border: isSelected
                        ? '1px solid rgba(0,255,157,0.45)'
                        : '1px solid rgba(255,255,255,0.07)',
                      borderRadius: '8px',
                      cursor: 'pointer',
                    }}
                  >
                    <span
                      style={{
                        display: 'grid',
                        placeItems: 'center',
                        flexShrink: 0,
                        width: '26px',
                        height: '26px',
                        borderRadius: '50%',
                        background: 'rgba(0,255,157,0.10)',
                        color: '#00FF9D',
                        fontSize: '11px',
                        fontWeight: 700,
                      }}
                    >
                      {index + 1}
                    </span>

                    <span style={{ flex: 1, minWidth: 0 }}>
                      <strong
                        style={{
                          display: 'block',
                          fontSize: '11px',
                          fontWeight: 600,
                          lineHeight: 1.4,
                          overflowWrap: 'anywhere',
                          wordBreak: 'break-word',
                        }}
                      >
                        {station.name}
                      </strong>

                      <small
                        style={{
                          display: 'block',
                          marginTop: '2px',
                          color: '#82968C',
                          fontSize: '10px',
                        }}
                      >
                        {station.river} · {station.status}
                      </small>
                    </span>

                    <span
                      style={{
                        flexShrink: 0,
                        color: '#00FF9D',
                        fontSize: '11px',
                        fontWeight: 700,
                      }}
                    >
                      {formatDistance(distance)}
                    </span>
                  </button>
                )
              })}
            </div>

            {nearbyStations.length > 4 && (
              <button
                type="button"
                onClick={() => setShowAllNearbyStations((show) => !show)}
                style={{
                  width: '100%',
                  padding: '9px',
                  marginTop: '10px',
                  background: 'transparent',
                  border: '1px solid rgba(255,255,255,0.12)',
                  borderRadius: '8px',
                  color: '#00FF9D',
                  cursor: 'pointer',
                  fontSize: '11px',
                }}
              >
                {showAllNearbyStations ? 'Show less' : `Show all ${nearbyStations.length} stations`}
              </button>
            )}
          </div>
        </div>

        {/* RIGHT-SIDE INTELLIGENCE PANEL */}
        <aside className="side-panel">
          <div className="panel-heading">
            <div>
              <div className="section-eyebrow">
                LOCATION INTELLIGENCE
              </div>

              <h2>
                {activeStation ? 'Selected station' : 'Selected location'}
              </h2>
            </div>

            <MapPin size={19} />
          </div>

          {/* LOCATION DETAILS */}
          <div className="location-card">
            <span className="location-country">
              {activeStation
                ? 'INDIA · HISTORICAL STATION'
                : 'SELECTED COORDINATES'}
            </span>

            <h3>
              {activeStation ? activeStation.name : 'Map location'}
            </h3>

            <p>
              {activeStation
                ? `${activeStation.river} · ${activeStation.basin}`
                : 'No monitoring station selected'}
            </p>

            {activeStation && (
              <div className="coordinate-row">
                <span>STATION ID</span>
                <strong title={activeStation.stationId}>{activeStation.stationId}</strong>
              </div>
            )}

            <div className="coordinate-row">
              <span>LATITUDE</span>
              <strong>
                {formatCoordinate(
                  selectedLocation.latitude,
                  'latitude',
                )}
              </strong>
            </div>

            <div className="coordinate-row">
              <span>LONGITUDE</span>
              <strong>
                {formatCoordinate(
                  selectedLocation.longitude,
                  'longitude',
                )}
              </strong>
            </div>
            
            {/* STATION STATUS */}
              {activeStation && (
                <div className="coordinate-row">
                  <span>STATION STATUS</span>
                  <strong>{activeStation.status}</strong>
                </div>
              )}

            {/* STATION MONITORING DATA */}
              {activeStation &&
                (activeStation.stationId.startsWith('CWC:') ||
                  activeStation.stationId.startsWith('KWD:')) && (
                <div style={{ marginTop: '18px' }}>
                  <h4 style={{ color: '#00ff9d' }}>
                    RIVER & WEATHER MONITORING
                  </h4>

                  {monitoringLoading && (
                    <p>Loading monitoring data...</p>
                  )}

                  {monitoringError && (
                    <p style={{ color: '#ff7777' }}>
                      {monitoringError}
                    </p>
                  )}

                  {activeStation.stationId.startsWith('CWC:') && stationMonitoring && (
                    <>
                      <div className="coordinate-row">
                        <span>AGENCY / TYPE</span>
                        <strong style={{ color: '#d8e9e0' }}>
                          {activeStation.agency} ·{' '}
                          {activeStation.measurementType === 'DISCHARGE' ? 'Discharge' : 'Water Level'}
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>
                          {activeStation.measurementType === 'DISCHARGE'
                            ? 'LATEST DISCHARGE'
                            : 'LAST CWC READING'}
                        </span>
                        <strong>
                          {stationMonitoring.river_observation.observation
                            ?.numeric_reading != null
                            ? activeStation.measurementType === 'DISCHARGE'
                              ? `${stationMonitoring.river_observation.observation.numeric_reading.toFixed(2)} m³/s`
                              : `${stationMonitoring.river_observation.observation.numeric_reading.toFixed(3)} m`
                            : stationMonitoring.river_observation.observation
                                ?.raw_reading ?? 'No verified observation available'}
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>DATA QUALITY</span>
                        <strong style={{ color: '#e6bd75' }}>
                          {getCwcReadingLabel(
                            stationMonitoring.river_observation.observation,
                          )}
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>RECORD DATE</span>
                        <strong>
                          {stationMonitoring.river_observation.observation
                            ?.timestamp
                            ? (parseObservationTimestamp(
                                stationMonitoring.river_observation.observation.timestamp,
                              )?.toLocaleDateString('en-IN') ??
                              stationMonitoring.river_observation.observation.timestamp)
                            : 'Data unavailable'}
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>DATA STATUS</span>
                        <strong
                          style={{
                            color:
                              stationMonitoring.river_observation.freshness === 'fresh'
                                ? '#00ff9d'
                                : (stationMonitoring.river_observation.freshness ?? 'unavailable') === 'unavailable'
                                  ? '#ff8a80'
                                  : '#e6bd75',
                          }}
                        >
                          {formatFreshnessLabel(stationMonitoring.river_observation.freshness)}
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>TEMPERATURE</span>
                        <strong>
                          {stationMonitoring.weather.current.temperature_2m ?? 'N/A'} °C
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>HUMIDITY</span>
                        <strong>
                          {stationMonitoring.weather.current.relative_humidity_2m ?? 'N/A'} %
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>WIND SPEED</span>
                        <strong>
                          {stationMonitoring.weather.current.wind_speed_10m ?? 'N/A'} km/h
                        </strong>
                      </div>

                      <div className="coordinate-row">
                        <span>RAINFALL · LAST 24 HOURS</span>
                        <strong>
                          {stationMonitoring.weather.rainfall_accumulation.last_24_hours_mm ?? 'N/A'} mm
                        </strong>
                      </div>

                      <details style={{ marginTop: '10px', fontSize: '10px', color: '#82968c' }}>
                        <summary style={{ cursor: 'pointer', color: '#9eb6aa' }}>
                          Technical data details
                        </summary>
                        <div style={{ marginTop: '6px', lineHeight: 1.7 }}>
                          {stationMonitoring.river_observation.observation?.quality_flag && (
                            <div>Raw quality flag: {stationMonitoring.river_observation.observation.quality_flag}</div>
                          )}
                          <div>
                            Convention status: {stationMonitoring.river_observation.measurement_convention_status ?? 'unverified'}
                          </div>
                          <div>
                            Source: Historical {activeStation.agency || 'CWC'} observation (not live telemetry). Weather values are Open-Meteo model estimates.
                          </div>
                        </div>
                      </details>
                    </>
                  )}
                  {activeStation.stationId.startsWith('KWD:') && (kwdDetails || kwdWeather) && (
                    <>
                      {kwdDetails && (
                        <>
                          <div className="coordinate-row">
                            <span>LATEST KWD DISCHARGE</span>
                            <strong style={{ color: kwdDetails.latest_value != null ? '#00ff9d' : '#e6bd75' }}>
                              {kwdDetails.latest_value != null
                                ? `${kwdDetails.latest_value.toFixed(2)} m³/s`
                                : 'No verified observation available'}
                            </strong>
                          </div>
                          <div className="coordinate-row">
                            <span>METADATA</span>
                            <strong>{kwdDetails.station_metadata}</strong>
                          </div>
                          <div className="coordinate-row">
                            <span>DISCHARGE DATA</span>
                            <strong
                              style={{
                                color:
                                  kwdDetails.observation_availability === 'available'
                                    ? '#00ff9d'
                                    : '#e6bd75',
                              }}
                            >
                              {kwdDetails.observation_availability}
                            </strong>
                          </div>
                          <div className="coordinate-row">
                            <span>DATA STATUS</span>
                            <strong
                              style={{
                                color:
                                  kwdDetails.freshness === 'fresh'
                                    ? '#00ff9d'
                                    : kwdDetails.freshness === 'unavailable'
                                      ? '#ff8a80'
                                      : '#e6bd75',
                              }}
                            >
                              {formatFreshnessLabel(kwdDetails.freshness)}
                            </strong>
                          </div>
                          <div className="coordinate-row">
                            <span>LATEST RECORD</span>
                            <strong>
                              {kwdDetails.latest_observation
                                ? (parseObservationTimestamp(kwdDetails.latest_observation)?.toLocaleDateString('en-IN') ?? kwdDetails.latest_observation)
                                : 'Unavailable'}
                            </strong>
                          </div>
                        </>
                      )}

                      {kwdWeather && (
                        <>
                          <div className="coordinate-row">
                            <span>TEMPERATURE</span>
                            <strong>
                              {kwdWeather.weather.current.temperature_2m ?? 'N/A'} °C
                            </strong>
                          </div>

                          <div className="coordinate-row">
                            <span>HUMIDITY</span>
                            <strong>
                              {kwdWeather.weather.current.relative_humidity_2m ?? 'N/A'} %
                            </strong>
                          </div>

                          <div className="coordinate-row">
                            <span>WIND SPEED</span>
                            <strong>
                              {kwdWeather.weather.current.wind_speed_10m ?? 'N/A'} km/h
                            </strong>
                          </div>

                          <div className="coordinate-row">
                            <span>RAINFALL · LAST 24 HOURS</span>
                            <strong>
                              {kwdWeather.weather.rainfall_accumulation.last_24_hours_mm ?? 'N/A'} mm
                            </strong>
                          </div>
                        </>
                      )}

                      <p style={{
                        color: '#82968C',
                        fontSize: '10px',
                        lineHeight: 1.5,
                        marginTop: '12px',
                      }}>
                        Discharge records are historical Karnataka Water Department
                        observations. Weather values are Open-Meteo modelled estimates.
                      </p>
                    </>
                  )}

                </div>
              )}

            {activeStation && (
              <button
                type="button"
                onClick={() => onUseStation(activeStation, selectedBasinName || undefined)}
                style={{
                  width: '100%',
                  marginTop: '18px',
                  padding: '13px',
                  background: '#00ff9d',
                  border: 'none',
                  borderRadius: '8px',
                  color: '#031009',
                  fontWeight: 800,
                  fontSize: '12px',
                  cursor: 'pointer',
                }}
              >
                INSPECT STATION IN HYDROLOGY EXPLORER →
              </button>
            )}

          </div>

          {/* SELECTED RAINFALL GRID CELL */}
          {selectedRainfallCell && (
            <div className="prediction-card" style={{ marginBottom: '16px' }}>
              <div className="station-heading" style={{ justifyContent: 'space-between', width: '100%' }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
                  <CloudRain size={17} />
                  <strong>Selected rainfall grid cell</strong>
                </span>
                <span
                  style={{
                    fontSize: '10px',
                    fontWeight: 700,
                    padding: '2px 7px',
                    borderRadius: '999px',
                    background:
                      selectedRainfallCell.classification === 'Observed'
                        ? 'rgba(56,189,248,0.14)'
                        : selectedRainfallCell.classification === 'Estimated'
                          ? 'rgba(230,189,117,0.14)'
                          : 'rgba(192,132,252,0.14)',
                    color:
                      selectedRainfallCell.classification === 'Observed'
                        ? '#38bdf8'
                        : selectedRainfallCell.classification === 'Estimated'
                          ? '#e6bd75'
                          : '#c084fc',
                  }}
                >
                  {selectedRainfallCell.classification}
                </span>
              </div>
              <div style={{ fontSize: '11px', color: '#a9bbb0', marginTop: '10px', lineHeight: 1.7 }}>
                <div>{selectedRainfallCell.label}</div>
                <div>
                  Coordinates: {selectedRainfallCell.latitude.toFixed(2)}°N,{' '}
                  {selectedRainfallCell.longitude.toFixed(2)}°E
                </div>
                <div>
                  Rainfall:{' '}
                  <strong
                    style={{
                      color:
                        selectedRainfallCell.classification === 'Observed'
                          ? '#38bdf8'
                          : selectedRainfallCell.classification === 'Estimated'
                            ? '#e6bd75'
                            : '#c084fc',
                    }}
                  >
                    {selectedRainfallCell.rainfall_mm.toFixed(2)} mm
                  </strong>
                </div>
                {selectedRainfallCell.method && (
                  <div style={{ color: '#82968c', fontSize: '10px' }}>
                    Method: {selectedRainfallCell.method}
                  </div>
                )}
                {selectedRainfallCell.uncertainty && (
                  <div style={{ color: '#82968c', fontSize: '10px' }}>
                    Uncertainty: {selectedRainfallCell.uncertainty}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* INTERACTIVE BASIN DETAILS PANEL */}
          {selectedBasinName && (
            <div className="prediction-card" style={{ marginBottom: '16px' }}>
              <div className="station-heading" style={{ justifyContent: 'space-between', width: '100%' }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
                  <Layers size={17} />
                  <strong>Basin intelligence · {selectedBasinName}</strong>
                </span>
                <button
                  type="button"
                  onClick={() => setSelectedBasinName('')}
                  style={{
                    background: 'transparent',
                    border: '1px solid rgba(255,255,255,0.14)',
                    borderRadius: '6px',
                    color: '#a9bbb0',
                    fontSize: '10px',
                    padding: '4px 8px',
                    cursor: 'pointer',
                  }}
                >
                  Clear
                </button>
              </div>

              {basinLoading && (
                <p style={{ fontSize: '11px', color: '#82968c', marginTop: '10px' }}>
                  Loading basin hydrology &amp; rainfall summary...
                </p>
              )}

              {basinError && (
                <p style={{ fontSize: '11px', color: '#ff8b8b', marginTop: '10px' }}>
                  {basinError}
                </p>
              )}

              {!basinLoading && basinOverview && (
                <div style={{ fontSize: '11px', color: '#a9bbb0', marginTop: '12px', lineHeight: 1.75 }}>
                  <div>
                    States: {basinOverview.basin.state || 'N/A'}
                  </div>
                  <div>
                    Catchment area:{' '}
                    <strong>
                      {basinOverview.basin.area_sqkm
                        ? `${Math.round(basinOverview.basin.area_sqkm).toLocaleString('en-IN')} km²`
                        : 'N/A'}
                    </strong>
                    {basinOverview.basin.average_annual_runoff_bcm != null &&
                      ` · Avg annual runoff: ${basinOverview.basin.average_annual_runoff_bcm} BCM`}
                  </div>
                  <div>
                    Stations in basin:{' '}
                    <strong>{basinOverview.stations.total}</strong> total (
                    <strong>{basinOverview.stations.cwc_count}</strong> CWC
                    {(basinOverview.stations.state_partner_count ?? 0) > 0 && (
                      <>
                        {' · '}
                        <strong>{basinOverview.stations.state_partner_count}</strong> State Partner
                      </>
                    )}
                    {' · '}
                    <strong>{basinOverview.stations.kwd_count}</strong> KWD ·{' '}
                    {(basinOverview.stations.cwc_discharge_count ?? 0) +
                      basinOverview.historical_availability.kwd_with_observations}{' '}
                    with discharge)
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                    <span>
                      IMD {basinOverview.imd_rainfall_2024.year ?? rainfallYear} gridded rainfall ({basinOverview.imd_rainfall_2024.period_label ?? basinOverview.imd_rainfall_2024.period}, Observed):{' '}
                      <strong>
                        {basinOverview.imd_rainfall_2024.mean_rainfall_mm != null
                          ? `Mean ${basinOverview.imd_rainfall_2024.mean_rainfall_mm} mm · Max ${basinOverview.imd_rainfall_2024.max_rainfall_mm} mm`
                          : 'Unavailable'}
                      </strong>
                      {basinOverview.imd_rainfall_2024.monsoon_share_pct != null &&
                        ` · Monsoon share: ${basinOverview.imd_rainfall_2024.monsoon_share_pct}%`}
                    </span>
                    <select
                      aria-label="Select basin IMD rainfall year"
                      value={rainfallYear}
                      onChange={(e) => {
                        const nextYear = Number(e.target.value)
                        setRainfallYear(nextYear)
                        if (rainfallPeriod === 'daily' && /^\d{4}-\d{2}-\d{2}$/.test(rainfallDate)) {
                          setRainfallDate(`${nextYear}${rainfallDate.slice(4)}`)
                        }
                      }}
                      style={{
                        background: '#07130e',
                        border: '1px solid rgba(56,189,248,0.35)',
                        borderRadius: '6px',
                        color: '#bae6fd',
                        padding: '2px 6px',
                        fontSize: '11px',
                      }}
                    >
                      {(basinOverview.imd_rainfall_2024.available_years ?? rainfallGrid?.available_years ?? [2019, 2020, 2021, 2022, 2023, 2024, 2025]).map((yr) => (
                        <option key={yr} value={yr}>
                          {yr}
                        </option>
                      ))}
                    </select>
                  </div>
                  {basinOverview.hydrological_patterns?.estimated_long_term_mean_discharge_m3s != null && (
                    <div>
                      Long-term mean discharge (Estimated):{' '}
                      <strong style={{ color: '#e6bd75' }}>
                        {basinOverview.hydrological_patterns.estimated_long_term_mean_discharge_m3s.toLocaleString('en-IN')} m³/s
                      </strong>
                    </div>
                  )}
                  <div style={{ color: '#e6bd75', marginTop: '6px' }}>
                    {basinOverview.experimental_research.summary}
                  </div>
                  <div style={{ color: '#82968c', marginTop: '4px' }}>
                    Experimental scenario analysis available; official flood warnings are not enabled pending validation.
                  </div>
                  <div style={{ display: 'flex', gap: '8px', marginTop: '12px', flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      onClick={() => onUseStation(visibleStations[0] ?? stations[0], selectedBasinName)}
                      style={{
                        flex: 1,
                        padding: '9px 10px',
                        borderRadius: '7px',
                        border: '1px solid rgba(0,255,157,0.3)',
                        background: 'rgba(0,255,157,0.08)',
                        color: '#00ff9d',
                        fontSize: '11px',
                        fontWeight: 700,
                        cursor: 'pointer',
                      }}
                    >
                      Inspect Basin Data
                    </button>
                    <button
                      type="button"
                      onClick={() => onSimulateBasin(selectedBasinName, visibleStations[0]?.stationId)}
                      style={{
                        flex: 1,
                        padding: '9px 10px',
                        borderRadius: '7px',
                        border: 'none',
                        background: '#00ff9d',
                        color: '#031009',
                        fontSize: '11px',
                        fontWeight: 800,
                        cursor: 'pointer',
                      }}
                    >
                      Simulate Scenario
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

        </aside>
      </section>

      {/* BOTTOM ANALYTICS */}
      <section className="bottom-grid">
        <DischargePanel activeStation={activeStation} />
        <WeatherPanel
          latitude={selectedLocation.latitude}
          longitude={selectedLocation.longitude}
          onRainfallSignal={handleRainfallSignal}
          historicalImdSummary={historicalImdSummary}
        />
        <FloodRiskPanel
          rainfallAssessment={rainfallAssessment}
          historicalImdSummary={historicalImdSummary}
          basinOverview={basinOverview}
          predictionGate={predictionGate}
          onOpenSimulator={handleOpenSimulator}
        />
        <SystemHealthPanel
          backendStatus={backendStatus}
          predictionGate={predictionGate}
          stationsCount={stations.length}
        />
      </section>

      {/* FOOTER */}
      <footer className="dashboard-footer">
        <span>FLOODCAST © 2026</span>
        <span>INDIA HYDROLOGICAL MONITORING &amp; RESEARCH</span>
        <span>HISTORICAL &amp; EXPERIMENTAL — NOT FOR EMERGENCY USE</span>
      </footer>
    </main>
  )
}

const PAGE_PATHS: Record<AppPage, string> = {
  login: '/login',
  register: '/register',
  dashboard: '/dashboard',
  hydrology: '/monitoring',
  prediction: '/prediction',
}

const PAGE_TITLES: Record<AppPage, string> = {
  login: 'FloodCast · Sign In',
  register: 'FloodCast · Create Account',
  dashboard: 'FloodCast · Dashboard',
  hydrology: 'FloodCast · Monitoring Overview',
  prediction: 'FloodCast · Flood Prediction',
}

function getPageFromPathname(pathname: string): AppPage {
  const normalized = pathname.toLowerCase().replace(/\/+$/, '') || '/'
  if (normalized === '/dashboard') return 'dashboard'
  if (normalized === '/monitoring' || normalized === '/hydrology') return 'hydrology'
  if (normalized === '/prediction') return 'prediction'
  if (normalized === '/register') return 'register'
  if (normalized === '/login') return 'login'
  if (typeof window !== 'undefined' && window.sessionStorage.getItem('floodcast_authenticated') === 'true') {
    return 'dashboard'
  }
  return 'login'
}

function App() {
  const [page, setPage] = useState<AppPage>(() =>
    typeof window !== 'undefined' ? getPageFromPathname(window.location.pathname) : 'login',
  )
  const [backendStatus, setBackendStatus] = useState<BackendStatus>('checking')
  const [predictionGate, setPredictionGate] =
    useState<ProductionPredictionGateStatus | null>(null)

  const [stationForExplore, setStationForExplore] =
    useState<MonitoringStation | null>(null)
  const [basinForExplore, setBasinForExplore] = useState<string>('')
  const [dashboardState, setDashboardState] =
    useState<DashboardSessionState>(DEFAULT_DASHBOARD_STATE)

  const navigate = useCallback((nextPage: AppPage) => {
    if (typeof window !== 'undefined') {
      if (nextPage === 'dashboard' || nextPage === 'hydrology' || nextPage === 'prediction') {
        window.sessionStorage.setItem('floodcast_authenticated', 'true')
      } else if (nextPage === 'login') {
        window.sessionStorage.removeItem('floodcast_authenticated')
      }
      const nextPath = PAGE_PATHS[nextPage]
      if (window.location.pathname !== nextPath) {
        window.history.pushState({ page: nextPage }, '', nextPath)
      }
      document.title = PAGE_TITLES[nextPage]
    }
    setPage(nextPage)
  }, [])

  useEffect(() => {
    document.title = PAGE_TITLES[page]
  }, [page])

  useEffect(() => {
    const handlePopState = () => {
      setPage(getPageFromPathname(window.location.pathname))
    }
    window.addEventListener('popstate', handlePopState)
    return () => window.removeEventListener('popstate', handlePopState)
  }, [])

  useEffect(() => {
    let active = true

    const updateBackendStatus = async () => {
      const result = await checkBackendHealth()
      if (active) {
        setBackendStatus(result.status === 'ok' ? 'connected' : 'offline')
      }
      if (result.status === 'ok') {
        try {
          const gate = await getProductionPredictionStatus()
          if (active) setPredictionGate(gate)
        } catch {
          if (active) setPredictionGate(null)
        }
      } else if (active) {
        setPredictionGate(null)
      }
    }

    void updateBackendStatus()
    const interval = window.setInterval(() => void updateBackendStatus(), 15000)
    return () => {
      active = false
      window.clearInterval(interval)
    }
  }, [])

  if (page === 'register') {
    return <Register onSignIn={() => navigate('login')} />
  }

  if (page === 'hydrology') {
    return (
      <Suspense fallback={<div style={{ padding: '48px', textAlign: 'center', color: '#82968c' }}>Loading Monitoring Overview...</div>}>
        <Prediction
          onNavigate={navigate}
          onLogout={() => {
            setStationForExplore(null)
            setBasinForExplore('')
            setDashboardState(DEFAULT_DASHBOARD_STATE)
            navigate('login')
          }}
          backendStatus={backendStatus}
          initialStation={stationForExplore?.name ?? ''}
          initialBasin={basinForExplore || 'ALL'}
        />
      </Suspense>
    )
  }

  if (page === 'prediction') {
    return (
      <Suspense fallback={<div style={{ padding: '48px', textAlign: 'center', color: '#82968c' }}>Loading Flood Prediction Simulator...</div>}>
        <FloodPrediction
          onNavigate={navigate}
          onLogout={() => {
            setStationForExplore(null)
            setBasinForExplore('')
            setDashboardState(DEFAULT_DASHBOARD_STATE)
            navigate('login')
          }}
          backendStatus={backendStatus}
          initialBasin={basinForExplore || 'Godavari'}
          initialStationId={stationForExplore?.stationId ?? ''}
        />
      </Suspense>
    )
  }

  if (page === 'dashboard') {
    return (
      <Dashboard
        persisted={dashboardState}
        onUpdatePersisted={setDashboardState}
        onLogout={() => {
          setStationForExplore(null)
          setBasinForExplore('')
          setDashboardState(DEFAULT_DASHBOARD_STATE)
          navigate('login')
        }}
        onNavigate={navigate}
        onUseStation={(station, basin) => {
          setStationForExplore(station ?? null)
          setBasinForExplore(basin ?? '')
          navigate('hydrology')
        }}
        onSimulateBasin={(basinName, stationId) => {
          setBasinForExplore(basinName)
          if (stationId) {
            setStationForExplore({
              stationId,
              name: stationId,
              river: '',
              basin: basinName,
              latitude: 0,
              longitude: 0,
              status: '',
            })
          }
          navigate('prediction')
        }}
        backendStatus={backendStatus}
        predictionGate={predictionGate}
      />
    )
  }

  return (
    <Login
      onAccess={() => navigate('dashboard')}
      onCreateAccount={() => navigate('register')}
    />
  )
}

export default App
