import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  LogIn, LogOut, Coffee, Play, Camera, CameraOff, LocateFixed, MapPinCheck, MapPinX, MapPin, Loader2,
  AlertTriangle, RefreshCw, Clock, WifiOff, CloudUpload, Trash2, FilePen,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import EmptyState from '../components/EmptyState'
import { useAuth } from '../context/AuthContext'
import { relativeToSite, osmLink } from '../services/geo'
import * as queue from '../services/offlineQueue'
import { useI18n } from '../i18n'
import { errorText } from '../services/errors'
import { InductionNudge } from '../components/learningCommon'   // 34 J
import { FieldPunchCard } from '../components/fieldCommon'       // 34 I1
import { ModuleOn } from '../components/ModuleOff'              // 50 E

// label: the message key (punch.js) of the button's text
const ACTIONS = {
  in:          { label: 'punch.action.in',          icon: LogIn,  cls: 'bg-emerald-700 hover:bg-emerald-800 text-white' },
  break_start: { label: 'punch.action.break_start', icon: Coffee, cls: 'bg-amber-700 hover:bg-amber-800 text-white' },
  break_end:   { label: 'punch.action.break_end',   icon: Play,   cls: 'bg-brand-600 hover:bg-brand-700 text-white' },
  out:         { label: 'punch.action.out',         icon: LogOut, cls: 'bg-slate-800 hover:bg-slate-900 text-white' },
}
const STATE_TEXT = { out: 'punch.state.out', in: 'punch.state.in', break: 'punch.state.break' }
const STATE_SINCE = { in: 'punch.state.inSince', break: 'punch.state.breakSince' }
// Today's punches as the server names them (its label is kept for any other kind)
const KIND_TEXT = { in: 'punch.kind.in', out: 'punch.kind.out', break_start: 'punch.kind.break_start',
  break_end: 'punch.kind.break_end', sighting: 'punch.kind.sighting' }
const NEXT_KINDS = { out: ['in'], in: ['break_start', 'out'], break: ['break_end', 'out'] }
const AFTER_KIND = { in: 'in', out: 'out', break_start: 'break', break_end: 'in' }
const SYNC_EVERY_MS = 30_000

// The server's own message is shown as it is; only the page's fallbacks are translated.
export const uuid = () => (crypto.randomUUID ? crypto.randomUUID()
  : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  }))

// One id per browser, so HR can tell which device a punch came from.
function deviceId() {
  try {
    let id = localStorage.getItem('punch_device_id')
    if (!id) { id = uuid(); localStorage.setItem('punch_device_id', id) }
    return id
  } catch { return null }
}

const timeIn = (iso, tz) => {
  try { return new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false, timeZone: tz || undefined }) }
  catch { return new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false }) }
}
const dateIn = (iso, tz) => {
  try { return new Date(iso).toLocaleDateString('en-CA', { timeZone: tz || undefined }) } catch { return iso.slice(0, 10) }
}

/* Online / offline, as the browser sees it. */
export function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine)
  useEffect(() => {
    const up = () => setOnline(true)
    const down = () => setOnline(false)
    window.addEventListener('online', up)
    window.addEventListener('offline', down)
    return () => { window.removeEventListener('online', up); window.removeEventListener('offline', down) }
  }, [])
  return online
}

/* Today's punch state. The last answer is kept on this device, so the page
 * still works without a connection (flagged `cached`). */
function usePunchState(owner) {
  const key = `punch_state:${owner}`
  return useQuery({
    queryKey: ['punch-state'],
    queryFn: async () => {
      try {
        const { data } = await api.get('/api/attendance/punch-state')
        try { localStorage.setItem(key, JSON.stringify(data)) } catch { /* full or blocked */ }
        return data
      } catch (e) {
        if (e?.response) throw e
        const saved = (() => { try { return JSON.parse(localStorage.getItem(key)) } catch { return null } })()
        if (!saved) throw e
        return { ...saved, cached: true }
      }
    },
    refetchInterval: 60_000,
    retry: (n, e) => !!e?.response && n < 2,
  })
}

