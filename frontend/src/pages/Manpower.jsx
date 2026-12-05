import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ResponsiveContainer, BarChart, Bar, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend } from 'recharts'
import { UsersRound, Plus, Trash2, Save, Send, Check, X, Undo2, GitBranch, Download, Upload, Loader2, Settings } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { errorText } from '../services/errors'
import { useAuth } from '../context/AuthContext'
import LoadingSpinner from '../components/LoadingSpinner'
import LoadError from '../components/LoadError'
import { Modal } from '../components/salaryCommon'
import { FormError, blobError } from '../components/expenseCommon'
import { fmtDay } from '../components/journeyCommon'
import { Badge, Empty, money } from '../components/hiringCommon'

/* 34 B: manpower planning. A plan per company and financial year (department x site x designation, heads per
 * month or quarter, monthly cost per head), approved through the company's levels and then locked; a change is a
 * new version. Plan vs actual: heads, open requisitions, accepted offers, joiners and the payroll cost. */

const STATUS = { draft: ['Draft', 'slate'], submitted: ['Waiting for approval', 'amber'], approved: ['Approved · locked', 'green'], superseded: ['Old version', 'slate'] }
const BY = [['department', 'Department'], ['site', 'Site'], ['line', 'Plan line'], ['entity', 'Company']]
const thisFy = (startMonth) => { const d = new Date(); return d.getMonth() + 1 >= startMonth ? d.getFullYear() : d.getFullYear() - 1 }
const n = (x) => (x === null || x === undefined ? '—' : Number(x).toLocaleString('en-IN', { maximumFractionDigits: 0 }))

function StatusBadge({ status }) {
  const [label, tone] = STATUS[status] || [status, 'slate']
  return <Badge tone={tone} testid="mp-status">{label}</Badge>
}

function blankLine(periods) { return { department_id: '', location_id: '', designation: '', headcount: Array(periods).fill('0'), ctc_monthly: '0', note: '' } }
function toEdit(lines) {
  return (lines || []).map((l) => ({ department_id: l.department_id ? String(l.department_id) : '', location_id: l.location_id ? String(l.location_id) : '',
    designation: l.designation || '', headcount: l.headcount.map(String), ctc_monthly: String(l.ctc_monthly ?? 0), note: l.note || '' }))
}

/* ─────────────────────────────────────────────── the plan grid */

