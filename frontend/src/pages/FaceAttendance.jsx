import { useEffect, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Plug, Video, VideoOff, UserPlus, Trash2, CheckCircle2, AlertTriangle, ImagePlus, Cctv, Eye, EyeOff, Plus, ScanFace } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { API_BASE } from '../services/config'
import { errorText } from '../services/errors'
import { CameraBadge, CameraProblem } from '../components/CameraStatus'
import EmployeePick from '../components/EmployeePick'
import EmptyState from '../components/EmptyState'
import LoadingSpinner from '../components/LoadingSpinner'
import { splitErrors } from '../components/expenseCommon'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'

const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)

const streamUrl = () => {
  const base = API_BASE
    ? API_BASE.replace(/^http/, 'ws')
    : `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}`
  return `${base}/api/face/stream`
}

function Section({ title, hint, children, right }) {
  return (
    <section className="card p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-slate-900">{title}</h2>
          {hint && <p className="text-sm text-slate-500 mt-0.5">{hint}</p>}
        </div>
        {right}
      </div>
      {children}
    </section>
  )
}

/* ------------------------------------------------------------ connection */
function Connection() {
  const qc = useQueryClient()
  const { data: settings } = useQuery({
    queryKey: ['face-settings'],
    queryFn: () => api.get('/api/face/settings').then((r) => r.data),
  })
  const [form, setForm] = useState({ url: '', api_key: '', camera_url: '' })
  const [result, setResult] = useState(null)
  const [errors, setErrors] = useState({})
  useEffect(() => {
    if (settings) setForm((f) => ({ ...f, url: settings.url || '', camera_url: settings.camera_url || '' }))
  }, [settings])

  const save = useMutation({
    mutationFn: () => api.put('/api/face/settings', {
      ...(settings?.url_from_env ? {} : { url: form.url.trim() }),
      camera_url: form.camera_url.trim(),
      ...(form.api_key.trim() ? { api_key: form.api_key.trim() } : {}),
    }).then((r) => r.data),
    onSuccess: (data) => {
      setResult(data)
      setForm((f) => ({ ...f, api_key: '' }))
      qc.invalidateQueries({ queryKey: ['face-settings'] })
      qc.invalidateQueries({ queryKey: ['face-status'] })
      data.error ? toast.error('Saved, but the model did not answer') : toast.success('Connected to the face model')
    },
    onError: (e) => {
      // an address the server refuses (a private or metadata address, the masked camera password) shows under it
      const r = splitErrors(e, ['url', 'camera_url'], 'Could not save')
      setErrors(r.fields)
      if (Object.keys(r.fields).length) focusFirstError()
      else toast.error(r.toast)
    },
  })

  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, { url: { required: true, label: 'Model address' } })
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    save.mutate()
  }
  return (
    <Section title="Model Connection"
      hint="Where the face-attendance model runs (its own server, reached by URL) and its API key. Greyed out when set in the HRMS's .env (FACE_MODEL_URL, FACE_MODEL_API_KEY).">
      <form id="face-conn" noValidate onSubmit={submit} className="grid gap-3 md:grid-cols-2">
        <div className="min-w-0">
          <label className="label label-req" htmlFor="face-url">Model Address</label>
          <input id="face-url" className="input" placeholder="http://face-server:5091" value={form.url} onChange={set('url')} inputMode="url"
            disabled={settings?.url_from_env} title={settings?.url_from_env ? "Set by FACE_MODEL_URL in the HRMS's .env" : undefined} {...invalidProps('face-url', errors.url)} />
          <Msg id="face-url" text={errors.url} />
        </div>
        <div className="min-w-0">
          <label className="label" htmlFor="face-key">API Key <span className="font-normal text-slate-400">(API_KEY in the model's .env)</span></label>
          <input id="face-key" className="input font-mono" type="password" autoComplete="new-password" value={form.api_key} onChange={set('api_key')}
            disabled={settings?.api_key_from_env} title={settings?.api_key_from_env ? "Set by FACE_MODEL_API_KEY in the HRMS's .env" : undefined}
            placeholder={settings?.api_key_set ? `saved ${settings.api_key_hint} — leave empty to keep` : 'not set'} />
        </div>
        <div className="md:col-span-2 min-w-0">
          <label className="label" htmlFor="face-cam">Default Camera <span className="font-normal text-slate-400">(optional; empty = the model's own CAMERA_URL)</span></label>
          <input id="face-cam" className="input font-mono" placeholder="rtsp://user:password@192.168.0.141:554/Streaming/Channels/101"
            value={form.camera_url} onChange={set('camera_url')} {...invalidProps('face-cam', errors.camera_url)} />
          <Msg id="face-cam" text={errors.camera_url} />
          {form.camera_url.includes(':***@') && <p className="text-xs text-slate-500 mt-1">The password is hidden (***): leave it to keep the saved one, or type the full address.</p>}
        </div>
      </form>
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" form="face-conn" className="btn-primary" disabled={save.isPending}>
          {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plug size={15} />} {save.isPending ? 'Saving…' : 'Save & Test'}
        </button>
        {result && (result.error
          ? <span className="flex items-center gap-1.5 text-sm text-rose-600 min-w-0 [overflow-wrap:anywhere]"><AlertTriangle size={15} className="shrink-0" /> {result.error}</span>
          : <span className="flex items-center gap-1.5 text-sm text-emerald-600"><CheckCircle2 size={15} />
              Connected — {result.health?.device === 'cuda' ? 'GPU' : 'CPU'}, {result.health?.enrolled_people} people enrolled</span>)}
      </div>
      <ModelLink />
    </Section>
  )
}

/* 2026-11-24: the live link (a WebSocket this HRMS keeps open on the model's /ws/detections). */
const hhmm = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '')
function ModelLink() {
  const { data } = useQuery({ queryKey: ['face-link'], queryFn: () => api.get('/api/face/link').then((r) => r.data),
    refetchInterval: 10000 })
  if (!data?.links?.length) return null
  return (
    <ul className="space-y-1.5" data-testid="model-link">
      {data.links.map((l) => {
        const ok = l.state === 'connected'
        const last = l.last_detection
        return (
          <li key={l.key} className={`rounded-lg px-3 py-2 text-sm ${ok ? 'bg-emerald-50 text-emerald-900' : 'bg-amber-50 text-amber-900'}`}>
            <span className="flex flex-wrap items-center gap-x-2">
              <span className={`h-2 w-2 rounded-full ${ok ? 'bg-emerald-500' : 'bg-amber-500'}`} aria-hidden="true" />
              <b>Live link{data.links.length > 1 ? ` · ${l.name}` : ''}:</b>
              {ok ? <span>connected{l.since ? ` since ${hhmm(l.since)}` : ''}</span>
                : l.state === 'reconnecting' ? <span>reconnecting{l.next_try_at ? ` at ${hhmm(l.next_try_at)}` : ''}</span>
                : <span>{l.state || 'starting'}</span>}
              {last && <span className="text-slate-600">· last: {last.name}{last.punch ? ` (${String(last.punch).replace('_', '-')})` : ''}{last.camera ? ` at ${last.camera}` : ''}{last.at ? ` ${hhmm(last.at)}` : ''}</span>}
            </span>
            {!ok && l.error && <span className="block text-xs mt-0.5">{l.error}</span>}
            {l.warning && <span className="block text-xs mt-0.5">{l.warning}</span>}
          </li>
        )
      })}
    </ul>
  )
}

