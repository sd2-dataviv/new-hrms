import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import toast from 'react-hot-toast'
import { Plus, Loader2, Download, Trash2, X, Search, BadgeCheck } from 'lucide-react'
import api from '../services/api'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { errorText } from '../services/errors'
import { usePick, useDebounced } from '../components/EmployeePick'
import { downloadPdf } from '../components/esignCommon'

/* Roadmap 34 J: Learning admin (/learning/admin, HR, English): courses, rules (who must take what, when), people
 * (assign, status, cancel, one more attempt), classroom sessions (schedule, attendance sheet, mark), the compliance
 * report with an Excel export, and the settings (the induction-before-work rule per company, off by default). */

const TABS = [['courses', 'Courses'], ['rules', 'Rules'], ['people', 'People'], ['sessions', 'Sessions'], ['report', 'Report'], ['settings', 'Settings']]
const WT = { staff: 'Staff', worker: 'Shop floor', contractor: 'Contractor', intern: 'Intern' }
const STATUS_TONE = { passed: 'text-emerald-700', overdue: 'text-red-700', failed: 'text-amber-700', expired: 'text-stone-500', cancelled: 'text-stone-500' }

const useLists = () => ({
  ents: useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data), retry: false }),
  sites: useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) }),
  depts: useQuery({ queryKey: ['departments'], queryFn: () => api.get('/api/departments').then((r) => r.data) }),
})
const asArr = (d) => (Array.isArray(d) ? d : d?.items || d?.entities || [])

