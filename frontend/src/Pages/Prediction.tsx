
import { useEffect, useMemo, useState, type CSSProperties, type FormEvent } from 'react'

import {
  ArrowLeft,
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
} from 'lucide-react'

import {
  getIndianMonitoringStations,
  getStationObservations,
  type IndiaMonitoringStation,
  type IndiaObservation,
  type StationObservationResponse,
} from '../services/indiaHydrologyApi'

interface PredictionProps {
  onBack: () => void
  initialStation?: string
}

const PAGE_SIZE = 100

function Prediction({ onBack, initialStation = '' }: PredictionProps) {
  const [stations, setStations] = useState<IndiaMonitoringStation[]>([])
  const [selectedStationId, setSelectedStationId] = useState('')
  const [search, setSearch] = useState('')
  const [selectedState, setSelectedState] = useState('ALL')
  const [selectedBasin, setSelectedBasin] = useState('ALL')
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

  const basins = useMemo(
    () =>
      [...new Set(
        stations
          .map((station) => station.basin)
          .filter((basin) => basin !== 'Basin metadata unavailable'),
      )].sort((a, b) => a.localeCompare(b)),
    [stations],
  )

  const filteredStations = useMemo(() => {
    const query = search.trim().toLowerCase()

    return stations.filter((station) => {
      const matchesSearch =
        !query ||
        station.name.toLowerCase().includes(query) ||
        station.stationId.toLowerCase().includes(query) ||
        station.river.toLowerCase().includes(query) ||
        station.district.toLowerCase().includes(query) ||
        station.state.toLowerCase().includes(query)

      const matchesState =
        selectedState === 'ALL' || station.state === selectedState

      const matchesBasin =
        selectedBasin === 'ALL' || station.basin === selectedBasin

      const matchesSource =
        selectedSource === 'ALL' || station.source === selectedSource

      const matchesMeasurement =
        selectedMeasurement === 'ALL' ||
        station.measurementType === selectedMeasurement

      return (
        matchesSearch &&
        matchesState &&
        matchesBasin &&
        matchesSource &&
        matchesMeasurement
      )
    })
  }, [
    stations,
    search,
    selectedState,
    selectedBasin,
    selectedSource,
    selectedMeasurement,
  ])

  const selectedStation = stations.find(
    (station) => station.stationId === selectedStationId,
  )

  async function loadObservationPage(nextOffset: number) {
    if (!selectedStation) return

    try {
      setLoadingObservations(true)
      setError('')

      const result = await getStationObservations(selectedStation, {
        startDate: startDate || undefined,
        endDate: endDate || undefined,
        limit: PAGE_SIZE,
        offset: nextOffset,
      })

      setObservations(result)
      setOffset(nextOffset)
    } catch (err) {
      setObservations(null)
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to retrieve historical observations.',
      )
    } finally {
      setLoadingObservations(false)
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()

    if (startDate && endDate && startDate > endDate) {
      setError('Start date cannot be after end date.')
      return
    }

    loadObservationPage(0)
  }

  function handleStationChange(stationId: string) {
    setSelectedStationId(stationId)
    setObservations(null)
    setError('')
  }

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
    const date = new Date(timestamp)

    if (Number.isNaN(date.getTime())) return timestamp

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
    const status =
      observation.reading_status ??
      (observation.quality_flag === 'FINITE_UNVERIFIED'
        ? 'finite_unverified'
        : observation.quality_flag === 'NEGATIVE_REVIEW'
          ? 'negative_review'
          : observation.quality_flag === 'EXTREME_NEGATIVE_REVIEW'
            ? 'extreme_negative_review'
            : observation.quality_flag === 'MISSING_NONFINITE'
              ? 'missing_nonfinite'
              : observation.quality_flag === 'NON_NUMERIC_REVIEW'
                ? 'non_numeric_review'
                : 'unknown')

    switch (status) {
      case 'finite_unverified':
        return 'Measurement convention unverified'
      case 'negative_review':
      case 'extreme_negative_review':
        return 'Review required'
      case 'missing_nonfinite':
      case 'non_numeric_review':
        return 'Unavailable'
      default:
        return 'Quality not verified'
    }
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
      ? 'Central Water Commission · historical river water level'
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
    <main
      style={{
        minHeight: '100vh',
        background: '#030906',
        color: '#e0eee6',
        padding: '30px 5%',
        fontFamily: 'inherit',
        boxSizing: 'border-box',
      }}
    >
      <header
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '16px',
          paddingBottom: '25px',
          borderBottom: '1px solid rgba(255,255,255,0.08)',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '11px',
            fontSize: '19px',
            fontWeight: 800,
            letterSpacing: '1px',
          }}
        >
          <Waves color="#00ff9d" size={25} />
          FLOODCAST<span style={{ color: '#00ff9d' }}>.</span>
        </div>

        <button
          type="button"
          onClick={onBack}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            padding: '11px 16px',
            background: '#0b1913',
            border: '1px solid rgba(0,255,157,0.2)',
            borderRadius: '8px',
            color: '#d3e1d9',
            cursor: 'pointer',
          }}
        >
          <ArrowLeft size={16} />
          Back to Dashboard
        </button>
      </header>

      <section style={{ maxWidth: '1100px', margin: '50px auto' }}>
        <div
          style={{
            color: '#00ff9d',
            fontSize: '11px',
            fontWeight: 700,
            letterSpacing: '2px',
            marginBottom: '14px',
          }}
        >
          INDIA HYDROLOGICAL INTELLIGENCE / 02
        </div>

        <h1
          style={{
            fontSize: 'clamp(28px, 4vw, 42px)',
            margin: '0 0 12px',
            color: '#f0f7f2',
          }}
        >
          Indian river <span style={{ color: '#00ff9d' }}>monitoring.</span>
        </h1>

        <p
          style={{
            color: '#91a69a',
            fontSize: '14px',
            lineHeight: 1.8,
            maxWidth: '760px',
            marginBottom: '30px',
          }}
        >
          Explore Indian hydrological monitoring stations and retrieve
          historical river observations. FloodCast is designed to expand
          across India's river basins as additional verified datasets
          become available.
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
              CONNECTED DATA SOURCES
            </div>
            <div style={{ fontSize: '25px', fontWeight: 800, marginTop: '5px' }}>
              02
            </div>
            <small style={{ color: '#82968c' }}>CWC and Karnataka Water Department</small>
          </div>

          <div style={cardStyle}>
            <MapPin color="#00ff9d" size={19} />
            <div style={{ color: '#82968c', fontSize: '10px', marginTop: '12px' }}>
              AVAILABLE STATIONS
            </div>
            <div style={{ fontSize: '25px', fontWeight: 800, marginTop: '5px' }}>
              {loadingStations ? '...' : stations.length.toLocaleString('en-IN')}
            </div>
            <small style={{ color: '#82968c' }}>Across currently integrated datasets</small>
          </div>

          <div style={cardStyle}>
            <Activity color="#00ff9d" size={19} />
            <div style={{ color: '#82968c', fontSize: '10px', marginTop: '12px' }}>
              DATA MODE
            </div>
            <div style={{ fontSize: '18px', fontWeight: 800, marginTop: '9px' }}>
              Historical
            </div>
            <small style={{ color: '#82968c' }}>Not a live telemetry feed</small>
          </div>
        </div>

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
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>

          {selectedStation?.source === 'CWC' && (
            <div
              style={{
                marginBottom: '14px',
                padding: '12px',
                borderRadius: '8px',
                border: '1px solid rgba(230,189,117,0.22)',
                background: 'rgba(230,189,117,0.07)',
                color: '#e6bd75',
                fontSize: '11px',
                lineHeight: 1.6,
              }}
            >
              CWC readings are historical and measurement conventions are unverified.
              They are not validated for operational flood decisions.
            </div>
          )}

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
                onChange={(event) => setSelectedState(event.target.value)}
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
                onChange={(event) => setSelectedBasin(event.target.value)}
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
                onChange={(event) => setSelectedSource(event.target.value)}
              >
                <option value="ALL">All sources</option>
                <option value="CWC">Central Water Commission</option>
                <option value="KARNATAKA_WATER_DEPARTMENT">
                  Karnataka Water Department
                </option>
              </select>
            </div>

            <div>
              <label style={labelStyle}>Measurement</label>
              <select
                style={inputStyle}
                value={selectedMeasurement}
                onChange={(event) => setSelectedMeasurement(event.target.value)}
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
            style={{ ...inputStyle, cursor: 'pointer' }}
            value={selectedStationId}
            onChange={(event) => handleStationChange(event.target.value)}
            disabled={loadingStations || filteredStations.length === 0}
          >
            {filteredStations.length === 0 ? (
              <option value="">No matching stations</option>
            ) : (
              filteredStations.map((station) => (
                <option key={station.stationId} value={station.stationId}>
                  {station.name} — {station.state} — {station.source}
                </option>
              ))
            )}
          </select>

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
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px' }}>
                    {selectedStation.name}
                  </div>
                  <small style={{ color: '#82968c' }}>{selectedStation.stationId}</small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>STATE / DISTRICT</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px' }}>
                    {selectedStation.state}
                  </div>
                  <small style={{ color: '#82968c' }}>{selectedStation.district}</small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>RIVER / BASIN</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px' }}>
                    {selectedStation.river}
                  </div>
                  <small style={{ color: '#82968c' }}>{selectedStation.basin}</small>
                </div>

                <div style={cardStyle}>
                  <small style={{ color: '#82968c' }}>MEASUREMENT</small>
                  <div style={{ fontSize: '15px', fontWeight: 700, marginTop: '8px' }}>
                    {measurementName}
                  </div>
                  <small style={{ color: '#82968c' }}>{measurementUnit}</small>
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
                <div>Station type: {selectedStation.stationType}</div>
                <div>
                  Coordinates: {selectedStation.latitude.toFixed(5)},{' '}
                  {selectedStation.longitude.toFixed(5)}
                </div>
                <div>Data status: {selectedStation.status}</div>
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
        {observations && selectedStation && (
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
              {observations.data_source} · {observations.total_records.toLocaleString('en-IN')} matching records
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
                  {observations.unit || (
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
                  {observations.observations.length.toLocaleString('en-IN')} records
                </strong>
              </div>
            </div>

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
                  {observations.observations.map((observation, index) => (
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
                          style={{
                            color: qualityColor(observation.quality_flag),
                            fontWeight: 700,
                            display: 'block',
                          }}
                        >
                          {readingStatusLabel(observation)}
                        </span>
                        {selectedStation?.source === 'CWC' &&
                          observation.quality_flag && (
                            <span
                              style={{
                                display: 'block',
                                marginTop: '4px',
                                color: '#82968c',
                                fontSize: '9px',
                                fontWeight: 500,
                              }}
                            >
                              {observation.quality_flag}
                            </span>
                          )}
                      </td>

                      <td style={{ padding: '13px', color: '#a9bbb0' }}>
                        {observation.source_count ?? '—'}
                      </td>
                    </tr>
                  ))}

                  {observations.observations.length === 0 && (
                    <tr>
                      <td
                        colSpan={4}
                        style={{
                          padding: '25px',
                          textAlign: 'center',
                          color: '#82968c',
                        }}
                      >
                        No observations found for this date range.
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
                Showing {observations.total_records === 0 ? 0 : offset + 1}–{Math.min(offset + observations.observations.length, observations.total_records)} of {observations.total_records.toLocaleString('en-IN')}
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
                    offset + observations.observations.length >= observations.total_records ||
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

        {/* FORECAST READINESS */}
        <section
          style={{
            marginTop: '25px',
            padding: '22px',
            background: '#07130e',
            border: '1px solid rgba(0,255,157,0.13)',
            borderRadius: '14px',
          }}
        >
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
            <BrainCircuit size={18} />
            INDIA FLOOD FORECASTING
          </div>

          <h3 style={{ fontSize: '17px', marginBottom: '9px' }}>
            India-specific prediction model
          </h3>

          <p style={{ color: '#91a69a', fontSize: '12px', lineHeight: 1.8, margin: 0 }}>
            Forecasts are not currently enabled for these Indian datasets.
            The existing synthetic model is not being applied to Indian
            observations. Forecasting will be introduced after India-specific
            training, validation and measurement-reference checks.
          </p>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: '8px',
              color: '#e6bd75',
              fontSize: '11px',
              marginTop: '14px',
            }}
          >
            <AlertCircle size={15} />
            Historical monitoring available · Validated Indian forecasts pending
          </div>
        </section>

        <p
          style={{
            color: '#72877b',
            fontSize: '10px',
            lineHeight: 1.7,
            textAlign: 'center',
            marginTop: '25px',
          }}
        >
          Current integration covers the available CWC Cauvery and Karnataka
          discharge datasets. Nationwide coverage will expand as additional
          verified Indian datasets are integrated.
        </p>
      </section>
    </main>
  )
}

export default Prediction
