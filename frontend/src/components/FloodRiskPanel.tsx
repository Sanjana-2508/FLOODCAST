import { memo } from 'react'
import {
  ShieldAlert,
  Activity,
  Waves,
  TrendingUp,
} from 'lucide-react'

import type {
  BasinOverviewResponse,
  ProductionPredictionGateStatus,
} from '../services/indiaHydrologyApi'

import type { HistoricalImdSummary } from './WeatherPanel'

function FloodRiskPanel({
  rainfallAssessment,
  historicalImdSummary = null,
  basinOverview = null,
  predictionGate = null,
  onOpenSimulator,
}: {
  rainfallAssessment: {
    level: string
    highestRainfall: number | null
    day: string
    dateIso?: string
    available?: boolean
  } | null
  historicalImdSummary?: HistoricalImdSummary | null
  basinOverview?: BasinOverviewResponse | null
  predictionGate?: ProductionPredictionGateStatus | null
  onOpenSimulator?: () => void
}) {
  const monsoonShare =
    basinOverview?.flood_indicators?.monsoon_rainfall_concentration_pct
  const estimatedDischarge =
    basinOverview?.hydrological_patterns?.estimated_long_term_mean_discharge_m3s

  const indicators = [
    {
      label: 'Historical IMD rainfall',
      value: historicalImdSummary
        ? historicalImdSummary.available && historicalImdSummary.valueMm !== null
          ? `${historicalImdSummary.valueMm.toFixed(1)} mm · ${historicalImdSummary.classification}`
          : 'Unavailable'
        : 'Loading...',
    },
    {
      label: 'Open-Meteo 7d forecast',
      value: rainfallAssessment
        ? rainfallAssessment.available === false || rainfallAssessment.highestRainfall === null
          ? 'Unavailable'
          : `${rainfallAssessment.level} · Estimated forecast (${rainfallAssessment.highestRainfall.toFixed(1)} mm)`
        : 'Loading...',
    },
    {
      label: 'Basin monsoon share',
      value:
        monsoonShare != null
          ? `${monsoonShare}% (JJAS)`
          : basinOverview
            ? 'Observed data partial'
            : 'All-India overview',
    },
    {
      label: 'Forecast status',
      value:
        estimatedDischarge != null
          ? `Research preview · Est. Q ${estimatedDischarge.toLocaleString('en-IN')} m³/s`
          : 'Research preview',
    },
  ]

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
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '12px',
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
            HYDROLOGICAL INDICATORS
          </div>

          <h2 style={{ fontSize: '18px', margin: '9px 0 5px' }}>
            Forecast &amp; risk readiness
          </h2>

          <p style={{ color: '#82968c', fontSize: '11px', margin: 0 }}>
            Scenario Forecast status &amp; basin indicators
          </p>
        </div>

        <ShieldAlert size={25} color="#00ff9d" />
      </div>

      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          flexWrap: 'wrap',
          gap: '12px',
          padding: '16px',
          marginTop: '20px',
          background: 'rgba(230,189,117,0.07)',
          border: '1px solid rgba(230,189,117,0.17)',
          borderRadius: '10px',
        }}
      >
        <div>
          <div
            style={{
              color: '#e6bd75',
              fontSize: '10px',
              fontWeight: 700,
              letterSpacing: '1px',
            }}
          >
            OPERATIONAL STATUS
          </div>

          <strong
            style={{
              display: 'block',
              fontSize: '17px',
              marginTop: '5px',
            }}
          >
            Research Preview
          </strong>

          <small style={{ color: '#82968c', fontSize: '10px' }}>
            {predictionGate?.operational_warnings_available
              ? 'Operational flood warnings active'
              : 'Experimental flood scenario analysis'}
          </small>
        </div>

        {onOpenSimulator && (
          <button
            type="button"
            onClick={onOpenSimulator}
            style={{
              padding: '9px 13px',
              borderRadius: '7px',
              border: 'none',
              background: '#00ff9d',
              color: '#031009',
              fontSize: '11px',
              fontWeight: 800,
              cursor: 'pointer',
            }}
          >
            Open Simulator →
          </button>
        )}
      </div>

      <div style={{ marginTop: '22px' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            marginBottom: '12px',
          }}
        >
          <Activity size={16} color="#00ff9d" />
          <strong style={{ fontSize: '12px' }}>
            Active hydrological indicators
          </strong>
        </div>

        {indicators.map((factor, index) => (
          <div
            key={factor.label}
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              padding: '11px 0',
              borderBottom:
                index === indicators.length - 1
                  ? 'none'
                  : '1px solid rgba(255,255,255,0.06)',
            }}
          >
            <span
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '9px',
                color: '#a9bbb0',
                fontSize: '11px',
              }}
            >
              {index === 0 ? (
                <TrendingUp size={14} color="#e6bd75" />
              ) : (
                <Waves size={14} color="#00ff9d" />
              )}
              {factor.label}
            </span>

            <span
              style={{
                color: index === 3 ? '#e6bd75' : '#d8e9e0',
                fontSize: '11px',
                fontWeight: 700,
              }}
            >
              {factor.value}
            </span>
          </div>
        ))}
      </div>

      <div
        style={{
          marginTop: '18px',
          padding: '11px 12px',
          background: 'rgba(230,189,117,0.06)',
          border: '1px solid rgba(230,189,117,0.14)',
          borderRadius: '8px',
          color: '#c5b99f',
          fontSize: '10px',
          lineHeight: 1.6,
        }}
      >
        Official flood warnings require verified CWC measurement conventions and
        authoritative danger thresholds. Use Flood Prediction for scenario analysis.
      </div>
    </section>
  )
}

export default memo(FloodRiskPanel)
