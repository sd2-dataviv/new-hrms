import { useEffect, useRef, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Loader2, Plug, Video, VideoOff, UserPlus, Trash2, CheckCircle2, AlertTriangle, ImagePlus, Cctv, ScanFace } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import CameraSnapshot, { CameraPicture } from '../components/CameraSnapshot'
import LivePlayer, { useLiveMode } from '../components/LivePlayer'
import { API_BASE } from '../services/config'
import { errorText, fieldErrors } from '../services/errors'
import EmployeePick from '../components/EmployeePick'
import EmptyState from '../components/EmptyState'
import LoadingSpinner from '../components/LoadingSpinner'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { useConfirm } from '../components/hiringCommon'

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

/* ------------------------------------------------------------ the default model */
function Connection() {
  const { data: settings, isLoading } = useQuery({
    queryKey: ['face-settings'],
    queryFn: () => api.get('/api/face/settings').then((r) => r.data),
  })
  const { data: scope } = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data) })
  const m = settings?.model
  const manage = scope?.group_hr
    ? <Link to="/devices?tab=servers" className="btn-secondary text-sm"><Plug size={15} aria-hidden="true" /> See Face Models</Link> : null
  return (
    <Section title="Face Model" right={manage}
      hint="The face-attendance model this page uses (the default one). Your system admin sets the models, their addresses and keys (System Console → Settings); cameras are on Devices → Cameras.">
      {isLoading && <LoadingSpinner size="sm" />}
      {!isLoading && !m && (
        <EmptyState icon={Plug} title="No Face Model Set Yet" compact testid="no-face-model"
          text="Your system admin adds the face-attendance model (System Console → Settings)." />
      )}
      {m && (
        <div className="flex flex-wrap items-center gap-3 text-sm" data-testid="face-model">
          <span className="font-medium text-slate-900">{m.name}</span>
          {m.online === false
            ? <span className="flex items-center gap-1 text-rose-600"><AlertTriangle size={14} /> Not answering</span>
            : m.online ? <span className="flex items-center gap-1 text-emerald-700"><CheckCircle2 size={14} aria-hidden="true" /> Online</span> : null}
          {!m.has_api_key && <span className="text-amber-700">No API key</span>}
          {m.online === false && m.last_error && <span className="basis-full text-xs text-rose-600 [overflow-wrap:anywhere]">{m.last_error}</span>}
        </div>
      )}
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

/* §77: how sure the model must be that a face is the employee (selfie, kiosk, camera); a camera may have its own */
const MATCH_MIN = 0.3
const MATCH_MAX = 0.9

function FaceMatch() {
  const qc = useQueryClient()
  const { data: settings } = useQuery({
    queryKey: ['face-settings'],
    queryFn: () => api.get('/api/face/settings').then((r) => r.data),
  })
  const [value, setValue] = useState(null)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: (v) => api.put('/api/face/settings', { match_threshold: v }).then((r) => r.data),
    onSuccess: (d) => {
      qc.setQueryData(['face-settings'], (old) => ({ ...(old || {}), ...d }))
      setValue(null)
      toast.success(`Match threshold ${Number(d.match_threshold).toFixed(2)}`)
    },
    onError: (e) => {
      const m = fieldErrors(e).match_threshold
      if (m) { setErr(m); focusFirstError() } else toast.error(errorText(e, 'Could not save the match threshold'))
    },
  })
  if (!settings || settings.match_threshold === undefined) return null
  return (
    <Section title={<span className="flex items-center gap-2"><ScanFace size={16} aria-hidden="true" /> Face Match</span>}
      hint="How sure the face model must be that a face is the employee before a selfie, kiosk or camera punch counts. A camera can have its own (Devices → Cameras → Edit).">
      <form noValidate className="flex flex-wrap items-start gap-3" data-testid="p11-face-match" onSubmit={(e) => {
        e.preventDefault()
        // FaceSettingsIn: 0.3 to 0.9
        const m = checkForm({ t: value ?? '' }, { t: { required: true, label: 'Match threshold', number: true, minNum: MATCH_MIN, maxNum: MATCH_MAX } }).t
        const msg = m && m.endsWith('is required') ? m : m ? 'Between 0.30 and 0.90' : ''
        setErr(msg)
        if (msg) { focusFirstError(); return }
        save.mutate(Math.round(Number(value) * 100) / 100)
      }}>
        <div>
          <label className="label" htmlFor="match-threshold">Match Threshold <span className="font-normal text-slate-500">(0.30 to 0.90)</span></label>
          <input id="match-threshold" type="number" min={MATCH_MIN} max={MATCH_MAX} step="0.01" inputMode="decimal" className="input w-28 min-h-11 sm:min-h-0"
            value={value ?? settings.match_threshold} onChange={(e) => { setValue(e.target.value); setErr('') }}
            data-testid="p11-face-match-threshold" {...invalidProps('match-threshold', err)} />
          <Msg id="match-threshold" text={err} />
        </div>
        <button type="submit" className="btn-secondary min-h-11 sm:min-h-0 sm:mt-6" disabled={save.isPending || value === null} data-testid="p11-face-match-save">
          {save.isPending ? 'Saving…' : 'Save Match Threshold'}</button>
        <p className="text-xs text-slate-500 sm:mt-7 min-w-0 flex-1 basis-60">Higher means fewer wrong matches, but more people not recognised. The default is 0.45.</p>
      </form>
    </Section>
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
  const [ask, dialog] = useConfirm()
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
                onChange={async () => {
                  if (mode === 'off' && !(await ask({ title: 'Turn Liveness Off?', confirmLabel: 'Turn Off', danger: true,
                    text: 'Turn the liveness check off? A photo or a screen held up to a camera would then punch for everyone.' }))) return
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
      {dialog}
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

/* Faces no employee has (a model shared by several HRMS sends everyone's), and how long face photos stay */
function FaceOptions() {
  const qc = useQueryClient()
  const { data: settings } = useQuery({ queryKey: ['face-settings'], queryFn: () => api.get('/api/face/settings').then((r) => r.data) })
  const [days, setDays] = useState(null)
  const [err, setErr] = useState('')
  const save = useMutation({
    mutationFn: (body) => api.put('/api/face/settings', body).then((r) => r.data),
    onSuccess: (d) => { qc.setQueryData(['face-settings'], (old) => ({ ...(old || {}), ...d })); setDays(null); toast.success('Saved') },
    onError: (e) => toast.error(errorText(e, 'Could not save')),
  })
  if (!settings || settings.unknown_faces === undefined) return null
  const unknown = (save.isPending && save.variables?.unknown_faces) || settings.unknown_faces    // the pick shows at once
  return (
    <Section title={<span className="flex items-center gap-2"><ScanFace size={16} aria-hidden="true" /> Unknown Faces and Photos</span>}
      hint="A face the model knows but no employee here has: with a model shared by other companies, theirs arrive too.">
      <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Faces no employee has">
        {[['domain', "Keep This Company's", "Kept on Devices → Not Matched when the e-mail is on this company's domain; other companies' people are skipped."],
          ['off', 'Skip All', 'Never kept: only employees punch.']].map(([v, label, text]) => (
          <label key={v} className={`rounded-lg border px-3 py-2 text-sm cursor-pointer ${unknown === v ? 'border-brand-400 bg-brand-50' : 'border-slate-200 hover:bg-slate-50'}`}>
            <span className="flex items-center gap-2 font-medium text-slate-900">
              <input type="radio" name="unknown-faces" checked={unknown === v} disabled={save.isPending} onChange={() => save.mutate({ unknown_faces: v })} /> {label}
            </span>
            <span className="block text-xs text-slate-500 mt-0.5">{text}</span>
          </label>
        ))}
      </div>
      <form noValidate className="flex flex-wrap items-start gap-3" onSubmit={(e) => {
        e.preventDefault()
        const m = checkForm({ d: days ?? '' }, { d: { required: true, label: 'Days', number: true, minNum: 0, maxNum: 3650 } }).d
        setErr(m || '')
        if (m) { focusFirstError(); return }
        save.mutate({ photo_days: Math.round(Number(days)) })
      }}>
        <div>
          <label className="label" htmlFor="photo-days">Keep Face Photos For <span className="font-normal text-slate-400">(days; 0 = keep)</span></label>
          <input id="photo-days" type="number" min="0" max="3650" step="1" inputMode="numeric" className="input w-28"
            value={days ?? settings.photo_days} onChange={(e) => { setDays(e.target.value); setErr('') }} {...invalidProps('photo-days', err)} />
          <Msg id="photo-days" text={err} />
        </div>
        <button type="submit" className="btn-secondary sm:mt-6" disabled={save.isPending || days === null}>{save.isPending ? 'Saving…' : 'Save Days'}</button>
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
        setKind(modelDown ? 'model' : data.error_kind === 'mode' ? '' : 'camera')     // §78 L: the live video mode changed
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
    <Section title="Live Camera" hint="Watch the default model's live view camera at full speed while this page is open. Attendance from CCTV runs on its own (Devices → Cameras)."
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
          <ul className="relative space-y-2 max-h-80 overflow-auto text-sm">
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

/* §78 L: the live camera by the Live Video mode: relayed through the HRMS, from the site's video gateway, or none */
function LiveSection() {
  const { data: live } = useLiveMode()
  if (!live) return null
  if (live.mode === 'relay') return <LiveCamera />
  return <GatewayLive live={live} />
}

function GatewayLive({ live }) {
  const [on, setOn] = useState(false)
  const cam = live.live_camera
  if (live.mode === 'off') {
    return (
      <Section title="Live Camera" hint="Live video is turned off (Devices → Face Models → Live Video). Attendance from the cameras goes on as usual.">
        <EmptyState icon={VideoOff} title="Live Video Is Off" compact testid="live-off"
          text="One picture can still be taken from a camera to register a face (below)." />
      </Section>
    )
  }
  const ready = !!cam?.live_path
  return (
    <Section title="Live Camera" hint="The default model's live view camera, straight from the site's video gateway. Names are not drawn on this video; punches show on Attendance."
      right={ready && (on
        ? <button type="button" className="btn-secondary" onClick={() => setOn(false)}><VideoOff size={15} aria-hidden="true" /> Stop</button>
        : <button type="button" className="btn-primary" onClick={() => setOn(true)}><Video size={15} aria-hidden="true" /> Start</button>)}>
      {!ready ? (
        <EmptyState icon={Cctv} title="No Camera for the Gateway Yet" compact testid="live-gateway-none"
          text={cam ? `${cam.name} has no stream name on the video gateway yet: add it with Edit on Devices → Cameras.`
            : 'Pick the default face model\'s live view camera on Devices → Face Models.'} />
      ) : on ? (
        <div className="max-w-3xl"><LivePlayer camera={cam} /></div>
      ) : (
        <div className="max-w-3xl aspect-video rounded-lg bg-slate-900 flex items-center justify-center p-4 text-center text-sm text-slate-200">
          Press Start to watch {cam.name}.</div>
      )}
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

  // This company's cameras (Devices); a face can be captured straight from one
  const cams = useQuery({
    queryKey: ['cameras'],
    queryFn: () => api.get('/api/devices/cameras').then((r) => r.data),
    retry: false,
  })
  const cameraList = (cams.data || []).filter((c) => c.is_active && c.model_camera_id)
  const liveMode = useLiveMode().data?.mode              // §78 L: with the gateway or none, one picture when asked

  const capture = useMutation({
    mutationFn: () => api.post(`/api/face/employees/${empId}/camera`, { camera_id: Number(camId), replace }).then((r) => r.data),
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
  const [ask, dialog] = useConfirm()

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
                {liveMode === 'relay' ? <CameraSnapshot id={camId} /> : <CameraPicture id={camId} />}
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
            <thead><tr className="text-start text-slate-500 border-b border-slate-100">
              <th className="py-2">Face</th><th>Photos</th><th>HR Employee</th><th></th>
            </tr></thead>
            <tbody>
              {people.map((p) => (
                <tr key={p.label} className="border-b border-slate-50">
                  <td className="py-2 font-medium text-slate-800">{p.label}</td>
                  <td>{p.samples}</td>
                  <td className="text-slate-600 max-w-[16rem] truncate" title={p.employee ? `${p.employee.name} · ${p.employee.email}` : undefined}>{p.employee ? `${p.employee.name} · ${p.employee.email}` : <span className="text-slate-400">not linked</span>}</td>
                  <td className="text-end">
                    {p.employee_id && (
                      <button type="button" className="p-1.5 rounded-md text-slate-400 hover:text-rose-600 hover:bg-rose-50" title="Remove this face" aria-label={`Remove the face ${p.label}`}
                        disabled={remove.isPending} onClick={async () => {
                          if (await ask({ title: 'Remove the Face?', confirmLabel: 'Remove', danger: true,
                            text: `Remove ${p.employee?.name || p.label}'s face? They can't punch by face until it is registered again.` })) remove.mutate(p.employee_id)
                        }}>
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
      {dialog}
    </>
  )
}

export default function FaceAttendance() {
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title">Face Attendance</h1>
        <p className="text-sm text-slate-500 mt-0.5">The face model's checks, the live camera and registered faces. Models and cameras are on Devices.</p>
      </div>
      <Connection />
      <FaceMatch />
      <Liveness />
      <SelfiePhotos />
      <FaceOptions />
      <LiveSection />
      <People />
    </div>
  )
}
