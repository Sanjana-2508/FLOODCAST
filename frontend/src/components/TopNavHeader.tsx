import { useState } from 'react'
import { Menu, Waves, X } from 'lucide-react'

export type AppPage = 'login' | 'register' | 'dashboard' | 'hydrology' | 'prediction'

interface TopNavHeaderProps {
  currentPage: 'dashboard' | 'hydrology' | 'prediction'
  onNavigate: (page: AppPage) => void
  onLogout: () => void
  backendStatus?: 'checking' | 'connected' | 'offline'
  breadcrumb: string
}

const NAV_ITEMS: Array<{
  page: 'dashboard' | 'hydrology' | 'prediction'
  label: string
}> = [
  { page: 'dashboard', label: 'Dashboard' },
  { page: 'hydrology', label: 'Monitoring Overview' },
  { page: 'prediction', label: 'Flood Prediction' },
]

export default function TopNavHeader({
  currentPage,
  onNavigate,
  onLogout,
  backendStatus = 'connected',
  breadcrumb,
}: TopNavHeaderProps) {
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <header
      className="dash-header"
      style={{
        width: '100%',
        maxWidth: '1360px',
        margin: '0 auto 24px',
        minHeight: '72px',
        height: 'auto',
        padding: '12px 20px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: '14px',
        flexWrap: 'wrap',
        borderRadius: '14px',
        border: '1px solid rgba(130, 190, 155, 0.14)',
        background: 'rgba(9, 24, 16, 0.88)',
        position: 'relative',
        zIndex: 100,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }}>
        <div
          className="dash-brand"
          style={{ cursor: 'pointer', whiteSpace: 'nowrap' }}
          onClick={() => onNavigate('dashboard')}
        >
          <div className="dash-brand-icon">
            <Waves size={22} />
          </div>
          <span>
            FLOODCAST<span className="brand-dot">.</span>
          </span>
        </div>

        <nav
          aria-label="Primary navigation"
          style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}
        >
          {NAV_ITEMS.map((item) => {
            const active = currentPage === item.page
            return (
              <button
                key={item.page}
                type="button"
                onClick={() => onNavigate(item.page)}
                style={{
                  padding: '8px 13px',
                  borderRadius: '8px',
                  border: active
                    ? '1px solid rgba(0,255,157,0.45)'
                    : '1px solid rgba(255,255,255,0.08)',
                  background: active ? 'rgba(0,255,157,0.12)' : 'transparent',
                  color: active ? '#00ff9d' : '#c5d7cd',
                  fontSize: '12px',
                  fontWeight: active ? 700 : 500,
                  whiteSpace: 'nowrap',
                  cursor: 'pointer',
                }}
              >
                {item.label}
              </button>
            )
          })}
        </nav>
      </div>

      <div
        className="header-center"
        style={{ fontSize: '10px', letterSpacing: '1.5px', whiteSpace: 'nowrap' }}
      >
        <span className="system-dot" />
        {breadcrumb}
      </div>

      <div className="header-actions" style={{ display: 'flex', alignItems: 'center', gap: '10px', flexShrink: 0 }}>
        <div
          className={`backend-status ${backendStatus}`}
          title={
            backendStatus === 'connected'
              ? 'Backend health check successful'
              : backendStatus === 'offline'
                ? 'Could not reach the backend health endpoint'
                : 'Checking backend connection'
          }
        >
          <span className="backend-status-dot" />
          <span>
            {backendStatus === 'checking'
              ? 'CHECKING'
              : backendStatus === 'connected'
                ? 'BACKEND ONLINE'
                : 'BACKEND OFFLINE'}
          </span>
        </div>

        <button
          className="icon-button menu-button"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          {menuOpen ? <X size={20} /> : <Menu size={20} />}
        </button>

        <button className="logout-button" style={{ whiteSpace: 'nowrap' }} onClick={onLogout}>
          Sign out
        </button>
      </div>

      {menuOpen && (
        <div
          style={{
            position: 'absolute',
            top: '68px',
            right: '0px',
            zIndex: 99999,
            width: '260px',
            padding: '12px',
            display: 'grid',
            gridTemplateColumns: 'minmax(0, 1fr)',
            gap: '5px',
            backgroundColor: '#091812',
            border: '1px solid rgba(0,255,157,0.2)',
            borderRadius: '12px',
            boxShadow: '0 18px 40px rgba(0,0,0,0.5)',
          }}
        >
          {NAV_ITEMS.map((item) => {
            const active = currentPage === item.page
            return (
              <button
                key={item.page}
                type="button"
                onClick={() => {
                  onNavigate(item.page)
                  setMenuOpen(false)
                }}
                style={{
                  display: 'block',
                  width: '100%',
                  height: '40px',
                  padding: '0 14px',
                  background: active ? 'rgba(0,255,157,0.1)' : 'transparent',
                  border: 'none',
                  borderRadius: '7px',
                  color: active ? '#00ff9d' : '#d3e1d9',
                  fontFamily: 'inherit',
                  fontSize: '13px',
                  fontWeight: active ? 700 : 500,
                  textAlign: 'left',
                  cursor: 'pointer',
                }}
              >
                {item.label}
              </button>
            )
          })}

          <div
            style={{
              width: '100%',
              marginTop: '6px',
              paddingTop: '8px',
              borderTop: '1px solid rgba(255,255,255,0.1)',
            }}
          >
            <button
              type="button"
              onClick={() => {
                setMenuOpen(false)
                onLogout()
              }}
              style={{
                display: 'block',
                width: '100%',
                height: '40px',
                padding: '0 14px',
                background: 'transparent',
                border: 'none',
                color: '#ff8b8b',
                fontFamily: 'inherit',
                fontSize: '13px',
                textAlign: 'left',
                cursor: 'pointer',
              }}
            >
              Sign out
            </button>
          </div>
        </div>
      )}
    </header>
  )
}