/* Punches saved on this device, sent whenever there is a connection: when the
 * page opens, when the browser comes back online and every 30 s. */
function useOfflineQueue(owner, online, onSent) {
  const [items, setItems] = useState([])
  const [syncing, setSyncing] = useState(false)
  const reload = useCallback(() => { queue.list(owner).then(setItems).catch(() => setItems([])) }, [owner])
  const onSentRef = useRef(onSent)
  onSentRef.current = onSent

  const sync = useCallback(async () => {
    if (!navigator.onLine) return
    const waiting = (await queue.list(owner).catch(() => [])).filter((x) => x.status === 'waiting')
    if (!waiting.length) return
    setSyncing(true)
    try {
      const r = await queue.send(owner)
      onSentRef.current?.(r)
    } finally {
      setSyncing(false)
    }
  }, [owner])

  useEffect(() => {
    reload()
    return queue.subscribe(reload)
  }, [reload])
  useEffect(() => {
    if (!online) return undefined
    sync()
    const t = setInterval(sync, SYNC_EVERY_MS)
    return () => clearInterval(t)
  }, [online, sync])

  return { items, syncing, sync }
}

const hm = (mins, t) => (mins == null ? null : t('punch.hm', { h: Math.floor(mins / 60), m: String(mins % 60).padStart(2, '0') }))

/* Live GPS: the latest fix, or why there is none. The error is kept as a
 * message key and translated when read, so it follows a language change. */
export function useGeolocation() {
  const { t } = useI18n()
  const [fix, setFix] = useState(null)
  const [error, setError] = useState(null)
  const [watching, setWatching] = useState(false)
  useEffect(() => {
    if (!('geolocation' in navigator)) { setError('punch.geo.none'); return }
    if (!window.isSecureContext) { setError('punch.geo.https'); return }
    setWatching(true)
    const id = navigator.geolocation.watchPosition(
      (p) => { setFix({ lat: p.coords.latitude, lng: p.coords.longitude, accuracy: p.coords.accuracy, at: p.timestamp }); setError(null) },
      (e) => setError(e.code === 1 ? 'punch.geo.blocked' : 'punch.geo.waiting'),
      { enableHighAccuracy: true, maximumAge: 10_000, timeout: 20_000 },
    )
    return () => navigator.geolocation.clearWatch(id)
  }, [])
  return { fix, error: error ? t(error) : null, watching }
}

/* Resolves once the video has a frame to draw (or after `ms`, whichever is first). */
function firstFrame(v, ms) {
  if (v.videoWidth && v.readyState >= 2) return Promise.resolve()
  return new Promise((resolve) => {
    const done = () => { clearTimeout(t); v.removeEventListener('loadeddata', done); resolve() }
    const t = setTimeout(done, ms)
    v.addEventListener('loadeddata', done)
  })
}

/* The front camera, live; capture() returns a JPEG Blob of the current frame.
 *
 * The camera can open before the <video> exists (the page is still loading,
 * and a returning user's permission is granted instantly), so the stream is
 * attached whenever the element appears (videoProps.ref), and "ready" means
 * a frame has actually arrived (videoProps.onLoadedData), not just that the
 * camera opened: a tap before that captured an empty picture. */
