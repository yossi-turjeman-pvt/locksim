import { useEffect, useMemo, useRef, useState } from 'react'
import { Plus, Trash2, Battery, Wifi, WifiOff, AlertTriangle, Key, Settings2, MapPin, Clock3 } from 'lucide-react'
import {
  getDevices,
  getDevice,
  createDevice,
  deleteDevice,
  updateDeviceState,
  updateDeviceConfig,
  getAccounts,
  getDeviceAuths,
  createDeviceAuth,
  deleteDeviceAuth,
  simulateDeviceKeypadEntry,
  simulateDeviceButtonPress,
  simulateDeviceLockAction,
} from '../api'

const STATE_LABELS = {
  locked: { label: 'Locked', color: 'var(--state-locked)', icon: '🔒' },
  unlocked: { label: 'Unlocked', color: 'var(--state-unlocked)', icon: '🔓' },
  unlatched: { label: 'Unlatched', color: 'var(--state-unlatched)', icon: '🚪' },
  unlocking: { label: 'Unlocking…', color: 'var(--accent-amber)', icon: '⏳' },
  locking: { label: 'Locking…', color: 'var(--accent-amber)', icon: '⏳' },
  motor_blocked: { label: 'Jammed', color: 'var(--accent-rose)', icon: '⚠️' },
  undefined: { label: 'Unknown', color: 'var(--text-muted)', icon: '❓' },
}

const NUKI_DAY_OPTIONS = [
  { label: 'M', name: 'Mon', mask: 64 },
  { label: 'Tu', name: 'Tue', mask: 32 },
  { label: 'W', name: 'Wed', mask: 16 },
  { label: 'Th', name: 'Thu', mask: 8 },
  { label: 'F', name: 'Fri', mask: 4 },
  { label: 'Sa', name: 'Sat', mask: 2 },
  { label: 'Su', name: 'Sun', mask: 1 },
]

const BUTTON_ACTION_OPTIONS = [
  { value: 0, label: 'No action' },
  { value: 1, label: 'Intelligent' },
  { value: 2, label: 'Unlock' },
  { value: 3, label: 'Lock' },
  { value: 4, label: 'Unlatch' },
  { value: 5, label: "Lock'n'Go" },
  { value: 6, label: 'Show status' },
]

const BATTERY_TYPE_OPTIONS = [
  { value: 0, label: 'Alkali' },
  { value: 1, label: 'Accumulator' },
  { value: 2, label: 'Lithium' },
  { value: 3, label: 'Fixed' },
]

const KEYPAD_ENTRY_OPTIONS = [
  { value: 'unlock', label: 'Valid code unlocks' },
  { value: 'unlatch', label: 'Valid code opens door' },
]

const KEYPAD_LOCK_OPTIONS = [
  { value: 'back_button', label: 'Triangle key locks' },
  { value: 'code', label: 'Valid code can lock' },
  { value: 'do_not_lock', label: 'Do not lock' },
]

const LOCK_ROTATION_OPTIONS = [
  { value: 360, label: '360° (1x)' },
  { value: 720, label: '720° (2x)' },
]

const COMMON_TIMEZONES = [
  'UTC',
  'Europe/Berlin',
  'Europe/Vienna',
  'Europe/London',
  'Asia/Jerusalem',
  'America/New_York',
  'America/Chicago',
  'America/Denver',
  'America/Los_Angeles',
]

const DOOR_FITTING_OPTIONS = [
  { value: 'handle', label: 'Handle / Lever', autoUnlatch: false, liftUpHandle: false, helper: 'Unlock only' },
  { value: 'knob_bar', label: 'Knob / Bar', autoUnlatch: true, liftUpHandle: false, helper: 'Open door (pull latch)' },
  { value: 'lift_handle', label: 'Lift-up Handle', autoUnlatch: false, liftUpHandle: true, helper: 'Unlock + lift-up handle' },
  { value: 'lift_knob_bar', label: 'Lift-up Handle + Knob / Bar', autoUnlatch: true, liftUpHandle: true, helper: 'Open door + lift-up handle' },
]

const emptyAuthForm = () => ({
  name: '',
  code: '',
  hasSchedule: false,
  allowed_from_date: '',
  allowed_until_date: '',
  allowed_week_days: 127,
  allowed_from_time: '',
  allowed_until_time: '',
})

function parseIntOr(value, fallback = 0) {
  const parsed = parseInt(value, 10)
  return Number.isFinite(parsed) ? parsed : fallback
}

function parseFloatOr(value, fallback = 0) {
  const parsed = parseFloat(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function buildTimeZoneOptions() {
  const supported = typeof Intl !== 'undefined' && typeof Intl.supportedValuesOf === 'function'
    ? Intl.supportedValuesOf('timeZone')
    : []
  const rest = supported
    .filter(zone => !COMMON_TIMEZONES.includes(zone))
    .sort((a, b) => a.localeCompare(b))
  return [...COMMON_TIMEZONES, ...rest]
}

const TIMEZONE_OPTIONS = buildTimeZoneOptions()

function parseOffsetMinutes(token) {
  if (!token || token === 'GMT' || token === 'UTC') return 0
  const match = token.match(/(?:GMT|UTC)([+-])(\d{1,2})(?::?(\d{2}))?/)
  if (!match) return null
  const sign = match[1] === '-' ? -1 : 1
  const hours = parseInt(match[2], 10)
  const minutes = parseInt(match[3] || '0', 10)
  return sign * (hours * 60 + minutes)
}

function getTimeZoneOffsetMinutes(timeZone) {
  if (!timeZone) return null
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone,
      timeZoneName: 'shortOffset',
      hour: '2-digit',
      minute: '2-digit',
    }).formatToParts(new Date())
    return parseOffsetMinutes(parts.find(part => part.type === 'timeZoneName')?.value)
  } catch {
    return null
  }
}

function formatUtcOffset(minutes) {
  const total = Number(minutes || 0)
  const sign = total >= 0 ? '+' : '-'
  const abs = Math.abs(total)
  const hours = Math.floor(abs / 60)
  const mins = abs % 60
  return `UTC ${sign}${hours}${mins ? `:${mins.toString().padStart(2, '0')}` : ''}`
}

function formatTimeZoneClock(timeZone, offsetMinutes) {
  try {
    return new Intl.DateTimeFormat([], {
      timeZone: timeZone || 'UTC',
      hour: '2-digit',
      minute: '2-digit',
      weekday: 'short',
    }).format(new Date())
  } catch {
    const now = new Date(Date.now() + Number(offsetMinutes || 0) * 60_000)
    return now.toLocaleString([], { hour: '2-digit', minute: '2-digit', weekday: 'short' })
  }
}

function resolveDoorFitting(autoUnlatch, liftUpHandle) {
  return DOOR_FITTING_OPTIONS.find(option => option.autoUnlatch === !!autoUnlatch && option.liftUpHandle === !!liftUpHandle)?.value || 'handle'
}

function describeDoorFitting(autoUnlatch, liftUpHandle) {
  return DOOR_FITTING_OPTIONS.find(option => option.autoUnlatch === !!autoUnlatch && option.liftUpHandle === !!liftUpHandle)
}

function clamp(value, min, max) {
  return Math.min(max, Math.max(min, value))
}

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms))
}

function getKeypadErrorFlashCount(reason) {
  const text = String(reason || '').toLowerCase()
  if (
    text.includes('not active yet') ||
    text.includes('has expired') ||
    text.includes('not allowed today') ||
    text.includes('outside the allowed time window')
  ) {
    return 5
  }
  if (
    text.includes('offline') ||
    text.includes('out of range') ||
    text.includes('connection')
  ) {
    return 2
  }
  if (
    text.includes('not found') ||
    text.includes('triangle key locking is disabled') ||
    text.includes('disabled') ||
    text.includes('rejected')
  ) {
    return 3
  }
  return 7
}

function describeSmartLockButtonAction(value) {
  const action = BUTTON_ACTION_OPTIONS.find(option => option.value === Number(value))
  return action?.label || 'No action'
}

function describeEntryAction(autoUnlatch) {
  return autoUnlatch ? 'Open door' : 'Unlock'
}