/* ------------------------------------------------------ liveness (spoofing) */
const LIVENESS_MODES = [
  ['off', 'Off', 'Ignore the check (the score is still recorded).'],
  ['flag', 'Flag', 'Record the punch, flagged "possible photo or screen", and alert HR.'],
  ['block', 'Block', 'Refuse the punch, and alert HR.'],
]

function Liveness() {
  const qc = useQueryClient()
  const { data: settings } = useQuery({
    queryKey: ['face-settings'],
    queryFn: () => api.get('/api/face/settings').then((r) => r.data),
  })
  const cfg = settings?.liveness
  const [threshold, setThreshold] = useState(null)
  const [thErr, setThErr] = useState('')
  const save = useMutation({
    mutationFn: (body) => api.put('/api/face/settings', body).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['face-settings'], (old) => ({ ...(old || {}), ...d }))
      setThreshold(null)
      toast.success(`Liveness: ${d.liveness.mode}, threshold ${d.liveness.threshold.toFixed(2)}`)
    },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  if (!cfg) return null
  const value = threshold ?? cfg.threshold
  return (
    <Section title={<span className="flex items-center gap-2"><ScanFace size={16} aria-hidden="true" /> Liveness (Anti-spoofing)</span>}
      hint="Is the face a real person, or a photo or a screen held up to the camera? The face model scores every face (0-1) when its LIVENESS=1 is set; a model without it gives no score and nothing here applies.">
      <div className="grid gap-2 sm:grid-cols-3" role="radiogroup" aria-label="When a face fails the liveness check">
        {LIVENESS_MODES.map(([mode, label, text]) => (
          <label key={mode} className={`rounded-lg border px-3 py-2 text-sm cursor-pointer ${cfg.mode === mode ? 'border-brand-400 bg-brand-50' : 'border-slate-200 hover:bg-slate-50'}`}>
            <span className="flex items-center gap-2 font-medium text-slate-900">
              <input type="radio" name="liveness-mode" checked={cfg.mode === mode} disabled={save.isPending}
                onChange={() => {
                  if (mode === 'off' && !window.confirm('Turn the liveness check off? A photo or a screen held up to a camera would then punch for everyone.')) return
                  save.mutate({ liveness_mode: mode })
                }} /> {label}
            </span>
            <span className="block text-xs text-slate-500 mt-0.5">{text}</span>
          </label>
        ))}
      </div>
      <form noValidate className="flex flex-wrap items-start gap-3" onSubmit={(e) => {
        e.preventDefault()
        // FaceSettingsIn: 0.3 to 0.99
        const err = checkForm({ t: threshold ?? '' }, { t: { required: true, label: 'Threshold', number: true, minNum: 0.3, maxNum: 0.99 } }).t
        setThErr(err || '')
        if (err) { focusFirstError(); return }
        save.mutate({ liveness_threshold: Number(threshold) })
      }}>
        <div>
          <label className="label" htmlFor="liveness-threshold">Threshold <span className="font-normal text-slate-400">(a score below it fails)</span></label>
          <input id="liveness-threshold" type="number" min="0.3" max="0.99" step="0.01" inputMode="decimal" className="input w-28"
            value={value} onChange={(e) => { setThreshold(e.target.value); setThErr('') }} {...invalidProps('liveness-threshold', thErr)} />
          <Msg id="liveness-threshold" text={thErr} />
        </div>
        <button type="submit" className="btn-secondary sm:mt-6" disabled={save.isPending || threshold === null}>
          {save.isPending ? 'Saving…' : 'Save Threshold'}</button>
        <p className="text-xs text-slate-500 sm:mt-7 min-w-0">Tune it on your own cameras: a real face usually scores above 0.9.</p>
      </form>
    </Section>
  )
}

