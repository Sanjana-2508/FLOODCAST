
import type { MonitoringStation } from '../components/Globe/EarthGlobe'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

/**
 * Parse an observation timestamp deterministically across browsers.
 * Naive ISO or space-separated timestamps (`YYYY-MM-DD HH:mm:ss` /
 * `YYYY-MM-DDTHH:mm:ss`) lack explicit offsets and are interpreted as UTC
 * (`assumed_utc_source_naive`) without mutating the source string.
 */
export function parseObservationTimestamp(
  timestamp: string | null | undefined,
): Date | null {
  if (!timestamp) return null
  const trimmed = timestamp.trim()
  if (!trimmed) return null
  const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed)
  const normalized = trimmed.replace(' ', 'T')
  const candidate = hasOffset ? normalized : `${normalized}Z`
  const parsed = new Date(candidate)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

interface CacheEntry<T> {
  value: T
  expiresAt: number
}

const MAX_RESPONSE_CACHE_ENTRIES = 120
const responseCache = new Map<string, CacheEntry<unknown>>()
const inflightRequests = new Map<string, Promise<unknown>>()

async function cachedRequest<T>(
  key: string,
  fetcher: () => Promise<T>,
  ttlMs = Number.POSITIVE_INFINITY,
): Promise<T> {
  const now = Date.now()
  const hit = responseCache.get(key)
  if (hit && hit.expiresAt > now) {
    return hit.value as T
  }
  const inflight = inflightRequests.get(key)
  if (inflight) {
    return inflight as Promise<T>
  }

  const promise = fetcher()
    .then((value) => {
      if (responseCache.size >= MAX_RESPONSE_CACHE_ENTRIES) {
        const oldestKey = responseCache.keys().next().value
        if (oldestKey !== undefined) responseCache.delete(oldestKey)
      }
      responseCache.set(key, {
        value,
        expiresAt: Number.isFinite(ttlMs) ? Date.now() + ttlMs : Number.POSITIVE_INFINITY,
      })
      return value
    })
    .finally(() => {
      inflightRequests.delete(key)
    })

  inflightRequests.set(key, promise)
  return promise
}

const WEATHER_CACHE_TTL_MS = 5 * 60 * 1000

export interface IndiaWeatherResponse {
  source: string
  fetched_at: string
  current: {
    time?: string | null
    precipitation?: number | null
  }
  hourly: {
    time: string[]
    precipitation: Array<number | null>
  }
  rainfall_accumulation: {
    last_6h_mm: number | null
    last_24h_mm: number | null
  }
}

export function formatFreshnessLabel(
  freshness: string | null | undefined,
): string {
  switch ((freshness || '').toLowerCase()) {
    case 'fresh':
      return 'Recent record'
    case 'stale':
      return 'Historical data'
    case 'future_timestamp':
      return 'Date review'
    case 'unavailable':
    case '':
      return 'Data unavailable'
    default:
      return freshness || 'Data unavailable'
  }
}

export function formatQualityLabel(
  qualityFlag: string | null | undefined,
  readingStatus?: string | null,
): string {
  const normalizedStatus = (readingStatus || '').toLowerCase()
  const normalizedFlag = (qualityFlag || '').toUpperCase()

  if (
    normalizedStatus === 'finite_unverified' ||
    normalizedFlag === 'FINITE_UNVERIFIED'
  ) {
    return 'Historical observation'
  }
  if (
    normalizedStatus === 'negative_review' ||
    normalizedStatus === 'extreme_negative_review' ||
    normalizedStatus === 'positive_unverified' ||
    normalizedFlag === 'POSITIVE_UNVERIFIED' ||
    normalizedFlag === 'NEGATIVE_REVIEW' ||
    normalizedFlag === 'EXTREME_NEGATIVE_REVIEW' ||
    normalizedFlag.includes('REVIEW')
  ) {
    return 'Quality review'
  }
  if (
    normalizedStatus === 'missing_nonfinite' ||
    normalizedStatus === 'non_numeric_review' ||
    normalizedFlag === 'MISSING_NONFINITE' ||
    normalizedFlag === 'NON_NUMERIC_REVIEW'
  ) {
    return 'Data unavailable'
  }
  return 'Historical observation'
}

export async function getIndiaWeather(
  latitude: number,
  longitude: number
): Promise<IndiaWeatherResponse> {
  const key = `weather:${latitude.toFixed(4)},${longitude.toFixed(4)}`
  return cachedRequest(
    key,
    async () => {
      const response = await fetch(
        `${API_BASE_URL}/api/india/weather?latitude=${latitude}&longitude=${longitude}`
      )

      if (!response.ok) {
        throw new Error(`Weather API returned ${response.status}`)
      }

      return response.json() as Promise<IndiaWeatherResponse>
    },
    WEATHER_CACHE_TTL_MS,
  )
}

interface CWCStation {
  station_id: string
  station?: string
  agency?: string
  source_type?: 'CWC' | 'STATE_PARTNER'
  measurement_type?: 'WATER_LEVEL' | 'DISCHARGE'
  unit?: 'm' | 'm3/sec'
  state?: string
  district?: string
  river?: string
  basin?: string
  basin_assignment_method?: string | null
  quality_flag?: string | null
  quality_notes?: string | null
  source_url?: string | null
  source_dataset?: string | null
  measurement_convention_status?: string | null
  latitude: number
  longitude: number
}