function formatDateTime(value) {
  if (!value) return ''
  return new Date(value).toLocaleString([], {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatTime(mins) {
  if (mins == null) return ''
  const h = Math.floor(mins / 60).toString().padStart(2, '0')
  const m = (mins % 60).toString().padStart(2, '0')
  return `${h}:${m}`
}

function formatDays(mask) {
  if (mask === 127 || !mask) return 'Every day'
  return NUKI_DAY_OPTIONS.filter(day => (mask & day.mask) !== 0).map(day => day.name).join(', ')
}

function buildConfigForm(device) {
  const config = device.config || {}
  const advanced = device.advanced_config || {}
  return {
    name: device.name || '',
    firmware_version: device.firmware_version || '3.5.8',
    hardware_version: device.hardware_version ?? 65536,
    favorite: !!device.favorite,
    admin_pin_state: device.admin_pin_state ?? 0,
    location_name: device.location_name || '',
    timezone_name: device.timezone_name || 'UTC',
    latitude: config.latitude ?? 0,
    longitude: config.longitude ?? 0,
    auto_unlatch: !!config.autoUnlatch,
    lift_up_handle: !!config.liftUpHandle,
    pairing_enabled: config.pairingEnabled ?? true,
    button_enabled: config.buttonEnabled ?? true,
    led_enabled: config.ledEnabled ?? true,
    led_brightness: config.ledBrightness ?? 3,
    timezone_offset: config.timezoneOffset ?? 0,
    daylight_saving_mode: config.daylightSavingMode ?? 1,
    timezone_id: config.timezoneId ?? 0,
    fob_paired: !!config.fobPaired,
    fob_action_1: config.fobAction1 ?? 0,
    fob_action_2: config.fobAction2 ?? 0,
    fob_action_3: config.fobAction3 ?? 0,
    single_lock: !!config.singleLock,
    advertising_mode: config.advertisingMode ?? 0,
    homekit_state: config.homekitState ?? 0,
    matter_state: config.matterState ?? 0,
    wifi_enabled: config.wifiEnabled ?? true,
    product_variant: config.productVariant ?? 0,
    battery_type: advanced.batteryType ?? 0,
    auto_lock: !!advanced.autoLock,
    auto_lock_timeout: advanced.autoLockTimeout ?? 0,
    auto_update_enabled: advanced.autoUpdateEnabled ?? true,
    lng_timeout: advanced.lngTimeout ?? 20,
    single_button_press_action: advanced.singleButtonPressAction ?? 1,
    double_button_press_action: advanced.doubleButtonPressAction ?? 5,
    automatic_battery_type_detection: advanced.automaticBatteryTypeDetection ?? true,
    unlatch_duration: advanced.unlatchDuration ?? 5,
    detached_cylinder: !!advanced.detachedCylinder,
    total_degrees: advanced.totalDegrees ?? 360,
    single_locked_position_offset_degrees: advanced.singleLockedPositionOffsetDegrees ?? 0,
    unlocked_to_locked_transition_offset_degrees: advanced.unlockedToLockedTransitionOffsetDegrees ?? 0,
    unlocked_position_offset_degrees: advanced.unlockedPositionOffsetDegrees ?? 0,
    locked_position_offset_degrees: advanced.lockedPositionOffsetDegrees ?? 0,
    night_mode: !!device.night_mode,
    keypad_entry_action: device.keypad_entry_action || 'unlock',
    keypad_lock_mode: device.keypad_lock_mode || 'do_not_lock',
  }
}

function StateIndicator({ state }) {
  const s = STATE_LABELS[state] || STATE_LABELS.undefined
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, color: s.color, fontWeight: 600, fontSize: '0.8rem' }}>
      {s.icon} {s.label}
    </span>
  )
}

function BatteryBar({ charge, critical }) {
  const color = critical ? 'var(--accent-rose)' : charge > 30 ? 'var(--accent-emerald)' : 'var(--accent-amber)'
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
      <Battery size={13} color={color} />
      <div style={{ width: 40, height: 6, background: 'var(--bg-700)', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{ width: `${charge}%`, height: '100%', background: color, borderRadius: 3, transition: 'width 0.3s' }} />
      </div>
      <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>{charge}%</span>
    </div>
  )
}

function SettingsToggle({ checked, onChange, label }) {
  return (
    <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.8rem', cursor: 'pointer' }}>
      <label className="toggle">
        <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />
        <span className="toggle-slider" />
      </label>
      {label}
    </label>
  )
}

function SectionTitle({ title, subtitle }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ fontSize: '0.9rem', fontWeight: 700 }}>{title}</div>
      {subtitle && <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>{subtitle}</div>}
    </div>
  )
}

function LocationPreview({ label, latitude, longitude, compact = false }) {
  const lat = Number(latitude || 0)
  const lng = Number(longitude || 0)
  const markerLeft = clamp(((lng + 180) / 360) * 100, 10, 90)
  const markerTop = clamp(((90 - lat) / 180) * 100, 14, 86)

  return (
    <div style={{
      borderRadius: compact ? 12 : 16,
      overflow: 'hidden',
      border: '1px solid rgba(255,255,255,0.08)',
      background: 'linear-gradient(180deg, rgba(255,255,255,0.04), rgba(255,255,255,0.02))',
    }}>
      <div style={{
        position: 'relative',
        height: compact ? 112 : 184,
        background: 'linear-gradient(135deg, #f4d18b 0%, #f7efe3 30%, #dbe8f5 30%, #b7d7ea 100%)',
      }}>
        <div style={{
          position: 'absolute',
          inset: 0,
          backgroundImage: 'linear-gradient(rgba(255,255,255,0.38) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,0.38) 1px, transparent 1px)',
          backgroundSize: '34px 34px',
          opacity: 0.35,
        }} />
        <div style={{
          position: 'absolute',
          left: `${markerLeft}%`,
          top: `${markerTop}%`,
          transform: 'translate(-50%, -100%)',
          width: compact ? 18 : 22,
          height: compact ? 18 : 22,
          borderRadius: '50% 50% 50% 0',
          background: '#ef4b4b',
          rotate: '-45deg',
          boxShadow: '0 10px 20px rgba(0,0,0,0.24)',
        }}>
          <div style={{
            position: 'absolute',
            inset: compact ? 4 : 5,
            borderRadius: '50%',
            background: 'rgba(255,255,255,0.88)',
          }} />
        </div>
      </div>
      <div style={{ padding: compact ? 10 : 12 }}>
        <div style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--text-primary)' }}>{label || 'Unlabeled location'}</div>
        <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: 2 }}>
          {lat.toFixed(6)}, {lng.toFixed(6)}
        </div>
      </div>
    </div>
  )
}

function TimezonePreview({ label, offsetMinutes, compact = false }) {
  return (
    <div style={{
      borderRadius: compact ? 12 : 16,
      padding: compact ? 12 : 14,
      border: '1px solid rgba(255,255,255,0.08)',
      background: 'linear-gradient(180deg, rgba(255,255,255,0.05), rgba(255,255,255,0.02))',
      display: 'flex',
      flexDirection: 'column',
      gap: 6,
    }}>
      <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>Timezone</div>
      <div style={{ fontWeight: 700, fontSize: compact ? '0.9rem' : '1rem' }}>{label || 'UTC'}</div>
      <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>{formatUtcOffset(offsetMinutes)}</div>
      <div style={{ fontSize: '0.76rem', color: 'var(--accent-cyan)' }}>{formatTimeZoneClock(label, offsetMinutes)}</div>
    </div>
  )
}

