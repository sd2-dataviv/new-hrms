import { useCallback, useEffect, useRef, useState } from 'react'
import axios from 'axios'
import { LogIn, LogOut, Coffee, Play, Loader2, WifiOff, CheckCircle2, AlertTriangle, Tablet, CloudUpload, Camera } from 'lucide-react'
import api from '../services/api'
import * as queue from '../services/offlineQueue'
import { useCamera, useGeolocation, useOnline, uuid } from './Punch'
import { useI18n, LanguagePicker } from '../i18n'

/* The shared tablet kiosk (/kiosk). No one signs in: the tablet holds a device
 * token from pairing (HR: Attendance → Kiosks). Every ~1.5 s it sends a small
 * camera frame; when the HRMS recognises the person it shows their name and
 * the punches open to them, and the tap records it at this kiosk's site.
 * Without a connection it can't recognise anyone, so a tap saves the photo and
 * the time; it is recognised (as a check-in / lunch / check-out by the shift's
 * windows, like CCTV) when the connection is back. */

const TOKEN_KEY = 'kiosk_token'
const SCAN_EVERY_MS = 1500
const PERSON_MS = 8000
const RESULT_MS = 3500
const SYNC_EVERY_MS = 30_000

const ACTIONS = {
  in:          { label: 'kiosk.action.in',          icon: LogIn,  cls: 'bg-green-600 hover:bg-green-700' },
  break_start: { label: 'kiosk.action.break_start', icon: Coffee, cls: 'bg-amber-500 hover:bg-amber-600' },
  break_end:   { label: 'kiosk.action.break_end',   icon: Play,   cls: 'bg-brand-600 hover:bg-brand-700' },
  out:         { label: 'kiosk.action.out',         icon: LogOut, cls: 'bg-slate-700 hover:bg-slate-800' },
}
// Message keys: "You are punched out." etc.
const STATE_TEXT = { out: 'kiosk.state.out', in: 'kiosk.state.in', break: 'kiosk.state.break' }

const kapi = axios.create({ baseURL: api.defaults.baseURL })
kapi.interceptors.request.use((c) => {
  try { const t = localStorage.getItem(TOKEN_KEY); if (t) c.headers['X-Kiosk-Token'] = t } catch { /* blocked */ }
  return c
})

const detailOf = (e, fallback, noConnection = 'No connection.') => {
  const d = e?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => x.msg).join(', ')
  return e?.response ? fallback : noConnection
}

const readToken = () => { try { return localStorage.getItem(TOKEN_KEY) } catch { return null } }

/* A smaller JPEG of the camera frame: enough for the face model, quick to send. */
async function shrink(blob, width = 480) {
  if (!blob) return null
  try {
    const bmp = await createImageBitmap(blob)
    const scale = Math.min(1, width / bmp.width)
    const canvas = document.createElement('canvas')
    canvas.width = Math.round(bmp.width * scale)
    canvas.height = Math.round(bmp.height * scale)
    canvas.getContext('2d').drawImage(bmp, 0, 0, canvas.width, canvas.height)
    return await new Promise((r) => canvas.toBlob(r, 'image/jpeg', 0.8))
  } catch { return blob }
}

function useClock(tz) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => { const t = setInterval(() => setNow(new Date()), 1000); return () => clearInterval(t) }, [])
  const o = { hour: '2-digit', minute: '2-digit', hour12: false }
  try { return now.toLocaleTimeString('en-GB', { ...o, timeZone: tz || undefined }) } catch { return now.toLocaleTimeString('en-GB', o) }
}