interface DischargeStation {
  station_id: string
  state?: string
  district?: string
  station_type?: string
  river?: string
  basin?: string
  latitude: number
  longitude: number
}

interface StationResponse<T> {
  total: number
  stations: T[]
}

export interface IndiaMonitoringStation extends MonitoringStation {
  source: 'CWC' | 'KARNATAKA_WATER_DEPARTMENT'
  sourceType: 'CWC' | 'STATE_PARTNER' | 'KWD'
  agency: string
  measurementType: 'WATER_LEVEL' | 'DISCHARGE'
  unit: 'm' | 'm3/sec'
  district: string
  state: string
  stationType: string
  originalStationId: string
  qualityFlag?: string | null
  qualityNotes?: string | null
  basinAssignmentMethod?: string | null
  sourceUrl?: string | null
  sourceDataset?: string | null
}

async function fetchStations<T>(endpoint: string): Promise<T[]> {
  const response = await fetch(`${API_BASE_URL}${endpoint}`)

  if (!response.ok) {
    throw new Error(`Station API returned ${response.status}`)
  }

  const data: StationResponse<T> = await response.json()
  return data.stations || []
}

export async function getIndianMonitoringStations():
Promise<IndiaMonitoringStation[]> {
  return cachedRequest('india:monitoring_stations', async () => {
    const [cwcStations, dischargeStations] = await Promise.all([
      fetchStations<CWCStation>('/api/india/stations'),
      fetchStations<DischargeStation>('/api/india/discharge/stations'),
    ])

    const cwc: IndiaMonitoringStation[] = cwcStations.map((station) => {
      const mtype = station.measurement_type === 'DISCHARGE' ? 'DISCHARGE' : 'WATER_LEVEL'
      const stype = station.source_type === 'STATE_PARTNER' ? 'STATE_PARTNER' : 'CWC'
      const agency = station.agency || 'CWC'
      const unit = station.unit || (mtype === 'DISCHARGE' ? 'm3/sec' : 'm')
      return {
        stationId: `CWC:${station.station_id}`,
        originalStationId: station.station_id,
        name: station.station || station.station_id,
        river: station.river && station.river !== '-' ? station.river : 'River metadata unavailable',
        basin: station.basin || 'Basin metadata unavailable',
        state: station.state || 'State unavailable',
        latitude: Number(station.latitude),
        longitude: Number(station.longitude),
        status:
          mtype === 'DISCHARGE'
            ? `HISTORICAL DISCHARGE DATA (${stype === 'STATE_PARTNER' ? agency : 'CWC'})`
            : `HISTORICAL WATER-LEVEL DATA (${stype === 'STATE_PARTNER' ? agency : 'CWC'})`,
        source: 'CWC',
        sourceType: stype,
        agency,
        measurementType: mtype,
        unit,
        district: station.district || 'District unavailable',
        stationType:
          stype === 'STATE_PARTNER'
            ? `${agency} (${mtype === 'DISCHARGE' ? 'Q' : 'WL'})`
            : mtype === 'DISCHARGE'
              ? 'CWC DISCHARGE GAUGE'
              : 'CWC WATER-LEVEL GAUGE',
        qualityFlag: station.quality_flag ?? null,
        qualityNotes: station.quality_notes ?? null,
        basinAssignmentMethod: station.basin_assignment_method ?? null,
        sourceUrl: station.source_url ?? null,
        sourceDataset: station.source_dataset ?? null,
      }
    })

    const discharge: IndiaMonitoringStation[] = dischargeStations.map((station) => ({
      stationId: `KWD:${station.station_id}`,
      originalStationId: station.station_id,
      name: station.station_id,
      river: station.river && station.river !== '-'
        ? station.river
        : 'River metadata unavailable',
      basin: station.basin && station.basin !== '-'
        ? station.basin
        : 'Basin metadata unavailable',
      state: station.state || 'State unavailable',
      latitude: Number(station.latitude),
      longitude: Number(station.longitude),
      status: 'HISTORICAL DISCHARGE DATA',
      source: 'KARNATAKA_WATER_DEPARTMENT',
      sourceType: 'KWD',
      agency: 'Karnataka Water Department',
      measurementType: 'DISCHARGE',
      unit: 'm3/sec',
      district: station.district || 'District unavailable',
      stationType: station.station_type || 'UNVERIFIED_WATER_STATION',
    }))

    return [...cwc, ...discharge].filter(
      (station) =>
        Number.isFinite(station.latitude) &&
        Number.isFinite(station.longitude) &&
        station.latitude >= -90 &&
        station.latitude <= 90 &&
        station.longitude >= -180 &&
        station.longitude <= 180,
    )
  })
}