export function useCamera(enabled = true) {
  const { t } = useI18n()
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState(null)

  const attach = useCallback((v) => {
    videoRef.current = v
    if (v && streamRef.current && v.srcObject !== streamRef.current) {
      v.srcObject = streamRef.current
      v.play().catch(() => {})
    }
  }, [])

  const start = useCallback(async () => {
    setError(null)
    setReady(false)
    if (!navigator.mediaDevices?.getUserMedia) {
      setError(window.isSecureContext ? 'punch.cam.none' : 'punch.cam.https')
      return
    }
    try {
      streamRef.current?.getTracks().forEach((t) => t.stop())
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } }, audio: false,
      })
      attach(videoRef.current)
    } catch (e) {
      setError(e?.name === 'NotAllowedError' ? 'punch.cam.blocked' : 'punch.cam.failed')   // a message key
    }
  }, [attach])

  useEffect(() => {
    if (!enabled) { setReady(false); return undefined }   // 45 C: a button punch needs no camera
    start()
    return () => { streamRef.current?.getTracks().forEach((t) => t.stop()); streamRef.current = null }
  }, [start, enabled])

  const capture = useCallback(() => new Promise((resolve) => {
    const v = videoRef.current
    if (!v) return resolve(null)
    return firstFrame(v, 3000).then(() => {
      if (!v.videoWidth) return resolve(null)
      const canvas = document.createElement('canvas')
      canvas.width = v.videoWidth
      canvas.height = v.videoHeight
      canvas.getContext('2d').drawImage(v, 0, 0)
      canvas.toBlob((b) => resolve(b), 'image/jpeg', 0.85)
    })
  }), [])

  const videoProps = { ref: attach, onLoadedData: () => setReady(true) }
  return { videoProps, ready, error: error ? t(error) : null, start, capture }
}

function useClock(tz) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(t) }, [])
  const opts = { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }
  try { return now.toLocaleTimeString('en-GB', { ...opts, timeZone: tz || undefined }) } catch { return now.toLocaleTimeString('en-GB', opts) }
}

