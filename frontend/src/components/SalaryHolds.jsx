import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Loader2, Download, History, Plus, Check, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import api from '../services/api'
import EmployeePick, { usePeopleByIds } from './EmployeePick'
import { money } from '../services/money'
import LoadError from './LoadError'
import LoadingSpinner from './LoadingSpinner'
import { splitErrors, FormError } from './expenseCommon'
import { downloadFile, dateText } from './taxCommon'
import EmptyState from './EmptyState'
import { focusFirstError } from '../services/validate'

/* Payroll → Holds (26 F): skip a person's payroll for some months, or hold their salary out of the bank files. */
const FIELDS = ['employee_id', 'kind', 'from_month', 'to_month', 'reason']
const ym = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
const ymd = (d) => `${ym(d)}-${String(d.getDate()).padStart(2, '0')}`
const KIND = { skip: ['Skip', 'bg-slate-100 text-slate-700'], hold: ['Hold', 'bg-amber-100 text-amber-800'] }

function KindChip({ kind }) {
  const [label, tone] = KIND[kind] || [kind, 'bg-slate-100 text-slate-700']
  return <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${tone}`}>{label}</span>
}

function FieldMsg({ id, text }) {
  return text ? <p id={id} className="field-error" role="alert">{text}</p> : null
}
const errProps = (id, text) => ({ 'aria-invalid': text ? true : undefined, 'aria-describedby': text ? `${id}-error` : undefined })

function NewHold({ refresh }) {
  const blank = { employee_id: '', kind: 'hold', from_month: ym(new Date()), to_month: '', reason: '' }
  const [form, setForm] = useState(blank)
  const [errors, setErrors] = useState({})
  const [error, setError] = useState('')
  const set = (k, v) => { setForm((f) => ({ ...f, [k]: v })); setErrors((x) => ({ ...x, [k]: undefined })); setError('') }
  const create = useMutation({
    mutationFn: (b) => api.post('/api/payroll/holds', b).then((r) => r.data),
    onSuccess: (h) => {
      toast.success(`${h.kind === 'skip' ? 'Payroll skipped' : 'Payment on hold'}: ${h.name}, ${h.span}`)
      setForm(blank)
      refresh()
    },
    onError: (e) => { const r = splitErrors(e, FIELDS, 'Could not save the skip or hold'); setErrors(r.fields); setError(r.text); focusFirstError() },
  })
  const submit = (e) => {
    e.preventDefault()
    const x = {}
    if (!form.employee_id) x.employee_id = 'Pick a person'
    if (!form.from_month) x.from_month = 'A month'
    if (form.kind === 'skip' && !form.to_month) x.to_month = 'A skip needs its last month'
    else if (form.to_month && form.from_month && form.to_month < form.from_month) x.to_month = 'On or after the first month'
    // services/salary_holds.py: a reason of 3+ characters
    if (form.reason.trim().length < 3) x.reason = form.reason.trim() ? 'At least 3 characters' : 'Say why'
    setErrors(x)
    setError('')
    if (Object.keys(x).length) { focusFirstError(); return }
    create.mutate({ employee_id: Number(form.employee_id), kind: form.kind, from_month: form.from_month,
      to_month: form.to_month || null, reason: form.reason.trim() })
  }
  const skip = form.kind === 'skip'
  return (
    <form onSubmit={submit} noValidate className="card p-5 space-y-4" data-testid="hold-form" aria-label="New skip or hold">
      <div>
        <h3 className="font-semibold text-slate-900">New Skip or Hold</h3>
        <ul className="mt-1 text-xs text-slate-500 space-y-0.5">
          <li><strong>Hold payment</strong>: payroll is computed and finalised as usual, but the salary is left out of the bank and cash files until you release it.</li>
          <li><strong>Skip payroll</strong>: the person is not computed at all for those months (a long unpaid absence); it ends by itself after the last month.</li>
        </ul>
      </div>
      <fieldset>
        <legend className="label label-req">Kind</legend>
        <div className="flex flex-wrap gap-4 text-sm">
          {[['hold', 'Hold payment'], ['skip', 'Skip payroll']].map(([k, l]) => (
            <label key={k} className="flex items-center gap-2">
              <input type="radio" name="hold-kind" value={k} checked={form.kind === k} onChange={() => set('kind', k)} disabled={create.isPending} /> {l}
            </label>
          ))}
        </div>
        <FieldMsg id="hold-kind-error" text={errors.kind} />
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="sm:col-span-3">
          <label className="label label-req" htmlFor="hold-employee">Employee</label>
          <EmployeePick id="hold-employee" value={form.employee_id} onChange={(e) => set('employee_id', e.target.value)}
            disabled={create.isPending} {...errProps('hold-employee', errors.employee_id)} placeholder="Select employee…"
            optionLabel={(e) => `${e.name}${e.employee_code ? ` (${e.employee_code})` : ''}${e.department ? ` — ${e.department}` : ''}`} />
          <FieldMsg id="hold-employee-error" text={errors.employee_id} />
        </div>
        <div>
          <label className="label label-req" htmlFor="hold-from">From month</label>
          <input id="hold-from" type="month" className="input" value={form.from_month} onChange={(e) => set('from_month', e.target.value)}
            disabled={create.isPending} {...errProps('hold-from', errors.from_month)} />
          <FieldMsg id="hold-from-error" text={errors.from_month} />
        </div>
        <div>
          <label className={skip ? 'label label-req' : 'label'} htmlFor="hold-to">To month {!skip && <span className="font-normal text-slate-400">(optional)</span>}</label>
          <input id="hold-to" type="month" className="input" value={form.to_month} min={form.from_month || undefined}
            onChange={(e) => set('to_month', e.target.value)} disabled={create.isPending}
            aria-invalid={errors.to_month ? true : undefined} aria-describedby={errors.to_month ? 'hold-to-error' : 'hold-to-hint'} />
          {errors.to_month ? <FieldMsg id="hold-to-error" text={errors.to_month} />
            : <p id="hold-to-hint" className="text-xs text-slate-400 mt-1">{skip ? 'The last month skipped' : 'blank = until released'}</p>}
        </div>
        <div className="sm:col-span-3">
          <label className="label label-req" htmlFor="hold-reason">Reason</label>
          <input id="hold-reason" className="input" maxLength={300} value={form.reason} onChange={(e) => set('reason', e.target.value)}
            disabled={create.isPending} aria-invalid={errors.reason ? true : undefined}
            aria-describedby={errors.reason ? 'hold-reason-error' : 'hold-reason-hint'} />
          {errors.reason ? <FieldMsg id="hold-reason-error" text={errors.reason} />
            : <p id="hold-reason-hint" className="text-xs text-slate-400 mt-1">For HR; the worker doesn't see it</p>}
        </div>
      </div>
      <FormError text={error} testid="hold-form-error" />
      <button type="submit" className="btn-primary" disabled={create.isPending}>
        {create.isPending ? <Loader2 size={15} className="animate-spin" /> : <Plus size={15} />} {create.isPending ? 'Saving…' : skip ? 'Skip Payroll' : 'Hold Payment'}
      </button>
    </form>
  )
}

function HoldRow({ h, currency, refresh }) {
  const [mode, setMode] = useState(null)              // 'release' | 'remove'
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const done = (msg) => { toast.success(msg); setMode(null); setNote(''); refresh() }
  const release = useMutation({
    mutationFn: () => api.post(`/api/payroll/holds/${h.id}/release`, { note: note.trim() || null }).then((r) => r.data),
    onSuccess: () => done(`Released: ${h.name}'s salary goes in the released salaries file`),
    onError: (e) => setError(splitErrors(e, [], 'Could not release the salary').toast),
  })
  const remove = useMutation({
    mutationFn: () => api.delete(`/api/payroll/holds/${h.id}`),
    onSuccess: () => done(`Removed the ${h.kind} for ${h.name}`),
    onError: (e) => setError(splitErrors(e, [], `Could not remove the ${h.kind}`).toast),
  })
  const open = (m) => { setMode(mode === m ? null : m); setError('') }
  const busy = release.isPending || remove.isPending
  return (
    <>
      <tr data-testid={`hold-row-${h.id}`}>
        <td className="px-3 py-2"><p className="max-w-[14rem] truncate font-medium text-slate-900" title={h.name}>{h.name}</p>{h.code && <p className="text-xs text-slate-400">{h.code}</p>}</td>
        <td className="px-3 py-2"><KindChip kind={h.kind} /></td>
        <td className="px-3 py-2 whitespace-nowrap">{h.span}</td>
        <td className="px-3 py-2 text-slate-600 max-w-xs [overflow-wrap:anywhere]">{h.reason || '—'}
          {h.source === 'sheet' && <span className="ms-1 px-2 py-0.5 rounded-full text-xs bg-blue-50 text-blue-700">From the sheet</span>}</td>
        <td className="px-3 py-2 whitespace-nowrap">{h.kind === 'hold' ? money(h.held_total || 0, currency) : '—'}</td>
        <td className="px-3 py-2 whitespace-nowrap text-xs text-slate-500">{dateText(h.created_at)}{h.by ? ` · ${h.by}` : ''}</td>
        <td className="px-3 py-2 text-end whitespace-nowrap">
          {h.kind === 'hold' && <button className="btn-secondary text-xs me-1" aria-expanded={mode === 'release'} aria-label={`Release ${h.name}`} onClick={() => open('release')} disabled={busy}><Check size={13} /> Release</button>}
          <button className="btn-secondary text-xs" aria-expanded={mode === 'remove'} aria-label={`Remove the ${h.kind} for ${h.name}`} onClick={() => open('remove')} disabled={busy}><Trash2 size={13} /> Remove</button>
        </td>
      </tr>
      {mode && (
        <tr>
          <td colSpan={7} className="px-3 pb-3">
            {mode === 'release' ? (
              <form className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2" aria-label={`Release ${h.name}`} noValidate
                onSubmit={(e) => { e.preventDefault(); setError(''); release.mutate() }}>
                <label className="label" htmlFor={`release-note-${h.id}`}>Note <span className="font-normal text-slate-400">(optional)</span></label>
                <input id={`release-note-${h.id}`} className="input" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} disabled={busy} />
                <p className="text-xs text-slate-500">The held months are paid by the released salaries file (below); months from now on are paid as usual.</p>
                <FormError text={error} />
                <div className="flex flex-wrap gap-2 justify-end">
                  <button type="button" className="btn-secondary text-xs" onClick={() => setMode(null)} disabled={busy}>Cancel</button>
                  <button type="submit" className="btn-primary text-xs" disabled={busy} data-testid={`hold-release-${h.id}`}>
                    {release.isPending ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} {release.isPending ? 'Releasing…' : 'Release the Salary'}</button>
                </div>
              </form>
            ) : (
              <div className="rounded-lg border border-red-200 bg-red-50/50 p-3 space-y-2" role="group" aria-label={`Remove the ${h.kind} for ${h.name}`}>
                <p className="text-sm text-slate-700">Remove this {h.kind === 'skip' ? 'skip' : 'hold'} for {h.name} ({h.span})? It is undone as if never set.</p>
                <FormError text={error} />
                <div className="flex flex-wrap gap-2 justify-end">
                  <button type="button" className="btn-secondary text-xs" onClick={() => setMode(null)} disabled={busy}>Keep It</button>
                  <button type="button" className="btn-primary bg-red-600 hover:bg-red-700 text-xs" disabled={busy} onClick={() => { setError(''); remove.mutate() }} data-testid={`hold-remove-${h.id}`}>
                    {remove.isPending ? <Loader2 size={13} className="animate-spin" /> : <Trash2 size={13} />} {remove.isPending ? 'Removing…' : 'Yes, Remove'}</button>
                </div>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  )
}

function ReleasedFile() {
  const today = new Date()
  const [range, setRange] = useState(() => ({ start: ymd(new Date(today.getFullYear(), today.getMonth(), today.getDate() - 30)), end: ymd(today) }))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const download = async () => {
    setBusy(true)
    setError(await downloadFile('/api/payroll/holds/released.csv', range, 'Released_salaries.csv', 'Could not download the file'))
    setBusy(false)
  }
  return (
    <div className="card p-5 space-y-3" data-testid="released-file">
      <div>
        <h3 className="font-semibold text-slate-900">Released Salaries File</h3>
        <p className="text-xs text-slate-500">A bank (NEFT) file of the held salaries released in these dates, to pay them once.</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <div><label className="label" htmlFor="released-start">From</label>
          <input id="released-start" type="date" className="input" value={range.start} onChange={(e) => { setRange({ ...range, start: e.target.value }); setError('') }} /></div>
        <div><label className="label" htmlFor="released-end">To</label>
          <input id="released-end" type="date" className="input" value={range.end} min={range.start} onChange={(e) => { setRange({ ...range, end: e.target.value }); setError('') }} /></div>
        <button type="button" className="btn-secondary" onClick={download} disabled={busy || !range.start || !range.end || range.end < range.start}>
          {busy ? <Loader2 size={14} className="animate-spin" /> : <Download size={14} />} {busy ? 'Downloading…' : 'Download'}</button>
      </div>
      {range.start && range.end && range.end < range.start && <p className="field-error" role="alert">The end date is before the start date</p>}
      <FormError text={error} />
    </div>
  )
}

export default function SalaryHolds() {
  const qc = useQueryClient()
  const [showHistory, setShowHistory] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['payroll-holds'] })
  const active = useQuery({ queryKey: ['payroll-holds', true], queryFn: () => api.get('/api/payroll/holds', { params: { active: true } }).then((r) => r.data) })
  const all = useQuery({ queryKey: ['payroll-holds', false], enabled: showHistory,
    queryFn: () => api.get('/api/payroll/holds', { params: { active: false } }).then((r) => r.data) })
  const holders = usePeopleByIds([...(active.data || []), ...(all.data || [])].map((h) => h.employee_id))
  const currency = Object.fromEntries((holders.data || []).map((e) => [e.id, e.currency || 'INR']))
  const activeIds = new Set((active.data || []).map((h) => h.id))
  const history = (all.data || []).filter((h) => h.released_at || !activeIds.has(h.id))
  return (
    <div className="space-y-5" data-testid="salary-holds">
      <div className="card p-5 space-y-3">
        <h3 className="font-semibold text-slate-900">On Hold Now</h3>
        {active.isLoading ? <LoadingSpinner /> : active.isError ? (
          <LoadError compact error={active.error} onRetry={active.refetch} retrying={active.isFetching} fallback="Could not load the holds" />
        ) : active.data.length === 0 ? <EmptyState compact title="Nobody's Payroll Is Skipped or Held" testid="holds-empty" text="Use the form below to hold someone's payment or skip their payroll for some months." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[760px]" data-testid="holds-table">
              <thead className="table-head"><tr>{['Person', 'Kind', 'Months', 'Reason', 'Held So Far', 'Since', ''].map((x, i) => <th key={i} className="px-3 py-2 text-start font-medium">{x}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {active.data.map((h) => <HoldRow key={h.id} h={h} currency={currency[h.employee_id]} refresh={refresh} />)}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <NewHold refresh={refresh} />

      <ReleasedFile />

      <div className="card p-4 space-y-3">
        <button type="button" className="text-sm font-semibold text-slate-700 flex items-center gap-1.5" aria-expanded={showHistory} onClick={() => setShowHistory((s) => !s)}>
          <History size={15} aria-hidden="true" /> History {showHistory ? '(Hide)' : '(Show)'}
        </button>
        {showHistory && (all.isLoading ? <LoadingSpinner /> : all.isError ? (
          <LoadError compact error={all.error} onRetry={all.refetch} retrying={all.isFetching} fallback="Could not load the history" />
        ) : history.length === 0 ? <EmptyState compact title="Nothing Released or Ended Yet" text="Holds you release and skips that end are listed here." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm min-w-[720px]" data-testid="holds-history">
              <thead className="table-head"><tr>{['Person', 'Kind', 'Months', 'Reason', 'Released'].map((x) => <th key={x} className="px-3 py-2 text-start font-medium">{x}</th>)}</tr></thead>
              <tbody className="divide-y divide-slate-100">
                {history.map((h) => (
                  <tr key={h.id}>
                    <td className="px-3 py-2"><p className="max-w-[14rem] truncate font-medium text-slate-900" title={h.name}>{h.name}</p>{h.code && <p className="text-xs text-slate-400">{h.code}</p>}</td>
                    <td className="px-3 py-2"><KindChip kind={h.kind} /></td>
                    <td className="px-3 py-2 whitespace-nowrap">{h.span}</td>
                    <td className="px-3 py-2 text-slate-600 max-w-xs break-words">{h.reason || '—'}</td>
                    <td className="px-3 py-2 text-xs text-slate-600">
                      {h.released_at ? <>{dateText(h.released_at)}{h.released_by ? ` · ${h.released_by}` : ''}{h.release_note && <span className="block text-slate-500">{h.release_note}</span>}</>
                        : <span className="text-slate-400">Ended</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </div>
    </div>
  )
}