export interface IndiaObservation {
  timestamp: string
  quality_flag: string | null
  reading_status?: (
    | 'finite_unverified'
    | 'negative_review'
    | 'extreme_negative_review'
    | 'missing_nonfinite'
    | 'non_numeric_review'
    | 'unknown'
  ) | null
  measurement_convention?: 'unknown' | null
  measurement_convention_status?: 'unverified' | null
  validated_for_flood_decisions?: boolean | null

  // CWC fields
  source_row?: number
  raw_reading?: string | null
  numeric_reading?: number | null

  // Karnataka discharge fields
  discharge?: number | null
  source_count?: number
}

export interface StationObservationResponse {
  station_id: string
  data_source: string
  total_records: number
  limit: number
  offset: number
  observations: IndiaObservation[]
  dataset_period?: string
  measurement?: string
  unit?: string
  data_type?: string
  freshness?: 'fresh' | 'stale' | 'unavailable'
  live_data?: boolean
  latest_observation?: string | null
  stale_after_days?: number
  stale_rule?: string
  measurement_convention?: string
  measurement_convention_status?: string
  validated_for_flood_decisions?: boolean
  station_actual_period?: {
    start: string | null
    end: string | null
  }
}

export interface ObservationFilters {
  startDate?: string
  endDate?: string
  limit?: number
  offset?: number
}

export async function getStationObservations(
  station: MonitoringStation & {
    source?: 'CWC' | 'KARNATAKA_WATER_DEPARTMENT'
    originalStationId?: string
  },
  filters: ObservationFilters = {},
): Promise<StationObservationResponse> {
  const isCwc =
    station.source === 'CWC' || station.stationId.startsWith('CWC:')
  const originalStationId =
    station.originalStationId ||
    station.stationId.replace(/^(CWC:|KWD:)/, '')

  const endpoint =
    isCwc
      ? `/api/india/stations/${encodeURIComponent(originalStationId)}/observations`
      : `/api/india/discharge/stations/${encodeURIComponent(originalStationId)}/observations`

  const params = new URLSearchParams()

  if (filters.startDate) params.set('start_date', filters.startDate)
  if (filters.endDate) params.set('end_date', filters.endDate)

  params.set('limit', String(filters.limit ?? 500))
  params.set('offset', String(filters.offset ?? 0))

  const response = await fetch(
    `${API_BASE_URL}${endpoint}?${params.toString()}`,
  )

  if (!response.ok) {
    throw new Error(`Observation API returned ${response.status}`)
  }

  return response.json() as Promise<StationObservationResponse>
}

export interface IndiaBasinFeature {
  type: 'Feature'
  properties: {
    ba_name?: string
    ba_code?: string
    area_sqkm?: number
    [key: string]: unknown
  }
  geometry: {
    type: 'MultiPolygon' | 'Polygon'
    coordinates: number[][][][] | number[][][]
  }
}

export interface IndiaBasinsResponse {
  source: string
  crs: string
  total_basins: number
  basins: IndiaBasinFeature[]
}

export async function getIndiaBasins(): Promise<IndiaBasinsResponse> {
  return cachedRequest('india:basins_geojson', async () => {
    const response = await fetch(`${API_BASE_URL}/api/india/basins`)

    if (!response.ok) {
      throw new Error(`Basin API returned ${response.status}`)
    }

    return response.json() as Promise<IndiaBasinsResponse>
  })
}


export interface StationMonitoringResponse {
  station: Record<string, unknown>
  river_observation: {
    source: string
    classification: string
    data_type?: string
    freshness?: 'fresh' | 'stale' | 'unavailable'
    live_data?: boolean
    latest_observation?: string | null
    stale_after_days?: number
    stale_rule?: string
    reading_status?: IndiaObservation['reading_status']
    measurement_convention?: IndiaObservation['measurement_convention']
    measurement_convention_status?: IndiaObservation['measurement_convention_status']
    validated_for_flood_decisions?: boolean | null
    observation: {
      timestamp: string
      numeric_reading: number | null
      raw_reading: string | null
      quality_flag: string | null
      reading_status?: IndiaObservation['reading_status']
      measurement_convention?: IndiaObservation['measurement_convention']
      measurement_convention_status?: IndiaObservation['measurement_convention_status']
      validated_for_flood_decisions?: boolean | null
    } | null
  }
  weather: {
    source: string
    fetched_at: string
    current: {
      time: string
      temperature_2m: number | null
      relative_humidity_2m: number | null
      precipitation: number | null
      wind_speed_10m: number | null
    }
    rainfall_accumulation: {
      last_6_hours_mm: number | null
      last_24_hours_mm: number | null
    }
  }
  monitoring_note: string
}

export interface CwcLatestObservationResponse {
  station_id: string
  data_source: string
  freshness: 'fresh' | 'stale' | 'unavailable'
  latest_observation: string | null
  measurement_convention_status: string
  validated_for_flood_decisions: boolean
  observation: {
    timestamp: string
    numeric_reading: number | null
    raw_reading: string | null
    quality_flag: string | null
    reading_status?: IndiaObservation['reading_status']
  } | null
}

