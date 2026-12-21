import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { LocateFixed, Pentagon, Trash2, Loader2 } from 'lucide-react'
import { fmtDistance } from '../services/geo'
import { focusFirstError, invalidProps } from '../services/validate'
import { cssColor } from '../services/themeColors'

const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

const INDIA = [20.59, 78.96]
const MODES = [
  ['off', 'Off: record GPS only'],
  ['lenient', 'Lenient: allow, but flag outside punches'],
  ['strict', 'Strict: refuse punches from outside'],
]
const APPLIES = [['both', 'Punch in and out'], ['in', 'Punch in only'], ['out', 'Punch out only']]

const num = (v) => (v === '' || v == null || Number.isNaN(Number(v)) ? null : Number(v))
const round7 = (v) => Math.round(v * 1e7) / 1e7

/* Where a location's punches must come from: click the map (or type the
 * coordinates, or use your own position) for the centre, set the radius, or
 * draw the site's outline point by point. OpenStreetMap tiles. */
// 45 C: one address or range per line (IPv4 / IPv6, optional /bits)
const IP_RE = /^(?:\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]*:[0-9a-fA-F:.]*)(?:\/\d{1,3})?$/
const ipList = (s) => String(s || '').split(/[\n,]+/).map((x) => x.trim()).filter(Boolean)
export const PUNCH_METHODS = [['face', 'Face Photo'], ['button', 'Button (Office)'], ['both', 'Button or Face']]

