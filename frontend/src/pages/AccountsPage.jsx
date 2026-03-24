import { useState, useEffect } from 'react'
import { Plus, Key, Trash2, Copy, ChevronDown, ChevronRight, Zap, Webhook } from 'lucide-react'
import {
  getAccounts,
  createAccount,
  deleteAccount,
  getAccountTokens,
  createToken,
  deleteToken,
  getOAuthApps,
  createOAuthApp,
  getAccountWebhooks,
  createAccountWebhook,
  deleteAccountWebhook,
} from '../api'

const WEBHOOK_FEATURES = [
  { key: 'DEVICE_STATUS', label: 'Status' },
  { key: 'DEVICE_LOGS', label: 'Logs' },
  { key: 'DEVICE_AUTHS', label: 'Auths' },
]

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)
  const copy = () => {
    navigator.clipboard.writeText(text)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }
  return (
    <button className="btn btn-sm btn-secondary" onClick={copy} title="Copy">
      {copied ? '✓' : <Copy size={12} />}
    </button>
  )
}

function CreateAccountModal({ onClose, onCreated }) {
  const [form, setForm] = useState({ name: '', email: '', provider: 'nuki' })
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true)
    try {
      const account = await createAccount(form)
      onCreated(account)
      onClose()
    } catch (err) {
      setError(err.response?.data?.detail || 'Failed to create account')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title">Create Simulated Account</div>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={submit}>
          <div className="form-group">
            <label className="form-label">Account Name</label>
            <input className="form-input" value={form.name} onChange={e => setForm({...form, name: e.target.value})}
              placeholder="My Test Account" required />
          </div>
          <div className="form-group">
            <label className="form-label">Email</label>
            <input className="form-input" type="email" value={form.email} onChange={e => setForm({...form, email: e.target.value})}
              placeholder="test@example.com" required />
          </div>
          <div className="form-group">
            <label className="form-label">Provider</label>
            <select className="form-select" value={form.provider} onChange={e => setForm({...form, provider: e.target.value})}>
              <option value="nuki">Nuki</option>
              <option value="igloohome" disabled>IglooHome (Phase 2)</option>
              <option value="salto" disabled>Salto KS (Phase 3)</option>
            </select>
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? 'Creating…' : 'Create Account'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function AccountCard({ account, onDeleted }) {
  const [expanded, setExpanded] = useState(false)
  const [tokens, setTokens] = useState([])
  const [oauthApps, setOauthApps] = useState([])
  const [webhooks, setWebhooks] = useState([])
  const [loadingDetails, setLoadingDetails] = useState(false)
  const [newTokenName, setNewTokenName] = useState('')
  const [newAppName, setNewAppName] = useState('')
  const [newWebhookUrl, setNewWebhookUrl] = useState('')
  const [webhookFeatures, setWebhookFeatures] = useState(WEBHOOK_FEATURES.map(feature => feature.key))
  const [webhookError, setWebhookError] = useState('')

  const loadDetails = async () => {
    if (expanded) {
      setExpanded(false)
      return
    }
    setExpanded(true)
    setLoadingDetails(true)
    try {
      const [tokensData, appsData, webhooksData] = await Promise.all([
        getAccountTokens(account.id),
        getOAuthApps(account.id),
        getAccountWebhooks(account.id),
      ])
      setTokens(tokensData)
      setOauthApps(appsData)
      setWebhooks(webhooksData)
    } finally {
      setLoadingDetails(false)
    }
  }

  const handleCreateToken = async () => {
    if (!newTokenName.trim()) return
    const token = await createToken(account.id, newTokenName)
    setTokens(prev => [...prev, token])
    setNewTokenName('')
  }

  const handleDeleteToken = async (tokenId) => {
    await deleteToken(account.id, tokenId)
    setTokens(prev => prev.filter(token => token.id !== tokenId))
  }

  const handleCreateApp = async () => {
    if (!newAppName.trim()) return
    const app = await createOAuthApp(account.id, newAppName)
    setOauthApps(prev => [...prev, app])
    setNewAppName('')
  }

  const handleCreateWebhook = async () => {
    if (!newWebhookUrl.trim()) return
    if (webhookFeatures.length === 0) {
      setWebhookError('Select at least one webhook feature')
      return
    }
    setWebhookError('')
    try {
      const webhook = await createAccountWebhook(account.id, {
        webhook_url: newWebhookUrl.trim(),
        features: webhookFeatures,
      })
      setWebhooks(prev => [webhook, ...prev])
      setNewWebhookUrl('')
    } catch (err) {
      setWebhookError(err.response?.data?.detail || 'Failed to register webhook')
    }
  }

  const handleDeleteWebhook = async (webhookId) => {
    await deleteAccountWebhook(account.id, webhookId)
    setWebhooks(prev => prev.filter(webhook => webhook.id !== webhookId))
  }

  const toggleFeature = (feature) => {
    setWebhookFeatures(prev =>
      prev.includes(feature)
        ? prev.filter(value => value !== feature)
        : [...prev, feature]
    )
  }

  const handleDelete = async () => {
    if (!confirm(`Delete account "${account.name}"? This will delete all associated locks.`)) return
    await deleteAccount(account.id)
    onDeleted(account.id)
  }

  return (
    <div className="card" style={{marginBottom: 12}}>
      <div style={{display:'flex', alignItems:'center', gap:12, cursor:'pointer'}} onClick={loadDetails}>
        <div style={{fontSize:'1.2rem'}}>👤</div>
        <div style={{flex:1}}>
          <div style={{fontWeight:600}}>{account.name}</div>
          <div style={{fontSize:'0.75rem', color:'var(--text-secondary)'}}>
            {account.email} &nbsp;·&nbsp;
            <span className={`badge badge-${account.provider}`}>{account.provider}</span>
          </div>
        </div>
        <div style={{display:'flex', gap:8, alignItems:'center'}}>
          <button className="btn btn-sm btn-danger" onClick={e => { e.stopPropagation(); handleDelete() }}>
            <Trash2 size={12} />
          </button>
          {expanded ? <ChevronDown size={16} color="var(--text-muted)" /> : <ChevronRight size={16} color="var(--text-muted)" />}
        </div>
      </div>

      {expanded && (
        <div style={{marginTop:16}}>
          <div className="divider" />

          <div style={{marginBottom:16}}>
            <div style={{display:'flex', alignItems:'center', gap:6, marginBottom:10}}>
              <Key size={13} style={{color:'var(--accent-cyan)'}} />
              <span style={{fontWeight:600, fontSize:'0.8rem'}}>API Tokens</span>
            </div>
            {loadingDetails ? <div className="text-muted text-sm">Loading…</div> : tokens.map(token => (
              <div key={token.id} style={{display:'flex', alignItems:'center', gap:8, marginBottom:6, padding:'6px 10px', background:'var(--bg-700)', borderRadius:6}}>
                <span className="mono truncate" style={{flex:1, fontSize:'0.75rem', color:'var(--accent-cyan)'}}>{token.token}</span>
                <span style={{fontSize:'0.7rem', color:'var(--text-muted)'}}>{token.name}</span>
                <CopyButton text={token.token} />
                <button className="btn btn-sm btn-danger" onClick={() => handleDeleteToken(token.id)}><Trash2 size={11}/></button>
              </div>
            ))}
            <div style={{display:'flex', gap:6, marginTop:8}}>
              <input className="form-input" value={newTokenName} onChange={e => setNewTokenName(e.target.value)}
                placeholder="Token name" style={{flex:1}} />
              <button className="btn btn-primary btn-sm" onClick={handleCreateToken}><Plus size={12}/> Add</button>
            </div>
          </div>

          <div style={{marginBottom:16}}>
            <div style={{display:'flex', alignItems:'center', gap:6, marginBottom:10}}>
              <Webhook size={13} style={{color:'var(--accent-emerald)'}} />
              <span style={{fontWeight:600, fontSize:'0.8rem'}}>Outbound Webhooks</span>
            </div>
            <div style={{fontSize:'0.72rem', color:'var(--text-secondary)', marginBottom:10}}>
              Register the destination URL that should receive Nuki-style decentral webhooks for this account.
            </div>
            {webhooks.map(webhook => (
              <div key={webhook.id} style={{padding:'10px 12px', background:'var(--bg-700)', borderRadius:6, marginBottom:8}}>
                <div style={{display:'flex', alignItems:'flex-start', justifyContent:'space-between', gap:10}}>
                  <div style={{minWidth:0, flex:1}}>
                    <div className="mono truncate" style={{fontSize:'0.74rem', color:'var(--accent-cyan)', marginBottom:6}}>
                      {webhook.webhook_url}
                    </div>
                    <div style={{display:'flex', gap:6, flexWrap:'wrap', marginBottom:6}}>
                      {webhook.features.map(feature => (
                        <span key={feature} className="badge badge-unlocked">{feature}</span>
                      ))}
                    </div>
                    <div style={{display:'flex', alignItems:'center', gap:6, flexWrap:'wrap'}}>
                      <span style={{fontSize:'0.68rem', color:'var(--text-muted)'}}>secret</span>
                      <span className="mono" style={{fontSize:'0.72rem', color:'var(--accent-emerald)'}}>{webhook.secret}</span>
                      <CopyButton text={webhook.secret} />
                    </div>
                  </div>
                  <button className="btn btn-sm btn-danger" onClick={() => handleDeleteWebhook(webhook.id)}>
                    <Trash2 size={11} />
                  </button>
                </div>
              </div>
            ))}
            {webhookError && <div className="alert alert-error" style={{marginBottom:8}}>{webhookError}</div>}
            <div style={{display:'flex', flexDirection:'column', gap:8, background:'var(--bg-700)', borderRadius:6, padding:12}}>
              <input className="form-input" value={newWebhookUrl} onChange={e => setNewWebhookUrl(e.target.value)}
                placeholder="https://example.com/nuki-webhook" />
              <div style={{display:'flex', gap:8, flexWrap:'wrap'}}>
                {WEBHOOK_FEATURES.map(feature => (
                  <label key={feature.key} style={{display:'flex', alignItems:'center', gap:6, fontSize:'0.75rem', cursor:'pointer'}}>
                    <input
                      type="checkbox"
                      checked={webhookFeatures.includes(feature.key)}
                      onChange={() => toggleFeature(feature.key)}
                    />
                    {feature.label}
                  </label>
                ))}
              </div>
              <div>
                <button className="btn btn-primary btn-sm" onClick={handleCreateWebhook}>
                  <Plus size={12} /> Register Webhook
                </button>
              </div>
            </div>
          </div>

          <div>
            <div style={{display:'flex', alignItems:'center', gap:6, marginBottom:10}}>
              <Zap size={13} style={{color:'var(--accent-violet)'}} />
              <span style={{fontWeight:600, fontSize:'0.8rem'}}>OAuth Applications</span>
            </div>
            {oauthApps.map(app => (
              <div key={app.id} style={{padding:'8px 10px', background:'var(--bg-700)', borderRadius:6, marginBottom:6}}>
                <div style={{fontWeight:500, fontSize:'0.8rem', marginBottom:4}}>{app.name}</div>
                <div style={{display:'flex', gap:8, flexWrap:'wrap'}}>
                  <div>
                    <span style={{fontSize:'0.65rem', color:'var(--text-muted)'}}>client_id </span>
                    <span className="mono" style={{fontSize:'0.72rem', color:'var(--accent-cyan)'}}>{app.client_id}</span>
                    <CopyButton text={app.client_id} />
                  </div>
                  <div>
                    <span style={{fontSize:'0.65rem', color:'var(--text-muted)'}}>secret </span>
                    <span className="mono" style={{fontSize:'0.72rem', color:'var(--accent-emerald)'}}>{app.client_secret}</span>
                    <CopyButton text={app.client_secret} />
                  </div>
                </div>
              </div>
            ))}
            <div style={{display:'flex', gap:6, marginTop:8}}>
              <input className="form-input" value={newAppName} onChange={e => setNewAppName(e.target.value)}
                placeholder="App name" style={{flex:1}} />
              <button className="btn btn-primary btn-sm" onClick={handleCreateApp}><Plus size={12}/> Add</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

export default function AccountsPage() {
  const [accounts, setAccounts] = useState([])
  const [showCreate, setShowCreate] = useState(false)

  useEffect(() => { getAccounts().then(setAccounts) }, [])

  return (
    <div>
      <div className="page-header" style={{display:'flex', alignItems:'center', justifyContent:'space-between'}}>
        <div>
          <div className="page-title">Accounts</div>
          <div className="page-subtitle">Simulated lock provider accounts with API credentials and outbound webhooks</div>
        </div>
        <button className="btn btn-primary" onClick={() => setShowCreate(true)}>
          <Plus size={14} /> New Account
        </button>
      </div>

      {accounts.length === 0 ? (
        <div className="empty-state">
          <div className="empty-state-icon">👤</div>
          <div className="empty-state-title">No accounts yet</div>
          <div className="empty-state-desc">Create your first simulated provider account to get started</div>
        </div>
      ) : (
        accounts.map(account => (
          <AccountCard key={account.id} account={account}
            onDeleted={(id) => setAccounts(prev => prev.filter(item => item.id !== id))} />
        ))
      )}

      {showCreate && (
        <CreateAccountModal
          onClose={() => setShowCreate(false)}
          onCreated={(account) => setAccounts(prev => [...prev, account])}
        />
      )}
    </div>
  )
}