export async function getCwcStationLatest(
  station: MonitoringStation,
): Promise<CwcLatestObservationResponse> {
  if (!station.stationId.startsWith('CWC:')) {
    throw new Error('Latest endpoint supports CWC stations only.')
  }
  const originalStationId = station.stationId.replace('CWC:', '')
  const response = await fetch(
    `${API_BASE_URL}/api/india/stations/${encodeURIComponent(originalStationId)}/latest`,
  )
  if (!response.ok) {
    throw new Error(`Latest observation API returned ${response.status}`)
  }
  return response.json() as Promise<CwcLatestObservationResponse>
}

export async function getCwcStationMonitoring(
  station: MonitoringStation,
): Promise<StationMonitoringResponse> {
  if (!station.stationId.startsWith('CWC:')) {
    throw new Error('Monitoring endpoint currently supports CWC stations only.')
  }

  const originalStationId = station.stationId.replace('CWC:', '')
  return cachedRequest(
    `cwc:monitoring:${originalStationId}`,
    async () => {
      const response = await fetch(
        `${API_BASE_URL}/api/india/stations/${encodeURIComponent(originalStationId)}/monitoring`,
      )

      if (!response.ok) {
        throw new Error(`Monitoring API returned ${response.status}`)
      }

      return response.json() as Promise<StationMonitoringResponse>
    },
    WEATHER_CACHE_TTL_MS,
  )
}

export interface KwdStationWeatherResponse {
  weather: {
    current: {
      temperature_2m: number | null
      relative_humidity_2m: number | null
      wind_speed_10m: number | null
    }
    rainfall_accumulation: {
      last_24_hours_mm: number | null
    }
  }
}

export async function getKwdStationWeather(station: MonitoringStation) {
  if (!station.stationId.startsWith('KWD:')) {
    throw new Error('Weather endpoint supports KWD stations only.')
  }

  const originalStationId = station.stationId.replace('KWD:', '')
  return cachedRequest(
    `kwd:weather:${originalStationId}`,
    async () => {
      const response = await fetch(
        `${API_BASE_URL}/api/india/discharge/stations/${encodeURIComponent(originalStationId)}/weather`,
      )

      if (!response.ok) {
        throw new Error(`Weather API returned ${response.status}`)
      }

      return response.json()
    },
    WEATHER_CACHE_TTL_MS,
  )
}

export interface CwcSummaryResponse {
  dataset: string
  agency: string
  period: string
  actual_period: {
    start: string | null
    end: string | null
  }
  data_type: string
  observation_type: string
  freshness: 'fresh' | 'stale' | 'unavailable'
  live_data: boolean
  latest_observation: string | null
  stale_after_days: number
  stale_rule: string
  stations: number
  observations: number
  state_coverage: Array<{ state: string; stations: number }>
  quality_summary: Array<{ quality_flag: string | null; records: number }>
  prediction_supported: boolean
}

export async function getCwcSummary(): Promise<CwcSummaryResponse> {
  return cachedRequest('cwc:summary', async () => {
    const response = await fetch(`${API_BASE_URL}/api/india/summary`)
    if (!response.ok) {
      throw new Error(`CWC summary API returned ${response.status}`)
    }
    return response.json() as Promise<CwcSummaryResponse>
  })
}

export interface KwdSummaryResponse {
  dataset: string
  agency: string
  measurement: string
  unit: string
  actual_period: {
    start: string | null
    end: string | null
  }
  stations: number
  raw_records: number
  canonical_observations: number
  conflicting_timestamps: number
  state_coverage: Array<{ state: string; stations: number }>
  station_types: Array<{ station_type: string; stations: number }>
  quality_summary: Array<{ quality_flag: string | null; record_count: number }>
  data_type: string
  freshness: 'fresh' | 'stale' | 'unavailable'
  live_data: boolean
  latest_observation: string | null
  stale_after_days: number
  stale_rule: string
  prediction_supported: boolean
  sampling: string
}

export async function getKwdSummary(): Promise<KwdSummaryResponse> {
  return cachedRequest('kwd:summary', async () => {
    const response = await fetch(`${API_BASE_URL}/api/india/discharge/summary`)
    if (!response.ok) {
      throw new Error(`KWD summary API returned ${response.status}`)
    }
    return response.json() as Promise<KwdSummaryResponse>
  })
}

export interface KwdStationDetailsResponse {
  station_id: string
  state?: string
  district?: string
  station_type?: string
  river?: string
  basin?: string
  latitude: number
  longitude: number
  data_type: string
  freshness: 'fresh' | 'stale' | 'unavailable'
  live_data: boolean
  latest_observation: string | null
  latest_value?: number | null
  latest_quality_flag?: string | null
  unit?: string
  availability: string
  station_metadata: 'available' | 'unavailable'
  observation_availability: 'available' | 'unavailable'
  stale_after_days: number
  stale_rule: string
}

export async function getKwdStationDetails(
  station: MonitoringStation,
): Promise<KwdStationDetailsResponse> {
  if (!station.stationId.startsWith('KWD:')) {
    throw new Error('Discharge station details endpoint supports KWD stations only.')
  }
  const originalStationId = station.stationId.replace('KWD:', '')
  return cachedRequest(`kwd:details:${originalStationId}`, async () => {
    const response = await fetch(
      `${API_BASE_URL}/api/india/discharge/stations/${encodeURIComponent(originalStationId)}`,
    )
    if (!response.ok) {
      throw new Error(`KWD station details API returned ${response.status}`)
    }
    return response.json() as Promise<KwdStationDetailsResponse>
  })
}

