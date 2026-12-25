import { useEffect, useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Play, Loader2, Download, Check, RotateCcw, AlertTriangle, History, Send, Settings } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import { money } from '../services/money'
import { errorText } from '../services/errors'
import { checkForm, focusFirstError, invalidProps } from '../services/validate'
import { FormError } from './expenseCommon'
import EmptyState from './EmptyState'
import { Modal } from './salaryCommon'
import { useAiMonth } from './ai/AiProvider'   // plan G
import { plural } from '../services/plural'

const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(2000, i).toLocaleString('en', { month: 'long' }))
const TONE = { ok: 'bg-emerald-50 text-emerald-700 ring-emerald-600/15', warnings: 'bg-amber-50 text-amber-800 ring-amber-600/20', failed: 'bg-red-50 text-red-700 ring-red-600/15', final: 'bg-blue-50 text-blue-700 ring-blue-600/15', skipped: 'bg-slate-100 text-slate-600 ring-slate-500/15' }
const LABEL = { ok: 'OK', warnings: 'Warnings', failed: 'Failed', final: 'Was final', skipped: 'Skipped' }
async function saveBlob(path) {
  try {
    const r = await api.get(path, { responseType: 'blob' })
    const url = URL.createObjectURL(r.data)
    const a = document.createElement('a')
    a.href = url
    a.download = (r.headers['content-disposition'] || '').match(/filename="([^"]+)"/)?.[1] || 'payroll.xlsx'
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) { toast.error(errorText(e, 'Could not download the Excel file')) }
}
const RULES = { year: { required: true, label: 'Year', number: true, integer: true, minNum: 2000, maxNum: 2100 } }
const lastMonth = () => { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1); return { year: d.getFullYear(), month: d.getMonth() + 1 } }

