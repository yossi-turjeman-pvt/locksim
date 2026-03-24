import { useState } from 'react'
import { loginSession, registerSession } from '../api'

export default function AuthPage({ onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({
    company_name: '',
    email: '',
    password: '',
  })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError('')
    try {
      const user = mode === 'register'
        ? await registerSession(form)
        : await loginSession({ email: form.email, password: form.password })
      onAuthenticated(user)
    } catch (err) {
      setError(err.response?.data?.detail || 'Authentication failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{minHeight:'100vh', display:'flex', alignItems:'center', justifyContent:'center', padding:'32px'}}>
      <div className="card" style={{width:420}}>
        <div style={{display:'flex', alignItems:'center', gap:10, marginBottom:12}}>
          <div className="sidebar-logo-icon">🔐</div>
          <div>
            <div className="page-title" style={{fontSize:'1.25rem'}}>LockSim Dashboard</div>
            <div className="page-subtitle">
              {mode === 'register' ? 'Create your company workspace' : 'Sign in to your company workspace'}
            </div>
          </div>
        </div>

        <div style={{display:'flex', gap:8, marginBottom:16}}>
          <button className={`btn btn-sm ${mode === 'login' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setMode('login')}>
            Sign In
          </button>
          <button className={`btn btn-sm ${mode === 'register' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setMode('register')}>
            Create Workspace
          </button>
        </div>

        {error && <div className="alert alert-error">{error}</div>}

        <form onSubmit={submit}>
          {mode === 'register' && (
            <div className="form-group">
              <label className="form-label">Company Name</label>
              <input
                className="form-input"
                value={form.company_name}
                onChange={e => setForm({...form, company_name: e.target.value})}
                placeholder="Acme Hospitality"
                required
              />
            </div>
          )}

          <div className="form-group">
            <label className="form-label">Email</label>
            <input
              className="form-input"
              type="email"
              value={form.email}
              onChange={e => setForm({...form, email: e.target.value})}
              placeholder="owner@example.com"
              required
            />
          </div>

          <div className="form-group">
            <label className="form-label">Password</label>
            <input
              className="form-input"
              type="password"
              value={form.password}
              onChange={e => setForm({...form, password: e.target.value})}
              placeholder="••••••••"
              required
            />
          </div>

          <button className="btn btn-primary" type="submit" disabled={loading} style={{width:'100%', justifyContent:'center'}}>
            {loading ? 'Working…' : mode === 'register' ? 'Create Workspace' : 'Sign In'}
          </button>
        </form>
      </div>
    </div>
  )
}