/* 46 A: the selfie of a phone / web / kiosk punch, kept with the punch as proof */
function SelfiePhotos() {
  const qc = useQueryClient()
  const { data: settings } = useQuery({
    queryKey: ['face-settings'],
    queryFn: () => api.get('/api/face/settings').then((r) => r.data),
  })
  const save = useMutation({
    mutationFn: (on) => api.put('/api/face/settings', { keep_selfie_photos: on }).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['face-settings'], (old) => ({ ...(old || {}), ...d }))
      toast.success(d.keep_selfie_photos ? 'Selfie photos are kept with each punch' : 'Selfie photos are no longer kept')
    },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  if (!settings || settings.keep_selfie_photos === undefined) return null
  return (
    <Section title={<span className="flex items-center gap-2"><ScanFace size={16} aria-hidden="true" /> Selfie Photos</span>}
      hint="The face photo of a phone, web or kiosk punch, kept as proof. The employee, their manager and HR can open it from the punch on the Attendance page. Deleted after the punch photo retention period.">
      <label className="flex items-center gap-2 text-sm text-slate-800">
        <input type="checkbox" checked={settings.keep_selfie_photos} disabled={save.isPending} data-testid="keep-selfie-photos"
          onChange={(e) => save.mutate(e.target.checked)} />
        Keep Selfie Photos With Each Punch
      </label>
    </Section>
  )
}