export default function GeofenceEditor({ location, saving, onSave, onCancel }) {
  const [f, setF] = useState(() => ({
    latitude: location.latitude ?? '',
    longitude: location.longitude ?? '',
    radius_m: location.radius_m ?? 200,
    polygon: location.polygon || [],
    geofence_mode: location.geofence_mode || 'off',
    geofence_applies_to: location.geofence_applies_to || 'both',
    punch_method: location.punch_method || 'face',
    office_ips: (location.office_ips || []).join('\n'),
  }))
  const [drawing, setDrawing] = useState(false)
  const [locating, setLocating] = useState(false)
  const [errors, setErrors] = useState({})
  const mapEl = useRef(null)
  const map = useRef(null)
  const layers = useRef(null)
  const state = useRef({ f, drawing })
  state.current = { f, drawing }

  // Create the map once.
  useEffect(() => {
    const lat = num(f.latitude)
    const lng = num(f.longitude)
    const m = L.map(mapEl.current, { zoomControl: true, attributionControl: true })
      .setView(lat != null && lng != null ? [lat, lng] : INDIA, lat != null ? 16 : 4)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, attribution: '&copy; OpenStreetMap contributors',
    }).addTo(m)
    layers.current = L.layerGroup().addTo(m)
    m.on('click', (e) => {
      const p = [round7(e.latlng.lat), round7(e.latlng.lng)]
      if (state.current.drawing) {
        setF((x) => ({ ...x, polygon: [...x.polygon, p] }))
      } else {
        setF((x) => ({ ...x, latitude: p[0], longitude: p[1] }))
      }
    })
    map.current = m
    // The modal finishes its layout after the first paint.
    const t = setTimeout(() => m.invalidateSize(), 50)
    return () => { clearTimeout(t); m.remove() }
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Redraw the fence whenever it changes.
  useEffect(() => {
    const g = layers.current
    if (!g) return
    g.clearLayers()
    const lat = num(f.latitude)
    const lng = num(f.longitude)
    const area = f.polygon.length >= 3
    const colour = f.geofence_mode === 'strict' ? '#dc2626' : f.geofence_mode === 'lenient' ? '#d97706' : cssColor('--brand-600')
    if (f.polygon.length) {
      const shape = area ? L.polygon(f.polygon, { color: colour, weight: 2, fillOpacity: 0.15 })
        : L.polyline(f.polygon, { color: colour, weight: 2, dashArray: '4 4' })
      shape.addTo(g)
      f.polygon.forEach((p) => L.circleMarker(p, { radius: 4, color: colour, fillOpacity: 1 }).addTo(g))
    }
    if (lat != null && lng != null) {
      if (!area) L.circle([lat, lng], { radius: num(f.radius_m) || 0, color: colour, weight: 2, fillOpacity: 0.12 }).addTo(g)
      const centre = L.marker([lat, lng], {
        draggable: true,
        icon: L.divIcon({ className: '', iconSize: [18, 18], iconAnchor: [9, 9],
          html: `<div style="width:18px;height:18px;border-radius:9999px;background:${colour};border:3px solid white;box-shadow:0 1px 4px rgba(0,0,0,.4)"></div>` }),
        title: 'Site centre (drag to move)',
      }).addTo(g)
      centre.on('dragend', (e) => {
        const p = e.target.getLatLng()
        setF((x) => ({ ...x, latitude: round7(p.lat), longitude: round7(p.lng) }))
      })
    }
  }, [f])

  const recentre = (lat, lng) => map.current?.setView([lat, lng], Math.max(map.current.getZoom(), 16))

  const useMyLocation = () => {
    if (!navigator.geolocation) return
    setLocating(true)
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setLocating(false)
        const lat = round7(p.coords.latitude)
        const lng = round7(p.coords.longitude)
        setF((x) => ({ ...x, latitude: lat, longitude: lng }))
        recentre(lat, lng)
      },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 15_000 },
    )
  }

  const save = () => {
    let { latitude, longitude } = f
    const polygon = f.polygon.length >= 3 ? f.polygon : []
    // An outline without a centre: its average point is the centre.
    if ((latitude === '' || longitude === '') && polygon.length) {
      latitude = round7(polygon.reduce((s, p) => s + p[0], 0) / polygon.length)
      longitude = round7(polygon.reduce((s, p) => s + p[1], 0) / polygon.length)
    }
    // routers/locations.py GeofenceFields: both or neither, -90..90 / -180..180, 20 m to 50 km, 3-100 corners
    const errs = {}
    const lat = num(latitude)
    const lng = num(longitude)
    const r = num(f.radius_m)
    if ((lat == null) !== (lng == null)) errs[lat == null ? 'latitude' : 'longitude'] = 'Set both latitude and longitude, or neither'
    if (lat != null && (lat < -90 || lat > 90)) errs.latitude = 'From -90 to 90'
    if (lng != null && (lng < -180 || lng > 180)) errs.longitude = 'From -180 to 180'
    if (f.radius_m !== '' && (r == null || !Number.isInteger(r) || r < 20 || r > 50000)) errs.radius_m = 'A whole number of metres, 20 to 50,000'
    if (f.polygon.length > 100) errs.polygon = 'A site area needs 3 to 100 corner points'
    const badIp = ipList(f.office_ips).find((x) => !IP_RE.test(x))
    if (badIp) errs.office_ips = `'${badIp.slice(0, 40)}' is not an IP address or range (e.g. 49.207.1.10 or 10.0.0.0/24)`
    if (f.geofence_mode !== 'off' && lat == null && !polygon.length) errs.latitude = errs.latitude || "Set the site's position on the map before turning the geofence on"
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    onSave({
      latitude: num(latitude), longitude: num(longitude), radius_m: num(f.radius_m) ?? 200,
      polygon, geofence_mode: f.geofence_mode, geofence_applies_to: f.geofence_applies_to,
      punch_method: f.punch_method, office_ips: ipList(f.office_ips),
    })
  }

  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors({}) }
  const area = f.polygon.length >= 3

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 p-4" data-testid="geofence-editor">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-800 min-w-0 [overflow-wrap:anywhere]">Geofence: {location.name}</h3>
        <p className="text-xs text-slate-500">
          {drawing ? 'Click the map to add corners of the site area.' : 'Click the map (or drag the dot) to set the site centre.'}
        </p>
      </div>
      <div ref={mapEl} className="h-64 w-full rounded-lg bg-slate-100 z-0" data-testid="geofence-map" />

      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={useMyLocation} className="btn-secondary text-xs">
          {locating ? <Loader2 size={14} className="animate-spin" /> : <LocateFixed size={14} />} Use My Location
        </button>
        <button type="button" onClick={() => setDrawing((d) => !d)}
          className={`btn-secondary text-xs ${drawing ? 'ring-2 ring-brand-500' : ''}`} aria-pressed={drawing}>
          <Pentagon size={14} /> {drawing ? 'Done Drawing' : 'Draw Site Area'}
        </button>
        {f.polygon.length > 0 && (
          <button type="button" onClick={() => setF((x) => ({ ...x, polygon: [] }))} className="btn-secondary text-xs">
            <Trash2 size={14} /> Clear Area ({f.polygon.length} points)
          </button>
        )}
      </div>

      {errors.polygon && <p id="gf-area-error" className="field-error" role="alert">{errors.polygon}</p>}
      <div className="grid grid-cols-1 min-[420px]:grid-cols-2 sm:grid-cols-3 gap-3 text-sm">
        <div>
          <label className="label" htmlFor="gf-lat">Latitude</label>
          <input id="gf-lat" type="number" step="any" min={-90} max={90} value={f.latitude} onChange={set('latitude')}
            onBlur={() => num(f.latitude) != null && num(f.longitude) != null && recentre(num(f.latitude), num(f.longitude))}
            className="input" placeholder="17.4474" inputMode="decimal" {...invalidProps('gf-lat', errors.latitude)} />
          <Msg id="gf-lat" text={errors.latitude} />
        </div>
        <div>
          <label className="label" htmlFor="gf-lng">Longitude</label>
          <input id="gf-lng" type="number" step="any" min={-180} max={180} value={f.longitude} onChange={set('longitude')}
            onBlur={() => num(f.latitude) != null && num(f.longitude) != null && recentre(num(f.latitude), num(f.longitude))}
            className="input" placeholder="78.3762" inputMode="decimal" {...invalidProps('gf-lng', errors.longitude)} />
          <Msg id="gf-lng" text={errors.longitude} />
        </div>
        <div>
          <label className="label" htmlFor="gf-radius">Radius (m){area && ' (area used)'}</label>
          <input id="gf-radius" type="number" min={20} max={50000} step={1} inputMode="numeric" value={f.radius_m} onChange={set('radius_m')}
            className="input" disabled={area} {...invalidProps('gf-radius', errors.radius_m)} />
          <Msg id="gf-radius" text={errors.radius_m} />
        </div>
        <div className="min-[420px]:col-span-2 sm:col-span-2">
          <label className="label" htmlFor="gf-mode">Enforcement</label>
          <select id="gf-mode" value={f.geofence_mode} onChange={set('geofence_mode')} className="input">
            {MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="gf-applies">Checked on</label>
          <select id="gf-applies" value={f.geofence_applies_to} onChange={set('geofence_applies_to')} className="input">
            {APPLIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
      </div>
      <fieldset className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm rounded-lg border border-slate-200 p-3" data-testid="punch-settings">
        <legend className="px-1 text-xs font-semibold text-slate-600">How Staff Punch</legend>
        <div>
          <label className="label" htmlFor="gf-method">Punch Page</label>
          <select id="gf-method" value={f.punch_method} onChange={set('punch_method')} className="input" data-testid="gf-method">
            {PUNCH_METHODS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </div>
        <div className="sm:col-span-2">
          <label className="label" htmlFor="gf-ips">Office Network (Optional)</label>
          <textarea id="gf-ips" rows={2} value={f.office_ips} onChange={set('office_ips')} className="input font-mono text-xs" dir="ltr"
            placeholder={'49.207.1.10\n10.0.0.0/24'} data-testid="gf-ips" {...invalidProps('gf-ips', errors.office_ips)} />
          <Msg id="gf-ips" text={errors.office_ips} />
          <p className="text-xs text-slate-400 mt-1">The office's public IP addresses, one per line. A button punch from elsewhere is recorded and flagged for HR.</p>
        </div>
      </fieldset>
      <p className="text-xs text-slate-500">
        {area ? `Punches must be inside the drawn area (${f.polygon.length} corners).`
          : `Punches must be within ${fmtDistance(num(f.radius_m) || 0)} of the centre.`}{' '}
        A phone location less precise than ±150 m counts as no location. Breaks are never checked.
      </p>

      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={onCancel} className="btn-secondary">Cancel</button>
        <button type="button" onClick={save} disabled={saving} className="btn-primary">
          {saving && <Loader2 size={15} className="animate-spin" />} {saving ? 'Saving…' : 'Save Geofence'}
        </button>
      </div>
    </div>
  )
}
