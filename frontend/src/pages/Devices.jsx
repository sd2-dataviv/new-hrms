import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Cctv, Server, Fingerprint, UserX, CameraOff, Plus, Loader2, Pencil, Trash2, X, RefreshCw, Upload, Check, Copy,
  Download, Image as ImageIcon,
} from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { errorText } from '../services/errors'
import EmptyState from '../components/EmptyState'
import { FormError, splitErrors } from '../components/expenseCommon'
import { checkForm, confirmDiscard, focusFirstError, invalidProps } from '../services/validate'
import { CameraBadge, CameraProblem } from '../components/CameraStatus'
import EmployeePick from '../components/EmployeePick'

const DIRECTIONS = [['entry', 'Entry (check-in)'], ['exit', 'Exit (check-out)'], ['both', 'Both (by time of day)'], ['watch', 'Watch only (no attendance)']]
const ago = (iso) => {
  if (!iso) return 'never'
  const s = Math.max(0, (Date.now() - new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).getTime()) / 1000)
  return s < 90 ? `${Math.round(s)} s ago` : s < 5400 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`
}
const localTime = (iso) => (iso ? new Date(iso.endsWith('Z') || iso.includes('+') ? iso : `${iso}Z`).toLocaleString() : '—')

function Pill({ ok, warn, children }) {
  const tone = ok ? 'bg-green-100 text-green-700' : warn ? 'bg-amber-100 text-amber-800' : 'bg-red-100 text-red-700'
  return <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`}>{children}</span>
}

function useSites() {
  return useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
}
function useServers() {
  return useQuery({ queryKey: ['face-servers'], queryFn: () => api.get('/api/devices/servers').then((r) => r.data) })
}

/* ─────────────────────────────── Cameras */
function Snapshot({ id }) {
  const [src, setSrc] = useState(null)
  useEffect(() => {
    let url, alive = true
    const load = () => api.get(`/api/devices/cameras/${id}/snapshot`, { responseType: 'blob' })
      .then((r) => { if (!alive) return; if (url) URL.revokeObjectURL(url); url = URL.createObjectURL(r.data); setSrc(url) })
      .catch(() => alive && setSrc(''))
    load()
    const t = setInterval(load, 3000)
    return () => { alive = false; clearInterval(t); if (url) URL.revokeObjectURL(url) }
  }, [id])
  return <div className="aspect-video bg-slate-900 rounded-lg flex items-center justify-center overflow-hidden">
    {src ? <img src={src} alt="Camera snapshot" className="w-full h-full object-contain" /> : <p className="text-xs text-slate-300">{src === '' ? 'No picture' : 'Loading…'}</p>}
  </div>
}

const Msg = ({ id, text }) => (text ? <p id={`${id}-error`} className="field-error" role="alert">{text}</p> : null)
const CAM_URL = /^(rtsp|rtsps|http|https):\/\//i
const SRV_URL = /^https?:\/\//i