/* ----------------------------------------------------------- CCTV cameras
 * Phase 7 A: cameras with a site and a direction are managed on Devices; this
 * list is the default face model's own (kept for registering faces from a camera). */
// Roadmap 25: a problem is shown by <CameraProblem>; this line is for a camera that works.
const cameraNote = (c) => {
  if (c.state !== 'running') return c.state === 'connecting' || c.state === 'starting' ? 'Opening the camera…' : ''
  const seen = (c.people_now || []).length ? c.people_now.join(', ') : 'nobody recognised'
  const last = c.last_frame_at ? ' · last frame ' + c.last_frame_at.slice(11, 19) : ''
  return `In view now: ${seen}${last}`
}

// The camera's latest picture, refreshed every 2 s while shown.
function Snapshot({ id }) {
  const [src, setSrc] = useState(null)
  const [missing, setMissing] = useState(false)
  useEffect(() => {
    let alive = true
    let url = null
    let timer
    const load = async () => {
      try {
        const r = await api.get(`/api/face/cameras/${id}/snapshot`, { responseType: 'blob' })
        if (!alive) return
        const next = URL.createObjectURL(r.data)
        if (url) URL.revokeObjectURL(url)
        url = next
        setSrc(next); setMissing(false)
      } catch {
        if (alive) setMissing(true)
      }
      if (alive) timer = setTimeout(load, 2000)
    }
    load()
    return () => { alive = false; clearTimeout(timer); if (url) URL.revokeObjectURL(url) }
  }, [id])
  return (
    <div className="relative aspect-video rounded-lg bg-slate-900 overflow-hidden flex items-center justify-center">
      {src && <img src={src} alt="Camera snapshot" className="w-full h-full object-contain" />}
      {!src && <p className="text-sm text-slate-300">{missing ? 'No picture from this camera yet.' : 'Loading…'}</p>}
    </div>
  )
}

