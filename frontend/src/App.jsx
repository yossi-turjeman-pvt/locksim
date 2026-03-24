import { Routes, Route, NavLink } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { Lock, Users, Activity, Webhook, LogOut } from 'lucide-react'
import AccountsPage from './pages/AccountsPage'
import DevicesPage from './pages/DevicesPage'
import WebhooksPage from './pages/WebhooksPage'
import RequestsPage from './pages/RequestsPage'
import AuthPage from './pages/AuthPage'
import { getCurrentSession, getHealth, logoutSession } from './api'

export default function App() {
  const [healthy, setHealthy] = useState(null)
  const [sessionUser, setSessionUser] = useState(undefined)

  useEffect(() => {
    getCurrentSession().then(setSessionUser).catch(() => setSessionUser(null))
    getHealth().then(d => setHealthy(!!d))
    const interval = setInterval(() => getHealth().then(d => setHealthy(!!d)), 15000)
    return () => clearInterval(interval)
  }, [])

  if (sessionUser === undefined) {
    return (
      <div style={{minHeight:'100vh', display:'flex', alignItems:'center', justifyContent:'center'}}>
        <div className="card">Loading dashboard…</div>
      </div>
    )
  }

  if (!sessionUser) {
    return <AuthPage onAuthenticated={setSessionUser} />
  }

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="sidebar-logo">
          <div className="sidebar-logo-icon">🔐</div>
          <span className="sidebar-logo-text">LockSim</span>
          <span className="sidebar-logo-badge">v0.1</span>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-section-label">Management</div>

          <NavLink to="/" end className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <Users size={15} /> Accounts
          </NavLink>

          <NavLink to="/devices" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <Lock size={15} /> Devices
          </NavLink>

          <div className="nav-section-label" style={{marginTop:12}}>Inspector</div>

          <NavLink to="/webhooks" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <Webhook size={15} /> Webhook Log
          </NavLink>

          <NavLink to="/requests" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
            <Activity size={15} /> API Requests
          </NavLink>
        </nav>

        <div className="sidebar-footer">
          <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginBottom:10}}>
            <div style={{fontWeight:600, color:'var(--text-primary)'}}>{sessionUser.company_name}</div>
            <div>{sessionUser.email}</div>
          </div>
          <button
            className="btn btn-sm btn-secondary"
            style={{width:'100%', justifyContent:'center', marginBottom:10}}
            onClick={async () => {
              await logoutSession()
              setSessionUser(null)
            }}
          >
            <LogOut size={12} /> Sign Out
          </button>
          <div className="health-indicator">
            <div className={`health-dot ${healthy === false ? 'offline' : ''}`} />
            <span>{healthy === null ? 'Connecting…' : healthy ? 'Backend online' : 'Backend offline'}</span>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <Routes>
          <Route path="/" element={<AccountsPage />} />
          <Route path="/devices" element={<DevicesPage />} />
          <Route path="/webhooks" element={<WebhooksPage />} />
          <Route path="/requests" element={<RequestsPage />} />
        </Routes>
      </main>
    </div>
  )
}