/* Run payroll: a month for everyone (or an entity / a site), then finalise. */
export default function PayrollRun() {
  const qc = useQueryClient()
  const [form, setForm] = useState(() => ({ ...lastMonth(), scope: '' }))
  const [runId, setRunId] = useState(null)
  const [filter, setFilter] = useState('all')
  const [picked, setPicked] = useState(new Set())
  const [errors, setErrors] = useState({})
  const [finErr, setFinErr] = useState('')
  const { data: entities = [] } = useQuery({ queryKey: ['entities'], queryFn: () => api.get('/api/org/entities').then((r) => r.data) })
  const { data: sites = [] } = useQuery({ queryKey: ['locations'], queryFn: () => api.get('/api/locations').then((r) => r.data) })
  const { data: runs = [] } = useQuery({ queryKey: ['payroll-runs'], queryFn: () => api.get('/api/payroll/runs').then((r) => r.data) })
  const { data: notComputed = [] } = useQuery({
    queryKey: ['advances-not-computed', Number(form.year), Number(form.month)], enabled: Number(form.year) >= 2000,
    queryFn: () => api.get('/api/advances/not-computed', { params: { year: Number(form.year), month: Number(form.month) } }).then((r) => r.data),
  })
  // 47 A: days with no punch while the camera was down, to settle before finalising
  const { data: needsCheck } = useQuery({
    queryKey: ['needs-check', Number(form.year), Number(form.month)], enabled: Number(form.year) >= 2020,
    queryFn: () => api.get('/api/attendance/needs-check', { params: { year: Number(form.year), month: Number(form.month) } }).then((r) => r.data),
  })
  // The full run (every person's result) once; while it is running, only the light progress
  // answer (the counts) every 2 s, then the full run again when it has finished (Stage 4).
  const { data: full } = useQuery({
    queryKey: ['payroll-run', runId], enabled: !!runId,
    queryFn: () => api.get(`/api/payroll/runs/${runId}`).then((r) => r.data),
  })
  const { data: progress } = useQuery({
    queryKey: ['payroll-run-progress', runId], enabled: !!runId && full?.status === 'running',
    queryFn: () => api.get(`/api/payroll/runs/${runId}/progress`).then((r) => r.data),
    refetchInterval: (q) => (q.state.data && q.state.data.status !== 'running' ? false : 2000),
  })
  const run = full && full.status === 'running' && progress?.id === full.id ? { ...full, ...progress, results: full.results || [] } : full
  // plan G: a question asked from this tab is about the open run's month, else the month chosen above
  useAiMonth(run ? run.year : form.year, run ? run.month : form.month)
  useEffect(() => {
    if (full?.status === 'running' && progress?.id === full.id && progress.status !== 'running') {
      qc.invalidateQueries({ queryKey: ['payroll-run', runId] })
    }
  }, [progress?.status, progress?.id, full?.status, full?.id, runId, qc])
  // When the run finishes, the History list shows its final counts
  useEffect(() => { if (run && run.status !== 'running') { qc.invalidateQueries({ queryKey: ['payroll-runs'] }); qc.invalidateQueries({ queryKey: ['advances-not-computed'] }) } }, [run?.status, run?.id, qc])
  const refresh = () => { qc.invalidateQueries({ queryKey: ['payroll-run', runId] }); qc.invalidateQueries({ queryKey: ['payroll-runs'] }) }
  const start = useMutation({
    mutationFn: (b) => api.post('/api/payroll/run', b).then((r) => r.data),
    onSuccess: (r) => { setRunId(r.id); setPicked(new Set()); qc.invalidateQueries({ queryKey: ['payroll-runs'] }); qc.invalidateQueries({ queryKey: ['advances-not-computed'] }); toast.success(`Payroll run started: ${MONTHS[r.month - 1]} ${r.year}`) },
    onError: (e) => toast.error(errorText(e, 'Could not start the run')),
  })
  const finalise = useMutation({
    mutationFn: (arg) => {
      const { ids, early, reason } = Array.isArray(arg) ? { ids: arg } : arg
      return api.post('/api/payroll/finalise', { record_ids: ids, ...(early ? { early: true, reason } : {}) }).then((r) => r.data)
    },
    onMutate: () => setFinErr(''),
    onSuccess: (r) => { refresh(); setPicked(new Set()); toast.success(`${plural(r.finalised, 'payslip')} final`) },
    onError: (e, arg) => {
      // the month is not over: finalise early only with a reason (kept in the audit log)
      if (e?.response?.data?.code === 'month_not_over' && Array.isArray(arg)) {
        const reason = window.prompt(`${errorText(e, 'The month has not ended yet.')}

Reason for finalising early:`, '')
        if (reason !== null) {
          if (reason.trim().length >= 5) { finalise.mutate({ ids: arg, early: true, reason: reason.trim() }); return }
          const m = 'Give a reason of at least 5 characters to finalise before the month ends'
          setFinErr(m); toast.error(m); return
        }
      }
      // a 409 names the payslips with negative net pay: keep it on screen
      const m = errorText(e, 'Could not finalise the payslips'); setFinErr(m); toast.error(m)
    },
  })
  // Phase 7: sent for finalising by who computed them; another pay HR person finalises (when the company's rule is on)
  const send = useMutation({
    mutationFn: (ids) => api.post('/api/payroll/send-for-finalising', { record_ids: ids }).then((r) => r.data),
    onMutate: () => setFinErr(''),
    onSuccess: (r) => { refresh(); setPicked(new Set()); toast.success(`${plural(r.sent, 'payslip')} sent: another pay HR person finalises them`) },
    onError: (e) => { const m = errorText(e, 'Could not send the payslips'); setFinErr(m); toast.error(m) },
  })
  const [settings, setSettings] = useState(false)
  const reopen = useMutation({
    mutationFn: (id) => api.post(`/api/payroll/records/${id}/reopen`).then((r) => r.data),
    onSuccess: () => { refresh(); toast.success('Reopened: it is a draft again') },
    onError: (e) => toast.error(errorText(e, 'Could not reopen the payslip')),
  })
  const submit = (e) => {
    e.preventDefault()
    const errs = checkForm(form, RULES)
    setErrors(errs)
    if (Object.keys(errs).length) { focusFirstError(); return }
    const [kind, id] = form.scope.split(':')
    start.mutate({ year: Number(form.year), month: Number(form.month),
      entity_id: kind === 'e' ? Number(id) : null, location_id: kind === 's' ? Number(id) : null })
  }
  const rows = (run?.results || []).filter((r) => filter === 'all' || r.status === filter)
  const skipped = (run?.results || []).filter((r) => r.status === 'skipped').length
  const drafts = (run?.results || []).filter((r) => r.record_id && r.record_status === 'draft')
  const okDrafts = drafts.filter((r) => r.status === 'ok')
  const unsent = okDrafts.filter((r) => r.needs_send)
  const finalisable = okDrafts.filter((r) => !r.needs_send && !r.mine)
  const pickedSend = drafts.filter((r) => picked.has(r.record_id) && r.needs_send).map((r) => r.record_id)
  const running = run?.status === 'running'
  const pct = run?.total ? Math.round(100 * run.done / run.total) : 0
  const toggle = (id) => setPicked((p) => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n })

  return (
    <div className="space-y-5" data-testid="payroll-run">
      <form onSubmit={submit} noValidate className="card p-5 grid gap-3 md:grid-cols-[1.2fr_0.8fr_2fr_auto] items-end">
        <div><label className="label label-req" htmlFor="run-month">Month</label>
          <select id="run-month" className="input" value={form.month} onChange={(e) => setForm({ ...form, month: e.target.value })}>
            {MONTHS.map((m, i) => <option key={m} value={i + 1}>{m}</option>)}</select></div>
        <div><label className="label label-req" htmlFor="run-year">Year</label>
          <input id="run-year" type="number" inputMode="numeric" min={2000} max={2100} step={1} className="input" value={form.year}
            onChange={(e) => { setForm({ ...form, year: e.target.value }); setErrors({}) }} {...invalidProps('run-year', errors.year)} />
          {errors.year && <p id="run-year-error" className="field-error" role="alert">{errors.year}</p>}</div>
        <div><label className="label" htmlFor="run-scope">Who</label>
          <select id="run-scope" className="input" value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })}>
            <option value="">Everyone</option>
            <optgroup label="An entity">{entities.filter((x) => x.is_active).map((x) => <option key={x.id} value={`e:${x.id}`}>{x.name}</option>)}</optgroup>
            <optgroup label="A site">{sites.filter((x) => x.is_active).map((x) => <option key={x.id} value={`s:${x.id}`}>{x.name}</option>)}</optgroup>
          </select></div>
        <button className="btn-primary" disabled={start.isPending || running}>{start.isPending ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} />} {start.isPending ? 'Starting…' : 'Run Payroll'}</button>
        <div className="md:col-span-4 flex flex-wrap items-start gap-3">
          <p className="flex-1 min-w-[16rem] text-xs text-slate-500">Each person's pay is computed as a draft (final ones are left as they are). Check the results, send them for finalising, then finalise: final payslips are locked, shown to the employee and used for the monthly files. On the 1st of each month last month runs by itself.</p>
          <button type="button" className="btn-secondary text-xs" onClick={() => setSettings(true)} data-testid="payroll-settings-open"><Settings size={14} aria-hidden="true" /> Payroll Settings</button>
        </div>
        {notComputed.length > 0 && (
          <p className="md:col-span-4 flex items-start gap-1.5 text-xs font-medium text-amber-800" data-testid="run-advances-not-computed">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" /> Salary advances paid to {notComputed.length} {notComputed.length === 1 ? 'person' : 'people'} not computed yet: {notComputed.map((x) => x.name).join(', ')}
          </p>
        )}
        {needsCheck?.days > 0 && (
          <p className="md:col-span-4 flex items-start gap-1.5 text-xs font-medium text-amber-800" data-testid="run-needs-check">
            <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{needsCheck.days} {needsCheck.days === 1 ? 'Day Needs' : 'Days Need'} Check for {needsCheck.people.length} {needsCheck.people.length === 1 ? 'person' : 'people'} (no punch while the camera was down): {needsCheck.people.map((x) => `${x.name} (${x.days.length})`).join(', ')}. Settle them on Attendance before finalising.</span>
          </p>
        )}
      </form>

      {run && (
        <div className="card p-5 space-y-4" data-testid="run-result">
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="font-semibold text-slate-900 flex-1 min-w-0">{MONTHS[run.month - 1]} {run.year} · Run #{run.id}{run.trigger === 'auto' ? ' (automatic)' : ''}</h3>
            <button className="btn-secondary text-xs" onClick={() => saveBlob(`/api/payroll/runs/${run.id}.xlsx`)} disabled={running}><Download size={14} /> Excel</button>
          </div>
          <div>
            <div className="flex justify-between gap-3 text-xs text-slate-500 mb-1.5"><span>{running ? 'Computing…' : run.status === 'failed' ? `Failed: ${run.error}` : 'Done'}</span><span className="shrink-0 tabular-nums" data-testid="run-progress">{run.done} / {run.total}</span></div>
            <div className="h-2 rounded-full bg-slate-100 overflow-hidden"><div className={`h-full rounded-full ${run.status === 'failed' ? 'bg-red-500' : 'bg-brand-600'} transition-all`} style={{ width: `${pct}%` }} /></div>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Show">
            {[['all', `All ${run.results.length}`], ['ok', `OK ${run.ok}`], ['warnings', `Warnings ${run.warned}`], ['failed', `Failed ${run.failed}`], ...(run.locked ? [['final', `Was final ${run.locked}`]] : []), ...(skipped ? [['skipped', `Skipped ${skipped}`]] : [])].map(([k, l]) => (
              <button key={k} aria-pressed={filter === k} onClick={() => setFilter(k)}
                className={`inline-flex min-h-10 items-center px-3 py-1 rounded-full border text-xs font-medium tabular-nums sm:min-h-0 ${filter === k ? 'bg-brand-600 text-white border-brand-600' : 'border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50'}`}>{l}</button>
            ))}
            <span className="flex-1" />
            {unsent.length > 0 && <button className="btn-secondary text-xs" disabled={send.isPending} onClick={() => send.mutate(unsent.map((r) => r.record_id))} data-testid="run-send-ok"><Send size={14} aria-hidden="true" /> {send.isPending ? 'Sending…' : `Send All OK for Finalising (${unsent.length})`}</button>}
            {finalisable.length > 0 && <button className="btn-primary text-xs" disabled={finalise.isPending} onClick={() => finalise.mutate(finalisable.map((r) => r.record_id))} data-testid="run-finalise-ok"><Check size={14} /> {finalise.isPending ? 'Finalising…' : `Finalise All OK (${finalisable.length})`}</button>}
            {pickedSend.length > 0 && <button className="btn-secondary text-xs" disabled={send.isPending} onClick={() => send.mutate(pickedSend)}><Send size={14} aria-hidden="true" /> {send.isPending ? 'Sending…' : `Send Selected (${pickedSend.length})`}</button>}
            {picked.size > 0 && <button className="btn-secondary text-xs" disabled={finalise.isPending} onClick={() => finalise.mutate([...picked])}><Check size={14} /> {finalise.isPending ? 'Finalising…' : `Finalise Selected (${picked.size})`}</button>}
          </div>
          <FormError text={finErr} testid="run-finalise-error" />
          {okDrafts.some((r) => r.mine) && <p className="text-xs text-slate-500" data-testid="run-maker-note">Payslips you computed or sent are finalised by another pay HR person (Payroll Settings).</p>}
          <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[720px]" data-testid="run-table">
              <thead className="table-head"><tr>{['', 'Employee', 'Result', 'Gross', 'Net', 'Payslip', 'Notes'].map((h, i) => <th key={i} className={`px-3 py-2 font-medium whitespace-nowrap ${i === 3 || i === 4 ? 'text-end' : 'text-start'}`}>{h}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map((r) => (
                  <tr key={r.employee_id} className="hover:bg-slate-50" data-testid={`run-row-${r.employee_id}`}>
                    <td className="px-3 py-2">{r.record_status === 'draft' && <input type="checkbox" aria-label={`Select ${r.name}`} checked={picked.has(r.record_id)} onChange={() => toggle(r.record_id)} />}</td>
                    <td className="px-3 py-2 font-medium text-slate-900 max-w-[14rem] truncate" title={r.name}>{r.name}</td>
                    <td className="px-3 py-2"><span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-medium whitespace-nowrap ring-1 ring-inset ${TONE[r.status]}`}>{LABEL[r.status]}</span></td>
                    <td className="px-3 py-2 text-end tabular-nums whitespace-nowrap">{r.gross != null ? money(r.gross, r.currency) : '—'}</td>
                    <td className="px-3 py-2 text-end font-medium text-slate-900 tabular-nums whitespace-nowrap">{r.net != null ? money(r.net, r.currency) : '—'}</td>
                    <td className="px-3 py-2 whitespace-nowrap">
                      {r.record_status === 'final' ? <span className="text-xs text-blue-700">Final <button className="ms-1 inline-flex rounded p-1 align-middle text-slate-500 hover:bg-slate-100 hover:text-red-600" aria-label={`Reopen ${r.name}`} onClick={() => reopen.mutate(r.record_id)}><RotateCcw size={12} /></button></span>
                        : r.record_status === 'draft' ? <span className="text-xs text-slate-500">Draft{r.sent_by && <span className="ms-1 text-slate-600" data-testid={`run-sent-${r.employee_id}`}>· Sent by {r.sent_by}</span>} {!r.mine && !r.needs_send && <button className="ms-1 text-brand-700 hover:underline" aria-label={`Finalise ${r.name}`} onClick={() => finalise.mutate([r.record_id])}>Finalise</button>}</span> : '—'}
                    </td>
                    <td className="px-3 py-2 text-xs text-slate-600 max-w-md">
                      {r.error && <span className={r.status === 'skipped' ? 'text-slate-600' : 'text-red-600'}>{r.error}</span>}
                      {r.warnings?.length > 0 && <details><summary className="cursor-pointer text-amber-700"><AlertTriangle size={12} className="inline me-1" />{plural(r.warnings.length, 'warning')}</summary>
                        <ul className="list-disc ps-4 mt-1 space-y-0.5">{r.warnings.map((w) => <li key={w}>{w}</li>)}</ul></details>}
                      {!r.signed_off && !['failed', 'skipped'].includes(r.status) && <span className="block text-slate-400">attendance not signed off</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {rows.length === 0 && !running && <EmptyState compact title="Nobody in This View" text="Pick another filter above to see the other results." testid="run-empty" />}
          </div>
        </div>
      )}

      {settings && <PayrollSettings entities={entities} entityId={run?.entity_id} onClose={() => setSettings(false)} />}

      {runs.length > 0 && (
        <div className="card p-5">
          <h3 className="text-sm font-semibold text-slate-900 mb-2 flex items-center gap-1.5"><History size={15} aria-hidden="true" /> History</h3>
          <ul className="divide-y divide-slate-100 text-sm" data-testid="run-history">
            {runs.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2.5">
                <button className="font-medium text-brand-700 hover:underline" onClick={() => { setRunId(r.id); setFilter('all'); setPicked(new Set()) }}>#{r.id} · {MONTHS[r.month - 1]} {r.year}</button>
                <span className="text-xs text-slate-500">{r.trigger === 'auto' ? 'automatic' : 'by HR'} · {new Date(r.started_at + 'Z').toLocaleString()}</span>
                <span className="flex-1" />
                <span className="text-xs text-slate-600 tabular-nums">{r.status === 'running' ? `running ${r.done}/${r.total}` : `${r.ok} OK · ${r.warned} warnings · ${r.failed} failed`}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}


/* Phase 7: a company's payroll controls (full HR saves): another pay HR person finalises; the usual pay day */
function PayrollSettings({ entities, entityId, onClose }) {
  const qc = useQueryClient()
  const active = entities.filter((x) => x.is_active)
  const [ent, setEnt] = useState(String(entityId || active.find((x) => x.is_default)?.id || active[0]?.id || ''))
  const [form, setForm] = useState(null)
  const [err, setErr] = useState('')
  const q = useQuery({
    queryKey: ['payroll-controls', ent], enabled: !!ent || active.length === 0,
    queryFn: () => api.get('/api/payroll/controls', { params: ent ? { entity_id: Number(ent) } : {} }).then((r) => r.data),
  })
  const cur = form || (q.data ? { finalise_checker: q.data.finalise_checker, pay_day: String(q.data.pay_day) } : null)
  const save = useMutation({
    mutationFn: () => api.put('/api/payroll/controls', { entity_id: ent ? Number(ent) : null, finalise_checker: cur.finalise_checker,
      pay_day: cur.pay_day === 'last' ? 'last' : Number(cur.pay_day) }).then((r) => r.data),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['payroll-controls'] }); toast.success('Payroll settings saved'); onClose() },
    onError: (e) => setErr(errorText(e, 'Could not save the payroll settings')),
  })
  return (
    <Modal title="Payroll Settings" onClose={onClose} testid="payroll-settings">
      <div className="space-y-4">
        {active.length > 1 && (
          <div><label className="label" htmlFor="ps-entity">Company</label>
            <select id="ps-entity" className="input" value={ent} onChange={(e) => { setEnt(e.target.value); setForm(null); setErr('') }}>
              {active.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></div>
        )}
        {q.isLoading || !cur ? <Loader2 size={18} className="animate-spin text-slate-400" aria-label="Loading" /> : (
          <>
            <label className="flex items-start gap-2 text-sm text-slate-700">
              <input type="checkbox" className="mt-1" checked={cur.finalise_checker} onChange={(e) => setForm({ ...cur, finalise_checker: e.target.checked })} data-testid="ps-checker" />
              <span><span className="font-medium text-slate-900">Finalise Needs a Second Person</span>
                <span className="block text-xs text-slate-500">Who computes payslips sends them for finalising; another pay HR person finalises them. With only one pay HR person who may approve, that person does both and the audit log records it. {q.data.approvers} pay HR {q.data.approvers === 1 ? 'person' : 'people'} may approve here.</span></span>
            </label>
            <div><label className="label" htmlFor="ps-payday">Usual Pay Day</label>
              <select id="ps-payday" className="input" value={cur.pay_day} onChange={(e) => setForm({ ...cur, pay_day: e.target.value })} data-testid="ps-payday">
                <option value="last">The last day of the month</option>
                {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>Day {d} of the next month</option>)}
              </select>
              <p className="mt-1 text-xs text-slate-500">A payment batch's pay date starts from it; the bank file's value date is the pay date.</p></div>
          </>
        )}
        <FormError text={err} testid="ps-error" />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={onClose}>Cancel</button>
          <button type="button" className="btn-primary" disabled={!cur || save.isPending} onClick={() => save.mutate()} data-testid="ps-save">
            {save.isPending && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}{save.isPending ? 'Saving…' : 'Save'}</button>
        </div>
      </div>
    </Modal>
  )
}