export interface PachegaonImdObservation {
  timestamp: string
  rainfall_mm: number
  unit: string
  quality_status: string
  validation_status: string
  source: string
  source_reference: string
  grid_station_id: string
  latitude: number
  longitude: number
}

export interface PachegaonImdRainfallResponse {
  status: 'available' | 'unavailable'
  station_id: string
  station: string
  basin: string
  spatial_coverage: string
  data_type: string
  units: string | null
  observation_timestamp: string | null
  observations: PachegaonImdObservation[]
  source?: string | null
  source_reference?: string | null
  download_reference?: string | null
  grid_station_id?: string
  nearest_grid_coordinates?: {
    latitude: number
    longitude: number
  }
  alignment?: string
  cadence?: string
  coverage?: string
  used_in_forecast: boolean
  reason?: string
  missing?: string[]
  limitations?: string[]
  issues?: string[]
}

export async function getPachegaonImdRainfall(
  observationTimestamp?: string,
): Promise<PachegaonImdRainfallResponse> {
  const query = observationTimestamp
    ? `?observation_timestamp=${encodeURIComponent(observationTimestamp)}`
    : ''
  return cachedRequest(`pachegaon:rainfall:${query}`, async () => {
    const response = await fetch(
      `${API_BASE_URL}/api/experimental/pachegaon/rainfall${query}`,
    )
    if (!response.ok) {
      throw new Error(`Pachegaon rainfall API returned ${response.status}`)
    }
    return response.json() as Promise<PachegaonImdRainfallResponse>
  })
}

export interface PachegaonForecastHorizon {
  horizon: '1h' | '6h' | '24h'
  horizon_minutes: number
  forecast_timestamp: string
  forecast_water_level: number
  predicted_change: number
  uncertainty: string
}

export interface PachegaonExperimentalForecastResponse {
  status: 'available' | 'unavailable'
  station_id: string
  station: string
  basin: string
  forecast_generation_timestamp: string
  forecast_method: string
  experimental_status: string
  measurement_convention: string
  measurement_convention_status: string
  validated_for_flood_decisions: boolean
  rainfall_inputs: PachegaonImdRainfallResponse
  limitations: string[]
  latest_observed_water_level: number | null
  latest_observation_timestamp: string | null
  observation_source_row: number | null
  observation_quality_flag: string | null
  data_freshness: 'fresh' | 'stale' | 'unavailable' | 'future_timestamp'
  forecasts: PachegaonForecastHorizon[]
  reason?: string
}

export async function getPachegaonExperimentalForecast(): Promise<PachegaonExperimentalForecastResponse> {
  return cachedRequest('pachegaon:forecast', async () => {
    const response = await fetch(
      `${API_BASE_URL}/api/experimental/pachegaon/forecast`,
    )
    if (!response.ok) {
      throw new Error(`Pachegaon experimental forecast API returned ${response.status}`)
    }
    return response.json() as Promise<PachegaonExperimentalForecastResponse>
  })
}

export interface ProductionPredictionGateStatus {
  httpStatus: number
  status: string
  data_type: string
  freshness: string
  live_data: boolean
  operational_warnings_available: boolean
  experimental_simulator_available: boolean
  message: string
}

let cachedProductionGateStatus: ProductionPredictionGateStatus | null = null
let pendingProductionGateRequest: Promise<ProductionPredictionGateStatus> | null = null

export async function getProductionPredictionStatus(
  forceRefresh = false,
): Promise<ProductionPredictionGateStatus> {
  if (!forceRefresh && cachedProductionGateStatus) {
    return cachedProductionGateStatus
  }
  if (!forceRefresh && pendingProductionGateRequest) {
    return pendingProductionGateRequest
  }

  pendingProductionGateRequest = (async () => {
    const response = await fetch(`${API_BASE_URL}/api/predictions/status`)
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail ?? payload ?? {}
    const gateCode =
      typeof detail.http_gate_status === 'number'
        ? detail.http_gate_status
        : response.status === 200
          ? 503
          : response.status
    const statusObj: ProductionPredictionGateStatus = {
      httpStatus: gateCode,
      status: detail.status ?? 'gated_unvalidated',
      data_type: detail.data_type ?? 'synthetic_development',
      freshness: detail.freshness ?? 'unavailable',
      live_data: Boolean(detail.live_data),
      operational_warnings_available: Boolean(detail.operational_warnings_available),
      experimental_simulator_available:
        detail.experimental_simulator_available !== false,
      message:
        detail.message ??
        'Operational flood warnings remain gated; experimental scenario forecasting is active.',
    }
    cachedProductionGateStatus = statusObj
    return statusObj
  })()

  try {
    return await pendingProductionGateRequest
  } finally {
    pendingProductionGateRequest = null
  }
}

export type RainfallPeriod = 'daily' | 'monthly' | 'monsoon_jjas' | 'annual'