function CameraModal({ camera, onClose }) {
  const qc = useQueryClient()
  const { data: sites = [] } = useSites()
  const { data: servers = [] } = useServers()
  const [initial] = useState(() => camera ? { name: camera.name, location_id: String(camera.location_id || ''), direction: camera.direction, url: '', server_id: camera.server_id ?? '' }
    : { name: '', location_id: '', direction: 'entry', url: '', server_id: '' })
  const [form, setForm] = useState(initial)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const dirty = JSON.stringify(form) !== JSON.stringify(initial)
  const close = () => { if (confirmDiscard(dirty)) onClose() }
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const save = useMutation({
    mutationFn: (b) => (camera ? api.put(`/api/devices/cameras/${camera.id}`, b) : api.post('/api/devices/cameras', b)).then((r) => r.data),
    onSuccess: (c) => { qc.invalidateQueries({ queryKey: ['cameras'] }); toast.success(`${c.name} saved`); onClose() },
    onError: (e) => {
      const r = splitErrors(e, ['name', 'location_id', 'direction', 'url', 'server_id'], 'Could not save the camera')
      setErrors(r.fields); setError(r.text); focusFirstError()
    },
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, {
      name: { required: true, label: 'Name', min: 2, max: 100 },
      location_id: { required: true, requiredText: 'Choose the site' },
      url: { required: !camera, label: 'Camera address', min: 8, max: 500 },
    })
    if (!errs.url && form.url.trim() && !CAM_URL.test(form.url.trim())) errs.url = 'The camera address starts with rtsp:// (or http:// for an MJPEG camera)'
    setError('')
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    const body = { name: form.name.trim(), location_id: Number(form.location_id), direction: form.direction }
    if (form.url.trim()) body.url = form.url.trim()
    if (!camera) body.server_id = form.server_id === '' ? null : Number(form.server_id)
    save.mutate(body)
  }
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <form onSubmit={submit} noValidate role="dialog" aria-modal="true" aria-labelledby="cam-title"
        className="bg-white rounded-2xl shadow-pop w-full max-w-lg max-h-[90dvh] overflow-y-auto p-4 sm:p-6 space-y-3" data-testid="camera-modal">
        <div className="flex justify-between items-center gap-3"><h2 id="cam-title" className="text-base font-semibold min-w-0 [overflow-wrap:anywhere]">{camera ? `Edit ${camera.name}` : 'Add a Camera'}</h2>
          <button type="button" onClick={close} aria-label="Close" className="p-1 text-slate-400"><X size={18} /></button></div>
        <div><label className="label label-req" htmlFor="cam-name">Name</label>
          <input id="cam-name" className="input" maxLength={100} placeholder="Gate 1 entry" value={form.name} onChange={(e) => set('name', e.target.value)} {...invalidProps('cam-name', errors.name)} />
          <Msg id="cam-name" text={errors.name} /></div>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div><label className="label label-req" htmlFor="cam-site">Site</label>
            <select id="cam-site" className="input" value={form.location_id} onChange={(e) => set('location_id', e.target.value)} {...invalidProps('cam-site', errors.location_id)}>
              <option value="">Select…</option>{sites.filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
            <Msg id="cam-site" text={errors.location_id} /></div>
          <div><label className="label" htmlFor="cam-dir">Direction</label>
            <select id="cam-dir" className="input" value={form.direction} onChange={(e) => set('direction', e.target.value)} {...invalidProps('cam-dir', errors.direction)}>
              {DIRECTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <Msg id="cam-dir" text={errors.direction} /></div>
        </div>
        {!camera && (
          <div><label className="label" htmlFor="cam-server">Face-model server</label>
            <select id="cam-server" className="input" value={form.server_id} onChange={(e) => set('server_id', e.target.value)} {...invalidProps('cam-server', errors.server_id)}>
              {servers.map((s) => <option key={s.id ?? 'default'} value={s.id ?? ''}>{s.name}</option>)}</select>
            <Msg id="cam-server" text={errors.server_id} /></div>
        )}
        <div><label className={`label ${camera ? '' : 'label-req'}`} htmlFor="cam-url">Camera address {camera && <span className="font-normal text-slate-400 [overflow-wrap:anywhere]">(leave empty to keep {camera.url || 'the current one'})</span>}</label>
          <input id="cam-url" className="input font-mono text-xs" maxLength={500} placeholder="rtsp://user:password@192.168.1.20:554/Streaming/Channels/101" value={form.url} onChange={(e) => set('url', e.target.value)} {...invalidProps('cam-url', errors.url)} />
          <Msg id="cam-url" text={errors.url} />
          <p className="text-xs text-slate-400 mt-1">Kept encrypted; the password is never shown again.</p></div>
        <FormError text={error} testid="camera-error" />
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={close}>Cancel</button>
          <button className="btn-primary" disabled={save.isPending}>{save.isPending && <Loader2 size={15} className="animate-spin" />} {save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </form>
    </div>
  )
}

function Cameras() {
  const qc = useQueryClient()
  const [editing, setEditing] = useState(null)
  const [peek, setPeek] = useState(null)
  const { data: cams = [], isLoading } = useQuery({ queryKey: ['cameras'], queryFn: () => api.get('/api/devices/cameras').then((r) => r.data), refetchInterval: 15000 })
  const { data: sites = [] } = useSites()
  const { data: servers = [] } = useServers()
  const [imp, setImp] = useState({ server_id: '', location_id: '' })
  const [impErr, setImpErr] = useState('')
  const check = useMutation({ mutationFn: () => api.post('/api/devices/check').then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['cameras'] }); toast.success(`Checked ${r.cameras} camera(s): ${r.offline} offline`) },
    onError: (e) => toast.error(errorText(e, 'Could not check the cameras')) })
  const importCams = useMutation({
    mutationFn: () => api.post('/api/devices/cameras/import', { server_id: imp.server_id === '' ? null : Number(imp.server_id), location_id: Number(imp.location_id) }).then((r) => r.data),
    onSuccess: (r) => { qc.invalidateQueries({ queryKey: ['cameras'] }); toast.success(`${r.imported} camera(s) imported`) },
    onError: (e) => toast.error(errorText(e, 'Could not import the cameras')),
  })
  const remove = useMutation({ mutationFn: (id) => api.delete(`/api/devices/cameras/${id}`), onSuccess: () => qc.invalidateQueries({ queryKey: ['cameras'] }),
    onError: (e) => toast.error(errorText(e, 'Could not remove the camera')) })
  const retry = useMutation({
    mutationFn: (id) => api.post(`/api/devices/cameras/${id}/retry`).then((r) => r.data),
    onSuccess: (r) => {
      if (r.retried) toast.success('Trying the camera again now')
      else toast('The camera is not waiting: it is connected or already connecting')
      qc.invalidateQueries({ queryKey: ['cameras'] })
      setTimeout(() => check.mutate(), 8000)            // its new state, once the model has tried
    },
    onError: (e) => toast.error(errorText(e, 'Could not retry the camera')),
  })
  if (isLoading) return <LoadingSpinner />
  const active = cams.filter((c) => c.is_active)
  const offline = active.filter((c) => c.offline_since)
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="text-sm text-slate-500 flex-1 min-w-0 basis-full sm:basis-0">IP cameras are the main source of attendance. An <b>entry</b> camera checks people in, an <b>exit</b> camera checks them out; <b>both</b> goes by the time of day. A camera silent for 10 minutes alerts HR.</p>
        <button className="btn-secondary text-xs" onClick={() => check.mutate()} disabled={check.isPending}><RefreshCw size={14} /> Check Now</button>
        {cams.length > 0 && <button className="btn-primary" onClick={() => setEditing({})}><Plus size={16} /> Add Camera</button>}
      </div>
      <div className="grid grid-cols-3 gap-3 text-center">
        <div className="card p-3"><p className="text-xs text-slate-500">Cameras</p><p className="text-xl font-bold">{active.length}</p></div>
        <div className="card p-3"><p className="text-xs text-slate-500">Online</p><p className="text-xl font-bold text-green-700">{active.length - offline.length}</p></div>
        <div className="card p-3"><p className="text-xs text-slate-500">Offline</p><p className={`text-xl font-bold ${offline.length ? 'text-red-600' : 'text-slate-400'}`} data-testid="cameras-offline">{offline.length}</p></div>
      </div>
      {cams.length === 0 && (
        <div className="card"><EmptyState icon={Cctv} title="No Cameras Yet" text="Add one, or import the cameras already on a face-model server below."
          action={<button className="btn-primary" onClick={() => setEditing({})}><Plus size={16} /> Add Camera</button>} /></div>
      )}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {cams.map((c) => (
          <div key={c.id} className={`card p-4 space-y-2 ${c.is_active ? '' : 'is-off'}`} data-testid={`camera-${c.id}`}>
            <div className="flex items-start gap-2">
              <div className="flex-1 min-w-0 [overflow-wrap:anywhere]">
                <p className="font-semibold text-slate-900">{c.name}</p>
                <p className="text-xs text-slate-500">{c.location || 'No site'} · {c.direction_label} · {c.server}</p>
              </div>
              <div className="flex flex-col items-end gap-1">
                <CameraBadge status={c.status} fallback={c.state} />
                {c.offline_since && <Pill>Offline since {localTime(c.offline_since)}</Pill>}
              </div>
            </div>
            <p className="text-xs text-slate-500 [overflow-wrap:anywhere]">Last picture {ago(c.last_frame_at)} · {c.today} punch(es) today{c.people_now.length ? ` · in view: ${c.people_now.join(', ')}` : ''}</p>
            {c.is_active && (
              <CameraProblem status={c.status} lastFrameAt={c.last_frame_at} nextTryAt={c.next_try_at}
                canRetry={!!c.model_camera_id && !['server_down', 'missing'].includes(c.status?.code)}
                onRetry={() => retry.mutate(c.id)} retrying={retry.isPending && retry.variables === c.id} sameAs={c.same_as} />
            )}
            {peek === c.id && <Snapshot id={c.id} />}
            <div className="flex flex-wrap gap-1">
              <button className="btn-secondary text-xs" onClick={() => setPeek(peek === c.id ? null : c.id)}><ImageIcon size={13} /> {peek === c.id ? 'Hide' : 'Picture'}</button>
              <button className="btn-secondary text-xs" aria-label={`Edit ${c.name}`} onClick={() => setEditing(c)}><Pencil size={13} /> Edit</button>
              <span className="flex-1" />
              <button className="p-1.5 text-slate-400 hover:text-red-600" aria-label={`Remove ${c.name}`}
                onClick={() => { if (window.confirm(`Remove the camera ${c.name}? Its outage history goes with it; past punches stay.`)) remove.mutate(c.id) }}><Trash2 size={14} /></button>
            </div>
          </div>
        ))}
      </div>
      <form className="card p-4 grid gap-3 md:grid-cols-[1fr_1fr_auto] items-start" noValidate data-testid="camera-import"
        onSubmit={(e) => { e.preventDefault(); if (!imp.location_id) { setImpErr('Choose the site'); focusFirstError(); return } importCams.mutate() }}>
        <div><label className="label" htmlFor="imp-server">Import the cameras of</label>
          <select id="imp-server" className="input" value={imp.server_id} onChange={(e) => setImp({ ...imp, server_id: e.target.value })}>
            {servers.map((s) => <option key={s.id ?? 'default'} value={s.id ?? ''}>{s.name}</option>)}</select></div>
        <div><label className="label label-req" htmlFor="imp-site">To the site</label>
          <select id="imp-site" className="input" value={imp.location_id} onChange={(e) => { setImp({ ...imp, location_id: e.target.value }); setImpErr('') }} {...invalidProps('imp-site', impErr)}>
            <option value="">Select…</option>{sites.filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          <Msg id="imp-site" text={impErr} /></div>
        <button className="btn-secondary md:mt-6" disabled={importCams.isPending}><Download size={15} /> Import</button>
      </form>
      {editing && <CameraModal camera={editing.id ? editing : null} onClose={() => setEditing(null)} />}
    </div>
  )
}

