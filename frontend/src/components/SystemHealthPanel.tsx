import { memo } from 'react'
import {
  Activity,
  CheckCircle2,
  AlertCircle,
  Clock,
  Database,
  BrainCircuit,
} from 'lucide-react'

import type { ProductionPredictionGateStatus } from '../services/indiaHydrologyApi'

interface SystemHealthPanelProps {
  backendStatus: 'checking' | 'connected' | 'offline'
  predictionGate?: ProductionPredictionGateStatus | null
  stationsCount?: number
}

function SystemHealthPanel({
  backendStatus,
  predictionGate = null,
  stationsCount = 0,
}: SystemHealthPanelProps) {
  const predictionGated = Boolean(
    predictionGate && !predictionGate.operational_warnings_available,
  )

  const items = [
    {
      label: 'Backend connectivity',
      detail:
        backendStatus === 'connected'
          ? 'FastAPI hydrological, basin & rainfall APIs responding'
          : backendStatus === 'checking'
            ? 'Checking server connection'
            : 'Backend server unreachable',
      status: backendStatus,
      statusLabel:
        backendStatus === 'connected'
          ? 'Connected'
          : backendStatus === 'checking'
            ? 'Checking'
            : 'Offline',
      isGate: false,
      icon: Activity,
    },
    {
      label: 'Historical observations',
      detail:
        stationsCount > 0
          ? `${stationsCount} CWC & KWD stations + IMD 0.25° gridded rainfall`
          : backendStatus === 'offline'
            ? 'Dataset catalogue unreachable'
            : 'Loading CWC, KWD & IMD catalogues',
      status:
        stationsCount > 0
          ? ('connected' as const)
          : backendStatus === 'offline'
            ? ('offline' as const)
            : ('checking' as const),
      statusLabel:
        stationsCount > 0
          ? 'Loaded'
          : backendStatus === 'offline'
            ? 'Offline'
            : 'Loading',
      isGate: false,
      icon: Database,
    },
    {
      label: 'Scenario analysis',
      detail:
        backendStatus === 'connected'
          ? 'Experimental flood scenario simulator ready'
          : 'Requires backend connection',
      status:
        backendStatus === 'connected'
          ? ('connected' as const)
          : backendStatus === 'checking'
            ? ('checking' as const)
            : ('offline' as const),
      statusLabel: backendStatus === 'connected' ? 'Active' : backendStatus === 'checking' ? 'Checking' : 'Offline',
      isGate: false,
      icon: BrainCircuit,
    },
    {
      label: 'Forecast status',
      detail: predictionGate
        ? 'Research preview · official flood warnings pending validation'
        : 'Checking forecast availability',
      status: predictionGated
        ? ('checking' as const)
        : predictionGate
          ? ('connected' as const)
          : ('checking' as const),
      statusLabel: predictionGated
        ? 'Research preview'
        : predictionGate
          ? 'Active'
          : 'Checking',
      isGate: predictionGated,
      icon: BrainCircuit,
    },
  ]

  return (
    <section className="system-health-panel">
      <div className="system-health-heading">
        <div>
          <span className="section-eyebrow">
            PLATFORM STATUS
          </span>
          <h2>System health</h2>
        </div>
        <Activity size={20} />
      </div>

      <div className="system-health-list">
        {items.map((item) => {
          const Icon = item.icon

          return (
            <div className="system-health-item" key={item.label}>
              <div className="system-health-icon">
                <Icon size={18} />
              </div>

              <div className="system-health-info">
                <strong>{item.label}</strong>
                <small>{item.detail}</small>
              </div>

              <span
                className={`health-status ${item.status}`}
                style={
                  item.isGate
                    ? {
                        color: '#e6bd75',
                        background: 'rgba(230,189,117,0.12)',
                        border: '1px solid rgba(230,189,117,0.3)',
                      }
                    : undefined
                }
              >
                {item.status === 'connected' ? (
                  <>
                    <CheckCircle2 size={13} />
                    {item.statusLabel}
                  </>
                ) : item.isGate ? (
                  <>
                    <AlertCircle size={13} />
                    {item.statusLabel}
                  </>
                ) : item.status === 'checking' ? (
                  <>
                    <Clock size={13} />
                    {item.statusLabel}
                  </>
                ) : (
                  <>
                    <AlertCircle size={13} />
                    {item.statusLabel}
                  </>
                )}
              </span>
            </div>
          )
        })}
      </div>

      <p className="system-health-note">
        Official operational flood warnings are not enabled pending scientific validation.
        Historical agency observations and experimental scenarios remain available.
      </p>
    </section>
  )
}

export default memo(SystemHealthPanel)
