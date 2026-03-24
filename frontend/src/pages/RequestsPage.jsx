import { useState, useEffect } from 'react'
import { RefreshCw } from 'lucide-react'
import { getRequestLog } from '../api'
import { formatDistanceToNow } from 'date-fns'

const METHOD_COLORS = {
  GET: 'var(--accent-emerald)',
  POST: 'var(--accent-cyan)',
  PUT: 'var(--accent-violet)',
  PATCH: 'var(--accent-amber)',
  DELETE: 'var(--accent-rose)',
}

export default function RequestsPage() {
  const [requests, setRequests] = useState([])
  const [loading, setLoading] = useState(true)
  const [selectedReq, setSelectedReq] = useState(null)

  const load = async () => {
    setLoading(true)
    const data = await getRequestLog()
    setRequests(data)
    setLoading(false)
  }

  useEffect(() => {
    load()
    const interval = setInterval(load, 5000)
    return () => clearInterval(interval)
  }, [])

  const statusColor = (s) => {
    if (!s) return 'var(--text-muted)'
    if (s < 300) return 'var(--accent-emerald)'
    if (s < 400) return 'var(--accent-amber)'
    return 'var(--accent-rose)'
  }

  const prettyJson = (str) => {
    try { return JSON.stringify(JSON.parse(str), null, 2) }
    catch { return str }
  }

  return (
    <div>
      <div className="page-header" style={{display:'flex', alignItems:'center', justifyContent:'space-between'}}>
        <div>
          <div className="page-title">API Request Inspector</div>
          <div className="page-subtitle">All incoming requests to the simulator — auto-refreshes every 5s</div>
        </div>
        <button className="btn btn-secondary" onClick={load} disabled={loading}>
          <RefreshCw size={13} /> Refresh
        </button>
      </div>

      {requests.length === 0 && !loading ? (
        <div className="empty-state">
          <div className="empty-state-icon">📋</div>
          <div className="empty-state-title">No requests yet</div>
          <div className="empty-state-desc">Hit any API endpoint and requests will appear here</div>
        </div>
      ) : (
        <div className="card" style={{padding:0}}>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Method</th>
                  <th>Path</th>
                  <th>Status</th>
                  <th>Duration</th>
                  <th>Provider</th>
                  <th>Time</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {requests.map(req => (
                  <tr key={req.id} onClick={() => setSelectedReq(req)} style={{cursor:'pointer'}}>
                    <td>
                      <span className="mono" style={{color: METHOD_COLORS[req.method] || 'var(--text-secondary)',
                        fontWeight:700, fontSize:'0.75rem'}}>
                        {req.method}
                      </span>
                    </td>
                    <td>
                      <span className="mono text-sm" style={{color:'var(--text-primary)'}}>
                        {req.path}{req.query_string ? '?' + req.query_string : ''}
                      </span>
                    </td>
                    <td>
                      <span style={{color: statusColor(req.response_status), fontWeight:700,
                        fontFamily:'var(--font-mono)', fontSize:'0.8rem'}}>
                        {req.response_status || '—'}
                      </span>
                    </td>
                    <td style={{fontSize:'0.75rem', color:'var(--text-muted)'}}>
                      {req.duration_ms ? `${req.duration_ms}ms` : '—'}
                    </td>
                    <td>
                      {req.provider
                        ? <span className={`badge badge-${req.provider}`}>{req.provider}</span>
                        : <span style={{color:'var(--text-muted)', fontSize:'0.75rem'}}>—</span>}
                    </td>
                    <td style={{fontSize:'0.75rem', color:'var(--text-muted)'}}>
                      {req.logged_at ? formatDistanceToNow(new Date(req.logged_at), {addSuffix: true}) : '—'}
                    </td>
                    <td><span style={{color:'var(--text-muted)', fontSize:'0.75rem'}}>›</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectedReq && (
        <div className="modal-overlay" onClick={() => setSelectedReq(null)}>
          <div className="modal" style={{width:620}} onClick={e => e.stopPropagation()}>
            <div className="modal-title">
              <span className="mono" style={{color: METHOD_COLORS[selectedReq.method]}}>{selectedReq.method}</span>
              {' '}{selectedReq.path}
            </div>
            <div className="grid-2" style={{gap:8, marginBottom:12, fontSize:'0.78rem'}}>
              <div><span className="text-muted">Status: </span><strong style={{color: 'var(--accent-emerald)'}}>{selectedReq.response_status}</strong></div>
              <div><span className="text-muted">Duration: </span><strong>{selectedReq.duration_ms}ms</strong></div>
            </div>
            {selectedReq.request_body && (
              <div style={{marginBottom:12}}>
                <div style={{fontSize:'0.75rem', fontWeight:600, color:'var(--text-muted)', marginBottom:4}}>Request Body</div>
                <pre className="code-block" style={{maxHeight:200, overflow:'auto'}}>{prettyJson(selectedReq.request_body)}</pre>
              </div>
            )}
            {selectedReq.response_body && (
              <div>
                <div style={{fontSize:'0.75rem', fontWeight:600, color:'var(--text-muted)', marginBottom:4}}>Response Body</div>
                <pre className="code-block" style={{maxHeight:200, overflow:'auto'}}>{prettyJson(selectedReq.response_body)}</pre>
              </div>
            )}
            <div className="modal-footer">
              <button className="btn btn-secondary" onClick={() => setSelectedReq(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