function PlanGrid({ plan, look, onSaved }) {
  const editable = plan.status === 'draft' && look
  const [rows, setRows] = useState(() => toEdit(plan.lines))
  const [formErr, setFormErr] = useState('')
  const fileRef = useRef(null)
  useEffect(() => { setRows(toEdit(plan.lines)); setFormErr('') }, [plan.id, plan.updated_at]) // eslint-disable-line react-hooks/exhaustive-deps
  const periods = plan.periods.length
  const sites = (look?.sites || []).filter((s) => s.entity_id === plan.entity_id)
  const save = useMutation({
    mutationFn: () => api.put(`/api/manpower/plans/${plan.id}`, { lines: rows.map((r) => ({
      department_id: r.department_id ? Number(r.department_id) : null, location_id: r.location_id ? Number(r.location_id) : null,
      designation: r.designation.trim() || null, headcount: r.headcount.map((x) => Number(x) || 0), ctc_monthly: Number(r.ctc_monthly) || 0,
      note: r.note.trim() || null,
    })) }).then((r) => r.data),
    onSuccess: () => { toast.success('Plan saved'); setFormErr(''); onSaved() },
    onError: (e) => { const t = errorText(e, 'Could not save the plan'); setFormErr(t); toast.error(t) },
  })
  const upload = useMutation({
    mutationFn: (file) => { const f = new FormData(); f.append('file', file); return api.post(`/api/manpower/plans/${plan.id}/import`, f).then((r) => r.data) },
    onSuccess: (r) => { toast.success(`${r.lines} line(s) read from the sheet`); onSaved() },
    onError: (e) => { const t = errorText(e, 'Could not read the sheet'); setFormErr(t); toast.error(t) },
  })
  const download = async () => {
    try {
      const res = await api.get(`/api/manpower/plans/${plan.id}/export.xlsx`, { responseType: 'blob' })
      const href = URL.createObjectURL(new Blob([res.data]))
      const a = document.createElement('a')
      a.href = href; a.download = `headcount_plan_${plan.fy_start}_v${plan.version}.xlsx`
      document.body.appendChild(a); a.click(); a.remove()
      setTimeout(() => URL.revokeObjectURL(href), 1000)
    } catch (e) { toast.error(await blobError(e, 'Could not download the sheet')) }
  }
  const set = (i, k, v) => setRows((x) => x.map((r, j) => (j === i ? { ...r, [k]: v } : r)))
  const setHc = (i, p, v) => setRows((x) => x.map((r, j) => (j === i ? { ...r, headcount: r.headcount.map((h, q) => (q === p ? v : h)) } : r)))
  const fillRight = (i) => setRows((x) => x.map((r, j) => (j === i ? { ...r, headcount: r.headcount.map(() => r.headcount[0]) } : r)))
  const annual = (r) => r.headcount.reduce((s, h) => s + (Number(h) || 0), 0) * (periods === 4 ? 3 : 1) * (Number(r.ctc_monthly) || 0)
  const total = rows.reduce((s, r) => s + annual(r), 0)
  const deptName = (id) => look?.departments.find((d) => String(d.id) === String(id))?.name
  const siteName = (id) => look?.sites.find((s) => String(s.id) === String(id))?.name
  const cell = 'px-2 py-1.5'
  return (
    <div className="card overflow-hidden" data-testid="mp-grid">
      <div className="flex flex-wrap items-center gap-2 px-4 py-3 border-b border-slate-100">
        <h2 className="font-semibold text-slate-900 me-auto">Plan lines <span className="text-sm font-normal text-slate-500">· budget {money(total, plan.currency)} a year</span></h2>
        <button type="button" className="btn-secondary text-sm" onClick={download} data-testid="mp-export"><Download size={15} /> Excel</button>
        {editable && <>
          <input ref={fileRef} type="file" accept=".xlsx" className="hidden" aria-label="Excel file to import"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ''; if (f) upload.mutate(f) }} />
          <button type="button" className="btn-secondary text-sm" disabled={upload.isPending} onClick={() => fileRef.current?.click()} data-testid="mp-import">
            {upload.isPending ? <Loader2 size={15} className="animate-spin" /> : <Upload size={15} />} Import Excel
          </button>
          <button type="button" className="btn-secondary text-sm" onClick={() => setRows((x) => [...x, blankLine(periods)])} data-testid="mp-add-line"><Plus size={15} /> Add line</button>
          <button type="button" className="btn-primary text-sm" disabled={save.isPending} onClick={() => save.mutate()} data-testid="mp-save">
            {save.isPending ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />} Save
          </button>
        </>}
      </div>
      <FormError text={formErr} />
      {rows.length === 0 ? <p className="p-6 text-sm text-slate-500 text-center">No lines yet. {editable ? 'Add a line, or import the Excel sheet.' : ''}</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="table-head"><tr>
              {['Department', 'Site', 'Designation', ...plan.periods, 'CTC a month per head', 'A year', ''].map((h, i) => <th key={i} scope="col" className={`${cell} text-start font-medium whitespace-nowrap`}>{h}</th>)}
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r, i) => (
                <tr key={i} data-testid="mp-line">
                  {editable ? <>
                    <td className={cell}><select className="input min-w-36" aria-label={`Department, line ${i + 1}`} value={r.department_id} onChange={(e) => set(i, 'department_id', e.target.value)}>
                      <option value="">Any</option>{look.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></td>
                    <td className={cell}><select className="input min-w-32" aria-label={`Site, line ${i + 1}`} value={r.location_id} onChange={(e) => set(i, 'location_id', e.target.value)}>
                      <option value="">Any</option>{sites.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></td>
                    <td className={cell}><input className="input min-w-32" aria-label={`Designation, line ${i + 1}`} placeholder="Any" value={r.designation} maxLength={100} onChange={(e) => set(i, 'designation', e.target.value)} /></td>
                    {r.headcount.map((h, p) => (
                      <td key={p} className={cell}><input className="input w-16 tabular-nums" type="number" min="0" aria-label={`${plan.periods[p]}, line ${i + 1}`} value={h}
                        onChange={(e) => setHc(i, p, e.target.value)} onDoubleClick={p === 0 ? () => fillRight(i) : undefined} title={p === 0 ? 'Double-click: the same for every period' : undefined} /></td>
                    ))}
                    <td className={cell}><input className="input w-28 tabular-nums" type="number" min="0" aria-label={`Monthly cost per head, line ${i + 1}`} value={r.ctc_monthly} onChange={(e) => set(i, 'ctc_monthly', e.target.value)} /></td>
                    <td className={`${cell} tabular-nums whitespace-nowrap`}>{money(annual(r), plan.currency)}</td>
                    <td className={cell}><button type="button" className="p-2 rounded text-red-600 hover:bg-red-50" aria-label={`Remove line ${i + 1}`} onClick={() => setRows((x) => x.filter((_, j) => j !== i))}><Trash2 size={15} /></button></td>
                  </> : <>
                    <td className={cell}>{deptName(r.department_id) || plan.lines[i]?.department || 'Any'}</td>
                    <td className={cell}>{siteName(r.location_id) || plan.lines[i]?.location || 'Any'}</td>
                    <td className={cell}>{r.designation || 'Any'}</td>
                    {r.headcount.map((h, p) => <td key={p} className={`${cell} tabular-nums`}>{h}</td>)}
                    <td className={`${cell} tabular-nums`}>{money(r.ctc_monthly, plan.currency)}</td>
                    <td className={`${cell} tabular-nums whitespace-nowrap`}>{money(annual(r), plan.currency)}</td>
                    <td />
                  </>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {editable && <p className="px-4 py-2 text-xs text-slate-500 border-t border-slate-100">An empty department, site or designation means any. Double-click the first period to copy it to the rest. Save before sending for approval.</p>}
    </div>
  )
}

/* ─────────────────────────────────────────────── approval */

function DecideDialog({ plan, approve, onClose, onDone }) {
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')
  const go = useMutation({
    mutationFn: () => api.post(`/api/manpower/plans/${plan.id}/${approve ? 'approve' : 'reject'}`, { note: note.trim() || null }).then((r) => r.data),
    onSuccess: (p) => { toast.success(p.status === 'approved' ? 'Approved and locked' : approve ? `Approved: now ${p.waiting_for}` : 'Sent back as a draft'); onDone(); onClose() },
    onError: (e) => { const t = errorText(e, 'Could not do that'); setErr(t); toast.error(t) },
  })
  return (
    <Modal title={`${approve ? 'Approve' : 'Reject'}: FY ${plan.fy_label} v${plan.version}`} titleId="mp-decide-title" onClose={onClose} testid="mp-decide">
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (!approve && !note.trim()) { setErr('Say why it is not approved'); return } go.mutate() }}>
        <p className="text-sm text-slate-600">Step: {plan.waiting_for}.</p>
        <div>
          <label className="label" htmlFor="mp-note">Note {approve ? <span className="font-normal text-slate-400">(optional)</span> : '*'}</label>
          <textarea id="mp-note" className="input" rows={2} maxLength={500} value={note} onChange={(e) => { setNote(e.target.value); setErr('') }} data-testid="mp-note" />
        </div>
        <FormError text={err} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Back</button>
          <button type="submit" className={approve ? 'btn-primary' : 'btn bg-red-600 text-white hover:bg-red-700'} disabled={go.isPending} data-testid="mp-decide-ok">
            {go.isPending && <Loader2 size={15} className="animate-spin" />} {approve ? 'Approve' : 'Reject'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

function ApprovalPanel({ plan, hr, onChanged, onVersion }) {
  const [deciding, setDeciding] = useState(null)
  const act = useMutation({
    mutationFn: (a) => (a === 'delete' ? api.delete(`/api/manpower/plans/${plan.id}`) : api.post(`/api/manpower/plans/${plan.id}/${a}`)).then((r) => [a, r.data]),
    onSuccess: ([a, p]) => {
      toast.success({ submit: 'Sent for approval', recall: 'Taken back as a draft', revise: `Version ${p?.version} made: change it and send it`, delete: 'Draft deleted' }[a])
      if (a === 'revise') onVersion(p.id); else onChanged(a === 'delete')
    },
    onError: (e) => toast.error(errorText(e, 'Could not do that')),
  })
  const busy = act.isPending
  return (
    <div className="card p-4 space-y-3" data-testid="mp-approval">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={plan.status} />
        {plan.waiting_for && <span className="text-sm text-slate-600">waiting for <b>{plan.waiting_for}</b></span>}
        <span className="me-auto" />
        {hr && plan.status === 'draft' && <button type="button" className="btn-primary text-sm" disabled={busy || !plan.lines?.length} onClick={() => act.mutate('submit')} data-testid="mp-submit"><Send size={15} /> Send for approval</button>}
        {hr && plan.status === 'draft' && <button type="button" className="btn-secondary text-sm text-red-700" disabled={busy} onClick={() => { if (window.confirm('Delete this draft?')) act.mutate('delete') }} aria-label="Delete the draft"><Trash2 size={15} /></button>}
        {hr && plan.status === 'submitted' && <button type="button" className="btn-secondary text-sm" disabled={busy} onClick={() => act.mutate('recall')} data-testid="mp-recall"><Undo2 size={15} /> Take back</button>}
        {plan.can_decide && <>
          <button type="button" className="btn-primary text-sm" onClick={() => setDeciding('approve')} data-testid="mp-approve"><Check size={15} /> Approve</button>
          <button type="button" className="btn-secondary text-sm text-red-700" onClick={() => setDeciding('reject')} data-testid="mp-reject"><X size={15} /> Reject</button>
        </>}
        {hr && plan.status === 'approved' && <button type="button" className="btn-secondary text-sm" disabled={busy} onClick={() => act.mutate('revise')} data-testid="mp-revise"><GitBranch size={15} /> Change (new version)</button>}
      </div>
      {plan.levels?.length > 0 && (
        <ol className="flex flex-wrap gap-2 text-xs" aria-label="Approval levels">
          {plan.levels.map((l, i) => (
            <li key={i} className={`rounded-full px-2.5 py-1 border ${plan.status === 'approved' || i < plan.step ? 'bg-emerald-50 border-emerald-200 text-emerald-800' : i === plan.step && plan.status === 'submitted' ? 'bg-amber-50 border-amber-200 text-amber-800' : 'border-slate-200 text-slate-500'}`}>{i + 1}. {l.name}</li>
          ))}
        </ol>
      )}
      {plan.decision_note && <p className="text-sm"><span className="text-slate-500">Note:</span> {plan.decision_note}</p>}
      {plan.history?.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-slate-600">History ({plan.history.length})</summary>
          <ul className="mt-2 space-y-1">
            {plan.history.map((h, i) => <li key={i} className="text-slate-600">{fmtDay(h.at)} · {h.name}: {h.action === 'approve' ? 'approved' : 'rejected'} by {h.by_name}{h.note ? ` (${h.note})` : ''}</li>)}
          </ul>
        </details>
      )}
      {deciding && <DecideDialog plan={plan} approve={deciding === 'approve'} onClose={() => setDeciding(null)} onDone={() => onChanged(false)} />}
    </div>
  )
}

/* ─────────────────────────────────────────────── plan vs actual */

function VsActual({ plan }) {
  const [by, setBy] = useState('department')
  const [asOf, setAsOf] = useState('')
  const q = useQuery({
    queryKey: ['manpower', 'vs', plan.id, by, asOf],
    queryFn: () => api.get(`/api/manpower/plans/${plan.id}/vs-actual`, { params: { by, ...(asOf ? { as_of: asOf } : {}) } }).then((r) => r.data),
  })
  const d = q.data
  const cur = plan.currency
  const label = (r) => [r.department, r.location, r.designation].filter(Boolean).join(' · ') || (by === 'entity' ? plan.entity : 'Any')
  return (
    <div className="space-y-4" data-testid="mp-vs">
      <div className="flex flex-wrap items-end gap-3">
        <div><label className="label" htmlFor="mp-by">Group by</label>
          <select id="mp-by" className="input" value={by} onChange={(e) => setBy(e.target.value)} data-testid="mp-by">{BY.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        <div><label className="label" htmlFor="mp-asof">As of</label>
          <input id="mp-asof" type="date" className="input" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></div>
        {d && <p className="text-sm text-slate-500 pb-2">Heads planned for {d.month}; cost from the start of the year to then.</p>}
      </div>
      {q.isLoading ? <LoadingSpinner /> : q.isError ? <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} /> : (
        <>
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-3 lg:grid-cols-6">
            {[['Planned', n(d.total.planned)], ['Active', n(d.total.active)], ['Open requisitions', n(d.total.open_requisitions)],
              ['Accepted offers', n(d.total.accepted_offers)], ['Joiners this year', n(d.total.joiners)],
              ['Budget used', d.total.budget_used_pct === null ? '—' : `${d.total.budget_used_pct}%`]].map(([k, v]) => (
              <div key={k} className="card p-3"><div className="text-xs text-slate-500">{k}</div><div className="text-xl font-semibold tabular-nums" data-testid={`mp-tile-${k.split(' ')[0].toLowerCase()}`}>{v}</div></div>
            ))}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="card p-4">
              <h3 className="section-title">Heads: planned and paid</h3>
              <ResponsiveContainer width="100%" height={240}>
                <BarChart data={d.series}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="month" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} allowDecimals={false} />
                  <Tooltip /><Legend />
                  <Bar dataKey="planned" name="Planned" fill="#94a3b8" radius={[3, 3, 0, 0]} />
                  <Bar dataKey="paid_heads" name="Paid" fill="#2557e0" radius={[3, 3, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            {!d.cost_hidden && (
              <div className="card p-4">
                <h3 className="section-title">Cost: budget and payroll ({cur})</h3>
                <ResponsiveContainer width="100%" height={240}>
                  <LineChart data={d.series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} />
                    <Tooltip formatter={(v) => money(v, cur)} /><Legend />
                    <Line type="monotone" dataKey="budget" name="Budget" stroke="#94a3b8" strokeWidth={2} dot={false} />
                    <Line type="monotone" dataKey="actual_cost" name="Payroll cost" stroke="#2557e0" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
          <div className="card overflow-x-auto">
            <table className="w-full text-sm min-w-[980px]">
              <thead className="table-head"><tr>
                {['', 'Planned', 'Active', 'Variance', 'Open req.', 'Offers', 'Joiners', 'Budget to date', 'Payroll cost', 'Cost variance', 'Budget used'].map((h, i) => <th key={i} scope="col" className={`px-3 py-2.5 font-medium ${i ? 'text-end' : 'text-start'}`}>{h}</th>)}
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {[...d.rows, { ...d.total, _total: true }].map((r, i) => (
                  <tr key={i} className={r._total ? 'bg-slate-50 font-semibold' : ''} data-testid="mp-vs-row">
                    <td className="px-3 py-2">{r._total ? 'Total' : label(r)} {!r._total && !r.in_plan && <Badge tone="amber">Not in the plan</Badge>}
                      {!r._total && r.over_plan > 0 && <Badge tone="red">Over plan by {r.over_plan}</Badge>}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{n(r.planned)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{n(r.active)}</td>
                    <td className={`px-3 py-2 text-end tabular-nums ${r.variance < 0 ? 'text-red-700' : ''}`}>{n(r.variance)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{n(r.open_requisitions)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{n(r.accepted_offers)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{n(r.joiners)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{money(r.budget_to_date, cur)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{r.actual_cost === null ? '—' : money(r.actual_cost, cur)}</td>
                    <td className={`px-3 py-2 text-end tabular-nums ${r.cost_variance < 0 ? 'text-red-700' : ''}`}>{r.cost_variance === null ? '—' : money(r.cost_variance, cur)}</td>
                    <td className="px-3 py-2 text-end tabular-nums">{r.budget_used_pct === null ? '—' : `${r.budget_used_pct}%`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {d.cost_hidden && <p className="text-xs text-slate-500">Payroll cost is shown to HR with pay access.</p>}
        </>
      )}
    </div>
  )
}

/* ─────────────────────────────────────────────── approval levels (Group HR) */

function LevelRow({ v, onChange, look, testid, onRemove }) {
  return (
    <div className="grid gap-2 sm:grid-cols-[1fr_1fr_1.5fr_auto] items-end" data-testid={testid}>
      <div><label className="label">Name</label><input className="input" value={v.name} maxLength={40} onChange={(e) => onChange({ ...v, name: e.target.value })} /></div>
      <div><label className="label">Who approves</label>
        <select className="input" value={v.who} onChange={(e) => onChange({ ...v, who: e.target.value })}>{look.who.map((w) => <option key={w.value} value={w.value}>{w.label}</option>)}</select></div>
      <div><label className="label">Also these people</label>
        <select className="input" multiple size={3} value={(v.people || []).map(String)} onChange={(e) => onChange({ ...v, people: [...e.target.selectedOptions].map((o) => Number(o.value)) })}>
          {look.approvers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></div>
      {onRemove ? <button type="button" className="btn-secondary text-red-700 mb-0.5" onClick={onRemove} aria-label="Remove the level"><Trash2 size={15} /></button> : <span />}
    </div>
  )
}

function SettingsDialog({ look, onClose }) {
  const q = useQuery({ queryKey: ['manpower', 'settings'], queryFn: () => api.get('/api/manpower/settings').then((r) => r.data) })
  const [v, setV] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => { if (q.data && !v) setV(q.data) }, [q.data, v])
  const save = useMutation({
    mutationFn: () => api.put('/api/manpower/settings', v).then((r) => r.data),
    onSuccess: () => { toast.success('Approval levels saved'); onClose() },
    onError: (e) => { const t = errorText(e, 'Could not save'); setErr(t); toast.error(t) },
  })
  return (
    <Modal title="Approval levels" titleId="mp-settings-title" onClose={onClose} testid="mp-settings" wide>
      {!v ? <LoadingSpinner /> : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate() }}>
          <p className="text-sm text-slate-600">A plan goes through these levels in order, then it is locked. A department head is the head of a department on the plan (HR if none).</p>
          {v.levels.map((l, i) => <LevelRow key={i} v={l} look={look} testid="mp-level" onChange={(x) => setV({ ...v, levels: v.levels.map((y, j) => (j === i ? x : y)) })}
            onRemove={v.levels.length > 1 ? () => setV({ ...v, levels: v.levels.filter((_, j) => j !== i) }) : null} />)}
          {v.levels.length < 5 && <button type="button" className="btn-secondary text-sm" onClick={() => setV({ ...v, levels: [...v.levels, { name: 'Finance', who: 'finance', people: [] }] })}><Plus size={15} /> Add a level</button>}
          <div className="border-t border-slate-100 pt-3">
            <h3 className="font-medium text-slate-900">Requisitions over the plan</h3>
            <p className="text-sm text-slate-600 mb-2">A new-position requisition beyond the approved plan needs this one extra level after HR's approval.</p>
            <LevelRow v={v.over_plan} look={look} testid="mp-over-level" onChange={(x) => setV({ ...v, over_plan: x })} />
          </div>
          <FormError text={err} />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={save.isPending} data-testid="mp-settings-save">{save.isPending && <Loader2 size={15} className="animate-spin" />} Save</button>
          </div>
        </form>
      )}
    </Modal>
  )
}

/* ─────────────────────────────────────────────── one plan */

function PlanView({ planId, look, hr, onChanged, onVersion }) {
  const qc = useQueryClient()
  const [tab, setTab] = useState('plan')
  const q = useQuery({ queryKey: ['manpower', 'plan', planId], queryFn: () => api.get(`/api/manpower/plans/${planId}`).then((r) => r.data) })
  if (q.isLoading) return <LoadingSpinner />
  if (q.isError) return <LoadError error={q.error} onRetry={q.refetch} retrying={q.isFetching} />
  const plan = q.data
  const refresh = (gone) => { qc.invalidateQueries({ queryKey: ['manpower'] }); onChanged?.(gone) }
  return (
    <div className="space-y-4">
      <div className="text-sm text-slate-600">{plan.entity} · FY {plan.fy_label} · version {plan.version}{plan.name ? ` · ${plan.name}` : ''}
        {plan.parent_id ? ' · changed from an earlier version' : ''}{plan.approved_at ? ` · approved ${fmtDay(plan.approved_at)} by ${plan.approved_by_name}` : ''}</div>
      <ApprovalPanel plan={plan} hr={hr} onChanged={refresh} onVersion={(id) => { qc.invalidateQueries({ queryKey: ['manpower'] }); onVersion?.(id) }} />
      {hr && (
        <div role="tablist" className="flex gap-1 border-b border-slate-200">
          {[['plan', 'Plan'], ['vs', 'Plan vs actual']].map(([k, l]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} data-testid={`mp-tab-${k}`}
              className={`px-3 py-2 text-sm -mb-px border-b-2 ${tab === k ? 'border-brand-600 text-brand-700 font-medium' : 'border-transparent text-slate-500 hover:text-slate-700'}`}>{l}</button>
          ))}
        </div>
      )}
      {tab === 'plan' || !hr ? <PlanGrid plan={plan} look={hr ? look : null} onSaved={() => refresh(false)} /> : <VsActual plan={plan} />}
    </div>
  )
}

/* ─────────────────────────────────────────────── the page */

function NewPlan({ entity, fy, onMade }) {
  const qc = useQueryClient()
  const [gran, setGran] = useState('month')
  const make = useMutation({
    mutationFn: () => api.post('/api/manpower/plans', { entity_id: entity.id, fy_start: fy, granularity: gran }).then((r) => r.data),
    onSuccess: (p) => { toast.success('Draft plan made'); qc.invalidateQueries({ queryKey: ['manpower', 'plans'] }); onMade(p.id) },
    onError: (e) => toast.error(errorText(e, 'Could not make the plan')),
  })
  return (
    <Empty testid="mp-empty">
      <p className="mb-3">No plan for {entity.name}, FY {fy}{entity.start_month === 1 ? '' : `-${String(fy + 1).slice(-2)}`} yet.</p>
      <div className="flex flex-wrap justify-center items-center gap-2">
        <label className="text-sm" htmlFor="mp-gran">Heads by</label>
        <select id="mp-gran" className="input w-auto" value={gran} onChange={(e) => setGran(e.target.value)}><option value="month">month</option><option value="quarter">quarter</option></select>
        <button type="button" className="btn-primary" disabled={make.isPending} onClick={() => make.mutate()} data-testid="mp-create"><Plus size={16} /> Make the plan</button>
      </div>
    </Empty>
  )
}

export default function Manpower() {
  const { user } = useAuth()
  const hr = user?.role === 'admin'
  const [params, setParams] = useSearchParams()
  const linked = Number(params.get('plan')) || null
  const [entityId, setEntityId] = useState('')
  const [fy, setFy] = useState(null)
  const [picked, setPicked] = useState(null)
  const [settings, setSettings] = useState(false)
  const look = useQuery({ queryKey: ['manpower', 'lookups'], queryFn: () => api.get('/api/manpower/lookups').then((r) => r.data), enabled: hr, staleTime: 300_000 })
  const entities = look.data?.entities || []
  const entity = entities.find((e) => String(e.id) === String(entityId)) || entities[0]
  const year = fy ?? (entity ? thisFy(entity.start_month) : new Date().getFullYear())
  const plans = useQuery({
    queryKey: ['manpower', 'plans', entity?.id, year],
    queryFn: () => api.get('/api/manpower/plans', { params: { entity_id: entity.id, fy_start: year } }).then((r) => r.data),
    enabled: hr && !!entity,
  })
  const list = useMemo(() => plans.data || [], [plans.data])
  const shown = list.find((p) => p.id === picked) || list.find((p) => ['draft', 'submitted'].includes(p.status)) || list.find((p) => p.status === 'approved') || list[0]
  const pick = (id) => setPicked(id)
  if (!hr) {
    return (
      <div className="space-y-4 max-w-6xl" data-testid="manpower-page">
        <h1 className="page-title flex items-center gap-2"><UsersRound size={22} className="text-brand-600" aria-hidden="true" /> Manpower plan</h1>
        {linked ? <PlanView planId={linked} look={null} hr={false} /> : <Empty>Open a plan from your Inbox to approve it.</Empty>}
      </div>
    )
  }
  return (
    <div className="space-y-4 max-w-7xl" data-testid="manpower-page">
      <div className="flex flex-wrap items-start gap-3">
        <div className="me-auto min-w-0">
          <h1 className="page-title flex items-center gap-2"><UsersRound size={22} className="text-brand-600" aria-hidden="true" /> Manpower plan</h1>
          <p className="text-sm text-slate-500 mt-0.5">The headcount and its budget per company and financial year. Requisitions beyond the approved plan need one extra approval; replacements don't use the plan.</p>
        </div>
        <button type="button" className="btn-secondary" onClick={() => setSettings(true)} disabled={!look.data} data-testid="mp-settings-btn"><Settings size={16} /> Approval levels</button>
      </div>
      {linked ? (
        <div className="space-y-3">
          <button type="button" className="btn-secondary text-sm" onClick={() => { setPicked(null); setParams({}, { replace: true }) }}>All plans</button>
          <PlanView planId={linked} look={look.data} hr={!!look.data} onVersion={(id) => setParams({ plan: String(id) }, { replace: true })} />
        </div>
      ) : look.isLoading ? <LoadingSpinner /> : look.isError ? <LoadError error={look.error} onRetry={look.refetch} retrying={look.isFetching} /> : entities.length === 0 ? (
        <Empty>No company to plan for yet.</Empty>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <div><label className="label" htmlFor="mp-entity">Company</label>
              <select id="mp-entity" className="input" value={entity?.id || ''} onChange={(e) => { setEntityId(e.target.value); setPicked(null) }} data-testid="mp-entity">
                {entities.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}</select></div>
            <div><label className="label" htmlFor="mp-fy">Financial year</label>
              <select id="mp-fy" className="input" value={year} onChange={(e) => { setFy(Number(e.target.value)); setPicked(null) }} data-testid="mp-fy">
                {[-1, 0, 1].map((k) => { const y = (entity ? thisFy(entity.start_month) : year) + k; return <option key={y} value={y}>{entity?.start_month === 1 ? y : `${y}-${String(y + 1).slice(-2)}`}</option> })}</select></div>
            {list.length > 0 && (
              <div role="group" aria-label="Versions" className="flex flex-wrap gap-1.5 pb-1">
                {list.map((p) => (
                  <button key={p.id} type="button" onClick={() => pick(p.id)} aria-pressed={shown?.id === p.id} data-testid="mp-version"
                    className={`rounded-full border px-3 py-1 text-xs ${shown?.id === p.id ? 'border-brand-600 bg-brand-50 text-brand-800' : 'border-slate-200 text-slate-600 hover:bg-slate-50'}`}>
                    v{p.version} · {STATUS[p.status]?.[0] || p.status}</button>
                ))}
              </div>
            )}
          </div>
          {plans.isLoading ? <LoadingSpinner /> : plans.isError ? <LoadError error={plans.error} onRetry={plans.refetch} retrying={plans.isFetching} />
            : !shown ? <NewPlan entity={entity} fy={year} onMade={pick} />
              : <PlanView key={shown.id} planId={shown.id} look={look.data} hr onChanged={(gone) => gone && setPicked(null)} onVersion={pick} />}
        </>
      )}
      {settings && look.data && <SettingsDialog look={look.data} onClose={() => setSettings(false)} />}
    </div>
  )
}
