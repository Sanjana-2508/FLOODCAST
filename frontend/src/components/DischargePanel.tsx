import { memo, useEffect, useState } from 'react'
import {
  Activity,
  Waves,
  TrendingUp,
  Gauge,
  AlertCircle,
} from 'lucide-react'

import {
  formatFreshnessLabel,
  getHybridStationSeries,
  getKwdStationDetails,
  getKwdSummary,
  parseObservationTimestamp,
  type HybridStationSeriesResponse,
  type KwdStationDetailsResponse,
  type KwdSummaryResponse,
} from '../services/indiaHydrologyApi'
import type { MonitoringStation } from './Globe/EarthGlobe'

interface DischargePanelProps {
  activeStation?: MonitoringStation | null
}

function formatShortDate(timestamp: string | null | undefined) {
  if (!timestamp) return 'Unavailable'
  const parsed = parseObservationTimestamp(timestamp)
  if (!parsed) return timestamp
  return parsed.toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: '2-digit',
  })
}

function DischargePanel({ activeStation = null }: DischargePanelProps) {
  const [summary, setSummary] = useState<KwdSummaryResponse | null>(null)
  const [summaryLoading, setSummaryLoading] = useState(true)
  const [summaryError, setSummaryError] = useState('')

  const [stationDetails, setStationDetails] =
    useState<KwdStationDetailsResponse | null>(null)
  const [hybridSeries, setHybridSeries] =
    useState<HybridStationSeriesResponse | null>(null)
  const [stationLoading, setStationLoading] = useState(false)
  const [stationError, setStationError] = useState('')

  const isKwdStation = Boolean(
    activeStation && activeStation.stationId.startsWith('KWD:'),
  )
  const isCwcStation = Boolean(
    activeStation && activeStation.stationId.startsWith('CWC:'),
  )
  const isDischarge = Boolean(
    isKwdStation || activeStation?.measurementType === 'DISCHARGE',
  )
  const unitLabel = isDischarge ? 'm³/s' : 'm (unverified)'
  const decimalPlaces = isDischarge ? 2 : 3
  const agencyTitle = isKwdStation
    ? 'Karnataka Water Department'
    : activeStation?.agency || 'Central Water Commission'

  useEffect(() => {
    let active = true

    async function loadSummary() {
      try {
        setSummaryLoading(true)
        setSummaryError('')
        const data = await getKwdSummary()
        if (active) setSummary(data)
      } catch (err) {
        if (active) {
          setSummaryError(
            err instanceof Error
              ? err.message
              : 'Unable to load KWD discharge summary.',
          )
        }
      } finally {
        if (active) setSummaryLoading(false)
      }
    }

    void loadSummary()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let active = true

    async function loadSelectedStationSeries() {
      if (
        !activeStation ||
        (!activeStation.stationId.startsWith('KWD:') &&
          !activeStation.stationId.startsWith('CWC:'))
      ) {
        setStationDetails(null)
        setHybridSeries(null)
        setStationError('')
        setStationLoading(false)
        return
      }

      try {
        setStationLoading(true)
        setStationDetails(null)
        setHybridSeries(null)
        setStationError('')
        if (activeStation.stationId.startsWith('KWD:')) {
          const [details, hybrid] = await Promise.all([
            getKwdStationDetails(activeStation),
            getHybridStationSeries(activeStation, { limit: 16, includeModelled: true }),
          ])
          if (!active) return
          setStationDetails(details)
          setHybridSeries(hybrid)
        } else {
          const hybrid = await getHybridStationSeries(activeStation, {
            limit: 16,
            includeModelled: true,
          })
          if (!active) return
          setStationDetails(null)
          setHybridSeries(hybrid)
        }
      } catch (err) {
        if (active) {
          setStationDetails(null)
          setHybridSeries(null)
          setStationError(
            err instanceof Error
              ? err.message
              : 'Unable to load station observation series.',
          )
        }
      } finally {
        if (active) setStationLoading(false)
      }
    }

    void loadSelectedStationSeries()
    return () => {
      active = false
    }
  }, [activeStation])

  const matchedStationDetails =
    activeStation &&
    stationDetails &&
    stationDetails.station_id === activeStation.stationId.replace(/^KWD:/, '')
      ? stationDetails
      : null
  const matchedHybridSeries =
    activeStation &&
    hybridSeries &&
    hybridSeries.station_id === activeStation.stationId
      ? hybridSeries
      : null

  const realPoints = (matchedHybridSeries?.real_observations ?? [])
    .filter(
      (item): item is typeof item & { value: number } =>
        typeof item.value === 'number' && Number.isFinite(item.value),
    )
    .map((item) => ({
      timestamp: item.timestamp,
      value: item.value,
      classification: 'Observed' as const,
    }))

  const estimatedPoints = (matchedHybridSeries?.modelled_estimates ?? []).map((item) => ({
    timestamp: item.timestamp,
    value: item.estimated_value,
    classification: 'Estimated' as const,
  }))

  const chartPointsSource = realPoints.length > 0 ? realPoints : estimatedPoints
  const isEstimatedFallback = realPoints.length === 0 && estimatedPoints.length > 0

  const average =
    chartPointsSource.length > 0
      ? chartPointsSource.reduce((sum, item) => sum + item.value, 0) /
        chartPointsSource.length
      : null

  const peak =
    chartPointsSource.length > 0
      ? chartPointsSource.reduce((highest, item) =>
          item.value > highest.value ? item : highest,
        )
      : null

  const latest =
    chartPointsSource.length > 0
      ? chartPointsSource[chartPointsSource.length - 1]
      : null

  const maxChartValue =
    peak && peak.value > 0 ? Math.ceil(peak.value * 1.15) : 100

  const polylinePoints =
    chartPointsSource.length > 1
      ? chartPointsSource
          .map((item, index) => {
            const x =
              38 +
              (index * 405) / Math.max(1, chartPointsSource.length - 1)
            const y = 145 - (item.value / maxChartValue) * 115
            return `${x.toFixed(1)},${y.toFixed(1)}`
          })
          .join(' ')
      : ''

  return (
    <section
      className="discharge-panel"
      style={{
        background: '#07130e',
        border: '1px solid rgba(0,255,157,0.13)',
        borderRadius: '14px',
        padding: '22px',
        color: '#e0eee6',
        minWidth: 0,
        boxSizing: 'border-box',
      }}
    >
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
            {activeStation
              ? `${activeStation.sourceType === 'STATE_PARTNER' ? 'STATE PARTNER' : isKwdStation ? 'KWD' : 'CWC'} ${isDischarge ? 'RIVER DISCHARGE' : 'WATER LEVEL'} · HYBRID`
              : 'KWD RIVER DISCHARGE · HYBRID'}
          </div>

          <h2 style={{ fontSize: '18px', margin: '9px 0 5px' }}>
            {activeStation
              ? `${activeStation.name} ${isDischarge ? 'discharge' : 'water level'}`
              : 'Karnataka discharge network'}
          </h2>

          <p style={{ color: '#82968c', fontSize: '11px', margin: 0 }}>
            {activeStation
              ? `${agencyTitle} · Observed & Estimated ${isDischarge ? 'discharge (m³/s)' : 'water level'}`
              : 'Observed KWD station coverage & canonical discharge summary'}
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
          <Waves size={22} />
        </div>
      </div>

      {isKwdStation || isCwcStation ? (
        <>
          {stationLoading && (
            <p style={{ color: '#82968c', fontSize: '12px', marginTop: '18px' }}>
              Loading station observations and gap estimates...
            </p>
          )}

          {stationError && (
            <div
              role="alert"
              style={{
                marginTop: '18px',
                padding: '12px',
                borderRadius: '8px',
                background: 'rgba(255,100,100,0.08)',
                color: '#ff9999',
                fontSize: '11px',
              }}
            >
              <AlertCircle size={14} style={{ verticalAlign: 'middle', marginRight: '6px' }} />
              {stationError}
            </div>
          )}

          {!stationLoading && !stationError && matchedHybridSeries && (
            <>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))',
                  gap: '10px',
                  marginTop: '20px',
                }}
              >
                {[
                  {
                    label: 'BASIS',
                    value: isEstimatedFallback ? 'Estimated' : 'Observed',
                    icon: Activity,
                  },
                  {
                    label: 'DATA STATUS',
                    value: formatFreshnessLabel(
                      matchedStationDetails?.freshness ?? matchedHybridSeries.freshness,
                    ),
                    icon: Gauge,
                  },
                  {
                    label: 'RECORDS',
                    value: matchedHybridSeries.total_records.toLocaleString('en-IN'),
                    icon: TrendingUp,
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
                          marginTop: '10px',
                        }}
                      >
                        {item.label}
                      </div>
                      <strong
                        style={{
                          display: 'block',
                          fontSize: '14px',
                          marginTop: '6px',
                          color:
                            item.value === 'Data unavailable'
                              ? '#ff8a80'
                              : item.value === 'Estimated' || item.value === 'Historical data' || item.value === 'Date review'
                                ? '#e6bd75'
                                : item.value === 'Recent record'
                                  ? '#00ff9d'
                                  : '#e0eee6',
                        }}
                      >
                        {item.value}
                      </strong>
                    </div>
                  )
                })}
              </div>

              {chartPointsSource.length === 0 ? (
                <div
                  style={{
                    marginTop: '18px',
                    padding: '14px',
                    background: 'rgba(230,189,117,0.07)',
                    border: '1px solid rgba(230,189,117,0.18)',
                    borderRadius: '9px',
                    color: '#e6bd75',
                    fontSize: '11px',
                    lineHeight: 1.6,
                  }}
                >
                  Station metadata is available, but neither direct observations nor
                  regional donor estimates are available for this station.
                </div>
              ) : (
                <>
                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))',
                      gap: '10px',
                      marginTop: '12px',
                    }}
                  >
                    <div
                      style={{
                        padding: '12px',
                        background: '#0b1913',
                        border: '1px solid rgba(255,255,255,0.06)',
                        borderRadius: '9px',
                      }}
                    >
                      <div style={{ color: '#82968c', fontSize: '9px' }}>
                        SAMPLE MEAN ({chartPointsSource.length})
                      </div>
                      <strong style={{ display: 'block', fontSize: '15px', marginTop: '6px' }}>
                        {average !== null ? average.toFixed(decimalPlaces) : 'N/A'}{' '}
                        <span style={{ fontSize: '10px', color: '#82968c' }}>
                          {unitLabel}
                        </span>
                      </strong>
                    </div>

                    <div
                      style={{
                        padding: '12px',
                        background: '#0b1913',
                        border: '1px solid rgba(255,255,255,0.06)',
                        borderRadius: '9px',
                      }}
                    >
                      <div style={{ color: '#82968c', fontSize: '9px' }}>
                        {isEstimatedFallback ? 'SAMPLE PEAK (EST.)' : 'LATEST / PEAK'}
                      </div>
                      <strong style={{ display: 'block', fontSize: '15px', marginTop: '6px' }}>
                        {matchedStationDetails?.latest_value != null
                          ? `${matchedStationDetails.latest_value.toFixed(2)} m³/s`
                          : latest
                            ? `${latest.value.toFixed(decimalPlaces)} ${unitLabel}`
                            : peak
                              ? `${peak.value.toFixed(decimalPlaces)} ${unitLabel}`
                              : 'No verified observation available'}
                      </strong>
                    </div>

                    <div
                      style={{
                        padding: '12px',
                        background: '#0b1913',
                        border: '1px solid rgba(255,255,255,0.06)',
                        borderRadius: '9px',
                      }}
                    >
                      <div style={{ color: '#82968c', fontSize: '9px' }}>
                        LATEST TIMESTAMP
                      </div>
                      <strong style={{ display: 'block', fontSize: '13px', marginTop: '6px' }}>
                        {formatShortDate(matchedStationDetails?.latest_observation ?? latest?.timestamp)}
                      </strong>
                    </div>
                  </div>

                  {polylinePoints && (
                    <div style={{ marginTop: '20px' }}>
                      <div
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          marginBottom: '10px',
                        }}
                      >
                        <strong style={{ fontSize: '12px' }}>
                          {isEstimatedFallback ? 'Estimated regional fallback trend' : 'Observed historical trend'}
                        </strong>
                        <span style={{ color: '#82968c', fontSize: '10px' }}>
                          {unitLabel}
                        </span>
                      </div>

                      <svg
                        viewBox="0 0 470 180"
                        role="img"
                        aria-label="River observation historical trend"
                        style={{ width: '100%', height: 'auto' }}
                      >
                        {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
                          const value = Math.round(maxChartValue * ratio)
                          const y = 145 - ratio * 115
                          return (
                            <g key={ratio}>
                              <line
                                x1="30"
                                y1={y}
                                x2="455"
                                y2={y}
                                stroke="rgba(255,255,255,0.09)"
                                strokeDasharray="3 5"
                              />
                              <text
                                x="24"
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
                          points={polylinePoints}
                          fill="none"
                          stroke={isEstimatedFallback ? '#e6bd75' : '#00ff9d'}
                          strokeDasharray={isEstimatedFallback ? '4 4' : undefined}
                          strokeWidth="2.5"
                          strokeLinejoin="round"
                          strokeLinecap="round"
                        />

                        {chartPointsSource.map((item, index) => {
                          const x =
                            38 +
                            (index * 405) / Math.max(1, chartPointsSource.length - 1)
                          const y = 145 - (item.value / maxChartValue) * 115
                          return (
                            <g key={`${item.timestamp}-${index}`}>
                              <circle
                                cx={x}
                                cy={y}
                                r="3.5"
                                fill={isEstimatedFallback ? '#e6bd75' : '#00ff9d'}
                                stroke="#07130e"
                                strokeWidth="1.5"
                              />
                              {(index === 0 ||
                                index === chartPointsSource.length - 1) && (
                                <text
                                  x={x}
                                  y="168"
                                  fill="#82968c"
                                  fontSize="9"
                                  textAnchor="middle"
                                >
                                  {formatShortDate(item.timestamp)}
                                </text>
                              )}
                            </g>
                          )
                        })}
                      </svg>
                    </div>
                  )}

                  {estimatedPoints.length > 0 && (
                    <div style={{ marginTop: '10px', fontSize: '10px', color: '#e6bd75' }}>
                      Estimated points available: {estimatedPoints.length} ({matchedHybridSeries.provenance_summary.modelled_status})
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </>
      ) : (
        <>
          {summaryLoading && (
            <p style={{ color: '#82968c', fontSize: '12px', marginTop: '18px' }}>
              Loading KWD discharge network summary...
            </p>
          )}

          {summaryError && (
            <div
              role="alert"
              style={{
                marginTop: '18px',
                padding: '12px',
                borderRadius: '8px',
                background: 'rgba(255,100,100,0.08)',
                color: '#ff9999',
                fontSize: '11px',
              }}
            >
              {summaryError}
            </div>
          )}

          {!summaryLoading && !summaryError && summary && (
            <>
              <div
                style={{
                  display: 'grid',
                  gridTemplateColumns: 'repeat(auto-fit, minmax(110px, 1fr))',
                  gap: '10px',
                  marginTop: '20px',
                }}
              >
                {[
                  {
                    label: 'KWD STATIONS',
                    value: summary.stations.toLocaleString('en-IN'),
                    icon: Activity,
                  },
                  {
                    label: 'OBSERVED RECORDS',
                    value: summary.canonical_observations.toLocaleString('en-IN'),
                    icon: TrendingUp,
                  },
                  {
                    label: 'CONFLICTS FLAGGED',
                    value: summary.conflicting_timestamps.toLocaleString('en-IN'),
                    icon: Gauge,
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
                          marginTop: '10px',
                        }}
                      >
                        {item.label}
                      </div>
                      <strong
                        style={{
                          display: 'block',
                          fontSize: '17px',
                          marginTop: '6px',
                        }}
                      >
                        {item.value}
                      </strong>
                    </div>
                  )
                })}
              </div>

              <div
                style={{
                  marginTop: '16px',
                  padding: '14px',
                  background: '#0b1913',
                  border: '1px solid rgba(255,255,255,0.06)',
                  borderRadius: '9px',
                  fontSize: '11px',
                  lineHeight: 1.7,
                  color: '#a9bbb0',
                }}
              >
                <div>
                  Coverage: {formatShortDate(summary.actual_period.start)} –{' '}
                  {formatShortDate(summary.actual_period.end)} ({summary.freshness})
                </div>
                <div>Sampling: {summary.sampling}</div>
                <div style={{ color: '#00ff9d', marginTop: '6px' }}>
                  Select any station on the map to inspect Observed &amp; Estimated river records.
                </div>
              </div>
            </>
          )}
        </>
      )}

      <div
        style={{
          marginTop: '18px',
          padding: '11px 12px',
          background: 'rgba(230,189,117,0.07)',
          border: '1px solid rgba(230,189,117,0.15)',
          borderRadius: '8px',
          color: '#e6bd75',
          fontSize: '10px',
          lineHeight: 1.6,
        }}
      >
        Historical agency records are kept separate from estimated gap-fill values.
        Detailed quality flags are available in Monitoring Overview.
      </div>
    </section>
  )
}

export default memo(DischargePanel)