/* ─────────────────────────────── Face-model servers */
function Servers() {
  const qc = useQueryClient()
  const { data: servers = [], isLoading } = useServers()
  const { data: sites = [] } = useSites()
  const [form, setForm] = useState({ name: '', url: '', api_key: '' })
  const [secret, setSecret] = useState(null)
  const [errors, setErrors] = useState({})
  const setF = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((er) => ({ ...er, [k]: undefined })) }
  const add = useMutation({
    mutationFn: (b) => api.post('/api/devices/servers', b).then((r) => r.data),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ['face-servers'] }); setSecret(s); setForm({ name: '', url: '', api_key: '' }) },
    onError: (e) => { const r = splitErrors(e, ['name', 'url', 'api_key'], 'Could not add the server'); setErrors(r.fields); toast.error(r.toast); focusFirstError() },
  })
  const rotate = useMutation({ mutationFn: (id) => api.post(`/api/devices/servers/${id}/secret`).then((r) => r.data), onSuccess: setSecret,
    onError: (e) => toast.error(errorText(e, 'Could not make a new secret')) })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, {
      name: { required: true, label: 'Name', min: 2, max: 100 },
      url: { required: true, label: 'Address', min: 8, max: 300 },
      api_key: { max: 200 },
    })
    if (!errs.url && !SRV_URL.test(form.url.trim())) errs.url = 'The server address starts with http:// or https://'
    if (Object.keys(errs).length) { setErrors(errs); focusFirstError(); return }
    add.mutate({ ...form, name: form.name.trim(), url: form.url.trim(), api_key: form.api_key || null })
  }
  if (isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">One face-model server (a GPU computer running the Attendence face model) per plant. Each has its own webhook secret, which goes in that server's <code>ATTENDANCE_WEBHOOK_SECRET</code>.</p>
      <div className="card divide-y divide-slate-100">
        {servers.map((s) => (
          <div key={s.id ?? 'default'} className="flex flex-wrap items-center gap-3 p-4" data-testid={`server-${s.id ?? 'default'}`}>
            <Server size={18} className="text-brand-600" />
            <div className="flex-1 min-w-0 [overflow-wrap:anywhere]"><p className="font-medium text-slate-900">{s.name}</p>
              <p className="text-xs text-slate-500 font-mono">{s.url || 'no address set'}</p>
              {s.location_ids?.length > 0 && <p className="text-xs text-slate-500">Sites: {sites.filter((x) => s.location_ids.includes(x.id)).map((x) => x.name).join(', ')}</p>}
              {s.last_error && <p className="text-xs text-red-600">{s.last_error}</p>}</div>
            {s.default ? <span className="text-xs text-slate-400">Face Attendance page settings</span>
              : <>{s.online === false ? <Pill>Offline</Pill> : s.online ? <Pill ok>Online</Pill> : <Pill warn>Not checked</Pill>}
                <button className="btn-secondary text-xs" disabled={rotate.isPending}
                  onClick={() => { if (window.confirm(`Make a new secret for ${s.name}? The old one stops at once: ${s.name}'s cameras stop punching until the new one is in its .env.`)) rotate.mutate(s.id) }}>New Secret</button></>}
          </div>
        ))}
      </div>
      {secret?.webhook_secret && (
        <div className="rounded-lg border border-blue-200 bg-blue-50 p-3 text-sm text-blue-900 space-y-1" data-testid="server-secret">
          <p>Put this in <b>{secret.name}</b>'s <code>.env</code> as <code>ATTENDANCE_WEBHOOK_SECRET</code>. It is shown only now.</p>
          <div className="flex flex-wrap items-center gap-2"><code className="flex-1 min-w-0 break-all bg-white px-2 py-1 rounded">{secret.webhook_secret}</code>
            <button className="btn-secondary text-xs" onClick={() => { navigator.clipboard?.writeText(secret.webhook_secret); toast.success('Copied') }}><Copy size={13} /> Copy</button></div>
        </div>
      )}
      <form className="card p-4 grid gap-3 md:grid-cols-[1fr_2fr_1fr_auto] items-start" noValidate onSubmit={submit} data-testid="server-form">
        <div><label className="label label-req" htmlFor="srv-name">Name</label><input id="srv-name" className="input" maxLength={100} placeholder="Pune plant" value={form.name} onChange={(e) => setF('name', e.target.value)} {...invalidProps('srv-name', errors.name)} /><Msg id="srv-name" text={errors.name} /></div>
        <div><label className="label label-req" htmlFor="srv-url">Address</label><input id="srv-url" className="input font-mono text-xs" maxLength={300} inputMode="url" placeholder="http://192.168.1.50:8000" value={form.url} onChange={(e) => setF('url', e.target.value)} {...invalidProps('srv-url', errors.url)} /><Msg id="srv-url" text={errors.url} /></div>
        <div><label className="label" htmlFor="srv-key">API key</label><input id="srv-key" className="input" type="password" maxLength={200} autoComplete="new-password" value={form.api_key} onChange={(e) => setF('api_key', e.target.value)} {...invalidProps('srv-key', errors.api_key)} /><Msg id="srv-key" text={errors.api_key} /></div>
        <button className="btn-primary md:mt-6" disabled={add.isPending}>{add.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} Add</button>
      </form>
    </div>
  )
}