function DeviceSettingsModal({ device, onClose, onSaved }) {
  const [form, setForm] = useState(() => buildConfigForm(device))
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setForm(buildConfigForm(device))
    setError('')
  }, [device])

  const setField = (key, value) => setForm(prev => ({ ...prev, [key]: value }))
  const doorFitting = describeDoorFitting(form.auto_unlatch, form.lift_up_handle)
  const lockRotationOptions = LOCK_ROTATION_OPTIONS.some(option => option.value === Number(form.total_degrees))
    ? LOCK_ROTATION_OPTIONS
    : [...LOCK_ROTATION_OPTIONS, { value: Number(form.total_degrees) || 360, label: `${Number(form.total_degrees) || 360}° (custom)` }]

  const handleTimezoneChange = (value) => {
    setForm(prev => {
      const nextOffset = getTimeZoneOffsetMinutes(value)
      return {
        ...prev,
        timezone_name: value,
        timezone_offset: nextOffset ?? prev.timezone_offset,
      }
    })
  }

  const handleDoorFittingChange = (value) => {
    const option = DOOR_FITTING_OPTIONS.find(item => item.value === value)
    if (!option) return
    setForm(prev => ({
      ...prev,
      auto_unlatch: option.autoUnlatch,
      lift_up_handle: option.liftUpHandle,
    }))
  }

  const submit = async (e) => {
    e.preventDefault()
    setSaving(true)
    setError('')
    try {
      const payload = {
        ...form,
        location_name: form.location_name || '',
        timezone_name: form.timezone_name || 'UTC',
        hardware_version: parseIntOr(form.hardware_version, 65536),
        admin_pin_state: parseIntOr(form.admin_pin_state, 0),
        latitude: parseFloatOr(form.latitude, 0),
        longitude: parseFloatOr(form.longitude, 0),
        led_brightness: parseIntOr(form.led_brightness, 3),
        timezone_offset: parseIntOr(form.timezone_offset, 0),
        daylight_saving_mode: parseIntOr(form.daylight_saving_mode, 1),
        timezone_id: parseIntOr(form.timezone_id, 0),
        fob_action_1: parseIntOr(form.fob_action_1, 0),
        fob_action_2: parseIntOr(form.fob_action_2, 0),
        fob_action_3: parseIntOr(form.fob_action_3, 0),
        advertising_mode: parseIntOr(form.advertising_mode, 0),
        homekit_state: parseIntOr(form.homekit_state, 0),
        matter_state: parseIntOr(form.matter_state, 0),
        product_variant: parseIntOr(form.product_variant, 0),
        battery_type: parseIntOr(form.battery_type, 0),
        auto_lock_timeout: parseIntOr(form.auto_lock_timeout, 0),
        lng_timeout: parseIntOr(form.lng_timeout, 20),
        single_button_press_action: parseIntOr(form.single_button_press_action, 1),
        double_button_press_action: parseIntOr(form.double_button_press_action, 5),
        unlatch_duration: parseIntOr(form.unlatch_duration, 5),
        total_degrees: parseIntOr(form.total_degrees, 360),
        single_locked_position_offset_degrees: parseIntOr(form.single_locked_position_offset_degrees, 0),
        unlocked_to_locked_transition_offset_degrees: parseIntOr(form.unlocked_to_locked_transition_offset_degrees, 0),
        unlocked_position_offset_degrees: parseIntOr(form.unlocked_position_offset_degrees, 0),
        locked_position_offset_degrees: parseIntOr(form.locked_position_offset_degrees, 0),
      }
      const updated = await updateDeviceConfig(device.id, payload)
      onSaved(updated)
      onClose()
    } catch (err) {
      setError(err.response?.data?.detail || err.message)
    } finally {
      setSaving(false)
    }
  }

  const modalStyle = {
    width: 'min(920px, calc(100vw - 32px))',
    maxHeight: '90vh',
    overflowY: 'auto',
  }

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" style={modalStyle} onClick={e => e.stopPropagation()}>
        <div className="modal-title">Lock Settings</div>
        {error && <div className="alert alert-error">{error}</div>}
        <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
          <section>
            <SectionTitle title="Identity & Location" subtitle="Fields reflected in Nuki device masterdata and device config." />
            <div className="grid-2">
              <div className="form-group">
                <label className="form-label">Device Name</label>
                <input className="form-input" value={form.name} onChange={e => setField('name', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Firmware Version</label>
                <input className="form-input" value={form.firmware_version} onChange={e => setField('firmware_version', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Hardware Version</label>
                <input className="form-input" type="number" value={form.hardware_version} onChange={e => setField('hardware_version', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Admin PIN State</label>
                <select className="form-select" value={form.admin_pin_state} onChange={e => setField('admin_pin_state', e.target.value)}>
                  <option value={0}>0 · OK</option>
                  <option value={1}>1 · Missing</option>
                  <option value={2}>2 · Invalid</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Location Name</label>
                <input className="form-input" value={form.location_name} onChange={e => setField('location_name', e.target.value)} placeholder="e.g. Sarona, Tel Aviv" />
              </div>
              <div className="form-group">
                <label className="form-label">Change Time Zone</label>
                <select className="form-select" value={form.timezone_name || 'UTC'} onChange={e => handleTimezoneChange(e.target.value)}>
                  {TIMEZONE_OPTIONS.map(zone => <option key={zone} value={zone}>{zone}</option>)}
                </select>
              </div>
              <div style={{ gridColumn: '1 / -1' }}>
                <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.35fr) minmax(240px, 0.9fr)', gap: 14 }}>
                  <LocationPreview label={form.location_name || form.name} latitude={form.latitude} longitude={form.longitude} />
                  <TimezonePreview label={form.timezone_name} offsetMinutes={form.timezone_offset} />
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Latitude</label>
                <input className="form-input" type="number" step="0.000001" value={form.latitude} onChange={e => setField('latitude', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Longitude</label>
                <input className="form-input" type="number" step="0.000001" value={form.longitude} onChange={e => setField('longitude', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Timezone Offset (minutes)</label>
                <input className="form-input" type="number" value={form.timezone_offset} onChange={e => setField('timezone_offset', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Provider Timezone ID</label>
                <input className="form-input" type="number" value={form.timezone_id} onChange={e => setField('timezone_id', e.target.value)} />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
              <SettingsToggle checked={form.favorite} onChange={value => setField('favorite', value)} label="Favorite" />
              <SettingsToggle checked={device.has_keypad} onChange={() => {}} label="Keypad paired (from device feature)" />
            </div>
          </section>

          <section>
            <SectionTitle title="Door Behavior" subtitle="Settings reflected in DEVICE_CONFIG and used by the simulator." />
            <div className="grid-2">
              <div className="form-group">
                <label className="form-label">Choose Door Fitting</label>
                <select className="form-select" value={resolveDoorFitting(form.auto_unlatch, form.lift_up_handle)} onChange={e => handleDoorFittingChange(e.target.value)}>
                  {DOOR_FITTING_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
                <div className="form-help" style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: 5 }}>
                  {doorFitting?.helper || 'Unlock only'}
                </div>
              </div>
              <div className="form-group">
                <label className="form-label">Locking Rotation</label>
                <select className="form-select" value={form.total_degrees} onChange={e => setField('total_degrees', e.target.value)}>
                  {lockRotationOptions.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Auto Lock Timeout (sec)</label>
                <input className="form-input" type="number" value={form.auto_lock_timeout} onChange={e => setField('auto_lock_timeout', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Lock'n'Go Timeout (sec)</label>
                <select className="form-select" value={form.lng_timeout} onChange={e => setField('lng_timeout', e.target.value)}>
                  {[5, 10, 15, 20, 30, 45, 60].map(value => <option key={value} value={value}>{value}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Unlatch Duration (sec)</label>
                <select className="form-select" value={form.unlatch_duration} onChange={e => setField('unlatch_duration', e.target.value)}>
                  {[1, 3, 5, 7, 10, 15, 20, 30].map(value => <option key={value} value={value}>{value}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Daylight Saving</label>
                <select className="form-select" value={form.daylight_saving_mode} onChange={e => setField('daylight_saving_mode', e.target.value)}>
                  <option value={0}>Off</option>
                  <option value={1}>European</option>
                </select>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
              <SettingsToggle checked={form.auto_lock} onChange={value => setField('auto_lock', value)} label="Auto Lock" />
              <SettingsToggle checked={form.single_lock} onChange={value => setField('single_lock', value)} label="Single Lock" />
              <SettingsToggle checked={form.night_mode} onChange={value => setField('night_mode', value)} label="Night Mode" />
            </div>
          </section>

          <section>
            <SectionTitle title="Button, LED & Radio" subtitle="Documented device config fields from the Nuki Web API." />
            <div className="grid-2">
              <div className="form-group">
                <label className="form-label">LED Brightness</label>
                <input className="form-input" type="number" min={0} max={5} value={form.led_brightness} onChange={e => setField('led_brightness', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Advertising Mode</label>
                <select className="form-select" value={form.advertising_mode} onChange={e => setField('advertising_mode', e.target.value)}>
                  <option value={0}>Automatic</option>
                  <option value={1}>Normal</option>
                  <option value={2}>Slow</option>
                  <option value={3}>Slowest</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">HomeKit State</label>
                <select className="form-select" value={form.homekit_state} onChange={e => setField('homekit_state', e.target.value)}>
                  <option value={0}>Unavailable</option>
                  <option value={1}>Disabled</option>
                  <option value={2}>Enabled</option>
                  <option value={3}>Enabled & Paired</option>
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Matter State</label>
                <select className="form-select" value={form.matter_state} onChange={e => setField('matter_state', e.target.value)}>
                  <option value={0}>Not available</option>
                  <option value={1}>Disabled, no certificate</option>
                  <option value={2}>Disabled</option>
                  <option value={3}>Enabled</option>
                  <option value={4}>Enabled & Paired</option>
                </select>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
              <SettingsToggle checked={form.pairing_enabled} onChange={value => setField('pairing_enabled', value)} label="Pairing Enabled" />
              <SettingsToggle checked={form.button_enabled} onChange={value => setField('button_enabled', value)} label="Button Enabled" />
              <SettingsToggle checked={form.led_enabled} onChange={value => setField('led_enabled', value)} label="LED Enabled" />
              <SettingsToggle checked={form.wifi_enabled} onChange={value => setField('wifi_enabled', value)} label="Wi-Fi Enabled" />
              <SettingsToggle checked={form.auto_update_enabled} onChange={value => setField('auto_update_enabled', value)} label="Auto Update Enabled" />
            </div>
          </section>

          <section>
            <SectionTitle title="Keypad & Accessories" subtitle="Keypad behavior is simulator-specific; the rest follows documented config fields." />
            <div className="grid-2">
              <div className="form-group">
                <label className="form-label">Entry Code Action</label>
                <select className="form-select" value={form.keypad_entry_action} onChange={e => setField('keypad_entry_action', e.target.value)}>
                  {KEYPAD_ENTRY_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Triangle Key / Lock Mode</label>
                <select className="form-select" value={form.keypad_lock_mode} onChange={e => setField('keypad_lock_mode', e.target.value)}>
                  {KEYPAD_LOCK_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Fob Action 1</label>
                <select className="form-select" value={form.fob_action_1} onChange={e => setField('fob_action_1', e.target.value)}>
                  {BUTTON_ACTION_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Fob Action 2</label>
                <select className="form-select" value={form.fob_action_2} onChange={e => setField('fob_action_2', e.target.value)}>
                  {BUTTON_ACTION_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Fob Action 3</label>
                <select className="form-select" value={form.fob_action_3} onChange={e => setField('fob_action_3', e.target.value)}>
                  {BUTTON_ACTION_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Product Variant</label>
                <input className="form-input" type="number" value={form.product_variant} onChange={e => setField('product_variant', e.target.value)} />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
              <SettingsToggle checked={form.fob_paired} onChange={value => setField('fob_paired', value)} label="Fob Paired" />
            </div>
          </section>

          <section>
            <SectionTitle title="Advanced Hardware" subtitle="AdvancedConfig fields exposed by the Web API." />
            <div className="grid-2">
              <div className="form-group">
                <label className="form-label">Battery Type</label>
                <select className="form-select" value={form.battery_type} onChange={e => setField('battery_type', e.target.value)}>
                  {BATTERY_TYPE_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Single Button Press Action</label>
                <select className="form-select" value={form.single_button_press_action} onChange={e => setField('single_button_press_action', e.target.value)}>
                  {BUTTON_ACTION_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Double Button Press Action</label>
                <select className="form-select" value={form.double_button_press_action} onChange={e => setField('double_button_press_action', e.target.value)}>
                  {BUTTON_ACTION_OPTIONS.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
                </select>
              </div>
              <div className="form-group">
                <label className="form-label">Single Locked Offset</label>
                <input className="form-input" type="number" value={form.single_locked_position_offset_degrees} onChange={e => setField('single_locked_position_offset_degrees', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Unlocked → Locked Transition Offset</label>
                <input className="form-input" type="number" value={form.unlocked_to_locked_transition_offset_degrees} onChange={e => setField('unlocked_to_locked_transition_offset_degrees', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Unlocked Position Offset</label>
                <input className="form-input" type="number" value={form.unlocked_position_offset_degrees} onChange={e => setField('unlocked_position_offset_degrees', e.target.value)} />
              </div>
              <div className="form-group">
                <label className="form-label">Locked Position Offset</label>
                <input className="form-input" type="number" value={form.locked_position_offset_degrees} onChange={e => setField('locked_position_offset_degrees', e.target.value)} />
              </div>
            </div>
            <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap' }}>
              <SettingsToggle checked={form.automatic_battery_type_detection} onChange={value => setField('automatic_battery_type_detection', value)} label="Automatic Battery Detection" />
              <SettingsToggle checked={form.detached_cylinder} onChange={value => setField('detached_cylinder', value)} label="Detached Cylinder" />
            </div>
          </section>

          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Saving…' : 'Save Settings'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function SmartLockDemo({ device, onStateChanged }) {
  const MIN_ACTION_MS = 1600
  const ROTATION_MS = 1800
  const currentConfig = device.config || {}
  const currentAdvanced = device.advanced_config || {}
  const [running, setRunning] = useState(false)
  const [feedback, setFeedback] = useState('')
  const [rotation, setRotation] = useState(0)
  const [latchOpen, setLatchOpen] = useState(device.state === 'unlatched')
  const [buttonPulse, setButtonPulse] = useState(false)
  const latchTimerRef = useRef(null)
  const pulseTimerRef = useRef(null)
  const refreshTimerRef = useRef(null)

  useEffect(() => {
    return () => {
      if (latchTimerRef.current) clearTimeout(latchTimerRef.current)
      if (pulseTimerRef.current) clearTimeout(pulseTimerRef.current)
      if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
    }
  }, [])

  useEffect(() => {
    if (device.state === 'unlatched') {
      triggerLatchPulse()
    } else if (!running) {
      setLatchOpen(false)
    }
  }, [device.state])

  const triggerLatchPulse = (durationSeconds = Number(currentAdvanced.unlatchDuration || 5)) => {
    if (latchTimerRef.current) clearTimeout(latchTimerRef.current)
    setLatchOpen(true)
    latchTimerRef.current = setTimeout(() => setLatchOpen(false), Math.max(1200, durationSeconds * 1000))
  }

  const triggerButtonPulse = () => {
    if (pulseTimerRef.current) clearTimeout(pulseTimerRef.current)
    setButtonPulse(true)
    pulseTimerRef.current = setTimeout(() => setButtonPulse(false), 1400)
  }

  const scheduleDeviceRefresh = (delayMs) => {
    if (refreshTimerRef.current) clearTimeout(refreshTimerRef.current)
    refreshTimerRef.current = setTimeout(async () => {
      try {
        const fresh = await getDevice(device.id)
        onStateChanged(device.id, fresh)
      } catch {
        // Ignore refresh failures; the user can still refresh manually.
      }
    }, delayMs)
  }

  const animateAction = (actionName) => {
    const turnDegrees = Number(currentAdvanced.totalDegrees || 360)
    const delta = {
      unlock: -turnDegrees,
      lock: turnDegrees,
      unlatch: -(turnDegrees + 45),
      lock_n_go: turnDegrees,
      lock_n_go_with_unlatch: -(turnDegrees + 45),
    }[actionName] || 0
    if (delta) setRotation(prev => prev + delta)
    if (actionName === 'unlatch' || actionName === 'lock_n_go_with_unlatch') {
      triggerLatchPulse()
    }
  }

  const resolveButtonAction = (presses) => {
    const configured = Number(presses === 1 ? currentAdvanced.singleButtonPressAction ?? 1 : currentAdvanced.doubleButtonPressAction ?? 5)
    if (configured === 1) {
      if (device.state === 'locked' || device.state === 'locking') return 'unlock'
      if (device.state === 'unlocked' || device.state === 'unlocking' || device.state === 'unlatched') return 'lock'
      return null
    }
    return {
      2: 'unlock',
      3: 'lock',
      4: 'unlatch',
      5: 'lock_n_go',
      6: null,
    }[configured] ?? null
  }

  const runDemo = async ({ type, actionName = null, presses = null }) => {
    setRunning(true)
    setFeedback('')
    const nextAction = type === 'button' ? resolveButtonAction(presses) : actionName
    triggerButtonPulse()
    try {
      const [result] = await Promise.all([
        type === 'button'
          ? simulateDeviceButtonPress(device.id, { presses })
          : simulateDeviceLockAction(device.id, { action: actionName }),
        sleep(MIN_ACTION_MS),
      ])
      onStateChanged(device.id, result.device)
      setFeedback(result.reason)
      if (result.success && result.performed !== false && nextAction) {
        animateAction(nextAction)
      }
      if (result.success && (nextAction === 'unlatch' || nextAction === 'lock_n_go_with_unlatch')) {
        scheduleDeviceRefresh((Number(currentAdvanced.unlatchDuration || 5) * 1000) + 350)
      }
    } catch (err) {
      await sleep(MIN_ACTION_MS)
      setFeedback(err.response?.data?.detail || err.message)
    } finally {
      setRunning(false)
    }
  }

  const entryActionLabel = describeEntryAction(currentConfig.autoUnlatch)
  const entryActionName = currentConfig.autoUnlatch ? 'unlatch' : 'unlock'
  const doorFitting = describeDoorFitting(currentConfig.autoUnlatch, currentConfig.liftUpHandle)
  const singleButtonLabel = describeSmartLockButtonAction(currentAdvanced.singleButtonPressAction ?? 1)
  const doubleButtonLabel = describeSmartLockButtonAction(currentAdvanced.doubleButtonPressAction ?? 5)
  const ledColor = device.error_mode
    ? 'var(--accent-rose)'
    : device.state === 'unlocked'
      ? 'var(--accent-amber)'
      : 'rgba(0,0,0,0.16)'

  return (
    <div style={{ marginTop: 16, background: 'linear-gradient(180deg, #f3f0ea 0%, #ebe5db 100%)', borderRadius: 18, padding: 18, border: '1px solid rgba(0,0,0,0.08)' }}>
      <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16, marginBottom: 14 }}>
        <div>
          <div style={{ fontSize: '0.78rem', color: '#756d61', textTransform: 'uppercase', letterSpacing: '0.08em' }}>Smart Lock Demo</div>
          <div style={{ fontSize: '1rem', fontWeight: 700, color: '#221f1a' }}>{device.model}</div>
          <div style={{ fontSize: '0.78rem', color: '#6f675b', marginTop: 4 }}>
            Door fitting: {doorFitting?.label || 'Handle / Lever'} · Rotation {currentAdvanced.totalDegrees || 360}° · Latch {currentAdvanced.unlatchDuration || 5}s
          </div>
        </div>
        <div style={{ fontSize: '0.76rem', color: '#6f675b', maxWidth: 320, textAlign: 'right' }}>
          Side controls simulate direct lock use. The center button follows the current Smart Lock button settings.
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '132px minmax(260px, 1fr) 132px', gap: 18, alignItems: 'center' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <button className="btn btn-secondary" disabled={running} onClick={() => runDemo({ type: 'action', actionName: entryActionName })} style={{ minHeight: 72, display: 'flex', flexDirection: 'column', gap: 4, justifyContent: 'center' }}>
            <span style={{ fontWeight: 700 }}>{entryActionLabel}</span>
            <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
              {currentConfig.autoUnlatch ? 'Pull latch for entry' : 'Rotate deadbolt open'}
            </span>
          </button>
          <button className="btn btn-secondary" disabled={running} onClick={() => runDemo({ type: 'action', actionName: 'unlock' })} style={{ minHeight: 64, display: 'flex', flexDirection: 'column', gap: 4, justifyContent: 'center' }}>
            <span style={{ fontWeight: 700 }}>Inside Turn</span>
            <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Unlock manually</span>
          </button>
        </div>

        <div style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 26 }}>
          <div style={{ position: 'relative', width: 220, height: 320 }}>
            <button
              type="button"
              disabled={running}
              onClick={() => runDemo({ type: 'button', presses: 1 })}
              style={{
                position: 'absolute',
                left: 36,
                top: 0,
                width: 148,
                height: 148,
                borderRadius: '50%',
                border: 'none',
                background: '#fdfcf9',
                boxShadow: '0 18px 40px rgba(0,0,0,0.14), inset 0 1px 0 rgba(255,255,255,0.9)',
                cursor: running ? 'default' : 'pointer',
                transform: `rotate(${rotation}deg) scale(${buttonPulse ? 1.03 : 1})`,
                transition: `transform ${ROTATION_MS}ms cubic-bezier(.22,.61,.36,1), box-shadow 0.45s ease`,
              }}
            >
              <div style={{
                position: 'absolute',
                inset: 14,
                borderRadius: '50%',
                border: `7px solid ${ledColor}`,
                opacity: device.state === 'locked' ? 0.35 : 0.95,
                transition: 'border-color 0.3s ease, opacity 0.3s ease',
              }} />
              <div style={{
                position: 'absolute',
                inset: 34,
                borderRadius: '50%',
                background: '#f4f1eb',
                boxShadow: 'inset 0 2px 8px rgba(0,0,0,0.08)',
              }} />
            </button>

            <div style={{
              position: 'absolute',
              left: 52,
              top: 118,
              width: 116,
              height: 186,
              borderRadius: 18,
              background: 'linear-gradient(180deg, #fdfcf9 0%, #f1ede4 100%)',
              boxShadow: '0 24px 45px rgba(0,0,0,0.12)',
            }}>
              <div style={{ position: 'absolute', bottom: 20, width: '100%', textAlign: 'center', letterSpacing: '0.18em', fontWeight: 700, color: '#8c867d' }}>
                NUKI
              </div>
              <div style={{
                position: 'absolute',
                left: '50%',
                bottom: 48,
                transform: 'translateX(-50%)',
                width: 6,
                height: 6,
                borderRadius: '50%',
                background: device.online ? '#6f675b' : '#cf574d',
              }} />
            </div>

            <div style={{ position: 'absolute', left: 28, top: 238, width: 164, display: 'flex', flexDirection: 'column', gap: 8 }}>
              <button className="btn btn-secondary" disabled={running} onClick={() => runDemo({ type: 'button', presses: 1 })}>
                Center Button · 1x · {singleButtonLabel}
              </button>
              <button className="btn btn-secondary" disabled={running} onClick={() => runDemo({ type: 'button', presses: 2 })}>
                Center Button · 2x · {doubleButtonLabel}
              </button>
            </div>
          </div>

          <div style={{ width: 96, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
            <div style={{ fontSize: '0.72rem', textTransform: 'uppercase', letterSpacing: '0.08em', color: '#7a7266' }}>Door Latch</div>
            <div style={{
              width: 84,
              height: 188,
              borderRadius: 18,
              background: 'linear-gradient(180deg, #d6d0c4 0%, #b9b09f 100%)',
              position: 'relative',
              boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.35)',
            }}>
              <div style={{
                position: 'absolute',
                left: latchOpen ? 8 : 20,
                top: 72,
                width: latchOpen ? 56 : 42,
                height: 28,
                borderRadius: 8,
                background: latchOpen ? '#f5c96f' : '#6d665d',
                transition: 'left 0.55s ease, width 0.55s ease, background 0.35s ease',
              }} />
              <div style={{
                position: 'absolute',
                right: latchOpen ? -8 : 0,
                top: 16,
                bottom: 16,
                width: 14,
                borderRadius: 8,
                background: '#f7f4ee',
                boxShadow: '0 10px 20px rgba(0,0,0,0.12)',
                transition: 'right 0.55s ease',
              }} />
            </div>
            <div style={{ fontSize: '0.74rem', color: '#6f675b', textAlign: 'center' }}>
              {latchOpen ? 'Latch pulled' : 'Latch resting'}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <button className="btn btn-secondary" disabled={running} onClick={() => runDemo({ type: 'action', actionName: 'lock' })} style={{ minHeight: 72, display: 'flex', flexDirection: 'column', gap: 4, justifyContent: 'center' }}>
            <span style={{ fontWeight: 700 }}>Lock</span>
            <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Throw deadbolt</span>
          </button>
          <button className="btn btn-secondary" disabled={running} onClick={() => runDemo({ type: 'action', actionName: 'lock_n_go' })} style={{ minHeight: 64, display: 'flex', flexDirection: 'column', gap: 4, justifyContent: 'center' }}>
            <span style={{ fontWeight: 700 }}>Lock&apos;n&apos;Go</span>
            <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Use current timeout</span>
          </button>
        </div>
      </div>

      {feedback && (
        <div style={{
          marginTop: 14,
          padding: '10px 12px',
          borderRadius: 10,
          background: 'rgba(34,31,26,0.06)',
          color: '#2a241d',
          fontSize: '0.82rem',
          fontWeight: 600,
        }}>
          {feedback}
        </div>
      )}
    </div>
  )
}

function CreateDeviceModal({ accounts, onClose, onCreated }) {
  const [form, setForm] = useState({
    account_id: accounts[0]?.id || '',
    name: 'Front Door Lock',
    model: 'Smart Lock 3.0 Pro',
    has_keypad: true,
    has_bridge: true,
    has_door_sensor: false,
  })
  const [loading, setLoading] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setLoading(true)
    try {
      const device = await createDevice(form)
      onCreated(device)
      onClose()
    } catch (err) {
      alert('Failed: ' + (err.response?.data?.detail || err.message))
      setLoading(false)
    }
  }

  const nukiModels = ['Smart Lock 3.0', 'Smart Lock 3.0 Pro', 'Smart Lock 4.0', 'Smart Lock 4.0 Pro', 'Opener', 'Smart Door']

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <div className="modal-title">Create Virtual Lock</div>
        <form onSubmit={submit}>
          <div className="form-group">
            <label className="form-label">Account</label>
            <select className="form-select" value={form.account_id} onChange={e => setForm({ ...form, account_id: e.target.value })} required>
              {accounts.map(a => <option key={a.id} value={a.id}>{a.name} ({a.provider})</option>)}
            </select>
          </div>
          <div className="form-group">
            <label className="form-label">Lock Name</label>
            <input className="form-input" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} required />
          </div>
          <div className="form-group">
            <label className="form-label">Model</label>
            <select className="form-select" value={form.model} onChange={e => setForm({ ...form, model: e.target.value })}>
              {nukiModels.map(model => <option key={model}>{model}</option>)}
            </select>
          </div>
          <div style={{ display: 'flex', gap: 16 }}>
            {[['has_keypad', 'Has Keypad'], ['has_bridge', 'Has Bridge'], ['has_door_sensor', 'Door Sensor']].map(([key, label]) => (
              <label key={key} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.8rem', cursor: 'pointer' }}>
                <input type="checkbox" checked={form[key]} onChange={e => setForm({ ...form, [key]: e.target.checked })} />
                {label}
              </label>
            ))}
          </div>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-primary" disabled={loading || !form.account_id}>
              {loading ? 'Creating…' : 'Create Lock'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function DeviceCard({ device, onDeleted, onStateChanged }) {
  const [expanded, setExpanded] = useState(false)
  const [updating, setUpdating] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [tab, setTab] = useState('controls')
  const [auths, setAuths] = useState([])
  const [loadingAuths, setLoadingAuths] = useState(false)
  const [newAuth, setNewAuth] = useState(emptyAuthForm())
  const [demo, setDemo] = useState({ code: '', running: false, message: '', success: null })
  const [keypadFeedback, setKeypadFeedback] = useState({ flashing: false, allOn: false })
  const keypadResetTimerRef = useRef(null)
  const keypadFlashTimerRef = useRef(null)

  useEffect(() => {
    if (expanded && (tab === 'auths' || tab === 'demo')) {
      loadAuths()
    }
  }, [expanded, tab])

  useEffect(() => {
    return () => {
      if (keypadResetTimerRef.current) clearTimeout(keypadResetTimerRef.current)
      if (keypadFlashTimerRef.current) clearInterval(keypadFlashTimerRef.current)
    }
  }, [])

  const clearKeypadTimers = () => {
    if (keypadResetTimerRef.current) clearTimeout(keypadResetTimerRef.current)
    if (keypadFlashTimerRef.current) clearInterval(keypadFlashTimerRef.current)
    keypadResetTimerRef.current = null
    keypadFlashTimerRef.current = null
  }

  const startKeypadResetCycle = ({ success, reason }) => {
    clearKeypadTimers()

    if (success) {
      setKeypadFeedback({ flashing: false, allOn: true })
      keypadResetTimerRef.current = setTimeout(() => {
        setKeypadFeedback({ flashing: false, allOn: false })
        setDemo({ code: '', running: false, message: '', success: null })
      }, 1200)
      return
    }

    const flashes = getKeypadErrorFlashCount(reason)
    let step = 0
    setKeypadFeedback({ flashing: true, allOn: true })
    keypadFlashTimerRef.current = setInterval(() => {
      step += 1
      const done = step >= flashes * 2
      if (done) {
        clearKeypadTimers()
        setKeypadFeedback({ flashing: false, allOn: false })
        setDemo({ code: '', running: false, message: '', success: null })
        return
      }
      setKeypadFeedback(prev => ({ ...prev, allOn: !prev.allOn }))
    }, 220)
  }

  const loadAuths = async () => {
    setLoadingAuths(true)
    try {
      const data = await getDeviceAuths(device.id)
      setAuths(data)
    } finally {
      setLoadingAuths(false)
    }
  }

  const patchState = async (patch) => {
    setUpdating(true)
    try {
      const updated = await updateDeviceState(device.id, patch)
      onStateChanged(device.id, updated)
    } finally {
      setUpdating(false)
    }
  }

  const handleDelete = async () => {
    if (!confirm(`Delete lock "${device.name}"?`)) return
    await deleteDevice(device.id)
    onDeleted(device.id)
  }

  const handleCreateAuth = async (e) => {
    e.preventDefault()
    if (!newAuth.name || !newAuth.code) return
    const payload = { name: newAuth.name, code: newAuth.code, enabled: true }
    if (newAuth.hasSchedule) {
      const formatDateTimeValue = (value) => (value ? `${value}:00` : null)
      if (newAuth.allowed_from_date) payload.allowed_from_date = formatDateTimeValue(newAuth.allowed_from_date)
      if (newAuth.allowed_until_date) payload.allowed_until_date = formatDateTimeValue(newAuth.allowed_until_date)
      payload.allowed_week_days = newAuth.allowed_week_days
      const parseTime = (value) => {
        if (!value) return null
        const [h, m] = value.split(':')
        return parseInt(h, 10) * 60 + parseInt(m, 10)
      }
      payload.allowed_from_time = parseTime(newAuth.allowed_from_time)
      payload.allowed_until_time = parseTime(newAuth.allowed_until_time)
    }
    const created = await createDeviceAuth(device.id, payload)
    setAuths(prev => [created, ...prev])
    setNewAuth(emptyAuthForm())
  }

  const handleDeleteAuth = async (authId) => {
    if (!confirm('Delete this code?')) return
    await deleteDeviceAuth(device.id, authId)
    setAuths(prev => prev.filter(auth => auth.id !== authId))
  }

  const runKeypadAction = async (mode, code = null) => {
    clearKeypadTimers()
    setKeypadFeedback({ flashing: false, allOn: false })
    setDemo(prev => ({ ...prev, running: true, message: '', success: null, code: code ?? prev.code }))
    try {
      const result = await simulateDeviceKeypadEntry(device.id, { mode, code })
      onStateChanged(device.id, result.device)
      await loadAuths()
      setDemo({
        code: result.success ? '' : '',
        running: false,
        message: result.reason,
        success: result.success,
      })
      startKeypadResetCycle({ success: result.success, reason: result.reason })
    } catch (err) {
      const message = err.response?.data?.detail || err.message
      setDemo(prev => ({
        ...prev,
        code: '',
        running: false,
        message,
        success: false,
      }))
      startKeypadResetCycle({ success: false, reason: message })
    }
  }

  const handleKeypadDigit = (digit) => {
    if (demo.running || keypadFeedback.flashing || demo.code.length >= 6) return
    const nextCode = `${demo.code}${digit}`
    if (nextCode.length === 6) {
      runKeypadAction('entry_code', nextCode)
      return
    }
    setDemo(prev => ({ ...prev, code: nextCode, message: '', success: null }))
  }

  const handleTriangleKey = () => {
    if (demo.running || keypadFeedback.flashing) return
    if (demo.code.length > 0) {
      setDemo(prev => ({ ...prev, code: prev.code.slice(0, -1), message: '', success: null }))
      return
    }
    runKeypadAction('back_button', null)
  }

  const currentConfig = device.config || {}
  const currentAdvanced = device.advanced_config || {}
  const state = STATE_LABELS[device.state] || STATE_LABELS.undefined
  const errorLabels = { offline: '📴 Device Offline', jammed: '⚠️ Motor Jammed', rate_limited: '🚦 Rate Limited' }
  const locationLabel = device.location_name || device.name
  const timezoneLabel = device.timezone_name || 'UTC'
  const doorFitting = describeDoorFitting(currentConfig.autoUnlatch, currentConfig.liftUpHandle)
  const keypadLitCount = keypadFeedback.flashing ? (keypadFeedback.allOn ? 6 : 0) : demo.code.length
  const keypadBusy = demo.running || keypadFeedback.flashing
  const keypadSummary = useMemo(() => {
    const entry = device.keypad_entry_action === 'unlatch' ? 'Codes open the door' : 'Codes unlock the door'
    const locking = {
      back_button: 'triangle key locks',
      code: 'valid codes can lock',
      do_not_lock: 'keypad does not lock',
    }[device.keypad_lock_mode] || 'keypad does not lock'
    return `${entry}; ${locking}`
  }, [device.keypad_entry_action, device.keypad_lock_mode])

  return (
    <div className="card">
      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 14 }}>
        <div style={{ fontSize: '2rem', lineHeight: 1, marginTop: 2 }}>{state.icon}</div>
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4, flexWrap: 'wrap' }}>
            <span style={{ fontWeight: 700 }}>{device.name}</span>
            {device.error_mode && (
              <span className="badge badge-error" title="Error injection active">
                {errorLabels[device.error_mode] || device.error_mode}
              </span>
            )}
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginBottom: 8 }}>
            {device.model} · <span className="mono">{device.serial_number}</span>
          </div>
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center' }}>
            <StateIndicator state={device.state} />
            <BatteryBar charge={device.battery_charge} critical={device.battery_critical} />
            <span style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.75rem', color: device.online ? 'var(--accent-emerald)' : 'var(--text-muted)' }}>
              {device.online ? <Wifi size={11} /> : <WifiOff size={11} />}
              {device.online ? 'Online' : 'Offline'}
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
              <MapPin size={11} />
              {locationLabel}
            </span>
            <span style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
              <Clock3 size={11} />
              {timezoneLabel} · {formatUtcOffset(currentConfig.timezoneOffset || 0)}
            </span>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 6, flexShrink: 0 }}>
          <button className="btn btn-sm btn-secondary" onClick={() => setExpanded(!expanded)}>
            {expanded ? 'Less' : 'Controls'}
          </button>
          <button className="btn btn-sm btn-danger" onClick={handleDelete}><Trash2 size={12} /></button>
        </div>
      </div>

      {expanded && (
        <div style={{ marginTop: 16, paddingTop: 14, borderTop: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 16, borderBottom: '1px solid var(--border)', paddingBottom: 8 }}>
            <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
              <button className={`btn btn-sm ${tab === 'controls' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('controls')}>
                Controls & State
              </button>
              <button className={`btn btn-sm ${tab === 'auths' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('auths')}>
                <Key size={12} /> Keypad Auths
              </button>
              <button className={`btn btn-sm ${tab === 'demo' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('demo')}>
                Demo Keypad
              </button>
            </div>
            <button className="btn btn-sm btn-secondary" onClick={() => setShowSettings(true)}>
              <Settings2 size={12} /> Settings
            </button>
          </div>

          {tab === 'controls' ? (
            <>
              <div className="grid-2" style={{ gap: 16 }}>
                <div>
                  <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>Lock State</div>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {['locked', 'unlocked', 'unlatched', 'motor_blocked'].map(nextState => (
                      <button
                        key={nextState}
                        className={`btn btn-sm ${device.state === nextState ? 'btn-primary' : 'btn-secondary'}`}
                        onClick={() => patchState({ state: nextState })}
                        disabled={updating}
                      >
                        {STATE_LABELS[nextState]?.icon} {STATE_LABELS[nextState]?.label || nextState}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>Connectivity</div>
                  <div style={{ display: 'flex', gap: 6, flexDirection: 'column' }}>
                    <SettingsToggle checked={device.online} onChange={value => patchState({ online: value })} label="Device Online" />
                    {device.has_bridge && <SettingsToggle checked={device.bridge_online} onChange={value => patchState({ bridge_online: value })} label="Bridge Connected" />}
                  </div>
                </div>

                <div>
                  <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>Battery</div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <input type="range" min={0} max={100} value={device.battery_charge} onChange={e => patchState({ battery_charge: parseInt(e.target.value, 10) })} style={{ flex: 1, accentColor: 'var(--accent-emerald)' }} />
                    <span style={{ fontSize: '0.75rem', fontWeight: 600, minWidth: 32 }}>{device.battery_charge}%</span>
                  </div>
                  <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: '0.78rem', marginTop: 6, cursor: 'pointer' }}>
                    <input type="checkbox" checked={device.battery_critical} onChange={e => patchState({ battery_critical: e.target.checked })} />
                    Battery Critical
                  </label>
                </div>

                <div>
                  <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 8 }}>
                    Error Injection <AlertTriangle size={11} style={{ color: 'var(--accent-amber)', verticalAlign: 'middle' }} />
                  </div>
                  <select className="form-select" value={device.error_mode || 'none'} onChange={e => patchState({ error_mode: e.target.value })}>
                    <option value="none">None (normal)</option>
                    <option value="offline">Device Offline error</option>
                    <option value="jammed">Motor Blocked / Jammed</option>
                    <option value="rate_limited">Rate Limited (429)</option>
                  </select>
                </div>
              </div>

              <SmartLockDemo device={device} onStateChanged={onStateChanged} />

              <div style={{ marginTop: 16, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
                <LocationPreview compact label={locationLabel} latitude={currentConfig.latitude} longitude={currentConfig.longitude} />
                <TimezonePreview compact label={timezoneLabel} offsetMinutes={currentConfig.timezoneOffset || 0} />
                <div style={{ background: 'var(--bg-700)', borderRadius: 10, padding: 14 }}>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 6 }}>Latch & Auto Lock</div>
                  <div style={{ fontWeight: 700 }}>Unlatch {currentAdvanced.unlatchDuration || 0}s · Auto lock {currentAdvanced.autoLock ? `${currentAdvanced.autoLockTimeout}s` : 'off'}</div>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: 6 }}>
                    {doorFitting?.label || 'Handle / Lever'}
                  </div>
                </div>
                <div style={{ background: 'var(--bg-700)', borderRadius: 10, padding: 14 }}>
                  <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 6 }}>Keypad Mode</div>
                  <div style={{ fontWeight: 700 }}>{keypadSummary}</div>
                </div>
              </div>
            </>
          ) : tab === 'auths' ? (
            <div style={{ display: 'flex', gap: 24 }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontSize: '0.8rem', fontWeight: 600, marginBottom: 12 }}>Active Codes</div>
                {loadingAuths ? (
                  <div className="text-muted">Loading…</div>
                ) : auths.length === 0 ? (
                  <div className="text-muted" style={{ fontSize: '0.8rem' }}>No keypad codes created yet.</div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {auths.map(auth => (
                      <div key={auth.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: 'var(--bg-700)', padding: '8px 12px', borderRadius: 6 }}>
                        <div>
                          <div style={{ fontWeight: 600, fontSize: '0.85rem' }}>{auth.name}</div>
                          <div className="mono text-muted" style={{ fontSize: '0.75rem' }}>Code: {auth.code}</div>
                          {(auth.allowed_week_days !== 127 || auth.allowed_from_time != null) && (
                            <div style={{ fontSize: '0.7rem', color: 'var(--accent-amber)', marginTop: 2 }}>
                              ⏱ {formatDays(auth.allowed_week_days)} {auth.allowed_from_time != null ? `(${formatTime(auth.allowed_from_time)} - ${formatTime(auth.allowed_until_time)})` : ''}
                            </div>
                          )}
                          {auth.allowed_from_date && (
                            <div style={{ fontSize: '0.7rem', color: 'var(--accent-cyan)' }}>
                              📅 {formatDateTime(auth.allowed_from_date)} to {auth.allowed_until_date ? formatDateTime(auth.allowed_until_date) : 'Forever'}
                            </div>
                          )}
                          {auth.last_active_date && (
                            <div style={{ fontSize: '0.7rem', color: 'var(--text-secondary)' }}>
                              Last used {formatDateTime(auth.last_active_date)} · {auth.lock_count} uses
                            </div>
                          )}
                        </div>
                        <button className="btn btn-sm btn-danger" onClick={() => handleDeleteAuth(auth.id)}><Trash2 size={12} /></button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div style={{ width: 320, background: 'var(--bg-700)', padding: 16, borderRadius: 8 }}>
                <div style={{ fontSize: '0.8rem', fontWeight: 600, marginBottom: 12 }}>New Keypad Code</div>
                <form onSubmit={handleCreateAuth} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <input className="form-input" placeholder="Name (e.g. Guest)" value={newAuth.name} onChange={e => setNewAuth({ ...newAuth, name: e.target.value })} required />
                  <input className="form-input mono" placeholder="PIN Code (e.g. 252525)" value={newAuth.code} type="number" onChange={e => setNewAuth({ ...newAuth, code: e.target.value })} required />

                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.75rem', marginTop: 4, cursor: 'pointer' }}>
                    <input type="checkbox" checked={newAuth.hasSchedule} onChange={e => setNewAuth({ ...newAuth, hasSchedule: e.target.checked })} />
                    Schedule time restrictions
                  </label>

                  {newAuth.hasSchedule && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8, background: 'var(--bg-800)', padding: 10, borderRadius: 6 }}>
                      <div>
                        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Dates</div>
                        <div style={{ display: 'flex', gap: 4 }}>
                          <input type="datetime-local" className="form-input" style={{ fontSize: '0.7rem', padding: 4 }} value={newAuth.allowed_from_date} onChange={e => setNewAuth({ ...newAuth, allowed_from_date: e.target.value })} />
                          <input type="datetime-local" className="form-input" style={{ fontSize: '0.7rem', padding: 4 }} value={newAuth.allowed_until_date} onChange={e => setNewAuth({ ...newAuth, allowed_until_date: e.target.value })} />
                        </div>
                      </div>
                      <div>
                        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)' }}>Times</div>
                        <div style={{ display: 'flex', gap: 4 }}>
                          <input type="time" className="form-input" style={{ fontSize: '0.7rem', padding: 4 }} value={newAuth.allowed_from_time} onChange={e => setNewAuth({ ...newAuth, allowed_from_time: e.target.value })} />
                          <input type="time" className="form-input" style={{ fontSize: '0.7rem', padding: 4 }} value={newAuth.allowed_until_time} onChange={e => setNewAuth({ ...newAuth, allowed_until_time: e.target.value })} />
                        </div>
                      </div>
                      <div>
                        <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginBottom: 4 }}>Allowed Days</div>
                        <div style={{ display: 'flex', gap: 2, flexWrap: 'wrap' }}>
                          {NUKI_DAY_OPTIONS.map(({ label, mask, name }) => {
                            const active = (newAuth.allowed_week_days & mask) !== 0
                            return (
                              <button
                                key={mask}
                                type="button"
                                title={name}
                                onClick={() => setNewAuth({ ...newAuth, allowed_week_days: newAuth.allowed_week_days ^ mask })}
                                style={{
                                  width: 26,
                                  height: 26,
                                  borderRadius: '50%',
                                  border: 'none',
                                  fontSize: '0.65rem',
                                  fontWeight: 'bold',
                                  cursor: 'pointer',
                                  background: active ? 'var(--accent-emerald)' : 'var(--bg-900)',
                                  color: active ? '#000' : 'var(--text-muted)',
                                }}
                              >
                                {label}
                              </button>
                            )
                          })}
                        </div>
                      </div>
                    </div>
                  )}

                  <button type="submit" className="btn btn-sm btn-primary" style={{ width: '100%', marginTop: 8 }}>Create Code</button>
                </form>
              </div>
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) 340px', gap: 22 }}>
              <div style={{ background: 'linear-gradient(180deg, #171a1f, #111316)', borderRadius: 18, padding: 18, border: '1px solid rgba(255,255,255,0.08)' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
                  <div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.08em' }}>Interactive Keypad</div>
                    <div style={{ fontSize: '1rem', fontWeight: 700 }}>Nuki Keypad v1</div>
                  </div>
                  <button className="btn btn-sm btn-secondary" onClick={() => setShowSettings(true)}>
                    <Settings2 size={12} /> Settings
                  </button>
                </div>

                <div style={{ display: 'flex', justifyContent: 'center', marginTop: 10 }}>
                  <div style={{
                    width: 220,
                    borderRadius: 24,
                    background: 'linear-gradient(180deg, #24272c 0%, #0e1013 100%)',
                    padding: '18px 18px 24px',
                    boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.08), 0 22px 50px rgba(0,0,0,0.45)',
                    border: '1px solid rgba(255,255,255,0.06)',
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'center', gap: 9, marginBottom: 18 }}>
                      {Array.from({ length: 6 }).map((_, index) => (
                        <span
                          key={index}
                          style={{
                            width: 7,
                            height: 7,
                            borderRadius: '50%',
                            background: index < keypadLitCount ? 'rgba(255,255,255,0.95)' : 'rgba(255,255,255,0.22)',
                            boxShadow: index < keypadLitCount ? '0 0 10px rgba(255,255,255,0.55)' : 'none',
                          }}
                        />
                      ))}
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 11 }}>
                      {['1', '2', '3', '4', '5', '6', '7', '8', '9', 'triangle'].map(keyValue => (
                        <button
                          key={keyValue}
                          type="button"
                          disabled={keypadBusy}
                          onClick={() => (keyValue === 'triangle' ? handleTriangleKey() : handleKeypadDigit(keyValue))}
                          style={{
                            height: 66,
                            borderRadius: 16,
                            border: '1px solid rgba(255,255,255,0.04)',
                            background: 'linear-gradient(180deg, #1a1d22 0%, #111316 100%)',
                            color: 'white',
                            fontSize: keyValue === 'triangle' ? '2rem' : '2rem',
                            fontWeight: 500,
                            cursor: keypadBusy ? 'default' : 'pointer',
                            boxShadow: 'inset 0 -2px 0 rgba(0,0,0,0.45), inset 0 1px 0 rgba(255,255,255,0.03)',
                            opacity: keypadBusy ? 0.84 : 1,
                          }}
                        >
                          {keyValue === 'triangle' ? '◀' : keyValue}
                        </button>
                      ))}
                    </div>
                    <div style={{ textAlign: 'center', marginTop: 22, fontSize: '1.3rem', letterSpacing: '0.16em', fontWeight: 700 }}>
                      NUKI
                    </div>
                  </div>
                </div>

                <div style={{ marginTop: 16, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
                  <div style={{ background: 'rgba(255,255,255,0.03)', borderRadius: 10, padding: 12 }}>
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 4 }}>Entry Codes</div>
                    <div style={{ fontWeight: 700 }}>{device.keypad_entry_action === 'unlatch' ? 'Open door' : 'Unlock'}</div>
                  </div>
                  <div style={{ background: 'rgba(255,255,255,0.03)', borderRadius: 10, padding: 12 }}>
                    <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 4 }}>Triangle Key</div>
                    <div style={{ fontWeight: 700 }}>{KEYPAD_LOCK_OPTIONS.find(option => option.value === device.keypad_lock_mode)?.label || 'Do not lock'}</div>
                  </div>
                </div>

                {demo.message && (
                  <div style={{
                    marginTop: 12,
                    padding: '10px 12px',
                    borderRadius: 8,
                    background: demo.success ? 'rgba(80, 187, 120, 0.12)' : 'rgba(227, 89, 89, 0.12)',
                    color: demo.success ? 'var(--accent-emerald)' : 'var(--accent-rose)',
                    fontSize: '0.82rem',
                    fontWeight: 600,
                  }}>
                    {demo.message}
                  </div>
                )}
              </div>

              <div style={{ background: 'var(--bg-700)', borderRadius: 14, padding: 16, border: '1px solid var(--border)' }}>
                <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 10 }}>Configured Codes</div>
                {loadingAuths ? (
                  <div className="text-muted">Loading codes…</div>
                ) : auths.length === 0 ? (
                  <div className="text-muted" style={{ fontSize: '0.8rem' }}>Create a keypad code first. After the sixth digit, the keypad submits automatically. Press the triangle key with an empty keypad to trigger the configured lock action.</div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    {auths.map(auth => (
                      <div key={auth.id} style={{ padding: '10px 12px', borderRadius: 10, background: 'var(--bg-800)', border: '1px solid rgba(255,255,255,0.05)' }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                          <div style={{ fontWeight: 700, fontSize: '0.82rem' }}>{auth.name}</div>
                          <span className="mono" style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>{auth.code}</span>
                        </div>
                        <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: 6 }}>
                          {auth.enabled ? 'Enabled' : 'Disabled'} · {auth.lock_count || 0} uses
                        </div>
                        {auth.last_active_date && (
                          <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)', marginTop: 4 }}>
                            Last used {formatDateTime(auth.last_active_date)}
                          </div>
                        )}
                        {auth.allowed_from_date && (
                          <div style={{ fontSize: '0.72rem', color: 'var(--accent-cyan)', marginTop: 4 }}>
                            Active {formatDateTime(auth.allowed_from_date)} to {auth.allowed_until_date ? formatDateTime(auth.allowed_until_date) : 'Forever'}
                          </div>
                        )}
                        {(auth.allowed_week_days !== 127 || auth.allowed_from_time != null) && (
                          <div style={{ fontSize: '0.72rem', color: 'var(--accent-amber)', marginTop: 4 }}>
                            {formatDays(auth.allowed_week_days)} {auth.allowed_from_time != null ? `${formatTime(auth.allowed_from_time)} - ${formatTime(auth.allowed_until_time)}` : ''}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {showSettings && <DeviceSettingsModal device={device} onClose={() => setShowSettings(false)} onSaved={(updated) => onStateChanged(device.id, updated)} />}
    </div>
  )
}

export default function DevicesPage() {
  const [devices, setDevices] = useState([])
  const [accounts, setAccounts] = useState([])
  const [showCreate, setShowCreate] = useState(false)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    Promise.all([getDevices(), getAccounts()]).then(([deviceData, accountData]) => {
      setDevices(deviceData)
      setAccounts(accountData)
      setLoading(false)
    })
  }, [])

  const handleStateChanged = (id, updated) => {
    setDevices(prev => prev.map(device => (device.id === id ? { ...device, ...updated } : device)))
  }

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">Devices</div>
          <div className="page-subtitle">Virtual lock devices with Nuki-style config, keypad behavior, and realistic webhook-driving demos.</div>
        </div>
        <button className="btn btn-primary" onClick={() => setShowCreate(true)} disabled={accounts.length === 0}>
          <Plus size={14} /> New Lock
        </button>
      </div>

      {accounts.length === 0 && !loading && (
        <div className="alert alert-info">Create an account first before adding devices.</div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        {loading ? (
          <div className="text-muted">Loading devices…</div>
        ) : devices.length === 0 ? (
          <div className="empty-state">
            <div className="empty-state-icon">🔐</div>
            <div className="empty-state-title">No virtual locks yet</div>
            <div className="empty-state-desc">Create your first virtual lock to start simulating</div>
          </div>
        ) : (
          devices.map(device => (
            <DeviceCard
              key={device.id}
              device={device}
              onDeleted={(id) => setDevices(prev => prev.filter(item => item.id !== id))}
              onStateChanged={handleStateChanged}
            />
          ))
        )}
      </div>

      {showCreate && (
        <CreateDeviceModal
          accounts={accounts}
          onClose={() => setShowCreate(false)}
          onCreated={(device) => setDevices(prev => [...prev, device])}
        />
      )}
    </div>
  )
}