function Pairing({ notice, onPaired }) {
  const { t } = useI18n()
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const submit = async (e) => {
    e.preventDefault()
    setBusy(true); setError(null)
    try {
      const { data } = await kapi.post('/api/kiosk/pair', { code })
      localStorage.setItem(TOKEN_KEY, data.token)
      onPaired()
    } catch (err) {
      setError(detailOf(err, t('kiosk.pairFailed'), t('kiosk.noConnection')))
    } finally { setBusy(false) }
  }
  const [hintBefore, hintAfter = ''] = t('kiosk.pairHint').split('{where}')
  return (
    <div className="relative min-h-screen flex items-center justify-center bg-slate-900 p-6">
      <LanguagePicker compact save={false} className="absolute top-4 end-4" />
      <form onSubmit={submit} noValidate className="w-full max-w-sm bg-white rounded-2xl p-6 space-y-4 text-center" data-testid="kiosk-pairing">
        <Tablet size={36} className="mx-auto text-brand-600" />
        <h1 className="text-lg font-semibold text-slate-900">{t('kiosk.pairTitle')}</h1>
        {notice && <p className="text-sm text-amber-700 bg-amber-50 rounded-lg px-3 py-2">{notice}</p>}
        <p className="text-sm text-slate-500">{hintBefore}<span className="font-medium">{t('kiosk.pairWhere')}</span>{hintAfter}</p>
        <input id="kiosk-code" aria-label={t('kiosk.pairingCode')} aria-invalid={error ? true : undefined} aria-describedby={error ? 'kiosk-code-error' : undefined} inputMode="numeric" autoComplete="one-time-code" maxLength={6} required pattern="\d{6}"
          value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ''))}
          className="input text-center text-3xl tracking-[0.4em] tabular-nums" placeholder="000000" />
        {error && <p id="kiosk-code-error" className="text-sm text-red-700" role="alert" data-testid="pair-error">{error}</p>}
        <button type="submit" disabled={busy || code.length !== 6} className="btn-primary w-full justify-center">
          {busy && <Loader2 size={16} className="animate-spin" />} {t('kiosk.pair')}
        </button>
      </form>
    </div>
  )
}

export default function Kiosk() {
  const [token, setToken] = useState(readToken)
  const [notice, setNotice] = useState(null)
  const [me, setMe] = useState(null)
  const unpair = useCallback((why) => {
    try { localStorage.removeItem(TOKEN_KEY) } catch { /* blocked */ }
    setToken(null); setMe(null); setNotice(why)
  }, [])

  useEffect(() => {
    if (!token) return
    let stop = false
    const load = () => kapi.get('/api/kiosk/me').then(({ data }) => {
      if (!stop) { setMe(data); try { localStorage.setItem('kiosk_me', JSON.stringify(data)) } catch { /* full */ } }
    }).catch((e) => {
      if (stop) return
      if (e?.response?.status === 401) unpair(e.response.data?.detail)
      else if (!e?.response) { try { setMe((m) => m || JSON.parse(localStorage.getItem('kiosk_me'))) } catch { /* none */ } }
    })
    load()
    const t = setInterval(load, 5 * 60_000)
    return () => { stop = true; clearInterval(t) }
  }, [token, unpair])

  if (!token) return <Pairing notice={notice} onPaired={() => { setNotice(null); setToken(readToken()) }} />
  if (!me) return <div className="min-h-screen flex items-center justify-center bg-slate-900 text-slate-300"><Loader2 className="animate-spin" /></div>
  return <KioskScreen me={me} onUnpaired={unpair} />
}