export interface IndiaImdGridCell {
  latitude: number
  longitude: number
  rainfall_mm: number
  valid_days: number
  intensity_band: 'no_rain' | 'light' | 'moderate' | 'heavy' | 'very_heavy'
  data_origin?: 'real' | 'modelled'
  classification?: 'Observed' | 'Estimated'
  generation_method?: string
  source_inputs?: string
  uncertainty?: string
}

export interface IndiaImdGridResponse {
  status: 'available' | 'estimated' | 'unavailable'
  data_origin: 'real' | 'modelled'
  classification?: 'Observed' | 'Estimated' | 'Unavailable'
  data_type: string
  source: string
  source_reference?: string
  download_reference?: string
  product?: string
  spatial_resolution?: string
  sampling_step_degrees?: number
  period: RainfallPeriod
  period_label?: string
  year?: number
  available_years?: number[]
  day_count?: number
  units: string
  coverage?: string
  cell_count?: number
  observed_cell_count?: number
  estimated_cell_count?: number
  summary?: {
    mean_rainfall_mm: number | null
    max_rainfall_mm: number | null
  }
  pachegaon_nearest_grid: {
    grid_station_id: string
    latitude: number
    longitude: number
    rainfall_mm: number | null
    unit: string
    is_rain_gauge: boolean
    alignment: string
    data_origin: 'real' | 'modelled'
    classification?: 'Observed' | 'Estimated'
  } | null
  cells: IndiaImdGridCell[]
  estimated_cells?: IndiaImdGridCell[]
  scenario_overlay: {
    data_origin: 'synthetic'
    classification?: string
    scenario_id: string
    generated_at: string
    method: string
    cells: Array<{
      latitude: number
      longitude: number
      rainfall_mm: number
      data_origin: 'synthetic'
    }>
  } | null
  limitations?: string[]
  reason?: string
}

export async function getIndiaImdRainfallGrid(options: {
  observationDate?: string
  period?: RainfallPeriod
  month?: number
  year?: number
  step?: number
  includeEstimated?: boolean
  includeScenarioOverlay?: boolean
} = {}): Promise<IndiaImdGridResponse> {
  const params = new URLSearchParams()
  if (options.observationDate) params.set('observation_date', options.observationDate)
  if (options.period) params.set('period', options.period)
  if (options.month !== undefined) params.set('month', String(options.month))
  if (options.year !== undefined) params.set('year', String(options.year))
  if (options.step !== undefined) params.set('step', String(options.step))
  if (options.includeEstimated !== undefined) {
    params.set('include_estimated', String(options.includeEstimated))
  }
  if (options.includeScenarioOverlay) params.set('include_scenario_overlay', 'true')

  const query = params.toString()
  return cachedRequest(`imd:grid:${query}`, async () => {
    const response = await fetch(
      `${API_BASE_URL}/api/experimental/rainfall/grid?${query}`,
    )
    if (!response.ok) {
      throw new Error(`IMD rainfall grid API returned ${response.status}`)
    }
    return response.json() as Promise<IndiaImdGridResponse>
  })
}

export interface BasinSummaryItem {
  name: string
  code?: string | null
  state?: string | null
  area_sqkm?: number | null
  centroid: {
    latitude: number
    longitude: number
  }
  bounds: {
    min_lon: number
    min_lat: number
    max_lon: number
    max_lat: number
  }
}

export async function getIndiaBasinSummaries(): Promise<{
  total: number
  basins: BasinSummaryItem[]
}> {
  return cachedRequest('india:basin_summaries', async () => {
    const response = await fetch(`${API_BASE_URL}/api/india/basins/summaries`)
    if (!response.ok) {
      throw new Error(`Basin summaries API returned ${response.status}`)
    }
    return response.json()
  })
}

export interface BasinStationItem {
  station_id: string
  original_station_id: string
  name: string
  agency?: string | null
  source_type?: 'CWC' | 'STATE_PARTNER' | null
  measurement_type?: 'WATER_LEVEL' | 'DISCHARGE' | null
  river?: string | null
  state?: string | null
  latitude: number
  longitude: number
  latest_reading?: number | null
  latest_timestamp?: string | null
  unit?: string | null
  quality_flag?: string | null
  observation_availability?: 'available' | 'unavailable'
  freshness: 'fresh' | 'stale' | 'unavailable'
  measurement_convention_status?: string
}

