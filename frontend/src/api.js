import axios from 'axios'

const api = axios.create({ baseURL: '' })

// ------------------ Dashboard Auth ------------------
export const getCurrentSession = () => api.get('/mgmt/auth/me').then(r => r.data.user)
export const registerSession = (data) => api.post('/mgmt/auth/register', data).then(r => r.data.user)
export const loginSession = (data) => api.post('/mgmt/auth/login', data).then(r => r.data.user)
export const logoutSession = () => api.post('/mgmt/auth/logout')

// ------------------ Accounts ------------------
export const getAccounts = () => api.get('/mgmt/accounts').then(r => r.data)
export const createAccount = (data) => api.post('/mgmt/accounts', data).then(r => r.data)
export const deleteAccount = (id) => api.delete(`/mgmt/accounts/${id}`)
export const getAccountTokens = (id) => api.get(`/mgmt/accounts/${id}/tokens`).then(r => r.data)
export const createToken = (accountId, name) => api.post(`/mgmt/accounts/${accountId}/tokens?name=${encodeURIComponent(name)}`).then(r => r.data)
export const deleteToken = (accountId, tokenId) => api.delete(`/mgmt/accounts/${accountId}/tokens/${tokenId}`)
export const getOAuthApps = (accountId) => api.get(`/mgmt/accounts/${accountId}/oauth-apps`).then(r => r.data)
export const createOAuthApp = (accountId, name) => api.post(`/mgmt/accounts/${accountId}/oauth-apps`, { account_id: accountId, name }).then(r => r.data)
export const getAccountWebhooks = (accountId) => api.get(`/mgmt/accounts/${accountId}/webhooks`).then(r => r.data)
export const createAccountWebhook = (accountId, data) => api.post(`/mgmt/accounts/${accountId}/webhooks`, data).then(r => r.data)
export const deleteAccountWebhook = (accountId, webhookId) => api.delete(`/mgmt/accounts/${accountId}/webhooks/${webhookId}`)

// ------------------ Devices ------------------
export const getDevices = (accountId) => api.get(`/mgmt/devices${accountId ? `?account_id=${accountId}` : ''}`).then(r => r.data)
export const getDevice = (id) => api.get(`/mgmt/devices/${id}`).then(r => r.data)
export const createDevice = (data) => api.post('/mgmt/devices', data).then(r => r.data)
export const deleteDevice = (id) => api.delete(`/mgmt/devices/${id}`)
export const updateDeviceState = (id, data) => api.patch(`/mgmt/devices/${id}/state`, data).then(r => r.data)
export const updateDeviceConfig = (id, data) => api.patch(`/mgmt/devices/${id}/config`, data).then(r => r.data)
export const getDeviceAuths = (id) => api.get(`/mgmt/devices/${id}/auth`).then(r => r.data)
export const createDeviceAuth = (id, data) => api.post(`/mgmt/devices/${id}/auth`, data).then(r => r.data)
export const deleteDeviceAuth = (id, authId) => api.delete(`/mgmt/devices/${id}/auth/${authId}`).then(r => r.data)
export const updateDeviceKeypadSettings = (id, data) => api.patch(`/mgmt/devices/${id}/keypad-settings`, data).then(r => r.data)
export const simulateDeviceKeypadEntry = (id, data) => api.post(`/mgmt/devices/${id}/demo/keypad`, data).then(r => r.data)
export const simulateDeviceButtonPress = (id, data) => api.post(`/mgmt/devices/${id}/demo/button`, data).then(r => r.data)
export const simulateDeviceLockAction = (id, data) => api.post(`/mgmt/devices/${id}/demo/lock-action`, data).then(r => r.data)

// ------------------ Webhooks ------------------
export const getWebhookDeliveries = (deviceId, limit = 100) => {
  const query = deviceId ? `?device_id=${deviceId}&limit=${limit}` : `?limit=${limit}`
  return api.get(`/mgmt/webhooks/deliveries${query}`).then(r => r.data)
}

// ------------------ Requests ------------------
export const getRequestLog = (limit = 100) => api.get(`/mgmt/requests?limit=${limit}`).then(r => r.data)

// ------------------ Health ------------------
export const getHealth = () => api.get('/health').then(r => r.data).catch(() => null)

// ------------------ Nuki API (via auth token) ------------------
export const nukiListLocks = (token) =>
  api.get('/smartlock', { headers: { Authorization: `Bearer ${token}` } }).then(r => r.data)
export const nukiAction = (token, lockId, action) =>
  api.post(`/smartlock/${lockId}/action`, { action }, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.data)
export const nukiGetCodes = (token, lockId) =>
  api.get(`/smartlock/${lockId}/auth`, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.data)
export const nukiCreateCode = (token, lockId, data) =>
  api.post(`/smartlock/${lockId}/auth`, data, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.data)
export const nukiDeleteCode = (token, lockId, codeId) =>
  api.delete(`/smartlock/${lockId}/auth/${codeId}`, { headers: { Authorization: `Bearer ${token}` } })