function CctvCameras() {
  const qc = useQueryClient()
  const [form, setForm] = useState({ name: '', url: '' })
  const [errors, setErrors] = useState({})
  const [viewing, setViewing] = useState(null)
  const cams = useQuery({
    queryKey: ['face-cameras'],
    queryFn: () => api.get('/api/face/cameras').then((r) => r.data),
    refetchInterval: 5000,
    retry: false,
  })

  const add = useMutation({
    mutationFn: () => api.post('/api/face/cameras', { name: form.name.trim(), url: form.url.trim() }).then((r) => r.data),
    onSuccess: (cam) => {
      toast.success(`Added ${cam.name}. The model is connecting to it.`)
      setForm({ name: '', url: '' }); setErrors({})
      qc.invalidateQueries({ queryKey: ['face-cameras'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not add the camera')),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/face/cameras/${id}`).then((r) => r.data),
    onSuccess: (_, id) => {
      toast.success('Camera removed')
      if (viewing === id) setViewing(null)
      qc.invalidateQueries({ queryKey: ['face-cameras'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not remove the camera')),
  })
  const retry = useMutation({
    mutationFn: (id) => api.post(`/api/face/cameras/${id}/retry`).then((r) => r.data),
    onSuccess: (d) => {
      if (d.retried) toast.success('Trying the camera again now')
      else toast('The camera is not waiting: it is connected or already connecting')
      qc.invalidateQueries({ queryKey: ['face-cameras'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not retry the camera')),
  })

  const list = cams.data?.cameras || []
  const set = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setErrors((er) => ({ ...er, [k]: undefined })) }
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm({ name: form.name.trim(), url: form.url.trim() }, { name: { required: true, label: 'Name' }, url: { required: true, label: 'RTSP address' } })
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    add.mutate()
  }
  return (
    <Section title="CCTV Cameras"
      hint="The model reads these cameras by itself, all the time, and marks attendance for every registered employee who walks past. No browser needs to stay open.">
      <p className="mb-2 rounded-lg bg-blue-50 px-3 py-2 text-xs text-blue-800">Give each camera its <b>site</b> and <b>entry / exit</b> direction, see which are offline and add more face-model servers on <a href="/devices" className="underline font-medium">Devices</a>.</p>
      {cams.isError && (
        <p className="text-sm text-rose-600" data-testid="face-model-down">
          <b>The face model server isn't answering</b>, so the cameras can't be listed (the cameras themselves may be fine): {errorText(cams.error, 'not reachable')}
        </p>
      )}
      {!cams.isError && list.length === 0 && !cams.isLoading && (
        <EmptyState icon={Cctv} title="No Cameras Yet" text="Add the RTSP address of an IP camera below." compact />
      )}
      {list.length > 0 && (
        <ul className="divide-y divide-slate-100">
          {list.map((c) => {
            const note = cameraNote(c)
            return (
              <li key={c.id} className="py-3 space-y-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <Cctv size={16} className="text-slate-400" aria-hidden="true" />
                      <span className="font-medium text-slate-800 [overflow-wrap:anywhere]">{c.name}</span>
                      <CameraBadge status={c.status} fallback={c.state} />
                      {c.source === 'env' && <span className="text-xs text-slate-400">from the model's .env</span>}
                      {c.source === 'platform' && <span className="text-xs text-slate-400">from the AI Ecosystem</span>}
                    </div>
                    <p className="text-xs font-mono text-slate-500 mt-1 break-all">{c.url}</p>
                    {note && <p className="text-xs mt-1 text-slate-500">{note}</p>}
                  </div>
                  <div className="flex items-center gap-1">
                    <button type="button" className="btn-secondary" onClick={() => setViewing(viewing === c.id ? null : c.id)}>
                      {viewing === c.id ? <><EyeOff size={15} /> Hide</> : <><Eye size={15} /> View</>}
                    </button>
                    {c.source !== 'env' && (
                      <button type="button" className="p-2 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50" title="Remove this camera" aria-label={`Remove ${c.name}`}
                        disabled={remove.isPending} onClick={() => { if (window.confirm(`Remove the camera ${c.name} from the face model? It stops marking attendance.`)) remove.mutate(c.id) }}>
                        <Trash2 size={15} />
                      </button>
                    )}
                  </div>
                </div>
                <CameraProblem status={c.status} lastFrameAt={c.last_frame_at} nextTryAt={c.next_try_at}
                  canRetry={c.can_retry} onRetry={() => retry.mutate(c.id)} retrying={retry.isPending && retry.variables === c.id}
                  sameAs={c.same_as} />
                {viewing === c.id && <Snapshot id={c.id} />}
              </li>
            )
          })}
        </ul>
      )}
      <form noValidate onSubmit={submit} className="grid gap-3 md:grid-cols-[200px_1fr_auto] items-start">
        <div className="min-w-0">
          <label className="label label-req" htmlFor="fc-name">Name</label>
          <input id="fc-name" className="input" placeholder="Main gate" value={form.name} onChange={set('name')} {...invalidProps('fc-name', errors.name)} />
          <Msg id="fc-name" text={errors.name} />
        </div>
        <div className="min-w-0">
          <label className="label label-req" htmlFor="fc-url">RTSP address</label>
          <input id="fc-url" className="input font-mono" placeholder="rtsp://user:password@192.168.0.12:554/Streaming/Channels/101"
            value={form.url} onChange={set('url')} {...invalidProps('fc-url', errors.url)} />
          <Msg id="fc-url" text={errors.url} />
        </div>
        <button type="submit" className="btn-primary md:mt-6 justify-center" disabled={add.isPending}>
          {add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {add.isPending ? 'Saving…' : 'Add Camera'}
        </button>
      </form>
    </Section>
  )
}

/* ------------------------------------------------------------ live camera */
const LIVE_RETRY_SECONDS = 15

function LiveCamera() {
  const wsRef = useRef(null)
  const retryRef = useRef(null)
  const [running, setRunning] = useState(false)
  const [frame, setFrame] = useState(null)
  const [message, setMessage] = useState('')
  const [kind, setKind] = useState('')          // roadmap 25: 'model' = the face model server, 'camera'
  const [events, setEvents] = useState([])

  const stop = () => {
    clearTimeout(retryRef.current)
    const ws = wsRef.current
    wsRef.current = null
    if (ws && ws.readyState === WebSocket.OPEN) {
      try { ws.send(JSON.stringify({ command: 'stop' })) } catch { /* closing anyway */ }
      ws.close()
    }
    setRunning(false)
  }
  useEffect(() => stop, [])

  const start = async (again = false) => {
    if (!again) { setMessage('Connecting to the camera…'); setKind(''); setFrame(null) }
    try { await api.get('/api/auth/me') } catch { /* refreshes the token if it expired */ }
    const ws = new WebSocket(streamUrl())
    // the token goes in the first message, not the URL (URLs end up in logs)
    ws.onopen = () => { try { ws.send(JSON.stringify({ token: localStorage.getItem('token') || '' })) } catch { /* closed */ } }
    wsRef.current = ws
    setRunning(true)
    let modelDown = false
    let gotFrame = false
    ws.onmessage = (m) => {
      let data
      try { data = JSON.parse(m.data) } catch { return }
      if (data.error) {
        modelDown = data.error_kind === 'model'
        setKind(modelDown ? 'model' : 'camera')
        setMessage(data.error)
        return
      }
      if (data.output_frame) { gotFrame = true; setFrame(`data:image/jpeg;base64,${data.output_frame}`); setMessage(''); setKind('') }
      if (data.events?.length) setEvents((prev) => [...data.events.reverse(), ...prev].slice(0, 30))
    }
    ws.onclose = () => {
      if (wsRef.current !== ws) return                    // stopped on purpose
      wsRef.current = null
      if (modelDown || gotFrame) {
        // The face model server didn't answer, or a running stream dropped: keep trying quietly while shown.
        setKind('model')
        setMessage((msg) => (modelDown ? msg : 'The connection to the face model server dropped.'))
        retryRef.current = setTimeout(() => start(true), LIVE_RETRY_SECONDS * 1000)
        return
      }
      setRunning(false)
    }
    ws.onerror = () => { setKind('model'); setMessage('Lost the connection to the face model server.') }
  }

  return (
    <Section title="Live Camera" hint="Watch the default camera live, at full speed, while this page is open. Attendance from CCTV runs on its own (see CCTV cameras)."
      right={running
        ? <button type="button" className="btn-secondary" onClick={stop}><VideoOff size={15} /> Stop</button>
        : <button type="button" className="btn-primary" onClick={() => start()}><Video size={15} /> Start</button>}>
      <div className="grid gap-4 lg:grid-cols-[1fr_280px]">
        <div className="relative aspect-video rounded-lg bg-slate-900 overflow-hidden flex items-center justify-center">
          {frame && <img src={frame} alt="Camera" className="w-full h-full object-contain" />}
          {(!frame || message) && (
            <div className={`absolute inset-x-4 ${frame ? 'top-4 bg-rose-600/90 rounded-lg px-3 py-2' : ''} text-sm text-center text-slate-200 space-y-1`} data-testid="live-message">
              {kind === 'model' && <p className="font-semibold">The face model server isn't answering</p>}
              {kind === 'camera' && <p className="font-semibold">Camera problem</p>}
              <p>{message || 'Press Start to watch the camera.'}</p>
              {kind === 'model' && running && <p className="text-xs text-slate-300">This is not the camera. Trying again every {LIVE_RETRY_SECONDS} s while this page is open.</p>}
            </div>
          )}
        </div>
        <div>
          <h3 className="text-sm font-medium text-slate-700 mb-2">Recent Punches</h3>
          <ul className="space-y-2 max-h-80 overflow-auto text-sm">
            {events.length === 0 && <li className="text-slate-400">Nothing yet.</li>}
            {events.map((e) => (
              <li key={e.id} className="border-b border-slate-100 pb-2 [overflow-wrap:anywhere]">
                <span className="font-medium text-slate-800">{e.name}</span>
                <span className="text-slate-500"> · {e.time}</span>
                <div className={e.error ? 'text-rose-600 text-xs' : 'text-slate-500 text-xs'}>{e.error || e.note}</div>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </Section>
  )
}

/* -------------------------------------------------------- register + list */
function People() {
  const qc = useQueryClient()
  const fileRef = useRef(null)
  const [empId, setEmpId] = useState('')
  const [files, setFiles] = useState([])
  const [replace, setReplace] = useState(false)
  const [camId, setCamId] = useState('')

  const status = useQuery({
    queryKey: ['face-status'],
    queryFn: () => api.get('/api/face/status').then((r) => r.data),
    retry: false,
  })

  const register = useMutation({
    mutationFn: () => {
      const form = new FormData()
      files.forEach((f) => form.append('images', f))
      form.append('replace', replace ? 'true' : 'false')
      return api.post(`/api/face/employees/${empId}`, form).then((r) => r.data)
    },
    onSuccess: (d) => {
      toast.success(`Registered ${d.name}: ${d.samples_added} photos used${d.samples_rejected ? `, ${d.samples_rejected} unclear skipped` : ''}`)
      setFiles([]); setReplace(false)
      qc.invalidateQueries({ queryKey: ['face-status'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not register the face')),
  })

  // The model's always-on cameras; a face can be captured straight from one
  const cams = useQuery({
    queryKey: ['face-cameras'],
    queryFn: () => api.get('/api/face/cameras').then((r) => r.data),
    retry: false,
  })
  const cameraList = cams.data?.cameras || []

  const capture = useMutation({
    mutationFn: () => api.post(`/api/face/employees/${empId}/camera`, { camera_id: camId, replace }).then((r) => r.data),
    onSuccess: (d) => {
      toast.success(`Registered ${d.name} from ${d.camera}: ${d.samples_added} pictures used`)
      setReplace(false)
      qc.invalidateQueries({ queryKey: ['face-status'] })
    },
    onError: (e) => toast.error(errorText(e, 'Could not register from the camera')),
  })

  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/face/employees/${id}`).then((r) => r.data),
    onSuccess: () => { toast.success('Face removed'); qc.invalidateQueries({ queryKey: ['face-status'] }) },
    onError: (e) => toast.error(errorText(e, 'Could not remove the face')),
  })

  const people = status.data?.people || []
  return (
    <>
      <Section title="Register a Face" hint="3 or more clear photos of one employee: front, slightly left, slightly right. On a phone this opens the camera. Or capture the employee straight from a CCTV camera.">
        <div className="grid gap-3 md:grid-cols-[1fr_auto] items-end">
          <div className="min-w-0">
            <label className="label label-req" htmlFor="fr-employee">Employee</label>
            <EmployeePick id="fr-employee" value={empId} onChange={(e) => setEmpId(e.target.value)} placeholder="Select an employee…"
              optionLabel={(e) => `${e.name} · ${e.email}`} />
          </div>
          <div>
            <input ref={fileRef} type="file" accept="image/*" capture="user" multiple className="hidden"
              onChange={(e) => setFiles((prev) => [...prev, ...Array.from(e.target.files || [])])} />
            <button type="button" className="btn-secondary" onClick={() => fileRef.current?.click()}>
              <ImagePlus size={15} /> Add Photos
            </button>
          </div>
        </div>
        {files.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {files.map((f, i) => (
              <span key={i} className="text-xs bg-slate-100 rounded-md px-2 py-1 max-w-[12rem] truncate" title={f.name}>{f.name || `photo ${i + 1}`}</span>
            ))}
            <button type="button" className="text-xs text-rose-600" onClick={() => setFiles([])}>Clear</button>
          </div>
        )}
        {cameraList.length > 0 && (
          <div className="rounded-lg border border-slate-200 p-3 space-y-3">
            <div className="grid gap-3 md:grid-cols-[1fr_auto] items-end">
              <div className="min-w-0">
                <label className="label" htmlFor="fr-cam">Or capture from a CCTV camera</label>
                <select id="fr-cam" className="input" value={camId} onChange={(e) => setCamId(e.target.value)}>
                  <option value="">Select a camera…</option>
                  {cameraList.map((c) => (
                    <option key={c.id} value={c.id} disabled={c.state !== 'running'}>
                      {c.name}{c.state !== 'running' ? ` (${c.status?.label || c.state})` : ''}
                    </option>
                  ))}
                </select>
              </div>
              <button type="button" className="btn-secondary" disabled={!empId || !camId || capture.isPending} onClick={() => capture.mutate()}>
                {capture.isPending ? <Loader2 size={15} className="animate-spin" /> : <Cctv size={15} />}
                {capture.isPending ? 'Capturing… (about 8 s)' : 'Capture from CCTV'}
              </button>
            </div>
            {camId && (
              <>
                <p className="text-xs text-slate-500">
                  The employee stands close to the camera, faces it and turns their head slightly left and right
                  while it captures. Only they should be in view.
                </p>
                <Snapshot id={camId} />
              </>
            )}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} /> Replace existing photos
          </label>
          <button type="button" className="btn-primary" disabled={!empId || files.length < 3 || register.isPending} onClick={() => register.mutate()}>
            {register.isPending ? <Loader2 size={15} className="animate-spin" /> : <UserPlus size={15} />}
            Register ({files.length} photo{files.length === 1 ? '' : 's'})
          </button>
        </div>
      </Section>

      <Section title="Enrolled Faces" hint="Only faces linked to an HR employee get attendance.">
        {status.isLoading && <LoadingSpinner size="sm" />}
        {status.isError && <p className="text-sm text-rose-600">{errorText(status.error, 'The face model is not reachable.')}</p>}
        {!status.isLoading && !status.isError && !people.length && (
          <EmptyState icon={ScanFace} title="No Faces Yet" text="Register a face above: 3 or more clear photos of one employee." compact />
        )}
        {!status.isLoading && !status.isError && people.length > 0 && (
          <div className="overflow-x-auto">
          <table className="w-full min-w-full text-sm">
            <thead><tr className="text-left text-slate-500 border-b border-slate-100">
              <th className="py-2">Face</th><th>Photos</th><th>HR Employee</th><th></th>
            </tr></thead>
            <tbody>
              {people.map((p) => (
                <tr key={p.label} className="border-b border-slate-50">
                  <td className="py-2 font-medium text-slate-800">{p.label}</td>
                  <td>{p.samples}</td>
                  <td className="text-slate-600 max-w-[16rem] truncate" title={p.employee ? `${p.employee.name} · ${p.employee.email}` : undefined}>{p.employee ? `${p.employee.name} · ${p.employee.email}` : <span className="text-slate-400">not linked</span>}</td>
                  <td className="text-right">
                    {p.employee_id && (
                      <button type="button" className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50" title="Remove this face" aria-label={`Remove the face ${p.label}`}
                        disabled={remove.isPending} onClick={() => { if (window.confirm(`Remove ${p.employee?.name || p.label}'s face? They can't punch by face until it is registered again.`)) remove.mutate(p.employee_id) }}>
                        <Trash2 size={15} />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        )}
      </Section>
    </>
  )
}

export default function FaceAttendance() {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title">Face Attendance</h1>
        <p className="text-sm text-slate-500 mt-0.5">Connect the face-attendance model, add CCTV cameras, watch them and manage registered faces.</p>
      </div>
      <Connection />
      <Liveness />
      <SelfiePhotos />
      <CctvCameras />
      <LiveCamera />
      <People />
    </div>
  )
}
