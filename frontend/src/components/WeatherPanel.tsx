
import {
  CloudRain,
  Droplets,
  TrendingUp,
  CalendarDays,
} from 'lucide-react'

import { memo, useEffect, useRef, useState } from 'react'
import { getIndiaWeather } from '../services/indiaHydrologyApi'

type RainfallDay = {
  day: string
  dateIso: string
  value: number | null
}

type RainfallSignal = {
  level: string
  highestRainfall: number | null
  day: string
  dateIso: string
  available: boolean
}

export interface HistoricalImdSummary {
  available: boolean
  valueMm: number | null
  classification: 'Observed' | 'Estimated' | 'Unavailable'
  periodLabel: string
  locationLabel: string
  dateLabel: string
  source: string
}

interface WeatherPanelProps {
  latitude: number
  longitude: number
  onRainfallSignal: (signal: RainfallSignal) => void
  historicalImdSummary?: HistoricalImdSummary | null
}

function WeatherPanel({
  latitude,
  longitude,
  onRainfallSignal,
  historicalImdSummary = null,
}: WeatherPanelProps) {
  const [rainfallData, setRainfallData] = useState<RainfallDay[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const requestSeqRef = useRef(0)
  const lastValidRef = useRef<{ key: string; days: RainfallDay[] } | null>(null)

  // Fetch Open-Meteo estimated forecast whenever coordinates change.
  useEffect(() => {
    let cancelled = false
    const requestId = ++requestSeqRef.current
    const coordKey = `${latitude.toFixed(4)},${longitude.toFixed(4)}`

    async function loadWeather() {
      try {
        setLoading(true)
        setError('')
        if (lastValidRef.current?.key !== coordKey) {
          setRainfallData([])
        }

        const weather = await getIndiaWeather(latitude, longitude)
        if (cancelled || requestId !== requestSeqRef.current) return

        const hourlyTimes = Array.isArray(weather.hourly?.time)
          ? weather.hourly.time
          : []
        const hourlyPrecip = Array.isArray(weather.hourly?.precipitation)
          ? weather.hourly.precipitation
          : []
        if (hourlyTimes.length === 0 || hourlyPrecip.length === 0) {
          throw new Error('Hourly precipitation forecast unavailable.')
        }

        // Anchor 7-day forecast buckets to Open-Meteo's IST date ("YYYY-MM-DD") so browser timezone never shifts hours.
        const anchorIso =
          (typeof weather.current?.time === 'string' && weather.current.time.slice(0, 10)) ||
          (typeof hourlyTimes[0] === 'string' && hourlyTimes[0].slice(0, 10)) ||
          new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date())

        const [yStr, mStr, dStr] = anchorIso.split('-')
        const anchorUtc = new Date(Date.UTC(Number(yStr), Number(mStr) - 1, Number(dStr)))

        const days: RainfallDay[] = Array.from(
          { length: 7 },
          (_, index) => {
            const date = new Date(anchorUtc)
            date.setUTCDate(anchorUtc.getUTCDate() + index)

            const dateKey = [
              date.getUTCFullYear(),
              String(date.getUTCMonth() + 1).padStart(2, '0'),
              String(date.getUTCDate()).padStart(2, '0'),
            ].join('-')

            let validHours = 0
            const total = hourlyTimes.reduce(
              (sum, time, i) => {
                if (typeof time !== 'string') return sum
                const hourKey = time.slice(0, 10)
                if (hourKey !== dateKey) return sum
                const precip = hourlyPrecip[i]
                if (typeof precip !== 'number' || !Number.isFinite(precip)) {
                  return sum
                }
                validHours += 1
                return sum + precip
              },
              0,
            )

            return {
              day: date.toLocaleDateString('en-US', {
                weekday: 'short',
                timeZone: 'UTC',
              }),
              dateIso: dateKey,
              value: validHours > 0 ? Math.round(total * 10) / 10 : null,
            }
          },
        )

        if (cancelled || requestId !== requestSeqRef.current) return
        lastValidRef.current = { key: coordKey, days }
        setRainfallData(days)
      } catch {
        if (cancelled || requestId !== requestSeqRef.current) return
        if (lastValidRef.current?.key === coordKey && lastValidRef.current.days.length > 0) {
          setRainfallData(lastValidRef.current.days)
          setError('')
        } else {
          setError('Open-Meteo forecast temporarily unavailable for these coordinates.')
        }
      } finally {
        if (!cancelled && requestId === requestSeqRef.current) {
          setLoading(false)
        }
      }
    }

    loadWeather()

    const refresh = window.setInterval(
      loadWeather,
      15 * 60 * 1000,
    )

    return () => {
      cancelled = true
      window.clearInterval(refresh)
    }
  }, [latitude, longitude])

  // Report rainfall assessment to the parent component.
  // This hook always runs, including during loading and error renders.
  useEffect(() => {
    if (loading) return
    if (error || rainfallData.length === 0) {
      onRainfallSignal({
        level: 'Unavailable',
        highestRainfall: null,
        day: '',
        dateIso: '',
        available: false,
      })
      return
    }

    const validDays = rainfallData.filter(
      (d): d is RainfallDay & { value: number } => d.value !== null,
    )
    if (validDays.length === 0) {
      onRainfallSignal({
        level: 'Unavailable',
        highestRainfall: null,
        day: '',
        dateIso: '',
        available: false,
      })
      return
    }

    const highestDay = validDays.reduce((highest, day) =>
      day.value > highest.value ? day : highest,
    )

    const level =
      highestDay.value >= 50
        ? 'High'
        : highestDay.value >= 20
          ? 'Moderate'
          : highestDay.value > 0
            ? 'Low'
            : 'Dry (0.0 mm)'

    onRainfallSignal({
      level,
      highestRainfall: highestDay.value,
      day: highestDay.day,
      dateIso: highestDay.dateIso,
      available: true,
    })
  }, [loading, error, rainfallData, onRainfallSignal])

  const maxRainfall = 80

  function getIntensity(value: number | null) {
    if (value === null) return 'Data unavailable'
    if (value === 0) return 'Dry (0.0)'
    if (value < 15) return 'Low'
    if (value < 35) return 'Moderate'
    if (value < 55) return 'Heavy'
    return 'Very heavy'
  }

  const renderHistoricalStrip = () => {
    if (!historicalImdSummary) return null
    return (
      <div
        style={{
          marginTop: '14px',
          padding: '12px 14px',
          background: 'rgba(56,189,248,0.07)',
          border: '1px solid rgba(56,189,248,0.22)',
          borderRadius: '9px',
          fontSize: '11px',
          lineHeight: 1.6,
        }}
      >
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <strong style={{ color: '#38bdf8' }}>
            Historical IMD rainfall — {historicalImdSummary.classification}
          </strong>
          <strong style={{ color: historicalImdSummary.available && historicalImdSummary.valueMm !== null ? '#e0eee6' : '#e6bd75' }}>
            {historicalImdSummary.available && historicalImdSummary.valueMm !== null
              ? `${historicalImdSummary.valueMm.toFixed(2)} mm`
              : 'Unavailable'}
          </strong>
        </div>
        <div style={{ color: '#9eb6aa', fontSize: '10px', marginTop: '4px' }}>
          {historicalImdSummary.locationLabel} · {historicalImdSummary.periodLabel} · {historicalImdSummary.source}
        </div>
      </div>
    )
  }

  // All hooks are declared above these conditional returns.
  if (loading) {
    return (
      <section
        style={{
          background: '#07130e',
          border: '1px solid rgba(0,255,157,0.13)',
          borderRadius: '14px',
          padding: '22px',
          color: '#e0eee6',
          minWidth: 0,
          height: '100%',
          boxSizing: 'border-box',
        }}
      >
        {renderHistoricalStrip()}
        <p style={{ margin: '12px 0 0', fontSize: '12px', color: '#91a69a' }}>
          Loading 7-day Open-Meteo forecast...
        </p>
      </section>
    )
  }

  if (error) {
    return (
      <section
        style={{
          background: '#07130e',
          border: '1px solid rgba(255,156,115,0.25)',
          borderRadius: '14px',
          padding: '22px',
          color: '#ff9c73',
          minWidth: 0,
          height: '100%',
          boxSizing: 'border-box',
        }}
      >
        {renderHistoricalStrip()}
        <strong style={{ display: 'block', marginTop: '12px', marginBottom: '6px' }}>
          Estimated 7-day weather forecast unavailable
        </strong>
        <span style={{ fontSize: '11px', color: '#c5d7cd' }}>{error}</span>
      </section>
    )
  }

  const validDays = rainfallData.filter(
    (d): d is RainfallDay & { value: number } => d.value !== null,
  )

  if (rainfallData.length === 0 || validDays.length === 0) {
    return (
      <section
        style={{
          background: '#07130e',
          border: '1px solid rgba(230,189,117,0.2)',
          borderRadius: '14px',
          padding: '22px',
          color: '#e6bd75',
          minWidth: 0,
          height: '100%',
          boxSizing: 'border-box',
        }}
      >
        {renderHistoricalStrip()}
        <p style={{ margin: '12px 0 0', fontSize: '12px' }}>
          No valid hourly precipitation forecast records available for this coordinate.
        </p>
      </section>
    )
  }

  const totalRainfall = validDays.reduce(
    (total, day) => total + day.value,
    0,
  )

  const averageRainfall = (
    totalRainfall / validDays.length
  ).toFixed(1)

  const highestDay = validDays.reduce(
    (highest, day) =>
      day.value > highest.value ? day : highest,
  )

  const chartMaxRainfall = Math.max(
    maxRainfall,
    Math.ceil(highestDay.value / 20) * 20,
  )
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((r) =>
    Math.round(chartMaxRainfall * r),
  )

  const rainfallSignal =
    highestDay.value >= 50
      ? { level: 'High', color: '#ff9c73' }
      : highestDay.value >= 20
        ? { level: 'Moderate', color: '#e6bd75' }
        : highestDay.value > 0
          ? { level: 'Low', color: '#00ff9d' }
          : { level: 'Dry forecast window', color: '#91a69a' }

  return (
    <section
      style={{
        background: '#07130e',
        border: '1px solid rgba(0,255,157,0.13)',
        borderRadius: '14px',
        padding: '22px',
        color: '#e0eee6',
        minWidth: 0,
        height: '100%',
        boxSizing: 'border-box',
      }}
    >
      {/* HEADER */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '12px',
          flexWrap: 'wrap',
        }}
      >
        <div>
          <div
            style={{
              color: '#00ff9d',
              fontSize: '10px',
              letterSpacing: '1.7px',
              fontWeight: 700,
            }}
          >
            OPEN-METEO RAINFALL — ESTIMATED FORECAST
          </div>

          <h2
            style={{
              fontSize: '18px',
              margin: '9px 0 5px',
            }}
          >
            7-day weather forecast
          </h2>

          <p
            style={{
              color: '#82968c',
              fontSize: '11px',
              margin: 0,
            }}
          >
            Open-Meteo hourly forecast (Next 7 days · separate from IMD observed rainfall)
          </p>
        </div>

        <div
          style={{
            display: 'grid',
            placeItems: 'center',
            width: '42px',
            height: '42px',
            borderRadius: '10px',
            background: 'rgba(0,255,157,0.09)',
            color: '#00ff9d',
          }}
        >
          <CloudRain size={22} />
        </div>
      </div>

      {renderHistoricalStrip()}

      {/* SUMMARY CARDS */}
      <div
        style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(115px, 1fr))',
          gap: '10px',
          marginTop: '22px',
        }}
      >
        {[
          {
            label: '7-DAY FORECAST TOTAL',
            value: `${totalRainfall.toFixed(1)} mm`,
            icon: Droplets,
          },
          {
            label: 'DAILY AVERAGE (EST.)',
            value: `${averageRainfall} mm`,
            icon: TrendingUp,
          },
          {
            label: 'PEAK FORECAST DAY',
            value: `${highestDay.value} mm`,
            icon: CloudRain,
          },
        ].map((item) => {
          const Icon = item.icon

          return (
            <div
              key={item.label}
              style={{
                padding: '14px',
                background: '#0b1913',
                border: '1px solid rgba(255,255,255,0.06)',
                borderRadius: '9px',
              }}
            >
              <Icon size={16} color="#00ff9d" />

              <div
                style={{
                  color: '#82968c',
                  fontSize: '9px',
                  letterSpacing: '0.7px',
                  marginTop: '12px',
                }}
              >
                {item.label}
              </div>

              <strong
                style={{
                  display: 'block',
                  fontSize: '19px',
                  marginTop: '6px',
                  color: '#e0eee6',
                }}
              >
                {item.value}
              </strong>
            </div>
          )
        })}
      </div>

      {/* RAINFALL-BASED SIGNAL */}
      <div
        style={{
          marginTop: '14px',
          padding: '12px',
          background: '#0b1913',
          border: '1px solid rgba(255,255,255,0.08)',
          borderRadius: '9px',
        }}
      >
        <div
          style={{
            color: '#82968c',
            fontSize: '10px',
            letterSpacing: '0.7px',
          }}
        >
          RAINFALL INTENSITY · ESTIMATED
        </div>

        <strong
          style={{
            display: 'block',
            marginTop: '5px',
            color: rainfallSignal.color,
            fontSize: '16px',
          }}
        >
          {rainfallSignal.level}
        </strong>

        <p
          style={{
            color: '#a9bbb0',
            fontSize: '11px',
            margin: '5px 0 0',
            lineHeight: 1.5,
          }}
        >
          {highestDay.value === 0
            ? `Open-Meteo returned 0.0 mm across all 7 forecast days (dry seasonal window near ${latitude.toFixed(2)}°N, ${longitude.toFixed(2)}°E). Separate from historical IMD monsoon rainfall.`
            : `Peak forecast day: ${highestDay.value} mm (${highestDay.day}). Rainfall indicator only — not an official flood warning.`}
        </p>
      </div>

      {/* RAINFALL CHART */}
      <div style={{ marginTop: '16px' }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '8px',
            marginBottom: '8px',
          }}
        >
          <strong style={{ fontSize: '12px' }}>
            Daily rainfall trend
          </strong>

          <span
            style={{
              color: '#82968c',
              fontSize: '10px',
            }}
          >
            mm / day
          </span>
        </div>

        <svg
          viewBox="0 0 470 140"
          role="img"
          aria-label="Seven-day rainfall forecast chart"
          style={{
            width: '100%',
            height: 'auto',
            overflow: 'visible',
          }}
        >
          {yTicks.map((value) => {
            const y = 112 - (value / chartMaxRainfall) * 92

            return (
              <g key={value}>
                <line
                  x1="30"
                  y1={y}
                  x2="455"
                  y2={y}
                  stroke="rgba(255,255,255,0.09)"
                  strokeDasharray="3 5"
                />

                <text
                  x="22"
                  y={y + 3}
                  fill="#82968c"
                  fontSize="9"
                  textAnchor="end"
                >
                  {value}
                </text>
              </g>
            )
          })}

          <polyline
            points={validDays
              .map((day, index) => {
                const x = 35 + index * 65
                const y = 112 - (day.value / chartMaxRainfall) * 92
                return `${x},${y}`
              })
              .join(' ')}
            fill="none"
            stroke="#00ff9d"
            strokeWidth="2.5"
            strokeLinejoin="round"
            strokeLinecap="round"
          />

          {validDays.map((day, index) => {
            const x = 35 + index * 65
            const y = 112 - (day.value / chartMaxRainfall) * 92

            return (
              <g key={day.day}>
                <circle
                  cx={x}
                  cy={y}
                  r="4"
                  fill="#00ff9d"
                  stroke="#07130e"
                  strokeWidth="2"
                />

                <text
                  x={x}
                  y="132"
                  fill="#82968c"
                  fontSize="10"
                  textAnchor="middle"
                >
                  {day.day}
                </text>
              </g>
            )
          })}
        </svg>
      </div>

      {/* DAILY READINGS */}
      <div style={{ marginTop: '14px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            marginBottom: '8px',
          }}
        >
          <CalendarDays size={15} color="#00ff9d" />

          <strong style={{ fontSize: '12px' }}>
            Daily readings
          </strong>
        </div>

        {rainfallData.map((day) => (
          <div
            key={day.day}
            style={{
              display: 'grid',
              gridTemplateColumns: '38px 1fr 55px 75px',
              alignItems: 'center',
              gap: '9px',
              marginBottom: '6px',
            }}
          >
            <span
              style={{
                fontSize: '10px',
                color: '#a9bbb0',
              }}
            >
              {day.day}
            </span>

            <div
              style={{
                height: '6px',
                background: '#15251d',
                borderRadius: '10px',
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  width:
                    day.value !== null
                      ? `${Math.min((day.value / chartMaxRainfall) * 100, 100)}%`
                      : '0%',
                  height: '100%',
                  background: '#00ff9d',
                  borderRadius: '10px',
                }}
              />
            </div>

            <strong
              style={{
                fontSize: '10px',
                textAlign: 'right',
              }}
            >
              {day.value !== null ? `${day.value} mm` : 'N/A'}
            </strong>

            <span
              style={{
                fontSize: '9px',
                textAlign: 'right',
                color:
                  day.value === null
                    ? '#82968c'
                    : day.value >= 55
                      ? '#ff9c73'
                      : day.value >= 35
                        ? '#e6bd75'
                        : '#91a69a',
              }}
            >
              {getIntensity(day.value)}
            </span>
          </div>
        ))}
      </div>

      {/* ESTIMATED PROVENANCE NOTE */}
      <div
        style={{
          marginTop: '22px',
          padding: '12px',
          background: 'rgba(230,189,117,0.07)',
          border: '1px solid rgba(230,189,117,0.15)',
          borderRadius: '8px',
          color: '#e6bd75',
          fontSize: '10px',
          lineHeight: 1.6,
        }}
      >
        ESTIMATED WEATHER FORECAST — Open-Meteo spatial model estimates,
        refreshed every 15 minutes. Not a local rain-gauge observation.
      </div>
    </section>
  )
}

export default memo(WeatherPanel)
