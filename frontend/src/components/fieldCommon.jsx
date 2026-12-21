import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { MapPinned, Navigation } from 'lucide-react'
import api from '../services/api'
import { useAuth } from '../context/AuthContext'
import { useI18n } from '../i18n'
import { canTrack, startTrack, stopTrack, trackState } from '../native'
import { cssColor } from '../services/themeColors'

/* Roadmap 34 I1: field staff. The person's status (useFieldMe), the trail sender while the app is open and they
 * are on duty with consent (FieldTracker, in the layout), the map (Leaflet), the Punch page card and the
 * Expenses mileage hint. Background tracking comes later with the native app (I2). */

export const OSM_TILES = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
const INDIA = [20.59, 78.96]
const QUEUE_MAX = 500
const SEND_MAX = 200

export function useFieldMe(enabled = true) {
  return useQuery({
    queryKey: ['field-me'],
    queryFn: () => api.get('/api/field/me').then((r) => r.data),
    enabled,
    retry: false,
    staleTime: 60_000,
    refetchInterval: (q) => (q.state.data?.enabled ? 120_000 : false),
  })
}

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`)

// Points taken without a connection wait here (this browser, this person) and go with the next send
const keyOf = (owner) => `field_points:${owner}`
function readQueue(owner) {
  try { return JSON.parse(localStorage.getItem(keyOf(owner)) || '[]') } catch { return [] }
}
function writeQueue(owner, items) {
  try { localStorage.setItem(keyOf(owner), JSON.stringify(items.slice(-QUEUE_MAX))) } catch { /* full or blocked */ }
}
export function queuePoint(owner, p) {
  writeQueue(owner, [...readQueue(owner), p])
}

let sending = false
export async function sendPoints(owner) {
  if (sending || !navigator.onLine) return
  const items = readQueue(owner)
  if (!items.length) return
  sending = true
  try {
    const batch = items.slice(0, SEND_MAX)
    await api.post('/api/field/points', { points: batch })
    const sent = new Set(batch.map((p) => p.client_uuid))
    writeQueue(owner, readQueue(owner).filter((p) => !sent.has(p.client_uuid)))
  } catch (e) {
    // turned off or consent withdrawn: nothing is kept on the phone either
    if (e?.response?.status === 403 || e?.response?.status === 422) writeQueue(owner, [])
  } finally {
    sending = false
  }
}

/* 35 C: in the Android app, on duty with consent, the phone's own service sends points with a short-lived key
 * (also when the app is closed). Returns 'started' | 'asking' | 'denied' | 'invalid' | 'error' | null. */
let bgState = null
const setBgState = (v) => { bgState = v; window.dispatchEvent(new CustomEvent('hrms:field-bg', { detail: v })) }

export function useBackgroundState() {
  const [v, setV] = useState(bgState)
  useEffect(() => {
    const on = (e) => setV(e.detail)
    window.addEventListener('hrms:field-bg', on)
    return () => window.removeEventListener('hrms:field-bg', on)
  }, [])
  return v
}

function useBackground(active, me, t) {
  const native = canTrack()
  const v = useBackgroundState()
  const serverHas = !!me?.background
  const tr = useRef(t)
  tr.current = t
  useEffect(() => {
    if (!native) return undefined
    const answer = (e) => setBgState(e.detail)
    window.addEventListener('hrshell:tracking', answer)
    return () => window.removeEventListener('hrshell:tracking', answer)
  }, [native])
  useEffect(() => {
    if (!native) return undefined
    if (!active) {
      if (trackState()?.running) stopTrack()
      setBgState(null)
      return undefined
    }
    if (trackState()?.running && serverHas) { setBgState('started'); return undefined }
    // refused: ask again only when the app is opened again
    if (bgState === 'denied') return undefined
    let off = false
    api.post('/api/field/tracking/start').then(({ data }) => {
      if (off) return
      const n = data.interval_min
      const t = tr.current
      setBgState(startTrack({
        base: `${window.location.origin}/api`, key: data.key, until: data.until, interval_min: n,
        notice: { title: t('field.bg.notice_title'), text: t('field.bg.notice_text', { n }), stop: t('field.bg.notice_stop') },
      }))
    }).catch(() => setBgState('error'))
    return () => { off = true }
  }, [native, active, serverHas])
  return v
}

/* While the app is open, the person is on duty and has agreed: a point every N minutes, sent (or queued). */
export function FieldTracker() {
  const { t } = useI18n()
  const { user } = useAuth()
  const owner = `emp-${user?.id ?? 'me'}`
  const { data: me } = useFieldMe(!!user?.id && !user?.alumni)
  const agreed = !!(me?.enabled && me?.consent)
  const active = agreed && !!me?.on_duty
  const every = Math.min(5, Math.max(2, Number(me?.settings?.interval_min) || 3)) * 60_000

  useEffect(() => {
    if (agreed) sendPoints(owner)
    else if (me && !agreed) writeQueue(owner, [])
  }, [agreed, owner, me])

  const bg = useBackground(active, me, t)

  useEffect(() => {
    if (!active || bg === 'started' || !('geolocation' in navigator) || !window.isSecureContext) return undefined
    let stopped = false
    const take = () => navigator.geolocation.getCurrentPosition((p) => {
      if (stopped) return
      queuePoint(owner, {
        client_uuid: newId(), lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy,
        captured_at: new Date(p.timestamp || Date.now()).toISOString(),
      })
      sendPoints(owner)
    }, () => {}, { enableHighAccuracy: true, maximumAge: 30_000, timeout: 30_000 })
    take()
    const timer = setInterval(take, every)
    const online = () => sendPoints(owner)
    window.addEventListener('online', online)
    return () => { stopped = true; clearInterval(timer); window.removeEventListener('online', online) }
  }, [active, every, owner, bg])

  if (!active) return null
  return (
    <Link to="/field" data-testid="field-pill"
      className="fixed z-30 bottom-20 lg:bottom-4 start-4 inline-flex items-center gap-1.5 rounded-full bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white shadow-lg hover:bg-emerald-800">
      <Navigation size={13} aria-hidden="true" /> {t('field.pill')}
    </Link>
  )
}

/* A map: the route (points), visits, places, work areas (zones), stops and people (last seen, coloured by p.color).
 * onPick(latlng) when the map is clicked; cursor = a replay marker; keepView = fit only the first time. */
export function FieldMap({ points = [], visits = [], places = [], zones = [], stops = [], people = [], cursor, tileUrl,
  attribution, onPick, keepView = false, className = 'h-80', testId = 'field-map' }) {
  const el = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)
  const dot = useRef(null)
  const fitted = useRef(false)
  const pick = useRef(onPick)
  pick.current = onPick
  const [gen, setGen] = useState(0)

  useEffect(() => {
    const m = L.map(el.current, { zoomControl: true }).setView(INDIA, 4)
    L.tileLayer(tileUrl || OSM_TILES, { maxZoom: 19, attribution: attribution || '&copy; OpenStreetMap contributors' }).addTo(m)
    layer.current = L.layerGroup().addTo(m)
    m.on('click', (e) => pick.current?.({ lat: Math.round(e.latlng.lat * 1e6) / 1e6, lng: Math.round(e.latlng.lng * 1e6) / 1e6 }))
    map.current = m
    fitted.current = false
    setGen((g) => g + 1)
    const timer = setTimeout(() => m.invalidateSize(), 50)
    return () => { clearTimeout(timer); m.remove(); map.current = null; dot.current = null }
  }, [tileUrl, attribution])

  useEffect(() => {
    const g = layer.current
    const m = map.current
    if (!g || !m) return
    g.clearLayers()
    const all = []
    zones.forEach((z) => {
      L.circle([z.latitude, z.longitude], { radius: z.radius_m, color: '#6a4ce2', weight: 2, dashArray: '6 6', fillOpacity: 0.04 })
        .bindTooltip(z.name).addTo(g)
      if (!people.length) all.push([z.latitude, z.longitude])
    })
    places.forEach((p) => {
      L.circle([p.latitude, p.longitude], { radius: p.radius_m || 100, color: cssColor('--slate-500'), weight: 1, fillOpacity: 0.08 })
        .bindTooltip(p.name).addTo(g)
      all.push([p.latitude, p.longitude])
    })
    const line = points.map((p) => [p.lat, p.lng])
    if (line.length > 1) L.polyline(line, { color: '#257de0', weight: 4, opacity: 0.8 }).addTo(g)
    points.forEach((p, i) => {
      const end = i === 0 || i === points.length - 1
      L.circleMarker([p.lat, p.lng], { radius: end ? 6 : 3, color: p.mock ? '#ec4647' : '#257de0', fillColor: end ? '#fff' : (p.mock ? '#ec4647' : '#257de0'), fillOpacity: 1, weight: 2 })
        .bindTooltip(`${p.t || ''} ±${Math.round(p.accuracy || 0)} m${p.mock ? ' · fake?' : ''}`).addTo(g)
    })
    all.push(...line)
    stops.forEach((st) => {
      L.circleMarker([st.lat, st.lng], { radius: 8, color: '#b45309', fillColor: '#f2a600', fillOpacity: 0.85, weight: 2 })
        .bindTooltip(`${st.start}–${st.end} · ${st.minutes} min`).addTo(g)
    })
    visits.forEach((v) => {
      if (v.lat == null) return
      L.circleMarker([v.lat, v.lng], { radius: 9, color: '#047857', fillColor: '#00b894', fillOpacity: 0.9, weight: 2 })
        .bindTooltip(`${v.start || ''}${v.end ? `–${v.end}` : ''} ${v.place}`).addTo(g)
      all.push([v.lat, v.lng])
    })
    people.forEach((p) => {
      if (p.lat == null) return
      L.circleMarker([p.lat, p.lng], { radius: 8, color: cssColor('--slate-800'), fillColor: p.color || '#f59e0b', fillOpacity: 0.9, weight: 2 })
        .bindTooltip(p.label, { permanent: people.length <= 15, direction: 'top' }).addTo(g)
      all.push([p.lat, p.lng])
    })
    if (keepView && fitted.current) return
    if (all.length) fitted.current = true
    if (all.length === 1) m.setView(all[0], 15)
    else if (all.length > 1) m.fitBounds(L.latLngBounds(all), { padding: [24, 24], maxZoom: 17 })
  }, [gen, points, visits, places, zones, stops, people, keepView])

  useEffect(() => {
    const m = map.current
    if (!m) return
    if (!cursor) { dot.current?.remove(); dot.current = null; return }
    if (!dot.current) {
      dot.current = L.circleMarker([cursor.lat, cursor.lng], { radius: 10, color: '#fff', fillColor: '#ec4647', fillOpacity: 1, weight: 3 }).addTo(m)
    } else dot.current.setLatLng([cursor.lat, cursor.lng])
  }, [gen, cursor])

  return <div className="isolate"><div ref={el} className={`${className} w-full rounded-lg border border-slate-200`} data-testid={testId} /></div>
}

/* The Punch page: a short card for field staff (agree first, or open Field visits). */
export function FieldPunchCard() {
  const { t } = useI18n()
  const { data: me } = useFieldMe()
  if (!me?.enabled) return null
  return (
    <Link to="/field" data-testid="punch-field-card"
      className="card p-4 flex items-center gap-3 hover:border-brand-300">
      <MapPinned size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
      <div className="flex-1 min-w-0">
        <p className="font-semibold text-slate-900 text-sm">{t('field.title')}</p>
        <p className="text-xs text-slate-500">
          {!me.consent ? t('field.punch.agree')
            : me.open_visit ? t('field.visit.at', { place: me.open_visit.place, time: me.open_visit.start })
              : t('field.punch.text')}
        </p>
      </div>
      <span className="btn-secondary text-xs">{t('field.punch.open')}</span>
    </Link>
  )
}

/* Expenses, a mileage line: the km of my route that day, to use if I want. */
export function FieldKmHint({ day, onUse }) {
  const { t } = useI18n()
  const { data: me } = useFieldMe()
  const q = useQuery({
    queryKey: ['field-mileage', day],
    queryFn: () => api.get('/api/field/mileage', { params: { day } }).then((r) => r.data),
    enabled: !!me?.enabled && !!day,
    retry: false,
  })
  const m = q.data
  if (!me?.enabled || !m || !(m.km > 0)) return null
  return (
    <p className="sm:col-span-2 text-sm text-slate-700 flex flex-wrap items-center gap-2" data-testid="el-field-km">
      <MapPinned size={14} className="text-brand-600" aria-hidden="true" />
      {t('field.km.gps', { km: m.km })}
      <button type="button" className="btn-secondary text-xs" onClick={() => onUse(m.suggest_km > 0 ? m.suggest_km : m.km, m.vehicle)}>
        {t('field.km.use')}
      </button>
    </p>
  )
}
