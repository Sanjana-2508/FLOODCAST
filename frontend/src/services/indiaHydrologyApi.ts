
import type { MonitoringStation } from '../components/Globe/EarthGlobe'

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export interface IndiaWeatherResponse {
  source: string
  fetched_at: string
  current: {
    precipitation?: number | null
  }
  hourly: {
    time: string[]
    precipitation: number[]
  }
  rainfall_accumulation: {
    last_6h_mm: number
    last_24h_mm: number
  }
}

export async function getIndiaWeather(
  latitude: number,
  longitude: number
): Promise<IndiaWeatherResponse> {
  const response = await fetch(
    `${API_BASE_URL}/api/india/weather?latitude=${latitude}&longitude=${longitude}`
  )

  if (!response.ok) {
    throw new Error(`Weather API returned ${response.status}`)
  }

  return response.json()
}

interface CWCStation {
  station_id: string
  station?: string
  state?: string
  district?: string
  river?: string
  basin?: string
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
  measurementType: 'WATER_LEVEL' | 'DISCHARGE'
  district: string
  state: string
  stationType: string
  originalStationId: string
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
  const [cwcStations, dischargeStations] = await Promise.all([
    fetchStations<CWCStation>('/api/india/stations'),
    fetchStations<DischargeStation>('/api/india/discharge/stations'),
  ])

  const cwc: IndiaMonitoringStation[] = cwcStations.map((station) => ({
    stationId: `CWC:${station.station_id}`,
    originalStationId: station.station_id,
    name: station.station || station.station_id,
    river: station.river || 'River metadata unavailable',
    basin: station.basin || 'Basin metadata unavailable',
    state: station.state || 'State unavailable',
    latitude: Number(station.latitude),
    longitude: Number(station.longitude),
    status: 'HISTORICAL WATER-LEVEL DATA',
    source: 'CWC',
    measurementType: 'WATER_LEVEL',
    district: station.district || 'District unavailable',
    stationType: 'CWC GAUGE',
  }))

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
    measurementType: 'DISCHARGE',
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
}

export interface ObservationFilters {
  startDate?: string
  endDate?: string
  limit?: number
  offset?: number
}

export async function getStationObservations(
  station: IndiaMonitoringStation,
  filters: ObservationFilters = {},
): Promise<StationObservationResponse> {
  const endpoint =
    station.source === 'CWC'
      ? `/api/india/stations/${encodeURIComponent(station.originalStationId)}/observations`
      : `/api/india/discharge/stations/${encodeURIComponent(station.originalStationId)}/observations`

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
  const response = await fetch(`${API_BASE_URL}/api/india/basins`)

  if (!response.ok) {
    throw new Error(`Basin API returned ${response.status}`)
  }

  return response.json() as Promise<IndiaBasinsResponse>
}


export interface StationMonitoringResponse {
  station: Record<string, unknown>
  river_observation: {
    source: string
    classification: string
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

export async function getCwcStationMonitoring(
  station: MonitoringStation,
): Promise<StationMonitoringResponse> {
  if (!station.stationId.startsWith('CWC:')) {
    throw new Error('Monitoring endpoint currently supports CWC stations only.')
  }

  const originalStationId = station.stationId.replace('CWC:', '')

  const response = await fetch(
    `${API_BASE_URL}/api/india/stations/${encodeURIComponent(originalStationId)}/monitoring`,
  )

  if (!response.ok) {
    throw new Error(`Monitoring API returned ${response.status}`)
  }

  return response.json() as Promise<StationMonitoringResponse>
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
  const response = await fetch(
    `${API_BASE_URL}/api/india/discharge/stations/${encodeURIComponent(originalStationId)}/weather`,
  )

  if (!response.ok) {
    throw new Error(`Weather API returned ${response.status}`)
  }

  return response.json()
}