function KioskScreen({ me, onUnpaired }) {
  const { t } = useI18n()
  const cam = useCamera()
  const geo = useGeolocation()
  const online = useOnline()
  const clock = useClock(me.timezone)
  const [person, setPerson] = useState(null)       // who the camera sees, with their punches
  const [result, setResult] = useState(null)       // { ok, text }
  const [busy, setBusy] = useState(false)
  const [waiting, setWaiting] = useState([])
  const scanning = useRef(false)
  const owner = `kiosk-${me.kiosk.id}`
  const gps = () => (geo.fix ? { lat: geo.fix.lat, lng: geo.fix.lng, accuracy: Math.round(geo.fix.accuracy) } : {})

  const flash = useCallback((ok, text) => {
    setPerson(null); setResult({ ok, text })
    setTimeout(() => setResult(null), RESULT_MS)
  }, [])

  const handle401 = useCallback((e) => {
    if (e?.response?.status === 401 && !/Too slow|ticket/i.test(e.response.data?.detail || '')) {
      onUnpaired(e.response.data?.detail); return true
    }
    return false
  }, [onUnpaired])

  // Recognise whoever is in front of the camera
  useEffect(() => {
    if (!online || !cam.ready || person || result || busy) return undefined
    const t = setInterval(async () => {
      if (scanning.current) return
      scanning.current = true
      try {
        const image = await shrink(await cam.capture())
        if (!image) return
        const form = new FormData()
        form.append('image', image, 'frame.jpg')
        const g = gps()
        if (g.lat != null) { form.append('lat', String(g.lat)); form.append('lng', String(g.lng)) }
        const { data } = await kapi.post('/api/kiosk/identify', form)
        if (data.person) {
          if (data.person.message && !data.person.ticket) flash(!/photo|screen/i.test(data.person.message), `${data.person.name}: ${data.person.message}`)
          else setPerson({ ...data.person, until: Date.now() + PERSON_MS })
        } else if (data.message) {
          flash(false, data.message)
        }
      } catch (e) {
        handle401(e)
      } finally { scanning.current = false }
    }, SCAN_EVERY_MS)
    return () => clearInterval(t)
  }, [online, cam.ready, person, result, busy]) // eslint-disable-line react-hooks/exhaustive-deps

  // The recognised person's buttons close by themselves
  useEffect(() => {
    if (!person) return undefined
    const t = setTimeout(() => setPerson(null), Math.max(0, person.until - Date.now()))
    return () => clearTimeout(t)
  }, [person])

  const tap = async (kind) => {
    setBusy(true)
    try {
      const { data } = await kapi.post('/api/kiosk/punch', { ticket: person.ticket, kind, client_uuid: uuid(), ...gps() })
      const r = data.record
      flash(true, t('kiosk.punchedAt', { name: data.name, action: t(ACTIONS[kind].label), time: r.time,
        flag: r.flagged ? t('kiosk.flagged', { reason: r.flag_reason }) : '' }))
    } catch (e) {
      if (!handle401(e) || /Too slow/i.test(e?.response?.data?.detail || '')) flash(false, detailOf(e, t('kiosk.punchFailed'), t('kiosk.noConnection')))
    } finally { setBusy(false) }
  }

  // Offline: a tap saves the photo; sent and recognised when back online
  const reload = useCallback(() => { queue.list(owner).then(setWaiting).catch(() => setWaiting([])) }, [owner])
  useEffect(() => { reload(); return queue.subscribe(reload) }, [reload])
  const post = useCallback((entry) => {
    const form = new FormData()
    form.append('image', entry.image, 'kiosk.jpg')
    form.append('captured_at', entry.captured_at)
    form.append('sent_at', new Date().toISOString())
    form.append('client_uuid', entry.client_uuid)
    if (entry.lat != null) { form.append('lat', String(entry.lat)); form.append('lng', String(entry.lng)); form.append('accuracy', String(entry.accuracy)) }
    return kapi.post('/api/kiosk/offline', form)
  }, [])
  useEffect(() => {
    if (!online) return undefined
    const sync = () => queue.send(owner, post).catch(() => {})
    sync()
    const t = setInterval(sync, SYNC_EVERY_MS)
    return () => clearInterval(t)
  }, [online, owner, post])

  const saveOffline = async () => {
    setBusy(true)
    try {
      const image = await shrink(await cam.capture(), 640)
      if (!image) return flash(false, t('kiosk.noPicture'))
      await queue.add({ client_uuid: uuid(), owner, kind: 'sighting', captured_at: new Date().toISOString(), image, ...gps() })
      flash(true, t('kiosk.savedOffline'))
    } catch (e) {
      flash(false, e?.message || t('kiosk.couldNotSave'))
    } finally { setBusy(false) }
  }

  const pending = waiting.filter((w) => w.status === 'waiting').length
  const failed = waiting.filter((w) => w.status === 'failed')

  return (
    <div className="min-h-screen bg-slate-900 text-white flex flex-col" data-testid="kiosk-screen">
      <header className="flex items-center justify-between px-6 py-4">
        <div>
          <p className="text-lg font-semibold">{me.site?.name || me.kiosk.location}</p>
          <p className="text-sm text-slate-300">{me.kiosk.name}</p>
        </div>
        <div className="flex items-center gap-4">
          <LanguagePicker compact save={false} />
          <p className="text-4xl font-semibold tabular-nums" dir="ltr" data-testid="kiosk-clock">{clock}</p>
        </div>
      </header>

      <main className="flex-1 flex flex-col items-center justify-center gap-6 px-6 pb-6">
        <div className="relative w-full max-w-2xl aspect-[4/3] rounded-3xl overflow-hidden bg-black">
          <video {...cam.videoProps} playsInline muted autoPlay className="absolute inset-0 h-full w-full object-cover -scale-x-100" />
          {!cam.ready && <p className="absolute inset-0 flex items-center justify-center text-slate-300">{cam.error || t('kiosk.openingCamera')}</p>}

          {person && (
            <div className="absolute inset-x-0 bottom-0 bg-slate-900/85 backdrop-blur p-5 space-y-4" data-testid="kiosk-person">
              <div className="text-center">
                <p className="text-2xl font-semibold [overflow-wrap:anywhere]">{t('kiosk.hello', { name: person.name })}</p>
                <p className="text-sm text-slate-300">{t(STATE_TEXT[person.state])} {t('kiosk.tapWhat')}</p>
              </div>
              <div className={`grid gap-3 ${person.allowed.length > 1 ? 'grid-cols-2' : 'grid-cols-1'}`}>
                {person.allowed.map((kind) => {
                  const A = ACTIONS[kind]
                  return (
                    <button key={kind} type="button" disabled={busy} onClick={() => tap(kind)}
                      className={`flex items-center justify-center gap-2 rounded-2xl py-5 text-xl font-semibold disabled:opacity-60 ${A.cls}`}>
                      {busy ? <Loader2 className="animate-spin" /> : <A.icon />} {t(A.label)}
                    </button>
                  )
                })}
              </div>
              <button type="button" className="block mx-auto text-sm text-slate-300" onClick={() => setPerson(null)}>{t('kiosk.notMe')}</button>
            </div>
          )}

          {result && (
            <div className={`absolute inset-x-0 bottom-0 p-6 text-center text-xl font-semibold ${result.ok ? 'bg-green-600/90' : 'bg-red-600/90'}`}
              data-testid="kiosk-result">
              <span className="inline-flex items-center gap-2 [overflow-wrap:anywhere]">{result.ok ? <CheckCircle2 className="shrink-0" /> : <AlertTriangle className="shrink-0" />} {result.text}</span>
            </div>
          )}
        </div>

        {!online ? (
          <div className="w-full max-w-2xl space-y-3 text-center" data-testid="kiosk-offline">
            <p className="flex items-center justify-center gap-2 text-amber-300"><WifiOff size={18} /> {t('kiosk.offline')}</p>
            <button type="button" disabled={busy || !cam.ready} onClick={saveOffline}
              className="w-full flex items-center justify-center gap-2 rounded-2xl bg-brand-600 hover:bg-brand-700 py-5 text-xl font-semibold disabled:opacity-60">
              <Camera /> {t('kiosk.tapToRecord')}
            </button>
          </div>
        ) : !person && !result && (
          <p className="text-xl text-slate-300">{t('kiosk.lookAtCamera')}</p>
        )}

        {(pending > 0 || failed.length > 0) && (
          <p className="text-sm text-slate-300 flex flex-wrap items-center justify-center gap-2" data-testid="kiosk-waiting">
            <CloudUpload size={15} /> {t('kiosk.waiting', { count: pending })}{failed.length ? t('kiosk.notMatched', { count: failed.length }) : ''}
            {failed.length > 0 && <button type="button" className="underline" onClick={() => failed.forEach((f) => queue.remove(f.client_uuid))}>{t('kiosk.clear')}</button>}
          </p>
        )}
      </main>
    </div>
  )
}