function PeoplePicker({ value, onChange, label = 'People' }) {
  const [q, setQ] = useState('')
  const found = usePick({ q: useDebounced(q) })
  const [names, setNames] = useState({})
  return (
    <div className="space-y-1.5">
      <label className="label" htmlFor="lrn-pp-q">{label}</label>
      <div className="flex flex-wrap gap-1.5">
        {value.map((id) => (
          <span key={id} className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-0.5 text-xs text-brand-800">
            {names[id] || `#${id}`}
            <button type="button" aria-label={`Remove ${names[id] || id}`} onClick={() => onChange(value.filter((x) => x !== id))}><X size={12} /></button>
          </span>
        ))}
      </div>
      <input id="lrn-pp-q" type="search" className="input text-sm" placeholder="Type a name or code" value={q} onChange={(e) => setQ(e.target.value)} />
      {q && (
        <ul className="max-h-48 overflow-auto rounded border border-slate-200 divide-y divide-slate-100">
          {(found.data || []).filter((p) => !value.includes(p.id)).map((p) => (
            <li key={p.id}>
              <button type="button" className="w-full text-start px-2 py-1.5 text-sm hover:bg-slate-50"
                onClick={() => { setNames({ ...names, [p.id]: p.name }); onChange([...value, p.id]) }}>
                {p.name}{p.employee_code ? ` (${p.employee_code})` : ''}{p.department ? ` · ${p.department}` : ''}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Courses() {
  const q = useQuery({ queryKey: ['learning-admin-courses'], queryFn: () => api.get('/api/learning/admin/courses').then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  return (
    <div className="space-y-3">
      <Link to="/learning/admin/courses/new" className="btn-primary" data-testid="lrn-new-course"><Plus size={15} /> New course</Link>
      {!q.data.length ? <p className="text-sm text-slate-500">No courses yet. Make one: safety, POSH, code of conduct, data privacy, product or sales training, onboarding.</p> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-slate-600 text-xs"><tr>
              <th className="text-start p-2">Course</th><th className="text-start p-2">Category</th><th className="p-2">Items / questions</th>
              <th className="p-2">Assigned</th><th className="p-2">Passed</th><th className="p-2">Overdue</th><th className="p-2">Valid</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {q.data.map((c) => (
                <tr key={c.id} className={c.is_active ? '' : 'opacity-60'} data-testid={`lrn-course-${c.id}`}>
                  <td className="p-2"><Link to={`/learning/admin/courses/${c.id}`} className="font-medium text-brand-700 hover:underline">{c.title}</Link>
                    {c.required_before_work && <span className="ms-2 text-[11px] font-semibold text-red-700">Before work</span>}
                    {!c.is_active && <span className="ms-2 text-[11px] text-slate-500">Off</span>}
                    {c.languages.length > 1 && <span className="ms-2 text-[11px] text-slate-500">{c.languages.join(' / ')}</span>}
                  </td>
                  <td className="p-2">{c.category_label}</td>
                  <td className="p-2 text-center">{c.items} / {c.questions}</td>
                  <td className="p-2 text-center">{c.assigned}</td>
                  <td className="p-2 text-center">{c.passed}</td>
                  <td className="p-2 text-center text-red-700">{c.overdue || ''}</td>
                  <td className="p-2 text-center">{c.validity_months ? `${c.validity_months} mo` : 'Always'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

const blankRule = () => ({ course_id: '', who: 'new_joiners', entity_ids: [], location_ids: [], department_ids: [], designations: '', worker_types: [], due_days: 7, starts_on: '', repeat: true, is_active: true })

function Multi({ id, label, options, value, onChange }) {
  return (
    <div>
      <label className="label" htmlFor={id}>{label} <span className="font-normal text-slate-400">(none: all)</span></label>
      <select id={id} multiple className="input min-h-[5rem]" value={value.map(String)} onChange={(e) => onChange([...e.target.selectedOptions].map((o) => Number(o.value)))}>
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
    </div>
  )
}

function Rules() {
  const qc = useQueryClient()
  const { ents, sites, depts } = useLists()
  const courses = useQuery({ queryKey: ['learning-admin-courses'], queryFn: () => api.get('/api/learning/admin/courses').then((r) => r.data) })
  const rules = useQuery({ queryKey: ['learning-rules'], queryFn: () => api.get('/api/learning/admin/rules').then((r) => r.data) })
  const [f, setF] = useState(null)
  const save = useMutation({
    mutationFn: () => {
      const b = { ...f, course_id: Number(f.course_id), due_days: Number(f.due_days), starts_on: f.starts_on || null,
        designations: f.designations.split(',').map((x) => x.trim()).filter(Boolean) }
      delete b.id
      return (f.id ? api.put(`/api/learning/admin/rules/${f.id}`, b) : api.post('/api/learning/admin/rules', b)).then((r) => r.data)
    },
    onSuccess: (d) => { toast.success(`Rule saved: ${d.assigned_now} assigned now`); setF(null); qc.invalidateQueries({ queryKey: ['learning-rules'] }); qc.invalidateQueries({ queryKey: ['learning-admin-courses'] }) },
    onError: (e) => toast.error(errorText(e)),
  })
  const del = useMutation({
    mutationFn: (id) => api.delete(`/api/learning/admin/rules/${id}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['learning-rules'] }),
    onError: (e) => toast.error(errorText(e)),
  })
  const name = (list, id) => asArr(list.data).find((x) => x.id === id)?.name || `#${id}`
  return (
    <div className="space-y-3">
      {!f && <button type="button" className="btn-primary" onClick={() => setF(blankRule())} data-testid="lrn-new-rule"><Plus size={15} /> New rule</button>}
      {f && (
        <form className="card p-4 grid grid-cols-1 sm:grid-cols-2 gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }} data-testid="lrn-rule-form">
          <div>
            <label className="label" htmlFor="lr-course">Course</label>
            <select id="lr-course" className="input" value={f.course_id} onChange={(e) => setF({ ...f, course_id: e.target.value })} disabled={!!f.id}>
              <option value="">Choose a course</option>
              {(courses.data || []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="lr-who">Who</label>
            <select id="lr-who" className="input" value={f.who} onChange={(e) => setF({ ...f, who: e.target.value })}>
              <option value="new_joiners">New joiners (joined from the start day)</option>
              <option value="hr_access">People with HR access</option>
              <option value="everyone">Everyone who fits</option>
            </select>
          </div>
          <Multi id="lr-ent" label="Companies" options={asArr(ents.data)} value={f.entity_ids} onChange={(v) => setF({ ...f, entity_ids: v })} />
          <Multi id="lr-site" label="Sites" options={asArr(sites.data)} value={f.location_ids} onChange={(v) => setF({ ...f, location_ids: v })} />
          <Multi id="lr-dept" label="Departments" options={asArr(depts.data)} value={f.department_ids} onChange={(v) => setF({ ...f, department_ids: v })} />
          <div>
            <label className="label" htmlFor="lr-des">Designations <span className="font-normal text-slate-400">(comma separated; none: all)</span></label>
            <input id="lr-des" className="input" value={f.designations} onChange={(e) => setF({ ...f, designations: e.target.value })} placeholder="Welder, Forklift operator" />
          </div>
          <fieldset>
            <legend className="label">Worker type <span className="font-normal text-slate-400">(none: all)</span></legend>
            {Object.entries(WT).map(([k, l]) => (
              <label key={k} className="me-3 inline-flex items-center gap-1.5 text-sm">
                <input type="checkbox" checked={f.worker_types.includes(k)} onChange={(e) => setF({ ...f, worker_types: e.target.checked ? [...f.worker_types, k] : f.worker_types.filter((x) => x !== k) })} /> {l}
              </label>
            ))}
          </fieldset>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="label" htmlFor="lr-due">Due within (days)</label>
              <input id="lr-due" type="number" min={0} max={365} className="input" value={f.due_days} onChange={(e) => setF({ ...f, due_days: e.target.value })} />
            </div>
            <div>
              <label className="label" htmlFor="lr-start">Starts on</label>
              <input id="lr-start" type="date" className="input" value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} />
            </div>
          </div>
          <p className="text-xs text-slate-400 sm:col-span-2">Due N days after joining, or after the start day for people already here. New joiners get it on their joining day.</p>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.repeat} onChange={(e) => setF({ ...f, repeat: e.target.checked })} /> Assign again when the certificate expires</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} /> Active</label>
          <div className="sm:col-span-2 flex gap-2">
            <button type="submit" className="btn-primary" disabled={save.isPending || !f.course_id}>{save.isPending && <Loader2 size={14} className="animate-spin" />} Save the rule</button>
            <button type="button" className="btn-secondary" onClick={() => setF(null)}>Cancel</button>
          </div>
        </form>
      )}
      {rules.isLoading ? <LoadingSpinner /> : rules.isError ? <LoadError error={rules.error} onRetry={rules.refetch} /> : !rules.data.length ? (
        <p className="text-sm text-slate-500">No rules yet. A rule assigns a course by itself, e.g. the safety induction to every new shop-floor worker.</p>
      ) : (
        <ul className="space-y-2">
          {rules.data.map((r) => (
            <li key={r.id} className={`card p-3 flex flex-wrap items-center gap-2 text-sm ${r.is_active ? '' : 'opacity-60'}`} data-testid={`lrn-rule-${r.id}`}>
              <div className="flex-1 min-w-0">
                <p className="font-medium">{r.course}</p>
                <p className="text-xs text-slate-500">
                  {r.who === 'new_joiners' ? 'New joiners' : r.who === 'hr_access' ? 'People with HR access' : 'Everyone'} · due in {r.due_days} days · from {r.starts_on}
                  {r.entity_ids.length > 0 && ` · ${r.entity_ids.map((x) => name(ents, x)).join(', ')}`}
                  {r.location_ids.length > 0 && ` · ${r.location_ids.map((x) => name(sites, x)).join(', ')}`}
                  {r.department_ids.length > 0 && ` · ${r.department_ids.map((x) => name(depts, x)).join(', ')}`}
                  {r.designations.length > 0 && ` · ${r.designations.join(', ')}`}
                  {r.worker_types.length > 0 && ` · ${r.worker_types.map((w) => WT[w]).join(', ')}`}
                  {r.repeat ? ' · repeats' : ''} · {r.assigned} assigned
                </p>
              </div>
              <button type="button" className="btn-secondary text-xs" onClick={() => setF({ ...r, designations: r.designations.join(', '), starts_on: r.starts_on || '' })}>Edit</button>
              <button type="button" className="p-1.5 text-slate-500 hover:text-red-600" aria-label={`Delete the rule for ${r.course}`} onClick={() => del.mutate(r.id)}><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function People() {
  const qc = useQueryClient()
  const courses = useQuery({ queryKey: ['learning-admin-courses'], queryFn: () => api.get('/api/learning/admin/courses').then((r) => r.data) })
  const [filters, setFilters] = useState({ course_id: '', status: '', q: '' })
  const qd = useDebounced(filters.q)
  const list = useQuery({
    queryKey: ['learning-assignments', filters.course_id, filters.status, qd],
    queryFn: () => api.get('/api/learning/admin/assignments', { params: { course_id: filters.course_id || undefined, status: filters.status || undefined, q: qd || undefined } }).then((r) => r.data),
  })
  const [assign, setAssign] = useState(null)
  const [check, setCheck] = useState('')
  const [checked, setChecked] = useState(null)
  const refresh = () => { qc.invalidateQueries({ queryKey: ['learning-assignments'] }); qc.invalidateQueries({ queryKey: ['learning-admin-courses'] }) }
  const send = useMutation({
    mutationFn: () => api.post('/api/learning/assign', { course_id: Number(assign.course_id), employee_ids: assign.people, due_on: assign.due_on || null }).then((r) => r.data),
    onSuccess: (d) => { toast.success(`Assigned to ${d.assigned}; already had it: ${d.skipped}`); setAssign(null); refresh() },
    onError: (e) => toast.error(errorText(e)),
  })
  const act = useMutation({
    mutationFn: ([id, what]) => api.post(`/api/learning/${what === 'cancel' ? 'admin/' : ''}assignments/${id}/${what}`).then((r) => r.data),
    onSuccess: refresh,
    onError: (e) => toast.error(errorText(e)),
  })
  const lookup = async () => {
    try { setChecked((await api.get(`/api/learning/admin/certificates/${encodeURIComponent(check.trim())}`)).data) } catch (e) { toast.error(errorText(e)) }
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 items-end">
        {!assign && <button type="button" className="btn-primary" onClick={() => setAssign({ course_id: '', people: [], due_on: '' })} data-testid="lrn-assign-open"><Plus size={15} /> Assign a course</button>}
        <div className="ms-auto flex items-end gap-2">
          <div>
            <label className="label" htmlFor="lrn-cert">Check a certificate</label>
            <input id="lrn-cert" className="input text-sm w-44" placeholder="TRN-2026-000123" value={check} onChange={(e) => setCheck(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && check.trim()) lookup() }} />
          </div>
          <button type="button" className="btn-secondary text-sm" onClick={lookup} disabled={!check.trim()}><BadgeCheck size={14} /> Check</button>
        </div>
      </div>
      {checked && (
        <p className={`text-sm ${checked.found && checked.valid ? 'text-emerald-700' : 'text-red-700'}`} role="status" data-testid="lrn-cert-result">
          {checked.found ? `${checked.number}: ${checked.name}, ${checked.course}, completed ${checked.completed_on}, ${checked.valid ? `valid${checked.valid_until ? ` until ${checked.valid_until}` : ''}` : 'expired'}` : `${checked.number}: not found`}
        </p>
      )}
      {assign && (
        <form className="card p-4 space-y-3" onSubmit={(e) => { e.preventDefault(); send.mutate() }}>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="label" htmlFor="la-course">Course</label>
              <select id="la-course" className="input" value={assign.course_id} onChange={(e) => setAssign({ ...assign, course_id: e.target.value })}>
                <option value="">Choose a course</option>
                {(courses.data || []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
              </select>
            </div>
            <div>
              <label className="label" htmlFor="la-due">Due by <span className="font-normal text-slate-400">(empty: in 14 days)</span></label>
              <input id="la-due" type="date" className="input" value={assign.due_on} onChange={(e) => setAssign({ ...assign, due_on: e.target.value })} />
            </div>
          </div>
          <PeoplePicker value={assign.people} onChange={(v) => setAssign({ ...assign, people: v })} />
          <div className="flex gap-2">
            <button type="submit" className="btn-primary" disabled={send.isPending || !assign.course_id || !assign.people.length}>{send.isPending && <Loader2 size={14} className="animate-spin" />} Assign</button>
            <button type="button" className="btn-secondary" onClick={() => setAssign(null)}>Cancel</button>
          </div>
        </form>
      )}
      <div className="flex flex-wrap gap-2">
        <select className="input w-auto text-sm" aria-label="Course" value={filters.course_id} onChange={(e) => setFilters({ ...filters, course_id: e.target.value })}>
          <option value="">All courses</option>
          {(courses.data || []).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
        </select>
        <select className="input w-auto text-sm" aria-label="Status" value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
          <option value="">Any status</option>
          {[['overdue', 'Overdue'], ['expiring', 'Expiring in 30 days'], ['assigned', 'Assigned'], ['in_progress', 'In progress'], ['failed', 'Failed'], ['passed', 'Passed'], ['expired', 'Expired'], ['cancelled', 'Cancelled']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <div className="relative">
          <Search size={14} className="absolute start-2 top-2.5 text-slate-400" aria-hidden="true" />
          <input type="search" className="input text-sm ps-7" placeholder="Name or code" aria-label="Search people" value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} />
        </div>
      </div>
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} /> : !list.data.length ? <p className="text-sm text-slate-500">Nobody here.</p> : (
        <div className="card overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-slate-600 text-xs"><tr>
              <th className="text-start p-2">Person</th><th className="text-start p-2">Course</th><th className="text-start p-2">Status</th>
              <th className="p-2">Due</th><th className="p-2">Score</th><th className="p-2">Valid until</th><th className="p-2">From</th><th className="p-2" />
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {list.data.map((a) => (
                <tr key={a.id} data-testid={`lrn-asg-${a.id}`}>
                  <td className="p-2">{a.name}{a.employee_code ? <span className="text-xs text-slate-400"> {a.employee_code}</span> : null}</td>
                  <td className="p-2">{a.title}</td>
                  <td className={`p-2 ${STATUS_TONE[a.state] || ''}`}>{a.state === 'overdue' ? 'Overdue' : a.status_label}</td>
                  <td className="p-2 text-center">{a.due_on || ''}</td>
                  <td className="p-2 text-center">{a.score ?? ''}</td>
                  <td className="p-2 text-center">{a.valid_until || ''}</td>
                  <td className="p-2 text-center">{a.source_label}</td>
                  <td className="p-2 whitespace-nowrap">
                    {a.certificate_no && <button type="button" className="text-xs text-brand-700 hover:underline me-2" onClick={async () => { const e = await downloadPdf(`/api/learning/assignments/${a.id}/certificate.pdf?lang=en`, `certificate-${a.certificate_no}.pdf`); if (e) toast.error(e) }}>Certificate</button>}
                    {a.status === 'failed' && a.attempts_left === 0 && <button type="button" className="text-xs text-brand-700 hover:underline me-2" onClick={() => act.mutate([a.id, 'retry'])}>One more attempt</button>}
                    {['assigned', 'in_progress', 'failed'].includes(a.status) && <button type="button" className="text-xs text-red-700 hover:underline" onClick={() => act.mutate([a.id, 'cancel'])}>Remove</button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function Sessions() {
  const qc = useQueryClient()
  const { sites } = useLists()
  const courses = useQuery({ queryKey: ['learning-admin-courses'], queryFn: () => api.get('/api/learning/admin/courses').then((r) => r.data) })
  const list = useQuery({ queryKey: ['learning-sessions'], queryFn: () => api.get('/api/learning/admin/sessions').then((r) => r.data) })
  const [f, setF] = useState(null)
  const [trainerQ, setTrainerQ] = useState('')
  const trainers = usePick({ q: useDebounced(trainerQ), enabled: !!f })
  const refresh = () => qc.invalidateQueries({ queryKey: ['learning-sessions'] })
  const save = useMutation({
    mutationFn: () => api.post('/api/learning/admin/sessions', {
      course_id: Number(f.course_id), trainer_id: f.trainer_id ? Number(f.trainer_id) : null, trainer_name: f.trainer_name || null,
      location_id: f.location_id ? Number(f.location_id) : null, venue: f.venue || null, starts_at: f.starts_at, minutes: Number(f.minutes),
      employee_ids: f.people,
    }).then((r) => r.data),
    onSuccess: () => { toast.success('Session scheduled; the people are told'); setF(null); refresh() },
    onError: (e) => toast.error(errorText(e)),
  })
  const [marking, setMarking] = useState(null)
  const mark = useMutation({
    mutationFn: (s) => api.post(`/api/learning/sessions/${s.id}/mark`, { marks: Object.entries(marking.marks).map(([id, m]) => ({ employee_id: Number(id), present: m.present, score: m.score === '' ? null : Number(m.score) })) }).then((r) => r.data),
    onSuccess: (d) => { toast.success(`${d.passed} passed`); setMarking(null); refresh() },
    onError: (e) => toast.error(errorText(e)),
  })
  const cancel = useMutation({ mutationFn: (id) => api.post(`/api/learning/admin/sessions/${id}/cancel`), onSuccess: refresh, onError: (e) => toast.error(errorText(e)) })
  return (
    <div className="space-y-3">
      {!f && <button type="button" className="btn-primary" onClick={() => setF({ course_id: '', trainer_id: '', trainer_name: '', location_id: '', venue: '', starts_at: '', minutes: 60, people: [] })} data-testid="lrn-new-session"><Plus size={15} /> Schedule a session</button>}
      {f && (
        <form className="card p-4 grid grid-cols-1 sm:grid-cols-2 gap-3" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
          <div>
            <label className="label" htmlFor="ls-course">Course</label>
            <select id="ls-course" className="input" value={f.course_id} onChange={(e) => setF({ ...f, course_id: e.target.value })}>
              <option value="">Choose a course</option>
              {(courses.data || []).filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}
            </select>
          </div>
          <div>
            <label className="label" htmlFor="ls-start">Day and time</label>
            <input id="ls-start" type="datetime-local" className="input" value={f.starts_at} onChange={(e) => setF({ ...f, starts_at: e.target.value })} />
          </div>
          <div>
            <label className="label" htmlFor="ls-trainer">Trainer (an employee)</label>
            <select id="ls-trainer" className="input" value={f.trainer_id} onChange={(e) => setF({ ...f, trainer_id: e.target.value })}>
              <option value="">An outside trainer</option>
              {(trainers.data || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <input type="search" className="input mt-1 text-sm" placeholder="Search people" aria-label="Search trainers" value={trainerQ} onChange={(e) => setTrainerQ(e.target.value)} />
            {!f.trainer_id && <input className="input mt-1 text-sm" placeholder="Outside trainer's name" aria-label="Outside trainer's name" value={f.trainer_name} onChange={(e) => setF({ ...f, trainer_name: e.target.value })} />}
          </div>
          <div>
            <label className="label" htmlFor="ls-site">Site</label>
            <select id="ls-site" className="input" value={f.location_id} onChange={(e) => setF({ ...f, location_id: e.target.value })}>
              <option value="">—</option>
              {asArr(sites.data).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
            <input className="input mt-1 text-sm" placeholder="Room / venue" aria-label="Venue" value={f.venue} onChange={(e) => setF({ ...f, venue: e.target.value })} />
          </div>
          <div>
            <label className="label" htmlFor="ls-min">Minutes</label>
            <input id="ls-min" type="number" min={5} className="input" value={f.minutes} onChange={(e) => setF({ ...f, minutes: e.target.value })} />
          </div>
          <div className="sm:col-span-2"><PeoplePicker value={f.people} onChange={(v) => setF({ ...f, people: v })} label="Who attends" /></div>
          <div className="sm:col-span-2 flex gap-2">
            <button type="submit" className="btn-primary" disabled={save.isPending || !f.course_id || !f.starts_at}>{save.isPending && <Loader2 size={14} className="animate-spin" />} Schedule</button>
            <button type="button" className="btn-secondary" onClick={() => setF(null)}>Cancel</button>
          </div>
        </form>
      )}
      {list.isLoading ? <LoadingSpinner /> : list.isError ? <LoadError error={list.error} onRetry={list.refetch} /> : !list.data.length ? (
        <p className="text-sm text-slate-500">No sessions. Classroom sessions are for people without phones: the trainer marks who came, and that counts as passed.</p>
      ) : (
        <ul className="space-y-2">
          {list.data.map((s) => (
            <li key={s.id} className="card p-3 space-y-2 text-sm" data-testid={`lrn-sess-${s.id}`}>
              <div className="flex flex-wrap items-center gap-2">
                <p className="font-medium me-auto">{s.course} · {s.starts_at?.slice(0, 16).replace('T', ' ')} · {s.trainer || '—'}{s.location ? ` · ${s.location}` : ''}{s.venue ? `, ${s.venue}` : ''}</p>
                <span className="text-xs">{s.status === 'done' ? 'Marked' : s.status === 'cancelled' ? 'Cancelled' : 'Planned'} · {s.attendees.length} people</span>
                <button type="button" className="btn-secondary text-xs" onClick={async () => { const e = await downloadPdf(`/api/learning/sessions/${s.id}/sheet.pdf`, `training-attendance-${s.id}.pdf`); if (e) toast.error(e) }}><Download size={13} /> Sheet</button>
                {s.status !== 'cancelled' && <button type="button" className="btn-secondary text-xs" onClick={() => setMarking({ id: s.id, marks: Object.fromEntries(s.attendees.map((x) => [x.employee_id, { present: x.present ?? true, score: x.score ?? '' }])) })}>Mark attendance</button>}
                {s.status === 'planned' && <button type="button" className="text-xs text-red-700 hover:underline" onClick={() => cancel.mutate(s.id)}>Cancel</button>}
              </div>
              {marking?.id === s.id && (
                <div className="space-y-1">
                  {s.attendees.map((x) => (
                    <div key={x.employee_id} className="flex items-center gap-2">
                      <label className="flex-1 flex items-center gap-2"><input type="checkbox" checked={!!marking.marks[x.employee_id]?.present}
                        onChange={(e) => setMarking({ ...marking, marks: { ...marking.marks, [x.employee_id]: { ...marking.marks[x.employee_id], present: e.target.checked } } })} /> {x.name}</label>
                      <input type="number" min={0} max={100} className="input w-20 text-sm" placeholder="%" aria-label={`Score for ${x.name}`} value={marking.marks[x.employee_id]?.score ?? ''}
                        onChange={(e) => setMarking({ ...marking, marks: { ...marking.marks, [x.employee_id]: { ...marking.marks[x.employee_id], score: e.target.value } } })} />
                    </div>
                  ))}
                  <button type="button" className="btn-primary text-sm" onClick={() => mark.mutate(s)} disabled={mark.isPending || !s.attendees.length}>Save: present = passed</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Report() {
  const q = useQuery({ queryKey: ['learning-report'], queryFn: () => api.get('/api/learning/admin/report').then((r) => r.data) })
  const exportIt = async () => {
    try {
      const r = await api.get('/api/learning/admin/report/export', { responseType: 'blob' })
      const href = URL.createObjectURL(r.data)
      const a = document.createElement('a')
      a.href = href
      a.download = 'training_compliance.xlsx'
      a.click()
      setTimeout(() => URL.revokeObjectURL(href), 1000)
    } catch (e) { toast.error(errorText(e)) }
  }
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} />
  const tbl = (rows, label, k) => (
    <div className="card overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-slate-600 text-xs"><tr><th className="text-start p-2">{label}</th><th className="p-2">Assigned</th><th className="p-2">Passed</th><th className="p-2">Done %</th><th className="p-2">Overdue</th><th className="p-2">Expiring (30 days)</th></tr></thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => (
            <tr key={r[k] ?? 'none'}>
              <td className="p-2">{r.course || r.site}</td><td className="p-2 text-center">{r.assigned}</td><td className="p-2 text-center">{r.passed}</td>
              <td className="p-2 text-center font-medium">{r.pct}%</td><td className="p-2 text-center text-red-700">{r.overdue || ''}</td><td className="p-2 text-center text-amber-700">{r.expiring || ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
  return (
    <div className="space-y-4" data-testid="lrn-report">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span>Assigned {q.data.total.assigned}</span><span className="text-emerald-700">Passed {q.data.total.passed}</span>
        <span className="text-red-700">Overdue {q.data.total.overdue}</span><span className="text-amber-700">Expiring {q.data.total.expiring}</span>
        <button type="button" className="btn-secondary text-sm ms-auto" onClick={exportIt}><Download size={14} /> Excel</button>
      </div>
      <h2 className="section-title">By course</h2>
      {tbl(q.data.by_course, 'Course', 'course_id')}
      <h2 className="section-title">By site</h2>
      {tbl(q.data.by_site, 'Site', 'location_id')}
    </div>
  )
}

function Settings() {
  const qc = useQueryClient()
  const meta = useQuery({ queryKey: ['learning-meta'], queryFn: () => api.get('/api/learning/admin/meta').then((r) => r.data) })
  const { ents } = useLists()
  const save = useMutation({
    mutationFn: (b) => api.put('/api/learning/admin/settings', b).then((r) => r.data),
    onSuccess: () => { toast.success('Saved'); qc.invalidateQueries({ queryKey: ['learning-meta'] }) },
    onError: (e) => toast.error(errorText(e)),
  })
  if (meta.isLoading) return <LoadingSpinner />
  if (meta.isError) return <LoadError error={meta.error} onRetry={meta.refetch} />
  const s = meta.data.settings
  const list = asArr(ents.data)
  return (
    <div className="card p-4 space-y-3 max-w-2xl" data-testid="lrn-settings">
      <h2 className="section-title">Safety induction before work</h2>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" checked={s.induction_before_work} onChange={(e) => save.mutate({ induction_before_work: e.target.checked })} data-testid="lrn-induction-on" />
        <span>Flag a punch by someone who has a "required before work" course not yet passed. The punch is recorded, not blocked; the supervisor and HR are told, and the person sees "Finish your safety induction" on Punch and the dashboard.</span>
      </label>
      {s.induction_before_work && list.length > 1 && (
        <fieldset className="space-y-1">
          <legend className="text-sm font-medium">Which companies <span className="font-normal text-slate-400">(none ticked: all)</span></legend>
          {list.map((e) => (
            <label key={e.id} className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={s.induction_entity_ids.includes(e.id)}
                onChange={(ev) => save.mutate({ induction_entity_ids: ev.target.checked ? [...s.induction_entity_ids, e.id] : s.induction_entity_ids.filter((x) => x !== e.id) })} /> {e.name}
            </label>
          ))}
        </fieldset>
      )}
      <p className="text-xs text-slate-400">Off by default. Give the induction course to joiners with a rule (Rules) or a journey step (Assign a course).</p>
      <p className="text-xs text-slate-400">Reminders: 3 days before the due date, on the day, then weekly while overdue; renewals 30 days before a certificate expires. In the app, and on WhatsApp for people who said yes (Messaging, event "Training to finish").</p>
    </div>
  )
}

export default function LearningAdmin() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some(([k]) => k === params.get('tab')) ? params.get('tab') : 'courses'
  return (
    <div className="space-y-5" data-testid="learning-admin">
      <div>
        <h1 className="page-title">Learning admin</h1>
        <p className="text-sm text-slate-500 mt-0.5">Courses for every kind of team: safety and induction, POSH, code of conduct, data privacy, product and sales training, office onboarding.</p>
      </div>
      <div className="flex flex-wrap gap-1 border-b border-slate-200" role="tablist">
        {TABS.map(([k, l]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} data-testid={`lrn-admin-tab-${k}`}
            className={`px-3 py-2 text-sm font-medium border-b-2 -mb-px ${tab === k ? 'border-brand-600 text-brand-700' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
            onClick={() => setParams(k === 'courses' ? {} : { tab: k })}>{l}</button>
        ))}
      </div>
      {tab === 'courses' && <Courses />}
      {tab === 'rules' && <Rules />}
      {tab === 'people' && <People />}
      {tab === 'sessions' && <Sessions />}
      {tab === 'report' && <Report />}
      {tab === 'settings' && <Settings />}
    </div>
  )
}