export interface BasinOverviewResponse {
  basin: {
    name: string
    code?: string | null
    state?: string | null
    area_sqkm?: number | null
    source_agency: string
    hydrological_observation_sites?: number | null
    utilizable_surface_water_bcm?: number | null
    average_annual_runoff_bcm?: number | null
    centroid: { latitude: number; longitude: number }
    bounds: {
      min_lon: number
      min_lat: number
      max_lon: number
      max_lat: number
    }
  }
  stations: {
    total: number
    cwc_count: number
    state_partner_count?: number
    cwc_water_level_count?: number
    cwc_discharge_count?: number
    kwd_count: number
    cwc: BasinStationItem[]
    kwd: BasinStationItem[]
  }
  historical_availability: {
    cwc_water_level_stations: number
    kwd_discharge_stations: number
    kwd_with_observations: number
    cwc_convention_status: string
    live_telemetry: boolean
  }
  imd_rainfall_2024: {
    status: 'available' | 'estimated' | 'unavailable'
    data_origin: 'real' | 'modelled'
    classification?: 'Observed' | 'Estimated' | 'Unavailable'
    source?: string
    spatial_resolution: string
    period: string
    period_label?: string
    year?: number
    available_years?: number[]
    units?: string
    cell_count: number
    mean_rainfall_mm: number | null
    max_rainfall_mm: number | null
    jjas_mean_mm?: number | null
    non_monsoon_mean_mm?: number | null
    monsoon_share_pct?: number | null
  }
  hydrological_patterns?: {
    cwc_latest_median_level: number | null
    cwc_latest_min_level: number | null
    cwc_latest_max_level: number | null
    estimated_long_term_mean_discharge_m3s: number | null
    estimated_discharge_method: string
    generated_at: string
  }
  flood_indicators?: {
    monsoon_rainfall_concentration_pct: number | null
    observed_station_coverage_total: number
    cwc_stations_requiring_review: number
    cwc_convention_status: string
    operational_warning_status: string
  }
  experimental_research: {
    supported: boolean
    station: string | null
    station_id: string | null
    summary: string
  }
  operational_risk_classification: string
  limitations: string[]
}

export async function getIndiaBasinOverview(
  basinName: string,
  period: 'daily' | 'monsoon_jjas' | 'annual' = 'monsoon_jjas',
  observationDate?: string,
  year?: number,
): Promise<BasinOverviewResponse> {
  const params = new URLSearchParams({ period })
  if (observationDate) params.set('observation_date', observationDate)
  if (year !== undefined) params.set('year', String(year))
  const query = params.toString()
  return cachedRequest(`india:basin_overview:${basinName}:${query}`, async () => {
    const response = await fetch(
      `${API_BASE_URL}/api/india/basins/${encodeURIComponent(basinName)}/overview?${query}`,
    )
    if (!response.ok) {
      throw new Error(`Basin overview API returned ${response.status}`)
    }
    return response.json() as Promise<BasinOverviewResponse>
  })
}

export interface HybridRealObservation {
  timestamp: string
  value: number | null
  raw_reading?: string | null
  quality_flag: string | null
  reading_status?: string | null
  source_count?: number | null
  data_origin: 'real'
}

export interface HybridModelledEstimate {
  timestamp: string
  estimated_value: number
  unit: string
  data_origin: 'modelled'
  generation_method: string
  generated_at: string
  source_inputs: string
  replaced_quality_flag: string | null
  uncertainty: string
  validated_for_flood_decisions: boolean
}

export interface HybridStationSeriesResponse {
  station_id: string
  original_station_id: string
  source: 'CWC' | 'KWD'
  station: Record<string, unknown>
  unit: string
  measurement_convention_status: string
  validated_for_flood_decisions: boolean
  observation_availability: 'available' | 'unavailable'
  freshness: 'fresh' | 'stale' | 'unavailable' | 'future_timestamp'
  latest_observation: string | null
  timestamp_timezone_status?: string
  timestamp_timezone_note?: string
  available_date_range?: {
    start: string | null
    end: string | null
  } | null
  applied_date_range?: {
    start: string | null
    end: string | null
  } | null
  total_records: number
  real_observations: HybridRealObservation[]
  modelled_estimates: HybridModelledEstimate[]
  provenance_summary: {
    real_record_count: number
    valid_real_count: number
    missing_or_flagged_count: number
    modelled_estimate_count: number
    modelled_status: 'available' | 'not_needed' | 'unavailable'
    modelled_method: string | null
    storage_category: string
    original_dataset_modified: boolean
  }
}

export async function getHybridStationSeries(
  station: MonitoringStation & {
    source?: 'CWC' | 'KARNATAKA_WATER_DEPARTMENT'
    originalStationId?: string
  },
  options: {
    startDate?: string
    endDate?: string
    limit?: number
    includeModelled?: boolean
  } = {},
): Promise<HybridStationSeriesResponse> {
  const isCwc = station.source === 'CWC' || station.stationId.startsWith('CWC:')
  const source = isCwc ? 'CWC' : 'KWD'
  const stationId =
    station.originalStationId || station.stationId.replace(/^(CWC:|KWD:)/, '')
  const params = new URLSearchParams({
    source,
    station_id: stationId,
    limit: String(options.limit ?? 100),
    include_modelled: String(options.includeModelled ?? true),
  })
  if (options.startDate) params.set('start_date', options.startDate)
  if (options.endDate) params.set('end_date', options.endDate)

  const response = await fetch(
    `${API_BASE_URL}/api/experimental/hybrid/series?${params.toString()}`,
  )
  if (!response.ok) {
    throw new Error(`Hybrid station series API returned ${response.status}`)
  }
  return response.json() as Promise<HybridStationSeriesResponse>
}

