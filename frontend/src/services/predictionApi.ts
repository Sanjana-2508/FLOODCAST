const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export interface Basin {
  basin_id: string
  name: string
  country: string
  latitude: number | null
  longitude: number | null
  area_km2: number
  elevation_m: number
  slope_deg: number
}

export interface BasinListResponse {
  total_basins: number
  data_source: string
  basins: Basin[]
}

export interface CaravanForecast {
  basin_id: string
  forecast_origin_date: string
  forecast_date: string
  data_through_date: string
  forecast_horizon_days: number
  predicted_streamflow_mm_day: number
  predicted_discharge_m3_s: number
  catchment_area_km2: number
  unit: {
    streamflow: string
    discharge: string
  }
  data_source: string
  model: string
  data_type: string
  is_live_forecast: boolean
  note: string
}

async function apiRequest<T>(endpoint: string): Promise<T> {
  let response: Response

  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`)
  } catch {
    throw new Error(
      'Cannot connect to the backend. Please check whether the server is running.',
    )
  }

  const data = await response.json().catch(() => null)

  if (!response.ok) {
    throw new Error(
      data?.detail ||
        data?.message ||
        `Request failed. Server returned ${response.status}.`,
    )
  }

  if (!data) {
    throw new Error('The server returned an invalid response.')
  }

  return data as T
}

export async function getBasins(): Promise<BasinListResponse> {
  return apiRequest<BasinListResponse>('/api/caravan/basins')
}

export async function getBasinForecast(
  basinId: string,
): Promise<CaravanForecast> {
  return apiRequest<CaravanForecast>(
    `/api/caravan/basins/${encodeURIComponent(basinId)}/forecast`,
  )
}