function SiteStatus({ site, geo }) {
  const { t } = useI18n()
  // units in the reader's language: a Latin "km" inside Arabic text jumps to the wrong side of the number
  const fmtDistance = (m) => (m >= 1000 ? t('punch.km', { n: (m / 1000).toFixed(1) }) : t('punch.m', { n: Math.round(m) }))
  if (!site) return null
  const rel = relativeToSite(site, geo.fix)
  const fenced = site.has_fence && site.geofence_mode !== 'off'
  const accuracy = geo.fix ? ` (±${fmtDistance(geo.fix.accuracy)})` : ''

  let tone = 'border-slate-200 bg-white text-slate-600'
  let icon = <MapPin size={18} />
  let text
  if (geo.error) {
    tone = fenced ? 'border-red-200 bg-red-50 text-red-700' : 'border-slate-200 bg-white text-slate-600'
    icon = <AlertTriangle size={18} />
    text = geo.error
  } else if (!geo.fix) {
    icon = <Loader2 size={18} className="animate-spin" />
    text = t('punch.site.finding')
  } else if (!rel) {
    text = t('punch.site.noFence', { accuracy, site: site.name })
  } else if (rel.inside) {
    tone = 'border-emerald-200 bg-emerald-50 text-emerald-800'
    icon = <MapPinCheck size={18} />
    text = t('punch.site.inside', { site: site.name, distance: fmtDistance(rel.distance), accuracy })
  } else {
    tone = site.geofence_mode === 'strict' ? 'border-red-200 bg-red-50 text-red-700' : 'border-amber-200 bg-amber-50 text-amber-800'
    icon = <MapPinX size={18} />
    const limit = rel.area ? t('punch.site.area') : `${fmtDistance(site.radius_m)}`
    text = t('punch.site.outside', { distance: fmtDistance(rel.distance), site: site.name, limit, accuracy })
      + (site.geofence_mode === 'strict' ? ` ${t('punch.site.strict')}`
        : site.geofence_mode === 'lenient' ? ` ${t('punch.site.lenient')}` : '')
  }
  return (
    <div className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-3 text-sm ${tone}`} data-testid="site-status">
      <span className="mt-0.5 shrink-0">{icon}</span>
      <p className="min-w-0 [overflow-wrap:anywhere]">{text}</p>
    </div>
  )
}

function Timeline({ punches, waiting = [], tz }) {
  const { t } = useI18n()
  if (!punches?.length && !waiting.length) return <EmptyState icon={Clock} title={t('punch.timeline.empty')} compact />
  return (
    <ol className="space-y-2" data-testid="punch-timeline">
      {punches.map((p) => (
        <li key={p.id} className="flex items-center gap-3 text-sm">
          <span className="w-12 tabular-nums font-medium text-slate-900">{p.time}</span>
          <span className="flex-1 text-slate-700">{KIND_TEXT[p.kind] ? t(KIND_TEXT[p.kind]) : p.label}{p.source !== 'selfie' && <span className="text-xs text-slate-400"> · {p.source}</span>}
            {p.offline && <span className="text-xs text-slate-400"> · {t('punch.timeline.sentLater')}</span>}</span>
          {p.flagged && (
            <span className="px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap bg-red-50 text-red-700 ring-1 ring-inset ring-red-600/15" title={p.flag_reason}>{t('punch.timeline.flagged')}</span>
          )}
          {p.inside_geofence === true && <span className="px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/15">{t('punch.timeline.atSite')}</span>}
          {p.lat != null && (
            <a href={osmLink(p.lat, p.lng)} target="_blank" rel="noreferrer" className="text-slate-400 hover:text-brand-600" title={t('punch.timeline.where')}>
              <MapPin size={15} className="shrink-0" />
            </a>
          )}
        </li>
      ))}
      {waiting.map((w) => (
        <li key={w.client_uuid} className="flex items-center gap-3 text-sm" data-testid="punch-waiting">
          <span className="w-12 tabular-nums font-medium text-slate-500">{timeIn(w.captured_at, tz)}</span>
          <span className="flex-1 text-slate-500">{KIND_TEXT[w.kind] && t(KIND_TEXT[w.kind])}</span>
          <span className="px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-500/15 flex items-center gap-1">
            <CloudUpload size={12} /> {t('punch.timeline.waiting')}
          </span>
        </li>
      ))}
    </ol>
  )
}

/* Punches the server refused after they were taken offline, with its reason. */
function NotSent({ items, tz, onDiscard }) {
  const { t } = useI18n()
  if (!items.length) return null
  return (
    <div className="card p-4 space-y-3 border-red-200" data-testid="punch-failed">
      <h2 className="text-sm font-semibold text-red-700 flex items-center gap-1.5"><AlertTriangle size={15} /> {t('punch.failed.title')}</h2>
      {items.map((f) => {
        const day = dateIn(f.captured_at, tz)
        return (
          <div key={f.client_uuid} className="text-sm space-y-1.5">
            <p className="text-slate-800">
              <span className="font-medium">{KIND_TEXT[f.kind] && t(KIND_TEXT[f.kind])}</span> {t('punch.failed.taken', { day, time: timeIn(f.captured_at, tz) })}
            </p>
            <p className="text-red-700">{f.error}</p>
            <div className="flex flex-wrap gap-2">
              <Link to={`/attendance?date=${day}&correct=1`} className="btn-secondary text-xs">
                <FilePen size={14} /> {t('punch.failed.correction')}
              </Link>
              <button type="button" onClick={() => onDiscard(f)} className="btn-secondary text-xs">
                <Trash2 size={14} /> {t('punch.failed.discard')}
              </button>
            </div>
          </div>
        )
      })}
    </div>
  )
}

/* Punch in / out / breaks with a selfie and your location: the page the
 * installed app opens on. The server checks the face is yours and judges the
 * location against your office's geofence; this page shows both live. */
export default function Punch() {
  const qc = useQueryClient()
  const { t, fmtDate } = useI18n()
  const { user } = useAuth()
  const owner = `emp-${user?.id ?? 'me'}`   // whose punches these are on a shared browser
  const online = useOnline()
  const { data: st, isLoading, refetch, isFetching } = usePunchState(owner)
  const refreshAll = useCallback(() => {
    qc.invalidateQueries({ queryKey: ['punch-state'] })
    qc.invalidateQueries({ queryKey: ['daily-punches'] })
    qc.invalidateQueries({ queryKey: ['monthly-report'] })
    qc.invalidateQueries({ queryKey: ['field-me'] })
  }, [qc])
  const q = useOfflineQueue(owner, online, ({ sent, failed }) => {
    if (sent.length) {
      toast.success(sent.length === 1 ? t('punch.toast.sentOne') : t('punch.toast.sentMany', { count: sent.length }))
      refreshAll()
    }
    if (failed) toast.error(failed === 1 ? t('punch.toast.refusedOne') : t('punch.toast.refusedMany', { count: failed }), { duration: 6000 })
  })
  const geo = useGeolocation()
  const method = st?.punch_method || 'face'
  const [faceChosen, setFaceChosen] = useState(false)       // 45 C: "both": the button unless they pick Face
  const byButton = method === 'button' || (method === 'both' && !faceChosen)
  const cam = useCamera(!!st && !byButton)
  const clock = useClock(st?.timezone)
  const fileRef = useRef(null)
  const [photo, setPhoto] = useState(null)        // fallback when there is no live camera
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(null)

  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview) }, [preview])

  const pick = (e) => {
    const f = e.target.files?.[0]
    if (!f) return
    if (preview) URL.revokeObjectURL(preview)
    setPhoto(f)
    setPreview(URL.createObjectURL(f))
  }

  // Without a connection (or when the request gets no answer) the punch is
  // saved on this phone with the time it was taken, and sent later.
  const saveOffline = async (entry) => {
    try {
      await queue.add(entry)
      toast(t('punch.toast.savedOffline', { action: t(KIND_TEXT[entry.kind]), time: timeIn(entry.captured_at, st?.timezone) }),
        { icon: '📶', duration: 6000 })
      setPhoto(null); setPreview(null)
    } catch (err) {
      toast.error(err?.message || t('punch.err.saveOffline'))
    }
  }

  const buttonPunch = async (kind) => {
    const entry = { client_uuid: uuid(), kind, device_id: deviceId(),
      ...(geo.fix ? { lat: geo.fix.lat, lng: geo.fix.lng, accuracy: geo.fix.accuracy } : {}) }
    const { data } = await api.post('/api/face/punch', entry)
    return data
  }

  const punch = async (kind) => {
    setBusy(kind)
    try {
      if (byButton) {
        const r = (await buttonPunch(kind)).record
        const action = t(KIND_TEXT[kind])
        if (r.flagged) toast(t('punch.toast.flagged', { action, time: r.time, reason: r.flag_reason }), { icon: '⚠️', duration: 6000 })
        else toast.success(t('punch.toast.done', { action, time: r.time }))
        refreshAll()
        return
      }
      const image = cam.ready ? await cam.capture() : photo
      if (!image) { toast.error(t('punch.err.noPhoto')); return }
      const entry = {
        client_uuid: uuid(), owner, kind, captured_at: new Date().toISOString(), image, device_id: deviceId(),
        ...(geo.fix ? { lat: geo.fix.lat, lng: geo.fix.lng, accuracy: geo.fix.accuracy } : {}),
      }
      // Punches already waiting go first, so this one is sent after them, in order.
      if (!navigator.onLine || q.items.some((x) => x.status === 'waiting')) {
        await saveOffline(entry)
        if (navigator.onLine) q.sync()
        return
      }
      let data
      try {
        ({ data } = await api.post('/api/face/checkin', queue.formFor(entry, { offline: false })))
      } catch (e) {
        if (!e?.response) { await saveOffline(entry); return }
        throw e
      }
      const r = data.record
      const action = t(KIND_TEXT[kind])      // the punch's name ("Punch in at 09:00"), not the button's
      if (r.flagged) toast(t('punch.toast.flagged', { action, time: r.time, reason: r.flag_reason }), { icon: '⚠️', duration: 6000 })
      else toast.success(t('punch.toast.done', { action, time: r.time }))
      setPhoto(null); setPreview(null)
      refreshAll()
    } catch (e) {
      toast.error(errorText(e, t('punch.err.failed')), { duration: 6000 })
      if (e?.response?.status === 409) refetch()
    } finally {
      setBusy(null)
    }
  }

  if (isLoading) return <LoadingSpinner />
  if (!st) return <p className="text-sm text-slate-500">{t('punch.err.load')} <button type="button" className="text-brand-600" onClick={() => refetch()}>{t('punch.retry')}</button></p>

  const shift = st.shift
  const since = st.punches.filter((p) => p.kind !== 'sighting').at(-1)
  const needPhoto = !byButton && !cam.ready && !photo
  // Where you are once the punches waiting on this phone are counted too.
  const waiting = q.items.filter((x) => x.status === 'waiting')
  const failed = q.items.filter((x) => x.status === 'failed')
  const state = waiting.reduce((s, w) => AFTER_KIND[w.kind] || s, st.state)
  const allowed = waiting.length ? NEXT_KINDS[state] : st.allowed
  const lastWaiting = waiting.at(-1)
  const sinceText = lastWaiting ? timeIn(lastWaiting.captured_at, st.timezone) : since?.time

  return (
    <div className="mx-auto w-full max-w-md space-y-4">
      <div className="text-center">
        <p className="text-4xl font-semibold tabular-nums text-slate-900" data-testid="punch-clock">{clock}</p>
        <p className="text-sm text-slate-500 [overflow-wrap:anywhere]">
          {fmtDate(st.date, { weekday: 'long', day: 'numeric', month: 'long' })} · {st.timezone}
        </p>
      </div>

      {online && <ModuleOn path="/learning"><InductionNudge /></ModuleOn>}
      {(!online || st.cached) && (
        <div className="flex items-start gap-2.5 rounded-xl border border-slate-300 bg-slate-100 px-3.5 py-3 text-sm text-slate-700" data-testid="offline-banner">
          <WifiOff size={18} className="mt-0.5 shrink-0" />
          <p>{t('punch.offline.banner', { hours: Math.round((st.offline_hours || 48)) })}</p>
        </div>
      )}
      {online && waiting.length > 0 && (
        <div className="flex items-center gap-2.5 rounded-xl border border-brand-200 bg-brand-50 px-3.5 py-3 text-sm text-brand-800" data-testid="sync-banner">
          {q.syncing ? <Loader2 size={18} className="animate-spin" /> : <CloudUpload size={18} />}
          <p className="flex-1">{t(waiting.length > 1 ? 'punch.sync.many' : 'punch.sync.one', { count: waiting.length })}{q.syncing ? '…' : '.'}</p>
          {!q.syncing && <button type="button" className="btn-secondary text-xs" onClick={q.sync}>{t('punch.sync.now')}</button>}
        </div>
      )}

      <div className="card p-4 sm:p-5 space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <p className="font-semibold text-slate-900 min-w-0" data-testid="punch-state">
            {sinceText && STATE_SINCE[state] ? t(STATE_SINCE[state], { time: sinceText }) : t(STATE_TEXT[state])}
          </p>
          <button type="button" onClick={() => refetch()} className="-m-2.5 inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-[10px] text-slate-500 hover:bg-slate-100 hover:text-slate-700" title={t('punch.refresh')} aria-label={t('punch.refresh')}>
            <RefreshCw size={15} className={isFetching ? 'animate-spin' : ''} />
          </button>
        </div>
        <p className="text-xs text-slate-500" data-testid="shift-hint">
          {t('punch.shift.today')} <span className="font-medium text-slate-700">{shift.name} {shift.start}–{shift.end}</span>
          {shift.is_off && ` ${t('punch.shift.weeklyOff')}`}; {t('punch.shift.lateAfter', { time: shift.late_after })}
          {st.check_in && <> {st.check_out ? t('punch.shift.checkedInOut', { in: st.check_in, out: st.check_out }) : t('punch.shift.checkedIn', { in: st.check_in })}</>}
          {st.worked_minutes != null && <> {t('punch.shift.worked', { time: hm(st.worked_minutes, t) })}</>}
        </p>
      </div>

      <SiteStatus site={st.site} geo={geo} />
      {online && <ModuleOn path="/field"><FieldPunchCard /></ModuleOn>}

      {method === 'both' && (
        <div className="flex gap-1 rounded-[10px] border border-slate-200 bg-white p-1 text-sm" role="group" data-testid="punch-mode">
          {[[false, 'punch.mode.button'], [true, 'punch.mode.face']].map(([face, label]) => (
            <button key={label} type="button" aria-pressed={faceChosen === face} onClick={() => setFaceChosen(face)}
              className={`flex-1 min-h-10 rounded-lg py-1.5 font-medium transition-colors sm:min-h-9 ${faceChosen === face ? 'bg-brand-600 text-white shadow-sm' : 'text-slate-600 hover:bg-slate-50'}`}>
              {t(label)}
            </button>
          ))}
        </div>
      )}
      {!byButton && <div className="card overflow-hidden">
        <div className={`relative bg-slate-900 ${cam.error && !preview ? 'aspect-video' : 'aspect-[4/3]'}`}>
          <video {...cam.videoProps} playsInline muted autoPlay
            className={`absolute inset-0 h-full w-full object-cover -scale-x-100 ${cam.ready ? '' : 'opacity-0'}`} />
          {!cam.ready && (preview ? (
            <img src={preview} alt={t('punch.cam.yourPhoto')} className="absolute inset-0 h-full w-full object-cover" />
          ) : (
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 px-6 text-center text-slate-300 text-sm">
              <CameraOff size={28} />
              <p>{cam.error || t('punch.cam.opening')}</p>
            </div>
          ))}
        </div>
        <input ref={fileRef} type="file" accept="image/*" capture="user" className="hidden" onChange={pick} />
        {!cam.ready && (
          <div className="flex gap-2 p-3 border-t border-slate-100">
            <button type="button" onClick={() => fileRef.current?.click()} className="btn-secondary flex-1 justify-center">
              <Camera size={15} /> {photo ? t('punch.cam.retake') : t('punch.cam.takePhoto')}
            </button>
            {cam.error && <button type="button" onClick={cam.start} className="btn-secondary">{t('punch.cam.tryCamera')}</button>}
          </div>
        )}
      </div>}

      <div className={`grid gap-3 ${allowed.length > 1 ? 'grid-cols-2' : 'grid-cols-1'}`}>
        {allowed.map((kind) => {
          const A = ACTIONS[kind]
          return (
            <button key={kind} type="button" onClick={() => punch(kind)} disabled={!!busy || needPhoto}
              className={`flex min-h-14 items-center justify-center gap-2 rounded-xl px-4 py-4 text-base font-semibold shadow-sm transition-colors disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-slate-400 disabled:shadow-none disabled:ring-1 disabled:ring-inset disabled:ring-slate-200 ${A.cls}`}>
              {busy === kind ? <Loader2 size={18} className="animate-spin" /> : <A.icon size={18} />}
              {busy === kind ? t('punch.checking') : t(A.label)}
            </button>
          )
        })}
      </div>
      <p className="text-xs text-center text-slate-500 text-balance">
        <LocateFixed size={12} className="inline-block align-[-2px]" /> {t(byButton ? 'punch.privacyButton' : 'punch.privacy')}
      </p>

      <div className="card p-4 sm:p-5">
        <h2 className="text-sm font-semibold text-slate-900 mb-3 flex items-center gap-1.5"><Clock size={15} /> {t('common.today')}</h2>
        <Timeline punches={st.punches} waiting={waiting} tz={st.timezone} />
      </div>

      <NotSent items={failed} tz={st.timezone} onDiscard={(f) => queue.remove(f.client_uuid)} />
    </div>
  )
}