export interface Phase4CScenarioMetrics {
  record_count: number
  total_cumulative_rainfall_mm: number
  mean_hourly_rainfall_mm: number
  maximum_hourly_rainfall_mm: number
  maximum_rolling_3_hour_mm: number | null
  maximum_rolling_6_hour_mm: number | null
  zero_rainfall_hours: number
  illustrative_intensity_band_counts: Record<string, number>
  illustrative_intensity_bands_mm: Record<string, number>
}

export interface Phase4CScenariosResponse {
  analysis_status: string
  analysis_type: string
  data_origin: 'synthetic'
  validation_status: 'scenario_only'
  scenarios: Record<
    string,
    {
      status: string
      scenario_id: string
      metrics: Phase4CScenarioMetrics | null
      issues: string[]
    }
  >
  series: Record<
    string,
    Array<{
      timestamp: string
      rainfall_mm: number
      data_origin: string
      scenario_id: string
      random_seed: number
      assumptions: string
    }>
  >
  limitations: string[]
}

export async function getPhase4CScenarios(): Promise<Phase4CScenariosResponse> {
  const response = await fetch(`${API_BASE_URL}/api/experimental/scenarios/phase4c`)
  if (!response.ok) {
    throw new Error(`Benchmark scenarios API returned ${response.status}`)
  }
  return response.json() as Promise<Phase4CScenariosResponse>
}

export type ScenarioIntensityProfile =
  | 'uniform'
  | 'monsoon_peak'
  | 'cloudburst_pulse'
  | 'receding'

export interface ScenarioSimulationRequest {
  basin_name: string
  station_id?: string | null
  rainfall_mm_per_hour: number
  baseline_discharge_m3s: number
  duration_hours: number
  intensity_profile: ScenarioIntensityProfile
  soil_saturation_factor: number
  random_seed: number
}

export interface ScenarioSimulationResponse {
  status: string
  data_origin: 'scenario'
  experimental_status: string
  operational_warning: boolean
  validated_for_flood_decisions: boolean
  generated_at: string
  parameters: ScenarioSimulationRequest
  summary: {
    total_rainfall_mm: number
    peak_rainfall_mm_hr: number
    baseline_discharge_m3s: number
    peak_simulated_discharge_m3s: number
    discharge_increase_pct: number | null
    time_to_peak_hour: number
    effective_runoff_coefficient: number
  }
  historical_context: {
    basin_name: string
    basin_area_sqkm: number | null
    cwc_station_count: number
    kwd_station_count: number
    imd_2024_monsoon_mean_mm: number | null
    imd_2024_monsoon_max_mm: number | null
    selected_station_id: string | null
    data_origin: 'real'
  } | null
  timeline: Array<{
    hour: number
    timestamp: string
    rainfall_mm: number
    cumulative_rainfall_mm: number
    simulated_discharge_m3s: number
    simulated_stage_rise_m: number
    data_origin: 'scenario'
  }>
  assumptions: string[]
  limitations: string[]
}

export async function simulateHydrologicalScenario(
  request: ScenarioSimulationRequest,
): Promise<ScenarioSimulationResponse> {
  const response = await fetch(`${API_BASE_URL}/api/experimental/scenarios/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
  if (!response.ok) {
    throw new Error(`Scenario simulation API returned ${response.status}`)
  }
  return response.json() as Promise<ScenarioSimulationResponse>
}

export interface StationShortTermProjectionResponse {
  status: 'available' | 'unavailable'
  station_id: string
  source: 'CWC' | 'KWD'
  station?: Record<string, unknown>
  unit: string
  measurement_convention_status?: string
  freshness?: string
  basis?: 'Observed' | 'Estimated'
  anchor_value?: number
  anchor_timestamp?: string
  anchor_age_days?: number | null
  stale_baseline_warning?: boolean
  timestamp_timezone_status?: string
  timestamp_timezone_note?: string
  method?: string
  supported_horizons: string[]
  unsupported_horizons: Array<{ horizon: string; reason: string }>
  projections: Array<{
    horizon: '1h' | '6h' | '24h'
    horizon_minutes: number
    target_timestamp: string
    projected_value: number
    predicted_change: number
    uncertainty_band: string
    classification: 'Scenario Forecast'
    basis: 'Observed' | 'Estimated'
  }>
  validated_for_flood_decisions: boolean
  reason?: string
  limitations?: string[]
}

export async function getStationShortTermProjections(
  station: MonitoringStation & {
    source?: 'CWC' | 'KARNATAKA_WATER_DEPARTMENT'
    originalStationId?: string
  },
): Promise<StationShortTermProjectionResponse> {
  const isCwc = station.source === 'CWC' || station.stationId.startsWith('CWC:')
  const source = isCwc ? 'CWC' : 'KWD'
  const stationId =
    station.originalStationId || station.stationId.replace(/^(CWC:|KWD:)/, '')
  const params = new URLSearchParams({ source, station_id: stationId })
  const response = await fetch(
    `${API_BASE_URL}/api/experimental/projections/station?${params.toString()}`,
  )
  if (!response.ok) {
    throw new Error(`Station projections API returned ${response.status}`)
  }
  return response.json() as Promise<StationShortTermProjectionResponse>
}