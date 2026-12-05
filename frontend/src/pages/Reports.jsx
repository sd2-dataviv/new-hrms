import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { FileSpreadsheet, Plus, Send, Download, Loader2, Trash2, Megaphone, Pause, Play, Newspaper } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import { errorText } from '../services/errors'

const FREQ = { daily: 'Daily (yesterday)', weekly: 'Weekly (last Mon–Sun, on Mondays)', monthly: 'Monthly (last month, on the 1st)' }
const STATUS = {
  emailed: ['E-mailed', 'bg-green-100 text-green-700'],
  not_emailed: ['Not e-mailed', 'bg-amber-100 text-amber-700'],
  failed: ['Failed', 'bg-red-100 text-red-700'],
}
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`

async function saveBlob(path) {
  const r = await api.get(path, { responseType: 'blob' })
  const url = URL.createObjectURL(r.data)
  const a = document.createElement('a')
  a.href = url
  a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || 'timesheet.xlsx'
  a.click()
  URL.revokeObjectURL(url)
}

/* Everyone / a site / a department / an agency */
function ScopePicker({ value, onChange }) {
  const { data: locations = [] } = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const { data: departments = [] } = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data.departments) })
  const { data: agencies = [] } = useQuery({ queryKey: ['agencies'], queryFn: () => api.get('/api/agencies').then((r) => r.data) })
  const set = (patch) => onChange({ ...value, ...patch })
  return (
    <div className="grid grid-cols-2 gap-2">
      <div>
        <label className="label" htmlFor="rp-scope">Who</label>
        <select id="rp-scope" className="input" value={value.scope} onChange={(e) => set({ scope: e.target.value, scope_id: '', scope_value: '' })}>
          <option value="all">Everyone</option><option value="location">A site</option>
          <option value="department">A department</option><option value="agency">An agency</option>
        </select>
      </div>
      {value.scope !== 'all' && (
        <div>
          <label className="label" htmlFor="rp-scope-of">{value.scope === 'location' ? 'Site' : value.scope === 'department' ? 'Department' : 'Agency'}</label>
          {value.scope === 'department' ? (
            <select id="rp-scope-of" className="input" required value={value.scope_value} onChange={(e) => set({ scope_value: e.target.value })}>
              <option value="">Choose…</option>
              {departments.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
            </select>
          ) : (
            <select id="rp-scope-of" className="input" required value={value.scope_id} onChange={(e) => set({ scope_id: e.target.value })}>
              <option value="">Choose…</option>
              {(value.scope === 'location' ? locations.filter((l) => l.is_active) : agencies.filter((a) => a.is_active))
                .map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
          )}
        </div>
      )}
    </div>
  )
}

const scopeBody = (v) => ({ scope: v.scope, scope_id: v.scope_id ? Number(v.scope_id) : null, scope_value: v.scope_value || null })

function ScheduleForm({ onDone }) {
  const qc = useQueryClient()
  const [form, setForm] = useState({ name: '', frequency: 'weekly', send_time: '08:00', recipients: '', scope: 'all', scope_id: '', scope_value: '' })
  const add = useMutation({
    mutationFn: (body) => api.post('/api/reports/schedules', body).then((r) => r.data),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ['report-schedules'] }); toast.success(`${s.name} scheduled`); onDone() },
    onError: (e) => toast.error(errorText(e, 'Could not save the schedule')),
  })
  const submit = (e) => {
    e.preventDefault()
    add.mutate({ name: form.name.trim(), frequency: form.frequency, send_time: form.send_time,
      recipients: form.recipients.split(/[\s,;]+/).filter(Boolean), ...scopeBody(form) })
  }
  return (
    <form onSubmit={submit} className="card p-4 grid gap-3 md:grid-cols-2" data-testid="schedule-form">
      <div><label className="label" htmlFor="rs-name">Report name</label>
        <input id="rs-name" className="input" required minLength={2} placeholder="e.g. Weekly timesheet – HQ" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
      <div className="grid grid-cols-[1fr_7rem] gap-2">
        <div><label className="label" htmlFor="rs-freq">How often</label>
          <select id="rs-freq" className="input" value={form.frequency} onChange={(e) => setForm({ ...form, frequency: e.target.value })}>
            {Object.entries(FREQ).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select></div>
        <div><label className="label" htmlFor="rs-time">At</label>
          <input id="rs-time" type="time" className="input" value={form.send_time} onChange={(e) => setForm({ ...form, send_time: e.target.value })} /></div>
      </div>
      <div><label className="label" htmlFor="rs-to">E-mail to <span className="font-normal text-slate-400">(commas or spaces)</span></label>
        <input id="rs-to" className="input" placeholder="hr@company.com, ops@company.com" value={form.recipients} onChange={(e) => setForm({ ...form, recipients: e.target.value })} /></div>
      <ScopePicker value={form} onChange={setForm} />
      <div className="md:col-span-2 flex justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={onDone}>Cancel</button>
        <button type="submit" className="btn-primary" disabled={add.isPending}>{add.isPending && <Loader2 size={15} className="animate-spin" />} Save schedule</button>
      </div>
    </form>
  )
}

function Schedules() {
  const qc = useQueryClient()
  const [adding, setAdding] = useState(false)
  const { data: schedules = [], isLoading } = useQuery({
    queryKey: ['report-schedules'], queryFn: () => api.get('/api/reports/schedules').then((r) => r.data),
  })
  const refresh = () => { qc.invalidateQueries({ queryKey: ['report-schedules'] }); qc.invalidateQueries({ queryKey: ['report-runs'] }) }
  const runNow = useMutation({
    mutationFn: (id) => api.post(`/api/reports/schedules/${id}/run`).then((r) => r.data),
    onSuccess: (r) => { refresh(); r.status === 'emailed' ? toast.success(`${r.name} sent to ${r.recipients.length}`) : toast(`${r.name} made, not e-mailed: ${r.error}`, { icon: '📄', duration: 6000 }) },
    onError: (e) => toast.error(errorText(e, 'Could not make the report')),
  })
  const toggle = useMutation({
    mutationFn: (s) => api.put(`/api/reports/schedules/${s.id}`, { is_active: !s.is_active }).then((r) => r.data),
    onSuccess: refresh,
    onError: (e) => toast.error(errorText(e, 'Could not change it')),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/api/reports/schedules/${id}`),
    onSuccess: () => { refresh(); toast.success('Schedule deleted') },
  })
  return (
    <div className="space-y-3">
      <div className="flex justify-between items-center">
        <p className="text-sm text-slate-500">Each report is an Excel file (Summary, Daily, Exceptions) e-mailed to its recipients. Without e-mail settings (SMTP) it is still made, for you to download under History.</p>
        {!adding && <button className="btn-primary shrink-0" onClick={() => setAdding(true)}><Plus size={16} /> New schedule</button>}
      </div>
      {adding && <ScheduleForm onDone={() => setAdding(false)} />}
      {isLoading ? <LoadingSpinner /> : schedules.length === 0 ? <p className="text-sm text-slate-400">No scheduled reports yet.</p> : (
        <div className="card divide-y divide-slate-100">
          {schedules.map((s) => (
            <div key={s.id} className={`flex flex-wrap items-center gap-3 p-4 ${s.is_active ? '' : 'opacity-60'}`} data-testid={`schedule-${s.id}`}>
              <div className="flex-1 min-w-[14rem]">
                <p className="font-medium text-slate-900">{s.name}{!s.is_active && <span className="ml-2 text-xs text-slate-400">paused</span>}</p>
                <p className="text-xs text-slate-500">{FREQ[s.frequency]} at {s.send_time} · {s.scope === 'all' ? 'Everyone' : s.scope} · {s.recipients.length ? s.recipients.join(', ') : 'no recipients'}{s.last_run_on ? ` · last ${s.last_run_on}` : ''}</p>
              </div>
              <button className="btn-secondary text-xs" onClick={() => runNow.mutate(s.id)} disabled={runNow.isPending} aria-label={`Send ${s.name} now`}>
                {runNow.isPending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />} Send now
              </button>
              <button className="p-1.5 rounded-md text-slate-400 hover:bg-slate-100" onClick={() => toggle.mutate(s)} aria-label={s.is_active ? `Pause ${s.name}` : `Resume ${s.name}`}>
                {s.is_active ? <Pause size={15} /> : <Play size={15} />}
              </button>
              <button className="p-1.5 rounded-md text-slate-400 hover:text-red-600 hover:bg-red-50" onClick={() => remove.mutate(s.id)} aria-label={`Delete ${s.name}`}><Trash2 size={15} /></button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

function History() {
  const { data: runs = [], isLoading } = useQuery({ queryKey: ['report-runs'], queryFn: () => api.get('/api/reports/runs').then((r) => r.data) })
  if (isLoading) return <LoadingSpinner />
  if (!runs.length) return <p className="text-sm text-slate-400">No reports made yet.</p>
  return (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm min-w-[720px]" data-testid="report-runs">
        <thead className="table-head"><tr>{['Made', 'Report', 'Period', 'Who', 'Status', ''].map((h) => <th key={h} className="px-4 py-3 text-left font-medium">{h}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100">
          {runs.map((r) => {
            const [label, tone] = STATUS[r.status] || [r.status, 'bg-slate-100']
            return (
              <tr key={r.id}>
                <td className="px-4 py-3 text-slate-500">{new Date(r.created_at).toLocaleString()}</td>
                <td className="px-4 py-3 font-medium text-slate-900">{r.name}</td>
                <td className="px-4 py-3">{r.start === r.end ? r.start : `${r.start} – ${r.end}`}</td>
                <td className="px-4 py-3 text-slate-600">{r.scope}</td>
                <td className="px-4 py-3"><span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`} title={r.error || ''}>{label}</span></td>
                <td className="px-4 py-3 text-right">
                  <button className="btn-secondary text-xs" onClick={() => saveBlob(`/api/reports/runs/${r.id}/download`)} aria-label={`Download ${r.filename}`}><Download size={14} /> Excel</button>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function DownloadAny() {
  const today = new Date()
  const [form, setForm] = useState({ start: iso(new Date(today.getFullYear(), today.getMonth(), 1)), end: iso(today), scope: 'all', scope_id: '', scope_value: '' })
  const dl = useMutation({
    mutationFn: () => {
      const b = scopeBody(form)
      const q = new URLSearchParams({ start: form.start, end: form.end, scope: b.scope, ...(b.scope_id ? { scope_id: b.scope_id } : {}), ...(b.scope_value ? { scope_value: b.scope_value } : {}) })
      return saveBlob(`/api/reports/timesheet.xlsx?${q}`)
    },
    onError: async (e) => {
      let msg = 'Could not make the file'
      try { msg = JSON.parse(await e.response.data.text()).detail || msg } catch { /* not JSON */ }
      toast.error(msg)
    },
  })
  return (
    <div className="card p-4 grid gap-3 md:grid-cols-[1fr_1fr_2fr_auto] items-end" data-testid="download-any">
      <div><label className="label" htmlFor="dl-start">From</label><input id="dl-start" type="date" className="input" value={form.start} onChange={(e) => setForm({ ...form, start: e.target.value })} /></div>
      <div><label className="label" htmlFor="dl-end">To</label><input id="dl-end" type="date" className="input" value={form.end} onChange={(e) => setForm({ ...form, end: e.target.value })} /></div>
      <ScopePicker value={form} onChange={setForm} />
      <button className="btn-primary" onClick={() => dl.mutate()} disabled={dl.isPending}>{dl.isPending ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Download</button>
    </div>
  )
}

function Broadcast() {
  const [form, setForm] = useState({ title: '', message: '', scope: 'all', scope_id: '', scope_value: '', email_copy: false })
  const send = useMutation({
    mutationFn: () => api.post('/api/notifications', {
      title: form.title.trim(), message: form.message.trim() || null, category: 'announcement',
      department: form.scope === 'department' ? form.scope_value : null,
      location_id: form.scope === 'location' && form.scope_id ? Number(form.scope_id) : null,
      email_copy: form.email_copy,
    }).then((r) => r.data),
    onSuccess: (r) => {
      toast.success(`Sent to ${r.sent} ${r.sent === 1 ? 'person' : 'people'}${form.email_copy ? `, ${r.emailed} e-mailed` : ''}`)
      setForm({ ...form, title: '', message: '' })
    },
    onError: (e) => toast.error(errorText(e, 'Could not send')),
  })
  return (
    <div className="space-y-4 max-w-2xl">
    {/* Phase 16 B: announcements are written in the company feed (read count, photo, pinned, WhatsApp) */}
    <div className="card p-4 flex flex-col sm:flex-row sm:items-center gap-3 border-brand-200 bg-brand-50/40" data-testid="broadcast-feed">
      <Newspaper size={20} className="text-brand-600 shrink-0" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-slate-900">Announcements are now in the company feed</p>
        <p className="text-sm text-slate-600">Choose who sees it, add a photo, pin it, send it on WhatsApp too, and see how many have read it.</p>
      </div>
      <Link to="/feed?compose=1" className="btn-primary min-h-11 sm:min-h-0 justify-center" data-testid="broadcast-to-feed">
        <Megaphone size={15} aria-hidden="true" /> Write an announcement
      </Link>
    </div>
    <form className="card p-4 space-y-3" data-testid="broadcast-form" onSubmit={(e) => { e.preventDefault(); send.mutate() }}>
      <p className="text-sm text-slate-500">Or a plain notification: in everyone's notification bell (or one department's, or one site's), with an optional e-mail copy. It is not in the feed.</p>
      <div><label className="label" htmlFor="bc-title">Title</label>
        <input id="bc-title" className="input" required maxLength={200} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></div>
      <div><label className="label" htmlFor="bc-message">Message</label>
        <textarea id="bc-message" className="input" rows={3} value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} /></div>
      <div className="grid grid-cols-2 gap-2">
        <div>
          <label className="label" htmlFor="bc-scope">To</label>
          <select id="bc-scope" className="input" value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value, scope_id: '', scope_value: '' })}>
            <option value="all">Everyone</option><option value="location">A site</option><option value="department">A department</option>
          </select>
        </div>
        {form.scope !== 'all' && <BroadcastTarget form={form} setForm={setForm} />}
      </div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.email_copy} onChange={(e) => setForm({ ...form, email_copy: e.target.checked })} /> Also e-mail it (when e-mail is set up)</label>
      <button type="submit" className="btn-primary" disabled={send.isPending}>{send.isPending ? <Loader2 size={15} className="animate-spin" /> : <Megaphone size={15} />} Broadcast</button>
    </form>
    </div>
  )
}

function BroadcastTarget({ form, setForm }) {
  const { data: locations = [] } = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const { data: departments = [] } = useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data.departments) })
  return (
    <div>
      <label className="label" htmlFor="bc-target">{form.scope === 'location' ? 'Site' : 'Department'}</label>
      {form.scope === 'location' ? (
        <select id="bc-target" className="input" required value={form.scope_id} onChange={(e) => setForm({ ...form, scope_id: e.target.value })}>
          <option value="">Choose…</option>{locations.filter((l) => l.is_active).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </select>
      ) : (
        <select id="bc-target" className="input" required value={form.scope_value} onChange={(e) => setForm({ ...form, scope_value: e.target.value })}>
          <option value="">Choose…</option>{departments.map((d) => <option key={d.id} value={d.name}>{d.name}</option>)}
        </select>
      )}
    </div>
  )
}

/* Timesheet reports and broadcasts (HR Head). */
export default function Reports() {
  const [tab, setTab] = useState('schedules')
  const tabs = [['schedules', 'Scheduled reports'], ['history', 'History'], ['download', 'Download'], ['broadcast', 'Broadcast']]
  return (
    <div className="space-y-5">
      <div>
        <h1 className="page-title flex items-center gap-2"><FileSpreadsheet size={22} className="text-brand-600" /> Reports</h1>
        <p className="text-sm text-slate-500 mt-0.5">Timesheet reports by e-mail, as Excel files, and announcements to staff.</p>
        <Link to="/report-builder" className="btn-secondary text-sm mt-2 min-h-11 sm:min-h-0" data-testid="reports-to-builder"><FileSpreadsheet size={15} aria-hidden="true" /> Report builder: make your own</Link>
      </div>
      <div className="flex gap-1 border-b border-slate-200 overflow-x-auto overflow-y-hidden" role="tablist">
        {tabs.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
            className={`px-3 sm:px-4 py-2 min-h-11 sm:min-h-0 text-sm font-medium border-b-2 -mb-px whitespace-nowrap shrink-0 ${tab === key ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'schedules' && <Schedules />}
      {tab === 'history' && <History />}
      {tab === 'download' && <DownloadAny />}
      {tab === 'broadcast' && <Broadcast />}
    </div>
  )
}