/* ─────────────────────────────── Biometric machines */
function Machines() {
  const qc = useQueryClient()
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['machines'], queryFn: () => api.get('/api/devices/biometric').then((r) => r.data), refetchInterval: 15000 })
  const { data: sites = [] } = useSites()
  const [draft, setDraft] = useState({})
  const [result, setResult] = useState(null)
  const save = useMutation({
    mutationFn: ({ id, body }) => api.put(`/api/devices/biometric/${id}`, body).then((r) => r.data),
    onSuccess: (m) => { qc.invalidateQueries({ queryKey: ['machines'] }); toast.success(`${m.name || m.serial} saved`) },
    onError: (e) => toast.error(errorText(e, 'Could not save the machine')),
  })
  const upload = async (file) => {
    if (!file) return
    if (file.size >= 5 * 1024 * 1024) { toast.error('The file must be under 5 MB'); return }
    const fd = new FormData()
    fd.append('file', file)
    try { const r = await api.post('/api/devices/biometric/import', fd); setResult(r.data); toast.success(`${r.data.recorded} punch(es) imported`) }
    catch (e) { toast.error(errorText(e, 'Could not import the punches')) }
  }
  if (isLoading) return <LoadingSpinner />
  const d = (m) => draft[m.id] || { name: m.name || '', location_id: m.location_id ? String(m.location_id) : '', direction: m.direction }
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">ZKTeco / eSSL machines and turnstiles push their punches by themselves: set the machine's <b>ADMS / Cloud server</b> to this HRMS's address (path <code>/iclock</code>). A new machine shows here waiting: give it a site and turn it on, and it sends its punches. Each employee needs their <b>device user ID</b> (Employees page).</p>
      {rows.length === 0 ? (
        <div className="card"><EmptyState icon={Fingerprint} title="No Machines Yet" text="No machine has contacted HRMS yet. Point its ADMS / Cloud server here and it shows up, waiting." /></div>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-full sm:min-w-[760px] text-sm" data-testid="machines-table">
            <thead className="table-head"><tr>{['Serial', 'Name', 'Site', 'Direction', 'Status', ''].map((h) => <th key={h} className="px-3 py-2 text-left font-medium">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((m) => {
                const v = d(m)
                const set = (k, val) => setDraft({ ...draft, [m.id]: { ...v, [k]: val } })
                return (
                  <tr key={m.id} data-testid={`machine-${m.serial}`}>
                    <td className="px-3 py-2 font-mono text-xs">{m.serial}</td>
                    <td className="px-3 py-2"><input id={`machine-name-${m.id}`} aria-label={`Name of ${m.serial}`} className="input py-1" maxLength={100} value={v.name} onChange={(e) => set('name', e.target.value)} /></td>
                    <td className="px-3 py-2"><select aria-label={`Site of ${m.serial}`} className="input py-1" value={v.location_id} onChange={(e) => set('location_id', e.target.value)}>
                      <option value="">—</option>{sites.filter((s) => s.is_active).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></td>
                    <td className="px-3 py-2"><select aria-label={`Direction of ${m.serial}`} className="input py-1" value={v.direction} onChange={(e) => set('direction', e.target.value)}>
                      {DIRECTIONS.map(([x, l]) => <option key={x} value={x}>{l}</option>)}</select></td>
                    <td className="px-3 py-2 text-xs">{!m.is_active ? <Pill warn>Waiting{m.info?.waiting_punches ? ` · ${m.info.waiting_punches} punch(es)` : ''}</Pill> : m.offline_since ? <Pill>Offline</Pill> : <Pill ok>Online</Pill>}
                      <span className="block text-slate-400 mt-0.5">last contact {ago(m.last_seen_at)}{m.last_ip ? ` · ${m.last_ip}` : ''}</span></td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      <button className="btn-secondary text-xs mr-1" disabled={save.isPending} onClick={() => {
                        // a name can be changed, not cleared
                        if (m.name && !v.name.trim()) { toast.error(`Give ${m.serial} a name`); document.getElementById(`machine-name-${m.id}`)?.focus(); return }
                        save.mutate({ id: m.id, body: { ...(v.name.trim() ? { name: v.name.trim() } : {}), location_id: v.location_id ? Number(v.location_id) : null, direction: v.direction } })
                      }}>Save</button>
                      <button className={m.is_active ? 'btn-secondary text-xs' : 'btn-primary text-xs'} aria-label={`${m.is_active ? 'Turn off' : 'Turn on'} ${m.serial}`}
                        onClick={() => save.mutate({ id: m.id, body: { is_active: !m.is_active, ...(v.location_id ? { location_id: Number(v.location_id) } : {}), direction: v.direction } })}>{m.is_active ? 'Turn Off' : <><Check size={13} /> Turn On</>}</button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      <div className="card p-4 space-y-2">
        <h3 className="font-medium text-slate-900">Import Punches from a File</h3>
        <p className="text-xs text-slate-500">For machines that can't push: a CSV with a user id column (e.g. "User ID" or "Employee Code") and a time column (e.g. "DateTime" or "LogDate"), optionally a direction (in / out).</p>
        <label className="btn-secondary text-xs cursor-pointer w-fit"><Upload size={13} /> Choose CSV<input type="file" accept=".csv,text/csv" className="hidden" data-testid="punch-csv" onChange={(e) => upload(e.target.files?.[0])} /></label>
        {result && <div className="text-xs text-slate-600" data-testid="import-result">{result.recorded} of {result.rows} recorded.{result.skipped.length > 0 && <ul className="list-disc pl-4 mt-1">{result.skipped.map((s) => <li key={s}>{s}</li>)}</ul>}</div>}
      </div>
    </div>
  )
}

/* ─────────────────────────────── Not matched */
function UnmatchedPhoto({ id }) {
  const [src, setSrc] = useState(null)
  useEffect(() => {
    let url
    api.get(`/api/devices/unmatched/${id}/photo`, { responseType: 'blob' }).then((r) => { url = URL.createObjectURL(r.data); setSrc(url) }).catch(() => setSrc(''))
    return () => { if (url) URL.revokeObjectURL(url) }
  }, [id])
  return src ? <img src={src} alt="Face" className="h-16 w-16 rounded object-cover" /> : <div className="h-16 w-16 rounded bg-slate-100" />
}

function Unmatched() {
  const qc = useQueryClient()
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['unmatched'], queryFn: () => api.get('/api/devices/unmatched').then((r) => r.data) })
  const [pick, setPick] = useState({})
  const refresh = () => qc.invalidateQueries({ queryKey: ['unmatched'] })
  const link = useMutation({
    mutationFn: ({ id, employee_id }) => api.post(`/api/devices/unmatched/${id}/link`, { employee_id }).then((r) => r.data),
    onSuccess: (r) => { refresh(); toast.success(`Linked: ${r.recorded} punch(es) recorded`) },
    onError: (e) => toast.error(errorText(e, 'Could not link the face')),
  })
  const ignore = useMutation({ mutationFn: (id) => api.post(`/api/devices/unmatched/${id}/ignore`), onSuccess: refresh,
    onError: (e) => toast.error(errorText(e, 'Could not ignore it')) })
  if (isLoading) return <LoadingSpinner />
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">A face the camera knew, whose e-mail is no employee's. Link it to the right employee: its punches are recorded, and from then on that face is them. Or ignore it (a visitor, a test).</p>
      {rows.length === 0 ? <div className="card"><EmptyState icon={UserX} title="Nothing Waiting" text="A face a camera knows but no employee has shows here to be linked." /></div> : (
        <div className="card divide-y divide-slate-100" data-testid="unmatched-list">
          {rows.map((u) => (
            <div key={u.id} className="flex flex-wrap items-center gap-3 p-3">
              {u.has_photo ? <UnmatchedPhoto id={u.id} /> : <div className="h-16 w-16 rounded bg-slate-100 flex items-center justify-center"><UserX size={18} className="text-slate-400" /></div>}
              <div className="flex-1 min-w-0 text-sm [overflow-wrap:anywhere]"><p className="font-medium text-slate-900">{u.name || u.email}</p>
                <p className="text-xs text-slate-500">{u.email} · {u.camera || 'a camera'} · {localTime(u.seen_at)}</p></div>
              <EmployeePick aria-label={`Employee for ${u.email}`} className="input py-1 w-full sm:w-56" value={pick[u.id] || ''} onChange={(e) => setPick({ ...pick, [u.id]: e.target.value })}
                placeholder="Link to…" optionLabel={(p) => p.name} searchClassName="input py-1 w-full sm:w-56 text-sm" searchLabel={`Search people for ${u.email}`} />
              <button className="btn-primary text-xs" disabled={!pick[u.id] || link.isPending} onClick={() => link.mutate({ id: u.id, employee_id: Number(pick[u.id]) })}>Link</button>
              <button className="btn-secondary text-xs" disabled={ignore.isPending} onClick={() => ignore.mutate(u.id)}>Ignore</button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

/* ─────────────────────────────── Outages */
function Outages() {
  const [day, setDay] = useState(() => new Date().toLocaleDateString('en-CA'))
  const { data: rows = [], isLoading } = useQuery({ queryKey: ['outages', day], queryFn: () => api.get(`/api/devices/outages?day=${day}`).then((r) => r.data) })
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2"><span className="text-sm text-slate-500">Day</span><input type="date" aria-label="Day" className="input w-44 py-1" value={day} onChange={(e) => setDay(e.target.value)} /></div>
      {isLoading ? <LoadingSpinner /> : rows.length === 0 ? <div className="card"><EmptyState icon={CameraOff} title="No Outages" text="No camera or machine was offline that day." compact /></div> : (
        <div className="card divide-y divide-slate-100" data-testid="outages-list">
          {rows.map((o) => (
            <div key={o.id} className="flex flex-wrap items-center gap-3 p-3 text-sm"><CameraOff size={16} className="text-red-500 shrink-0" />
              <span className="flex-1 min-w-0 [overflow-wrap:anywhere]"><b>{o.name}</b> ({o.kind === 'camera' ? 'camera' : 'biometric'}) · {localTime(o.started_at)} → {o.ended_at ? localTime(o.ended_at) : <b className="text-red-600">still offline</b>}</span>
              <span className="text-xs text-slate-500">{o.reason}</span></div>
          ))}
        </div>
      )}
    </div>
  )
}

/* Attendance devices (Phase 7 A): CCTV first, then biometric machines. */
export default function Devices() {
  const [params, setParams] = useSearchParams()
  const { data: scope } = useQuery({ queryKey: ['org-scope'], queryFn: () => api.get('/api/org/scope').then((r) => r.data) })
  const tabs = [['cameras', 'Cameras', Cctv], ...(scope?.group_hr ? [['servers', 'Face Servers', Server]] : []),
    ['biometric', 'Biometric Machines', Fingerprint], ['unmatched', 'Not Matched', UserX], ['outages', 'Outages', CameraOff]]
  const tab = tabs.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'cameras'
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><Cctv size={22} className="text-brand-600" /> Devices</h1>
        <p className="text-sm text-slate-500 mt-0.5">Where attendance comes from: IP cameras first, then biometric machines and turnstiles.</p>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist">
        {tabs.map(([key, label, Icon]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setParams({ tab: key })}
            className={`flex shrink-0 items-center gap-1.5 px-3 py-2 text-sm font-medium border-b-2 -mb-px whitespace-nowrap ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500'}`}>
            <Icon size={15} /> {label}
          </button>
        ))}
      </div>
      {tab === 'cameras' && <Cameras />}
      {tab === 'servers' && <Servers />}
      {tab === 'biometric' && <Machines />}
      {tab === 'unmatched' && <Unmatched />}
      {tab === 'outages' && <Outages />}
    </div>
  )
}
