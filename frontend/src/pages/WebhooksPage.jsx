import { useState, useEffect } from 'react'
import { RefreshCw, CheckCircle, XCircle } from 'lucide-react'
import { getWebhookDeliveries } from '../api'
import { formatDistanceToNow } from 'date-fns'

export default function WebhooksPage() {
  const [deliveries, setDeliveries] = useState([])
  const [loading, setLoading] = useState(true)
  const [selectedPayload, setSelectedPayload] = useState(null)

  const load = async () => {
    setLoading(true)
    const data = await getWebhookDeliveries()
    setDeliveries(data)
    setLoading(false)
  }

  useEffect(() => { load() }, [])

  const prettyJson = (str) => {
    try { return JSON.stringify(JSON.parse(str), null, 2) }
    catch { return str }
  }

  return (
    <div>
      <div className="page-header" style={{display:'flex', alignItems:'center', justifyContent:'space-between'}}>
        <div>
          <div className="page-title">Webhook Log</div>
          <div className="page-subtitle">All webhook events fired by virtual locks. Register outbound destinations from the Accounts page.</div>
        </div>
        <button className="btn btn-secondary" onClick={load} disabled={loading}>
          <RefreshCw size={13} className={loading ? 'spin' : ''} /> Refresh
        </button>
      </div>

      {deliveries.length === 0 && !loading ? (
        <div className="empty-state">
          <div className="empty-state-icon">📡</div>
          <div className="empty-state-title">No webhooks captured yet</div>
          <div className="empty-state-desc">Trigger a lock action to see webhook events appear here</div>
        </div>
      ) : (
        <div className="card" style={{padding:0}}>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Feature</th>
                  <th>Lock ID</th>
                  <th>Destination URL</th>
                  <th>HTTP</th>
                  <th>Time</th>
                  <th>Payload</th>
                </tr>
              </thead>
              <tbody>
                {deliveries.map(d => (
                  <tr key={d.id}>
                    <td>
                      {d.success
                        ? <CheckCircle size={14} color="var(--accent-emerald)" />
                        : <XCircle size={14} color="var(--accent-rose)" />}
                    </td>
                    <td>
                      <span className="badge badge-unlocked">{d.feature || 'UNKNOWN'}</span>
                    </td>
                    <td><span className="mono">#{d.smart_lock_id}</span></td>
                    <td>
                      {d.url ? (
                        <span className="mono text-sm truncate" style={{maxWidth:160, display:'block', color:'var(--accent-cyan)'}}>
                          {d.url}
                        </span>
                      ) : (
                        <span style={{color:'var(--text-muted)', fontSize:'0.75rem'}}>inspector only</span>
                      )}
                    </td>
                    <td>
                      {d.response_status ? (
                        <span className={`badge ${d.response_status < 300 ? 'badge-unlocked' : 'badge-locked'}`}>
                          {d.response_status}
                        </span>
                      ) : '—'}
                    </td>
                    <td style={{fontSize:'0.75rem', color:'var(--text-muted)'}}>
                      {d.delivered_at ? formatDistanceToNow(new Date(d.delivered_at), {addSuffix: true}) : '—'}
                    </td>
                    <td>
                      <button className="btn btn-sm btn-secondary"
                        onClick={() => setSelectedPayload(prettyJson(d.payload))}>
                        View
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {selectedPayload && (
        <div className="modal-overlay" onClick={() => setSelectedPayload(null)}>
          <div className="modal" style={{width:580}} onClick={e => e.stopPropagation()}>
            <div className="modal-title">Webhook Payload</div>
            <pre className="code-block" style={{maxHeight:400, overflow:'auto'}}>{selectedPayload}</pre>
            <div className="modal-footer">
              <button className="btn btn-secondary" onClick={() => setSelectedPayload(null)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
